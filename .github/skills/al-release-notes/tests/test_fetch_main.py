import json
import re
import subprocess
import urllib.error

import pytest

import fetch
from fetch import API, main, resolve_token, resolve_window, build_release, TagProblem, RateLimited, IncompleteWindow
from fakes import fake_get_json

ENV = {"AL_NOTES_GITHUB_TOKEN": "t"}
REPOS = ["assemblyline-base", "assemblyline-rust"]
TAGS_BY_REPO = {"assemblyline-base": {"v4.7.4.stable11": "a", "4.8.0.stable0": "b", "4.8.0.stable1": "c"},
                "assemblyline-rust": {"4.7.4.stable11": "d", "4.8.0.stable0": "e", "4.8.0.stable1": "f", "4.8.1.dev2": "g"}}
lt = lambda path: TAGS_BY_REPO[path.split("/", 1)[1]]


def cfg(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"owner": "O", "umbrella_repo": "assemblyline", "repos": REPOS, "branch": "master",
                             "scrub_patterns": [], "staff_handles": [], "staff_login_patterns": ["cccs"],
                             "max_body_chars": 4000}))
    return str(p)


def _one_error_line(capsys):
    err = capsys.readouterr().err
    assert err.startswith("error:") and err.count("\n") == 1 and "Traceback" not in err


def run(tmp_path, *extra, **kw):
    out = tmp_path / "prs.json"
    kw.setdefault("list_tags", lt)
    kw.setdefault("get_json", lambda u: None)
    kw.setdefault("environ", ENV)
    rc = main(["--release", "4.8.0.2", "--config", cfg(tmp_path), "--out", str(out), *extra], **kw)
    return rc, out


def test_token_reads_only_dedicated_variable():
    assert resolve_token({"AL_NOTES_GITHUB_TOKEN": "a", "GITHUB_TOKEN": "b"}) == "a"
    assert resolve_token({"GITHUB_TOKEN": "b"}) is None


def test_missing_token_exits_5_before_any_network(tmp_path, capsys):
    out = tmp_path / "prs.json"
    rc = main(["--release", "4.8.0.2", "--config", cfg(tmp_path), "--out", str(out)],
              list_tags=lambda p: pytest.fail("must not list tags"), environ={"GITHUB_TOKEN": "t"})
    err = capsys.readouterr().err
    assert rc == 5 and not out.exists()
    assert "AL_NOTES_GITHUB_TOKEN" in err and "Public repositories (read-only)" in err


def test_default_window_is_shared_base_to_branch():
    assert resolve_window(TAGS_BY_REPO, None, None, "master") == {
        "base_tag": "4.8.0.stable1", "end_ref": "master", "end_is_tag": False,
        "refs": {"assemblyline-base": ["4.8.0.stable1", "master"], "assemblyline-rust": ["4.8.0.stable1", "master"]},
        "newest_tag": "4.8.0.stable1", "tags_behind": {}}


def test_explicit_tags_use_each_repos_own_name():
    w = resolve_window(TAGS_BY_REPO, "4.7.4.stable11", "v4.8.0.stable0", "master")
    assert (w["base_tag"], w["end_ref"], w["end_is_tag"]) == ("4.7.4.stable11", "4.8.0.stable0", True)
    assert w["refs"] == {"assemblyline-base": ["v4.7.4.stable11", "4.8.0.stable0"],
                         "assemblyline-rust": ["4.7.4.stable11", "4.8.0.stable0"]}


def test_branch_override_sets_that_repos_end_ref():
    w = resolve_window(TAGS_BY_REPO, None, None, "master", {"assemblyline-rust": "main"})
    assert w["end_ref"] == "master"
    assert w["refs"] == {"assemblyline-base": ["4.8.0.stable1", "master"], "assemblyline-rust": ["4.8.0.stable1", "main"]}


def test_branch_override_ignored_for_end_tag():
    w = resolve_window(TAGS_BY_REPO, None, "4.8.0.stable1", "master", {"assemblyline-rust": "main"})
    assert w["refs"]["assemblyline-rust"] == ["4.8.0.stable0", "4.8.0.stable1"]


