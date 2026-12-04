import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from runlog import fetch_metrics
from diffs import DEFAULT_DIFF_MAX_LINES, DEFAULT_INTERFACE_MAX_LINES, DEFAULT_THIN_LIMIT, full_diff, interface_lines, is_thin
from common import (DEFAULT_CONFIG_PATH, find_tag, first_parent_chain, is_credit_eligible, latest_stable, repos_behind,
                    linked_issue_refs, load_config, make_id, manifest_changes, nested_pr_numbers, normalize_tag,
                    parse_dependency_bump, parse_ls_remote, parse_stable_tag,
                    pr_number_from_subject, scrub, shared_base_tag, truncate)

API = "https://api.github.com"
DIFF_MODES = ("none", "full", "fallback")


REQUIRED_CONFIG_KEYS = ("owner", "repos", "branch", "scrub_patterns", "umbrella_repo", "max_body_chars",
                        "staff_handles")


NULL_DIFF = {"diff": None, "diff_truncated": False, "diff_partial_files": [], "diff_omitted_files": []}


class NotFound(Exception):
    pass


class RateLimited(Exception):
    pass


class IncompleteWindow(Exception):
    pass


class TagProblem(Exception):
    pass


def make_get_json(token: str | None) -> Callable[[str], Any]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "al-release-notes"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    def get_json(url: str) -> Any:
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                raise NotFound(url) from e
            if e.code in (403, 429):
                raise RateLimited(url) from e
            raise

    return get_json


def compare_commits(get_json, repo: str, base: str, head: str) -> list[dict]:
    commits: list[dict] = []
    page = 1
    while True:
        data = get_json(f"{API}/repos/{repo}/compare/{base}...{head}?per_page=100&page={page}")
        total = data["total_commits"]
        batch = data["commits"]
        commits.extend(batch)
        if len(commits) >= total or not batch:
            break
        page += 1
    if len(commits) < total:
        raise IncompleteWindow(f"{repo} {base}...{head}: got {len(commits)} of {total} commits")
    return commits


def pr_file_entries(get_json, repo: str, number: int) -> list[dict]:
    files: list[dict] = []
    page = 1
    while True:
        batch = get_json(f"{API}/repos/{repo}/pulls/{number}/files?per_page=100&page={page}")
        files.extend(batch)
        if len(batch) != 100:
            return files
        page += 1


_MERGE_BRANCH = re.compile(r"^(Merge (?:remote-tracking )?branch)\b.*$")


def _redact_merge(subject: str) -> str:
    return _MERGE_BRANCH.sub(r"\1 [redacted]", subject)


