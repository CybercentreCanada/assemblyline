from fetch import API, build_repo_prs
from fakes import fake_get_json

R = "CybercentreCanada/assemblyline-base"
P = f"{API}/repos/{R}"
CFG = {"repo": R, "scrub_patterns": [r"\bAL-\d+\b", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"],
       "staff_handles": [], "max_body_chars": 80}

def c(sha, *parents, subject):
    return {"sha": sha, "parents": [{"sha": p} for p in parents], "commit": {"message": subject}}

def pr(n, title, body, login, assoc, merged, labels=()):
    return {"number": n, "title": title, "body": body, "user": {"login": login}, "author_association": assoc,
            "labels": [{"name": l} for l in labels], "merged_at": merged,
            "html_url": f"https://github.com/{R}/pull/{n}"}

O = "CybercentreCanada"
U = f"{API}/repos/{O}/assemblyline"
CFG2 = {"owner": O, "repos": ["assemblyline-base", "assemblyline-rust"], "umbrella_repo": "assemblyline",
        "scrub_patterns": CFG["scrub_patterns"], "staff_handles": [], "staff_login_patterns": ["cccs"],
        "max_body_chars": 4000}

def issue(n, repo, login, assoc):
    return {"number": n, "title": f"Issue {n}", "body": None, "user": {"login": login},
            "author_association": assoc, "html_url": f"https://github.com/{O}/{repo}/issues/{n}"}

V2 = {
    f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 5, "commits": [
        c("m1", "base", "x", subject="Merge pull request #2220 from someone/safelist"),
        c("q1", "m1", subject="Bump pillow from 12.3.0 to 13.0.0 (#2231)"),
        c("q2", "q1", subject="Bump the pip group across 1 directory with 2 updates (#2232)"),
        c("d1d1d1d1d1", "q2", subject="Bump version AL-140"),
        c("m2", "d1d1d1d1d1", "y", subject="Merge pull request #2240 from CybercentreCanada/gone")]},
    f"{P}/pulls/2220": pr(2220, "Bound tag safelist patterns",
                          "Fixes CybercentreCanada/assemblyline#444, closes #12, closes #13, "
                          "fixes CybercentreCanada/other#9", "cccs-rs", "CONTRIBUTOR", "2026-10-01T00:00:00Z"),
    f"{P}/pulls/2220/files?per_page=100&page=1": [{"filename": "assemblyline/odm/models/tagging.py"}],
    f"{U}/issues/444": issue(444, "assemblyline", "jpl1337", "CONTRIBUTOR"),
    f"{P}/issues/12": issue(12, "assemblyline-base", "cccs-jh", "CONTRIBUTOR"),
    f"{P}/pulls/2231": pr(2231, "Bump pillow from 12.3.0 to 13.0.0", "Fixes CVE-2026-1234",
                          "dependabot[bot]", "NONE", "2026-10-02T00:00:00Z"),
    f"{P}/pulls/2231/files?per_page=100&page=1": [{"filename": "setup.py"}],
    f"{P}/pulls/2232": pr(2232, "Bump the pip group across 1 directory with 2 updates", None,
                          "dependabot[bot]", "NONE", "2026-10-03T00:00:00Z"),
    f"{P}/pulls/2232/files?per_page=100&page=1": [{"filename": "setup.py"}],
}

def test_build_repo_prs_v2():
    g = fake_get_json(V2)
    doc = build_repo_prs("assemblyline-base", "a", "b", CFG2, g)
    ids = [p["id"] for p in doc["prs"]]
    assert ids == ["assemblyline-base#2240", "assemblyline-base#2220", "assemblyline-base#2231", "assemblyline-base#2232"]
    by = {p["id"]: p for p in doc["prs"]}
    fix = by["assemblyline-base#2220"]
    assert fix["repo"] == "assemblyline-base" and fix["number"] == 2220
    assert fix["credit_eligible"] is False and fix["dependency"] is None and fix["skipped"] is None
    assert fix["linked_issues"] == [
        {"id": "assemblyline#444", "title": "Issue 444", "body": "", "url": f"https://github.com/{O}/assemblyline/issues/444",
         "reporter": "jpl1337", "credit_eligible": True},
        {"id": "assemblyline-base#12", "title": "Issue 12", "body": "", "url": f"https://github.com/{O}/assemblyline-base/issues/12",
         "reporter": "cccs-jh", "credit_eligible": False}]
    assert f"{API}/repos/{O}/other/issues/9" not in g.calls
    bump = by["assemblyline-base#2231"]
    assert bump["dependency"] == {"package": "pillow", "from": "12.3.0", "to": "13.0.0"} and bump["skipped"] is None
    assert bump["body"] == "Fixes CVE-2026-1234" and bump["files"] == ["setup.py"] and bump["credit_eligible"] is False
    group = by["assemblyline-base#2232"]
    assert group["dependency"] is None and group["skipped"] is None and group["body"] == ""
    gone = by["assemblyline-base#2240"]
    assert gone["skipped"] == {"reason": "fetch failed"} and gone["dependency"] is None
    assert gone["url"] == f"https://github.com/{O}/assemblyline-base/pull/2240"
    assert doc["unattributed_commits"] == [
        {"repo": "assemblyline-base", "sha": "d1d1d1d1d1", "subject": "Bump version [redacted]"}]
    assert set(fix) == set(gone) == {"id", "repo", "number", "title", "body", "url", "author", "credit_eligible",
                                     "labels", "files", "merged_at", "linked_issues", "dependency", "skipped",
                                     "dependency_changes"}
    assert fix["dependency_changes"] == gone["dependency_changes"] == []


