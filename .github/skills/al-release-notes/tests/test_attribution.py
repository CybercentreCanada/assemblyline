import pytest
from common import pr_number_from_subject, first_parent_chain

@pytest.mark.parametrize("subject,expected", [
    ("Merge pull request #2220 from nbargnesi/fix-delete-batch-response", 2220),
    ("Improve identification of coff32 files (#2230)", 2230),
    ("Merge branch 'master' into image_upgrade", None),
    ("Remove line to build custom MinIO image", None),
])
def test_pr_number_from_subject(subject, expected):
    assert pr_number_from_subject(subject) == expected

def c(sha, *parents, subject="x"):
    return {"sha": sha, "parents": [{"sha": p} for p in parents], "commit": {"message": subject + "\n\nbody"}}

def test_first_parent_chain_follows_mainline_only():
    commits = [c("b1", "base"), c("b2", "b1"),
               c("m1", "base", "b2", subject="Merge pull request #1 from x/y"),
               c("d1", "m1", subject="Direct push")]
    assert [x["sha"] for x in first_parent_chain(commits)] == ["d1", "m1"]

def test_first_parent_chain_empty():
    assert first_parent_chain([]) == []


from common import (make_id, parse_id, link_text, id_sort_key, linked_issue_refs, manifest_changes,
                    parse_dependency_bump)


def test_ids_round_trip_and_link_text():
    assert make_id("assemblyline-base", 2230) == "assemblyline-base#2230"
    assert parse_id("assemblyline-ui-frontend#2043") == ("assemblyline-ui-frontend", 2043)
    assert link_text("assemblyline-base#2230") == "base#2230"
    assert link_text("assemblyline-ui-frontend#2043") == "ui-frontend#2043"
    assert link_text("assemblyline#444") == "assemblyline#444"


@pytest.mark.parametrize("bad", ["2230", "#2230", "Assemblyline-base#1", "assemblyline-base#", "a b#1", "base#1a"])
def test_parse_id_rejects_malformed(bad):
    with pytest.raises(ValueError):
        parse_id(bad)


def test_id_sort_key_is_config_order_then_number():
    repos = ["assemblyline-base", "assemblyline-rust"]
    ids = ["assemblyline-rust#2", "assemblyline-base#10", "assemblyline#1", "assemblyline-base#9"]
    assert sorted(ids, key=lambda i: id_sort_key(i, repos)) == [
        "assemblyline-base#9", "assemblyline-base#10", "assemblyline-rust#2", "assemblyline#1"]


ALLOWED = {"assemblyline-base", "assemblyline"}


def test_linked_issue_refs_follow_allowed_cross_repo_links():
    body = ("Closes #10. fixes #11, Resolved #12\nFIX #13 see #14 fixes CybercentreCanada/assemblyline#444 "
            "closes cybercentrecanada/assemblyline-base#15 fixes CybercentreCanada/other#16 fixes Someone/assemblyline#17")
    assert linked_issue_refs(body, "assemblyline-base", "CybercentreCanada", ALLOWED) == [
        ("assemblyline-base", 10), ("assemblyline-base", 11), ("assemblyline-base", 12),
        ("assemblyline-base", 13), ("assemblyline", 444), ("assemblyline-base", 15)]


def test_linked_issue_refs_dedupe_and_none():
    body = "fixes #3 and closes CybercentreCanada/assemblyline-base#3"
    assert linked_issue_refs(body, "assemblyline-base", "CybercentreCanada", ALLOWED) == [("assemblyline-base", 3)]
    assert linked_issue_refs(None, "assemblyline-base", "CybercentreCanada", ALLOWED) == []


def test_linked_issue_refs_follow_issue_urls_in_mention_mode():
    body = ("Related to: https://github.com/CybercentreCanada/assemblyline/issues/497 and #3, "
            "http://github.com/cybercentrecanada/assemblyline-base/issues/8#issuecomment-1, "
            "not https://github.com/CybercentreCanada/other/issues/9, https://github.com/Someone/assemblyline/issues/10, "
            "https://github.com/CybercentreCanada/assemblyline-base/pull/2231 or https://example.com/CybercentreCanada/assemblyline/issues/11")
    assert linked_issue_refs(body, "assemblyline-base", "CybercentreCanada", ALLOWED, mentions=True) == [
        ("assemblyline", 497), ("assemblyline-base", 3), ("assemblyline-base", 8)]
    assert linked_issue_refs(body, "assemblyline-base", "CybercentreCanada", ALLOWED) == []


def test_linked_issue_refs_follow_plain_mentions():
    body = ("Follow-up to #211 / #212 (CybercentreCanada/assemblyline#444). Fixes #3, see #3 again. "
            "Not: abc#5, &#39;, Someone/assemblyline#17, CybercentreCanada/other#16, PrefectHQ/fastmcp#5934, "
            "https://github.com/x/y/pull/7#issuecomment-1")
    assert linked_issue_refs(body, "assemblyline-base", "CybercentreCanada", ALLOWED, mentions=True) == [
        ("assemblyline-base", 211), ("assemblyline-base", 212), ("assemblyline", 444), ("assemblyline-base", 3)]
    assert linked_issue_refs(body, "assemblyline-base", "CybercentreCanada", ALLOWED) == [("assemblyline-base", 3)]


def test_manifest_changes_keep_added_and_removed_lines_of_manifest_files():
    patch = "@@ -1,4 +1,4 @@\n deps = [\n-    'pysftp',\n+    'pysftp-ng',\n+\n-    'paramiko<4',\n ]"
    entries = [
        {"filename": "pyproject.toml", "patch": patch},
        {"filename": "src/x.py", "patch": "+import os"},
        {"filename": "ui/package-lock.json", "patch": "+x"},
        {"filename": "deps/requirements-dev.txt", "patch": "--- a\n+++ b\n+pytest==8"},
        {"filename": "Cargo.toml"},
        {"filename": "web/package.json", "patch": "+  \"react\": \"19.0.0\","},
        {"filename": "setup.py", "patch": " unchanged"},
        {"filename": "rust/Cargo.toml", "patch": "-serde = \"1.0.1\"\n+serde = \"1.0.2\""},
    ]
    assert manifest_changes(entries) == [
        {"file": "pyproject.toml", "added": ["'pysftp-ng',"], "removed": ["'pysftp',", "'paramiko<4',"]},
        {"file": "deps/requirements-dev.txt", "added": ["pytest==8"], "removed": []},
        {"file": "web/package.json", "added": ["\"react\": \"19.0.0\","], "removed": []},
        {"file": "rust/Cargo.toml", "added": ["serde = \"1.0.2\""], "removed": ["serde = \"1.0.1\""]},
    ]


@pytest.mark.parametrize("title,expected", [
    ("Bump pillow from 12.3.0 to 13.0.0", {"package": "pillow", "from": "12.3.0", "to": "13.0.0"}),
    ("Bump fastmcp from 3.4.7 to 3.4.10 in /docker", {"package": "fastmcp", "from": "3.4.7", "to": "3.4.10"}),
    ("Bump the pip group across 1 directory with 2 updates", None),
    ("bump pillow from 1 to 2", None),
    ("Update pillow to 13.0.0", None),
])
def test_parse_dependency_bump(title, expected):
    assert parse_dependency_bump(title) == expected