def build_repo_prs(repo: str, base: str, end: str, config: dict, get_json) -> dict:
    owner = config["owner"]
    full = f"{owner}/{repo}"
    patterns = config["scrub_patterns"]
    limit = config["max_body_chars"]
    staff = config["staff_handles"]
    staff_patterns = config.get("staff_login_patterns", [])
    allowed = set(config["repos"]) | {config["umbrella_repo"]}
    diff_mode = config.get("diff_mode", "none")
    diff_max_lines = config.get("diff_max_lines", DEFAULT_DIFF_MAX_LINES)
    thin_limit = config.get("thin_body_chars", DEFAULT_THIN_LIMIT)
    interface_max = config.get("interface_max_lines", DEFAULT_INTERFACE_MAX_LINES)

    def clean(text: str | None) -> str:
        return truncate(scrub(text, patterns), limit)

    commits = compare_commits(get_json, full, base, end)
    by_sha = {commit["sha"]: commit for commit in commits}
    chain = first_parent_chain(commits)
    mainline = {commit["sha"] for commit in chain}
    numbers: list[int] = []
    unattributed = []
    for commit in chain:
        subject = commit["commit"]["message"].split("\n", 1)[0]
        n = pr_number_from_subject(subject)
        if n is None:
            unattributed.append({"repo": repo, "sha": commit["sha"],
                                 "subject": _redact_merge(scrub(subject, patterns))})
            continue
        for m in [n, *nested_pr_numbers(commit, by_sha, mainline)]:
            if m not in numbers:
                numbers.append(m)

    prs = []
    thin_numbers = set()
    for n in numbers:
        try:
            data = get_json(f"{API}/repos/{full}/pulls/{n}")
            entries = pr_file_entries(get_json, full, n)
        except NotFound:
            stub: dict = {}
            if diff_mode != "none":
                stub.update(NULL_DIFF)
            if diff_mode == "fallback":
                stub["interface_changes"] = []
            prs.append({"id": make_id(repo, n), "repo": repo, "number": n, "title": "", "body": "",
                        "url": f"https://github.com/{full}/pull/{n}", "author": "", "credit_eligible": False,
                        "labels": [], "files": [], "merged_at": "", "linked_issues": [], "dependency": None,
                        "dependency_changes": [], "skipped": {"reason": "fetch failed"}, **stub})
            continue
        login = data["user"]["login"]
        title = scrub(data["title"], patterns)
        body = scrub(data["body"], patterns)
        dependency = parse_dependency_bump(title)
        linked = []
        # Bump bodies quote upstream changelogs, whose bare #N belong to another project.
        for issue_repo, issue_number in linked_issue_refs(body, repo, owner, allowed, mentions=dependency is None):
            try:
                issue = get_json(f"{API}/repos/{owner}/{issue_repo}/issues/{issue_number}")
            except NotFound:
                continue
            if "pull_request" in issue:
                continue
            reporter = issue["user"]["login"]
            linked.append({"id": make_id(issue_repo, issue_number), "title": scrub(issue["title"], patterns),
                           "body": clean(issue["body"]), "url": issue["html_url"], "reporter": reporter,
                           "credit_eligible": is_credit_eligible(issue["author_association"], reporter,
                                                                 staff, staff_patterns)})
        changes = [{"file": ch["file"], "added": [scrub(l, patterns) for l in ch["added"]],
                    "removed": [scrub(l, patterns) for l in ch["removed"]]} for ch in manifest_changes(entries)]
        # thin stays out of prs.json (the model doesn't need it); it is recorded in run.json.
        thin = is_thin(body, [i["body"] for i in linked], thin_limit)
        if thin:
            thin_numbers.add(n)
        extra: dict = {}
        if diff_mode == "full" or (diff_mode == "fallback" and thin):
            result = full_diff(entries, diff_max_lines)
            extra.update(result, diff=scrub(result["diff"], patterns) if result["diff"] else None,
                         diff_partial_files=[scrub(p, patterns) for p in result["diff_partial_files"]],
                         diff_omitted_files=[scrub(p, patterns) for p in result["diff_omitted_files"]])
        elif diff_mode == "fallback":
            extra.update(NULL_DIFF)
        if diff_mode == "fallback":
            extra["interface_changes"] = [
                {"file": scrub(i["file"], patterns), "sign": i["sign"], "line": scrub(i["line"], patterns)}
                for i in interface_lines(entries, interface_max)]
        prs.append({
            "id": make_id(repo, n),
            "repo": repo,
            "number": n,
            "title": title,
            "body": truncate(body, limit),
            "url": data["html_url"],
            "author": login,
            "credit_eligible": is_credit_eligible(data["author_association"], login, staff, staff_patterns),
            "labels": [label["name"] for label in data["labels"]],
            "files": [f["filename"] for f in entries],
            "merged_at": data["merged_at"] or "",
            "linked_issues": linked,
            "dependency": dependency,
            "dependency_changes": changes,
            "skipped": None,
            **extra,
        })

    prs.sort(key=lambda p: (p["merged_at"], p["number"]))
    return {"prs": prs, "unattributed_commits": unattributed,
            "thin_pr_ids": [p["id"] for p in prs if p["number"] in thin_numbers]}


def resolve_token(environ: Mapping[str, str]) -> str | None:
    return environ.get("AL_NOTES_GITHUB_TOKEN") or None