def test_dependency_changes_recorded_and_scrubbed():
    g = fake_get_json({
        f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 1, "commits": [c("q", "base", subject="Deps (#2234)")]},
        f"{P}/pulls/2234": pr(2234, "Update package dependencies", None, "cccs-rs", "MEMBER", "2026-10-01T00:00:00Z"),
        f"{P}/pulls/2234/files?per_page=100&page=1": [
            {"filename": "assemblyline/filestore/transport/sftp.py", "patch": "+import pysftp"},
            {"filename": "pyproject.toml", "patch": "-    'pysftp',  # AL-11\n+    'pysftp-ng',  # AL-12"}]})
    p = build_repo_prs("assemblyline-base", "a", "b", CFG2, g)["prs"][0]
    assert p["files"] == ["assemblyline/filestore/transport/sftp.py", "pyproject.toml"]
    assert p["dependency_changes"] == [
        {"file": "pyproject.toml", "added": ["'pysftp-ng',  # [redacted]"], "removed": ["'pysftp',  # [redacted]"]}]

def test_build_repo_prs_scrubs_and_truncates():
    g = fake_get_json({
        f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 1, "commits": [c("q", "base", subject="Fix (#7)")]},
        f"{P}/pulls/7": pr(7, "Fix AL-1", "Mail jane.doe@cyber.gc.ca " + "é" * 100, "ext", "CONTRIBUTOR", "2026-10-01T00:00:00Z"),
        f"{P}/pulls/7/files?per_page=100&page=1": []})
    p = build_repo_prs("assemblyline-base", "a", "b", {**CFG2, "max_body_chars": 80}, g)["prs"][0]
    assert p["title"] == "Fix [redacted]" and p["body"].startswith("Mail [redacted] é") and p["body"].endswith("…[truncated]")
    assert p["credit_eligible"] is True

def test_merge_commit_subjects_do_not_expose_branch_names():
    subjects = ["Merge branch 'feature/AL-1-secret' into main", 'Merge branch "wip/thing"',
                "Merge remote-tracking branch 'origin/dev'", "Merge branch 'a'"]
    commits = [c(f"u{i}", f"u{i-1}" if i else "base", subject=s) for i, s in enumerate(subjects)]
    g = fake_get_json({f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 4, "commits": commits}})
    doc = build_repo_prs("assemblyline-base", "a", "b", CFG2, g)
    assert [u["subject"] for u in doc["unattributed_commits"]] == [
        "Merge branch [redacted]", "Merge remote-tracking branch [redacted]",
        "Merge branch [redacted]", "Merge branch [redacted]"]
    assert all(u["repo"] == "assemblyline-base" for u in doc["unattributed_commits"])


