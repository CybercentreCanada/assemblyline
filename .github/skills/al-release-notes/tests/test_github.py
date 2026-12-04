import io, urllib.error, urllib.request
import pytest
from fetch import API, NotFound, RateLimited, IncompleteWindow, make_get_json, compare_commits, pr_file_entries
from fakes import fake_get_json

CMP = f"{API}/repos/R/compare/a...b?per_page=100&page="

def test_compare_paginates_until_total():
    g = fake_get_json({CMP + "1": {"total_commits": 3, "commits": [{"sha": "1"}, {"sha": "2"}]},
                       CMP + "2": {"total_commits": 3, "commits": [{"sha": "3"}]}})
    assert [x["sha"] for x in compare_commits(g, "R", "a", "b")] == ["1", "2", "3"]
    assert len(g.calls) == 2

def test_compare_raises_when_github_returns_fewer_than_total():
    g = fake_get_json({CMP + "1": {"total_commits": 300, "commits": [{"sha": "1"}]},
                       CMP + "2": {"total_commits": 300, "commits": []}})
    with pytest.raises(IncompleteWindow):
        compare_commits(g, "R", "a", "b")

def test_compare_empty_window():
    g = fake_get_json({CMP + "1": {"total_commits": 0, "commits": []}})
    assert compare_commits(g, "R", "a", "b") == []

def test_pr_file_entries_paginates_at_100():
    F = f"{API}/repos/R/pulls/5/files?per_page=100&page="
    g = fake_get_json({F + "1": [{"filename": f"f{i}"} for i in range(100)], F + "2": [{"filename": "last"}]})
    files = pr_file_entries(g, "R", 5)
    assert len(files) == 101 and files[-1] == {"filename": "last"}

def test_get_json_sends_headers(monkeypatch):
    seen = {}
    def fake_urlopen(req, timeout=None):
        seen.update({k.lower(): v for k, v in req.header_items()})
        return io.BytesIO(b'{"ok": true}')
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert make_get_json("tok")(f"{API}/x") == {"ok": True}
    assert seen["authorization"] == "Bearer tok"
    assert seen["user-agent"] == "al-release-notes"
    assert seen["accept"] == "application/vnd.github+json"

@pytest.mark.parametrize("code,exc", [(404, NotFound), (410, NotFound), (403, RateLimited), (429, RateLimited)])
def test_get_json_maps_http_errors(monkeypatch, code, exc):
    def boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(exc):
        make_get_json(None)(f"{API}/x")