def test_main_passes_branch_overrides(monkeypatch, tmp_path):
    p = tmp_path / "c.json"
    doc = json.loads(open(cfg(tmp_path)).read())
    doc["branch_overrides"] = {"assemblyline-rust": "main"}
    p.write_text(json.dumps(doc))
    seen = {}

    class Captured(Exception):
        pass

    def capture(release, window, *a):
        seen.update(window)
        raise Captured

    monkeypatch.setattr(fetch, "build_release", capture)
    with pytest.raises(Captured):
        main(["--release", "4.8.0.2", "--config", str(p), "--out", str(tmp_path / "o.json")],
             list_tags=lt, get_json=lambda u: None, environ=ENV)
    assert seen["refs"]["assemblyline-rust"] == ["4.8.0.stable1", "main"]


@pytest.mark.parametrize("overrides", [{"assemblyline-nope": "main"}, {"assemblyline-rust": ""}, ["main"]])
def test_bad_branch_overrides_exit_1(overrides, tmp_path, capsys):
    p = tmp_path / "c.json"
    doc = json.loads(open(cfg(tmp_path)).read())
    doc["branch_overrides"] = overrides
    p.write_text(json.dumps(doc))
    rc = main(["--release", "4.8.0.2", "--config", str(p)], list_tags=lambda r: pytest.fail("no tags"),
              get_json=lambda u: None, environ=ENV)
    assert rc == 1
    _one_error_line(capsys)


def test_end_tag_alone_defaults_base_to_older_shared_tag():
    assert resolve_window(TAGS_BY_REPO, None, "4.8.0.stable1", "master")["base_tag"] == "4.8.0.stable0"


@pytest.mark.parametrize("base,end,fragment", [
    ("4.8.1.dev2", None, "not a stable tag"),
    ("4.6.0.stable0", None, "missing from assemblyline-base, assemblyline-rust"),
    (None, "4.9.0.stable0", "missing from"),
    ("4.8.0.stable1", "4.8.0.stable0", "older"),
    ("4.8.0.stable1", "4.8.0.stable1", "older"),
])
def test_bad_window_lists_newest_per_repo(base, end, fragment):
    with pytest.raises(TagProblem) as e:
        resolve_window(TAGS_BY_REPO, base, end, "master")
    assert fragment in str(e.value)
    assert "Newest stable tag per repo: assemblyline-base 4.8.0.stable1, assemblyline-rust 4.8.0.stable1" in str(e.value)


def test_no_shared_tag_raises():
    with pytest.raises(TagProblem, match="No stable tag is shared"):
        resolve_window({"a": {"4.8.0.stable1": "x"}, "b": {"4.8.0.stable0": "y"}}, None, None, "master")


