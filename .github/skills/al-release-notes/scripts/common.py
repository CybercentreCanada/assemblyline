import json
import re
from pathlib import Path

_STABLE_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)\.stable(\d+)$")


def parse_stable_tag(tag):
    m = _STABLE_RE.match(tag)
    return tuple(int(g) for g in m.groups()) if m else None


def parse_ls_remote(output):
    """Tag names from `git ls-remote --tags` output; annotated tags' `^{}` lines name the same tag."""
    tags = set()
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[1].startswith("refs/tags/"):
            tags.add(parts[1][len("refs/tags/"):].strip().removesuffix("^{}"))
    return tags


def latest_stable(tags):
    stable = [t for t in tags if parse_stable_tag(t)]
    return max(stable, key=parse_stable_tag) if stable else None


def repos_behind(tags_by_repo):
    """The newest stable tag in any repo, and each repo whose own newest stable tag is older (None if it has none)."""
    newest_by_repo = {repo: latest_stable(tags) for repo, tags in tags_by_repo.items()}
    known = [t for t in newest_by_repo.values() if t]
    if not known:
        return None, {}
    newest = normalize_tag(max(known, key=parse_stable_tag))
    return newest, {repo: tag and normalize_tag(tag) for repo, tag in newest_by_repo.items()
                    if tag is None or parse_stable_tag(tag) < parse_stable_tag(newest)}


def normalize_tag(tag):
    return tag[1:] if tag.startswith("v") else tag


def find_tag(name, tags):
    if name in tags:
        return name
    wanted = normalize_tag(name)
    for tag in tags:
        if normalize_tag(tag) == wanted:
            return tag
    return None


def shared_base_tag(tags_by_repo, before=None):
    if not tags_by_repo:
        return None
    shared = None
    for tags in tags_by_repo.values():
        names = {normalize_tag(t) for t in tags if parse_stable_tag(t)}
        shared = names if shared is None else shared & names
    if before is not None:
        limit = parse_stable_tag(before)
        if limit is None:
            return None
        shared = {n for n in shared if parse_stable_tag(n) < limit}
    return max(shared, key=parse_stable_tag) if shared else None


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"

_CREDIT_ASSOCIATIONS = {"CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "NONE"}


def scrub(text, patterns):
    text = text or ""
    for pattern in patterns:
        text = re.sub(pattern, "[redacted]", text)
    return text


def truncate(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit] + "…[truncated]"


def is_credit_eligible(association, login, staff_handles, staff_login_patterns=()):
    if login.endswith("[bot]"):
        return False
    if login.lower() in {h.lower() for h in staff_handles}:
        return False
    if any(p.lower() in login.lower() for p in staff_login_patterns):
        return False
    return association in _CREDIT_ASSOCIATIONS


def load_config(path=DEFAULT_CONFIG_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


_MERGE_PR_RE = re.compile(r"^Merge pull request #(\d+)")
_SQUASH_PR_RE = re.compile(r"\(#(\d+)\)$")
def pr_number_from_subject(subject):
    m = _MERGE_PR_RE.match(subject) or _SQUASH_PR_RE.search(subject)
    return int(m.group(1)) if m else None


ID_RE = re.compile(r"^[a-z0-9-]+#\d+$")
_REF_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+(?:([\w.-]+)/([\w.-]+))?#(\d+)", re.IGNORECASE
)
_MENTION_RE = re.compile(r"https?://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)\b"
                         r"|(?<![\w/#&.-])(?:([\w.-]+)/([\w.-]+))?#(\d+)\b")
_BUMP_RE = re.compile(r"^Bump (\S+) from (\S+) to (\S+)")
_MANIFEST_RE = re.compile(r"(?:^|/)(?:pyproject\.toml|setup\.py|requirements[^/]*\.txt|package\.json|Cargo\.toml)$")


def manifest_changes(file_entries):
    """Added and removed lines of each dependency manifest in a PR's file list (from GitHub's `patch`)."""
    changes = []
    for entry in file_entries:
        if not _MANIFEST_RE.search(entry["filename"]):
            continue
        lines = (entry.get("patch") or "").splitlines()
        added = [l[1:].strip() for l in lines if l.startswith("+") and not l.startswith("+++") and l[1:].strip()]
        removed = [l[1:].strip() for l in lines if l.startswith("-") and not l.startswith("---") and l[1:].strip()]
        if added or removed:
            changes.append({"file": entry["filename"], "added": added, "removed": removed})
    return changes


def make_id(repo, number):
    return f"{repo}#{number}"


def parse_id(item_id):
    if not ID_RE.fullmatch(item_id):
        raise ValueError(f"malformed id: {item_id!r}")
    repo, number = item_id.split("#")
    return repo, int(number)


def short_repo(repo):
    return repo.removeprefix("assemblyline-") if repo != "assemblyline" else repo


def link_text(item_id):
    repo, number = parse_id(item_id)
    return f"{short_repo(repo)}#{number}"


def id_sort_key(item_id, repos):
    repo, number = parse_id(item_id)
    return (repos.index(repo) if repo in repos else len(repos), number)


def linked_issue_refs(body, repo, owner, allowed, mentions=False):
    """Issue references in a PR body: closing keywords only, or, with mentions=True, every `#N`,
    `owner/repo#N` and `https://github.com/owner/repo/issues/N`."""
    if not body:
        return []
    refs = []
    for m in (_MENTION_RE if mentions else _REF_RE).finditer(body):
        groups = m.groups()
        if len(groups) == 6:
            groups = groups[:3] if groups[2] is not None else groups[3:]
        org, name, number = groups
        if org is None:
            ref = (repo, int(number))
        elif org.lower() == owner.lower() and name in allowed:
            ref = (name, int(number))
        else:
            continue
        if ref not in refs:
            refs.append(ref)
    return refs


def parse_dependency_bump(title):
    m = _BUMP_RE.match(title)
    if not m:
        return None
    return {"package": m.group(1), "from": m.group(2), "to": m.group(3)}


def first_parent_chain(commits):
    if not commits:
        return []
    by_sha = {c["sha"]: c for c in commits}
    referenced = {p["sha"] for c in commits for p in c["parents"]}
    tips = [sha for sha in by_sha if sha not in referenced]
    if len(tips) != 1:
        raise ValueError(f"expected exactly one tip commit, found {len(tips)}")
    chain = []
    sha = tips[0]
    while sha in by_sha:
        commit = by_sha[sha]
        chain.append(commit)
        parents = commit["parents"]
        if not parents:
            break
        sha = parents[0]["sha"]
    return chain


def nested_pr_numbers(commit, by_sha, mainline):
    """PR numbers in the history a merge commit brought in through its second and later parents."""
    numbers = []
    stack = [p["sha"] for p in reversed(commit["parents"][1:])]
    seen = set()
    while stack:
        sha = stack.pop()
        if sha in seen or sha in mainline or sha not in by_sha:
            continue
        seen.add(sha)
        side = by_sha[sha]
        n = pr_number_from_subject(side["commit"]["message"].split("\n", 1)[0])
        if n is not None and n not in numbers:
            numbers.append(n)
        stack.extend(p["sha"] for p in reversed(side["parents"]))
    return numbers