def test_prs_merged_into_a_mainline_prs_branch_are_attributed():
    # Like rust#218: #219 and #221 were merged into a feature branch that then landed on the mainline.
    RP = f"{API}/repos/{O}/assemblyline-rust"
    commits = [
        c("f1", "base", subject="Feature work"),
        c("s1", "base", subject="Side commit, not a PR"),
        c("n221", "f1", "s1", subject="Merge pull request #221 from CybercentreCanada/stream_pdf"),
        c("sq", "n221", subject="Stream json (#230)"),
        c("m5", "base", "x", subject="Merge pull request #5 from CybercentreCanada/earlier"),
        c("up", "sq", "m5", subject="Merge branch 'main' into format_identify"),
        c("n219", "up", "j1", subject="Merge pull request #219 from CybercentreCanada/stream_json"),
        c("j1", "base", subject="Stream json"),
        c("m218", "m5", "n219", subject="Merge pull request #218 from CybercentreCanada/format_identify"),
    ]
    responses = {f"{RP}/compare/a...b?per_page=100&page=1": {"total_commits": len(commits), "commits": commits}}
    for n, day in [(5, 1), (221, 2), (230, 3), (219, 4), (218, 5)]:
        responses[f"{RP}/pulls/{n}"] = {**pr(n, f"PR {n}", None, "cccs-dev", "MEMBER", f"2026-10-0{day}T00:00:00Z"),
                                       "html_url": f"https://github.com/{O}/assemblyline-rust/pull/{n}"}
        responses[f"{RP}/pulls/{n}/files?per_page=100&page=1"] = []
    g = fake_get_json(responses)
    doc = build_repo_prs("assemblyline-rust", "a", "b", CFG2, g)
    assert [p["id"] for p in doc["prs"]] == [f"assemblyline-rust#{n}" for n in (5, 221, 230, 219, 218)]
    assert all(p["skipped"] is None for p in doc["prs"])
    assert doc["unattributed_commits"] == []
    assert sum(u == f"{RP}/pulls/5" for u in g.calls) == 1


def test_plain_mentions_followed_for_non_bump_prs_only():
    g = fake_get_json({
        f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 2, "commits": [
            c("q1", "base", subject="Bound patterns (#2229)"), c("q2", "q1", subject="Bump pillow from 1 to 2 (#2235)")]},
        f"{P}/pulls/2229": pr(2229, "Bound patterns", "Follow-up to #211 / #212 (CybercentreCanada/assemblyline#444)",
                              "jpl1337", "CONTRIBUTOR", "2026-10-01T00:00:00Z"),
        f"{P}/pulls/2229/files?per_page=100&page=1": [],
        f"{P}/issues/211": {**issue(211, "assemblyline-base", "cccs-x", "MEMBER"), "pull_request": {"url": "…"}},
        f"{U}/issues/444": issue(444, "assemblyline", "jpl1337", "CONTRIBUTOR"),
        f"{P}/pulls/2235": pr(2235, "Bump pillow from 1 to 2",
                              "Upstream: Fix crash #9901. Fixes #12. https://github.com/CybercentreCanada/assemblyline/issues/77",
                              "dependabot[bot]", "NONE", "2026-10-02T00:00:00Z"),
        f"{P}/pulls/2235/files?per_page=100&page=1": [],
        f"{P}/issues/12": issue(12, "assemblyline-base", "ext", "CONTRIBUTOR")})
    by = {p["id"]: p for p in build_repo_prs("assemblyline-base", "a", "b", CFG2, g)["prs"]}
    assert [i["id"] for i in by["assemblyline-base#2229"]["linked_issues"]] == ["assemblyline#444"]
    assert f"{P}/issues/212" in g.calls
    assert [i["id"] for i in by["assemblyline-base#2235"]["linked_issues"]] == ["assemblyline-base#12"]
    assert f"{P}/issues/9901" not in g.calls and f"{U}/issues/77" not in g.calls


def test_dependency_bump_parsed_from_scrubbed_title():
    cfg = {**CFG2, "scrub_patterns": [r"\bpillow\b"]}
    g = fake_get_json({
        f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 1, "commits": [
            c("q1", "base", subject="Bump pillow from 12.3.0 to 13.0.0 (#2231)")]},
        f"{P}/pulls/2231": pr(2231, "Bump pillow from 12.3.0 to 13.0.0", None, "dependabot[bot]", "NONE",
                              "2026-10-02T00:00:00Z"),
        f"{P}/pulls/2231/files?per_page=100&page=1": []})
    doc = build_repo_prs("assemblyline-base", "a", "b", cfg, g)
    assert doc["prs"][0]["title"] == "Bump [redacted] from 12.3.0 to 13.0.0"
    assert doc["prs"][0]["dependency"] == {"package": "[redacted]", "from": "12.3.0", "to": "13.0.0"}

def test_pr_whose_file_list_is_gone_is_a_fetch_failed_skip():
    g = fake_get_json({
        f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 1, "commits": [c("q", "base", subject="Fix (#7)")]},
        f"{P}/pulls/7": pr(7, "Fix", "Closes #9", "ext", "CONTRIBUTOR", "2026-10-01T00:00:00Z")})
    p = build_repo_prs("assemblyline-base", "a", "b", CFG2, g)["prs"][0]
    assert p["id"] == "assemblyline-base#7" and p["skipped"] == {"reason": "fetch failed"}
    assert p["credit_eligible"] is False and p["linked_issues"] == [] and p["files"] == []
    assert not any("/issues/" in url for url in g.calls)