def test_tag_problem_exits_2(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(fetch, "build_release", lambda *a: pytest.fail("must not fetch"))
    rc, _ = run(tmp_path, "--base", "4.6.0.stable0")
    assert rc == 2
    assert "Newest stable tag per repo:" in capsys.readouterr().err


def test_build_release_concatenates_repos_in_config_order(monkeypatch):
    calls = []

    def fake_repo(repo, base, end, config, gj):
        calls.append((repo, base, end))
        return {"prs": [{"id": f"{repo}#1"}], "unattributed_commits": [{"repo": repo, "sha": "s", "subject": "x"}],
                "thin_pr_ids": [f"{repo}#1"]}
    monkeypatch.setattr(fetch, "build_repo_prs", fake_repo)
    window = {"base_tag": "4.8.0.stable1", "end_ref": "master", "end_is_tag": False,
              "refs": {"assemblyline-base": ["4.8.0.stable1", "master"], "assemblyline-rust": ["v4.8.0.stable1", "master"]},
              "newest_tag": "4.8.0.stable2", "tags_behind": {"assemblyline-rust": "4.8.0.stable1"}}
    doc = build_release("4.8.0.2", window, {"owner": "O", "repos": REPOS}, fake_get_json({}))
    assert calls == [("assemblyline-base", "4.8.0.stable1", "master"), ("assemblyline-rust", "v4.8.0.stable1", "master")]
    assert doc == {"release": "4.8.0.2", "base_tag": "4.8.0.stable1", "end_ref": "master", "end_date": None,
                   "end_refs": {"assemblyline-base": "master", "assemblyline-rust": "master"},
                   "newest_tag": "4.8.0.stable2", "tags_behind": {"assemblyline-rust": "4.8.0.stable1"},
                   "repos": REPOS, "prs": [{"id": "assemblyline-base#1"}, {"id": "assemblyline-rust#1"}],
                   "unattributed_commits": [{"repo": r, "sha": "s", "subject": "x"} for r in REPOS],
                   "thin_pr_ids": [f"{r}#1" for r in REPOS]}


def test_build_release_dates_an_end_tag(monkeypatch):
    monkeypatch.setattr(fetch, "build_repo_prs", lambda *a: {"prs": [], "unattributed_commits": []})
    g = fake_get_json({f"{API}/repos/O/assemblyline-base/commits/v4.8.0.stable1":
                       {"commit": {"committer": {"date": "2026-11-05T14:00:00Z"}}},
                       f"{API}/repos/O/assemblyline-rust/commits/4.8.0.stable1":
                       {"commit": {"committer": {"date": "2026-11-07T09:00:00Z"}}}})
    window = {"base_tag": "4.8.0.stable0", "end_ref": "4.8.0.stable1", "end_is_tag": True,
              "refs": {"assemblyline-base": ["4.8.0.stable0", "v4.8.0.stable1"], "assemblyline-rust": ["4.8.0.stable0", "4.8.0.stable1"]},
              "newest_tag": "4.8.0.stable1", "tags_behind": {}}
    assert build_release("4.8.0.1", window, {"owner": "O", "repos": REPOS}, g)["end_date"] == "2026-11-07"


def test_success_writes_utf8_doc(monkeypatch, tmp_path):
    seen = {}

    def fake_release(release, window, config, gj):
        seen.update(release=release, base=window["base_tag"])
        return {"release": release, "prs": [{"title": "Améliore l'identification"}]}
    monkeypatch.setattr(fetch, "build_release", fake_release)
    rc, out = run(tmp_path)
    assert rc == 0
    assert seen == {"release": "4.8.0.2", "base": "4.8.0.stable1"}
    assert "Améliore" in out.read_text(encoding="utf-8")


def test_differing_newest_tags_warn_but_continue(monkeypatch, tmp_path, capsys):
    tags = {**TAGS_BY_REPO, "assemblyline-base": {**TAGS_BY_REPO["assemblyline-base"], "4.8.0.stable2": "h"}}
    seen = {}
    monkeypatch.setattr(fetch, "build_release", lambda r, w, *a: seen.update(w) or {"prs": []})
    rc, out = run(tmp_path, list_tags=lambda path: tags[path.split("/", 1)[1]])
    err = capsys.readouterr().err
    assert rc == 0 and out.exists() and seen["base_tag"] == "4.8.0.stable1"
    assert seen["tags_behind"] == {"assemblyline-rust": "4.8.0.stable1"}
    assert err == ("warning: newest stable tags differ: newest is 4.8.0.stable2; "
                   "behind: assemblyline-rust (4.8.0.stable1)\n")


def test_matching_newest_tags_print_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(fetch, "build_release", lambda *a: {"prs": []})
    rc, _ = run(tmp_path)
    assert rc == 0 and capsys.readouterr().err == ""


def test_rate_limited_exits_3(monkeypatch, tmp_path, capsys):
    def boom(*a, **k): raise RateLimited("403")
    monkeypatch.setattr(fetch, "build_release", boom)
    rc, _ = run(tmp_path)
    assert rc == 3
    assert "AL_NOTES_GITHUB_TOKEN" in capsys.readouterr().err


def test_incomplete_window_exits_4_and_writes_nothing(monkeypatch, tmp_path):
    def boom(*a, **k): raise IncompleteWindow("300 > 250")
    monkeypatch.setattr(fetch, "build_release", boom)
    rc, out = run(tmp_path)
    assert rc == 4 and not out.exists()


@pytest.mark.parametrize("exc", [subprocess.CalledProcessError(128, "git"), FileNotFoundError("git"), OSError("boom")])
def test_list_tags_failure_exits_1(exc, capsys, tmp_path):
    def bad(repo): raise exc
    rc, out = run(tmp_path, list_tags=bad)
    assert rc == 1 and not out.exists()
    _one_error_line(capsys)


@pytest.mark.parametrize("make_cfg", [lambda p: p / "missing.json", lambda p: (p / "c.json").write_text("{nope") or p / "c.json"])
def test_bad_config_exits_1(make_cfg, capsys, tmp_path):
    assert main(["--release", "4.8.0.2", "--config", str(make_cfg(tmp_path))], list_tags=lt,
                get_json=lambda u: None, environ=ENV) == 1
    _one_error_line(capsys)


@pytest.mark.parametrize("exc", [urllib.error.HTTPError("u", 500, "Server Error", {}, None), urllib.error.URLError("no route")])
def test_other_http_errors_exit_1(exc, monkeypatch, capsys, tmp_path):
    def boom(*a, **k): raise exc
    monkeypatch.setattr(fetch, "build_release", boom)
    rc, out = run(tmp_path)
    assert rc == 1 and not out.exists()
    _one_error_line(capsys)


@pytest.mark.parametrize("exc", [ValueError("expected exactly one tip commit, found 2"), re.error("bad pattern"),
                                 TimeoutError("timed out"), json.JSONDecodeError("bad", "x", 0),
                                 UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad")])
def test_build_failures_exit_1_with_one_line(exc, monkeypatch, capsys, tmp_path):
    def boom(*a, **k): raise exc
    monkeypatch.setattr(fetch, "build_release", boom)
    rc, out = run(tmp_path)
    assert rc == 1 and not out.exists()
    _one_error_line(capsys)


def test_unwritable_out_exits_1(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(fetch, "build_release", lambda *a, **k: {"prs": []})
    out = tmp_path / "no-such-dir" / "prs.json"
    rc = main(["--release", "4.8.0.2", "--config", cfg(tmp_path), "--out", str(out)], list_tags=lt,
              get_json=lambda u: None, environ=ENV)
    assert rc == 1
    _one_error_line(capsys)


def test_missing_compare_url_exits_1_with_one_error_line(tmp_path, capsys):
    rc, out = run(tmp_path, get_json=fake_get_json({}))
    assert rc == 1 and not out.exists()
    _one_error_line(capsys)


@pytest.mark.parametrize("key", ["owner", "repos", "branch", "scrub_patterns", "umbrella_repo",
                                 "max_body_chars", "staff_handles"])
def test_missing_required_config_key_exits_1(key, tmp_path, capsys):
    p = tmp_path / "c.json"
    doc = json.loads(open(cfg(tmp_path)).read())
    del doc[key]
    p.write_text(json.dumps(doc))
    rc = main(["--release", "4.8.0.2", "--config", str(p)], list_tags=lambda r: pytest.fail("no tags"),
              get_json=lambda u: None, environ=ENV)
    assert rc == 1
    _one_error_line(capsys)


@pytest.mark.parametrize("bad", [{"diff_mode": "everything"}, {"diff_max_lines": 0},
                                 {"thin_body_chars": "200"}, {"interface_max_lines": True}])
def test_bad_diff_settings_exit_1(bad, tmp_path, capsys):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({**json.loads(open(cfg(tmp_path)).read()), **bad}))
    rc = main(["--release", "4.8.0.2", "--config", str(p)], list_tags=lambda r: pytest.fail("no tags"),
              get_json=lambda u: None, environ=ENV)
    assert rc == 1
    _one_error_line(capsys)