def list_tags(repo: str) -> set[str]:
    result = subprocess.run(
        ["git", "ls-remote", "--tags", f"https://github.com/{repo}.git"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return parse_ls_remote(result.stdout)


def resolve_window(tags_by_repo: dict[str, set[str]], base: str | None, end: str | None,
                   branch: str, branch_overrides: dict[str, str] | None = None) -> dict:
    def problem(message: str) -> TagProblem:
        newest = ", ".join(f"{repo} {latest_stable(tags) or 'none'}"
                           for repo, tags in tags_by_repo.items())
        return TagProblem(f"{message} Newest stable tag per repo: {newest}")

    given = [t for t in (base, end) if t is not None]
    for tag in given:
        if parse_stable_tag(tag) is None:
            raise problem(f"'{tag}' is not a stable tag.")
    for tag in given:
        missing = [repo for repo, tags in tags_by_repo.items() if find_tag(tag, tags) is None]
        if missing:
            raise problem(f"Tag '{tag}' is missing from {', '.join(missing)}.")
    if base is None:
        base = shared_base_tag(tags_by_repo, before=end)
        if base is None:
            raise problem("No stable tag is shared by all repos.")
    base = normalize_tag(base)
    if end is not None:
        end = normalize_tag(end)
        if parse_stable_tag(base) >= parse_stable_tag(end):
            raise problem(f"Base '{base}' must be older than end '{end}'.")
    end_ref = end if end is not None else branch
    overrides = branch_overrides or {}
    refs = {repo: [find_tag(base, tags),
                   find_tag(end, tags) if end is not None else overrides.get(repo, branch)]
            for repo, tags in tags_by_repo.items()}
    newest, behind = repos_behind(tags_by_repo)
    return {"base_tag": base, "end_ref": end_ref, "end_is_tag": end is not None, "refs": refs,
            "newest_tag": newest, "tags_behind": behind}


def build_release(release: str, window: dict, config: dict, get_json) -> dict:
    repos = config["repos"]
    prs: list[dict] = []
    unattributed: list[dict] = []
    thin_ids: list[str] = []
    for repo in repos:
        base_name, end_name = window["refs"][repo]
        result = build_repo_prs(repo, base_name, end_name, config, get_json)
        prs.extend(result["prs"])
        unattributed.extend(result["unattributed_commits"])
        thin_ids.extend(result.get("thin_pr_ids", []))
    end_date = None
    if window["end_is_tag"]:
        end_date = max(
            get_json(f"{API}/repos/{config['owner']}/{repo}/commits/{window['refs'][repo][1]}")
            ["commit"]["committer"]["date"] for repo in repos)[:10]
    return {"release": release, "base_tag": window["base_tag"], "end_ref": window["end_ref"],
            "end_date": end_date, "end_refs": {repo: window["refs"][repo][1] for repo in repos},
            "newest_tag": window["newest_tag"], "tags_behind": window["tags_behind"],
            "repos": list(repos), "prs": prs, "unattributed_commits": unattributed, "thin_pr_ids": thin_ids}


def main(argv: list[str] | None = None, *, get_json=None, list_tags=list_tags,
         environ: Mapping[str, str] = os.environ,
         now: Callable[[], str] = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")) -> int:
    parser = argparse.ArgumentParser(description="Fetch merged PRs for an AssemblyLine release across repos.")
    parser.add_argument("--release", required=True)
    parser.add_argument("--base")
    parser.add_argument("--end")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--out", default="prs.json")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")

    def fail(message: str) -> int:
        print(f"error: {message}".replace("\n", " "), file=sys.stderr)
        return 1

    try:
        config = load_config(args.config)
        owner, repos, branch = config["owner"], config["repos"], config["branch"]
        for key in REQUIRED_CONFIG_KEYS:
            config[key]
        branch_overrides = config.get("branch_overrides", {})
        if not isinstance(branch_overrides, dict) or any(
                repo not in repos or not isinstance(name, str) or not name
                for repo, name in branch_overrides.items()):
            raise ValueError("'branch_overrides' must map configured repos to branch names")
        if config.get("diff_mode", "none") not in DIFF_MODES:
            raise ValueError(f"'diff_mode' must be one of {', '.join(DIFF_MODES)}")
        for key in ("diff_max_lines", "thin_body_chars", "interface_max_lines"):
            value = config.get(key, 1)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"'{key}' must be an integer >= 1")
    except (OSError, ValueError, KeyError, TypeError) as e:
        return fail(f"cannot read config {args.config}: {e!r}")

    token = resolve_token(environ)
    if not token:
        print("error: AL_NOTES_GITHUB_TOKEN is not set. Create a fine-grained GitHub token with "
              "\"Public repositories (read-only)\" access and export it as AL_NOTES_GITHUB_TOKEN.",
              file=sys.stderr)
        return 5

    diff_mode = config.get("diff_mode", "none")
    started = now()
    tags_by_repo: dict[str, set[str]] = {}
    try:
        for repo in repos:
            tags_by_repo[repo] = list_tags(f"{owner}/{repo}")
    except subprocess.CalledProcessError as e:
        return fail(f"git ls-remote failed (exit {e.returncode}): {(e.stderr or '').strip()}")
    except OSError as e:
        return fail(f"could not run git: {e}")

    try:
        window = resolve_window(tags_by_repo, args.base, args.end, branch, branch_overrides)
    except TagProblem as e:
        print(str(e), file=sys.stderr)
        return 2
    if window["tags_behind"]:
        behind = ", ".join(f"{repo} ({tag or 'none'})" for repo, tag in window["tags_behind"].items())
        print(f"warning: newest stable tags differ: newest is {window['newest_tag']}; behind: {behind}",
              file=sys.stderr)

    if get_json is None:
        get_json = make_get_json(token)
    try:
        result = build_release(args.release, window, config, get_json)
    except NotFound as e:
        return fail(f"GitHub returned 404 for {e} (check config 'branch', 'branch_overrides' and repo names)")
    except RateLimited:
        print("GitHub rate limit reached (or access denied). Check that AL_NOTES_GITHUB_TOKEN "
              "is a valid GitHub token and retry.", file=sys.stderr)
        return 3
    except IncompleteWindow as e:
        print(f"Incomplete commit window: {e}", file=sys.stderr)
        return 4
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        return fail(f"GitHub API request failed: {e}")
    except TimeoutError as e:
        return fail(f"GitHub API request timed out: {e}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return fail(f"GitHub API returned an unreadable response: {e}")
    except ValueError as e:
        return fail(f"unexpected commit history: {e}")
    except re.error as e:
        return fail(f"invalid scrub pattern in config: {e}")

    thin_ids = result.pop("thin_pr_ids", [])
    prs_text = json.dumps(result, ensure_ascii=False, indent=2)
    try:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(prs_text)
    except OSError as e:
        return fail(f"cannot write {args.out}: {e}")
    run_path = Path(args.out).with_name("run.json")
    metrics = fetch_metrics(result, prs_text, diff_mode, started, now(), thin_ids)
    try:
        with open(run_path, "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)
    except OSError as e:
        return fail(f"cannot write {run_path}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