import pytest

PATCH1 = "@@ -1 +1 @@\n-def f(a):\n+def f(a, b):  # x@y.ca"
W = {
    f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 2, "commits": [
        c("q1", "base", subject="One (#1)"), c("q2", "q1", subject="Two (#2)")]},
    f"{P}/pulls/1": pr(1, "One", None, "ext", "CONTRIBUTOR", "2026-10-01T00:00:00Z"),
    f"{P}/pulls/1/files?per_page=100&page=1": [{"filename": "a.py", "patch": PATCH1},
                                               {"filename": "uv.lock", "patch": "@@ -1 +1 @@\n-a\n+b"}],
    f"{P}/pulls/2": pr(2, "Two", "y" * 300, "ext", "CONTRIBUTOR", "2026-10-02T00:00:00Z"),
    f"{P}/pulls/2/files?per_page=100&page=1": [{"filename": "b.py", "patch": "@@ -1 +1 @@\n-x = 1\n+x = 2"}],
}
NULL_DIFF = {"diff": None, "diff_truncated": False, "diff_partial_files": [], "diff_omitted_files": []}


def run_mode(mode=None, resp=W, **extra):
    g = fake_get_json(resp)
    cfg = {**CFG2, **extra, **({"diff_mode": mode} if mode else {})}
    by = {p["number"]: p for p in build_repo_prs("assemblyline-base", "a", "b", cfg, g)["prs"]}
    return by, g


def thin_ids(mode=None, resp=W):
    cfg = {**CFG2, **({"diff_mode": mode} if mode else {})}
    return build_repo_prs("assemblyline-base", "a", "b", cfg, fake_get_json(resp))["thin_pr_ids"]


def test_none_mode_adds_no_pr_fields():
    by, _ = run_mode()
    for p in by.values():
        assert not {"thin", "diff", "diff_truncated", "diff_partial_files", "diff_omitted_files",
                    "interface_changes"} & set(p)


@pytest.mark.parametrize("mode", [None, "none", "full", "fallback"])
def test_thin_is_returned_beside_prs_not_inside_them(mode):
    assert thin_ids(mode) == ["assemblyline-base#1"]
    assert all("thin" not in p for p in run_mode(mode)[0].values())


def test_modes_make_identical_requests():
    calls = [run_mode(m)[1].calls for m in (None, "none", "full", "fallback")]
    assert calls[0] == calls[1] == calls[2] == calls[3]


def test_full_mode():
    by, _ = run_mode("full")
    assert isinstance(by[1]["diff"], str) and isinstance(by[2]["diff"], str)
    assert "[redacted]" in by[1]["diff"] and "x@y.ca" not in by[1]["diff"]
    assert "interface_changes" not in by[1] and "interface_changes" not in by[2]


def test_fallback_mode():
    by, _ = run_mode("fallback")
    assert isinstance(by[1]["diff"], str)
    assert {k: by[2][k] for k in NULL_DIFF} == NULL_DIFF
    assert by[1]["interface_changes"] == [{"file": "a.py", "sign": "-", "line": "def f(a):"},
                                          {"file": "a.py", "sign": "+", "line": "def f(a, b):  # [redacted]"}]
    assert "interface_changes" in by[2]


def test_diff_max_lines_config_reaches_helper():
    by, _ = run_mode("full", diff_max_lines=1)
    assert by[1]["diff_truncated"] is True and by[1]["diff_partial_files"] == ["a.py"]


def test_fallback_not_thin_when_linked_issue_is_long():
    resp = {**W, f"{P}/pulls/1": pr(1, "One", "closes #12", "ext", "CONTRIBUTOR", "2026-10-01T00:00:00Z"),
            f"{P}/issues/12": {**issue(12, "assemblyline-base", "u", "NONE"), "body": "z" * 250}}
    by, _ = run_mode("fallback", resp)
    assert thin_ids("fallback", resp) == [] and by[1]["diff"] is None


@pytest.mark.parametrize("mode,extra", [
    ("none", {}),
    ("full", NULL_DIFF),
    ("fallback", {**NULL_DIFF, "interface_changes": []})])
def test_fetch_failed_stub_fields(mode, extra):
    resp = {**W, f"{P}/compare/a...b?per_page=100&page=1": {"total_commits": 1, "commits": [
        c("q1", "base", subject="Gone (#3)")]}}
    p = run_mode(mode, resp)[0][3]
    assert p["skipped"] == {"reason": "fetch failed"} and "thin" not in p
    assert thin_ids(mode, resp) == []
    assert {k: p[k] for k in p if k in NULL_DIFF or k == "interface_changes"} == extra
