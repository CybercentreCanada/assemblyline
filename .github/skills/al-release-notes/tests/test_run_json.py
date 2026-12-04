import json

import fetch
import render
from fetch import RateLimited
from runlog import fetch_metrics
from test_fetch_main import run
from test_render import LINES, PRS

DOC = {"release": "r", "base_tag": "b", "end_ref": "master", "repos": [], "prs": []}


def _diff(n):
    return "@@ -1 +1 @@\n" + "".join(f"+x{i}\n" for i in range(n))


def test_fetch_metrics_counts():
    doc = {"base_tag": "b", "end_ref": "master", "prs": [
        {"id": "a#1", "diff": _diff(3), "interface_changes": ["x"] * 2},
        {"id": "a#2", "diff": _diff(4), "interface_changes": ["y"] * 3},
        {"id": "a#3", "diff": None, "interface_changes": []},
        {"id": "a#4"}]}
    text = json.dumps(doc)
    m = fetch_metrics(doc, text, "fallback", "T1", "T2", ["a#1"])
    assert m["variant"] == "C" and m["diff_mode"] == "fallback"
    assert m["window"] == {"base_tag": "b", "end_ref": "master"}
    assert (m["fetch_started"], m["fetch_finished"]) == ("T1", "T2")
    assert m["diff_lines_total"] == 7 and m["interface_lines_total"] == 5
    assert m["prs_with_diff"] == 2 and m["thin_prs"] == 1 and m["thin_pr_ids"] == ["a#1"]
    assert m["prs_json_chars"] == len(text) and m["approx_input_tokens"] == len(text) // 4


def test_thin_ids_go_to_run_json_not_prs_json(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "build_release", lambda *a: {**DOC, "thin_pr_ids": ["a#1", "b#2"]})
    rc, out = run(tmp_path, now=lambda: "T")
    data = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert rc == 0 and "thin" not in out.read_text(encoding="utf-8")
    assert data["thin_prs"] == 2 and data["thin_pr_ids"] == ["a#1", "b#2"]


def test_fetch_main_writes_run_json(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "build_release", lambda *a: DOC)
    times = iter(["T1", "T2"])
    rc, out = run(tmp_path, now=lambda: next(times))
    data = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert rc == 0
    assert data["fetch_started"] == "T1" and data["fetch_finished"] == "T2"
    assert data["diff_mode"] == "none" and data["variant"] == "A"
    assert data["prs_json_chars"] == len(out.read_text(encoding="utf-8"))


def test_failed_fetch_writes_no_run_json(tmp_path, monkeypatch):
    def boom(*a):
        raise RateLimited()
    monkeypatch.setattr(fetch, "build_release", boom)
    rc, _ = run(tmp_path, now=lambda: "T1")
    assert rc == 3 and not (tmp_path / "run.json").exists()


def _render(tmp_path, lines=LINES):
    (tmp_path / "p.json").write_text(json.dumps(PRS), encoding="utf-8")
    (tmp_path / "l.json").write_text(json.dumps(lines), encoding="utf-8")
    return render.main(["--prs", str(tmp_path / "p.json"), "--lines", str(tmp_path / "l.json"),
                        "--model", "m", "--out", str(tmp_path / "notes.md")],
                       today=lambda: "2026-11-12", now=lambda: "T3")


def test_render_extends_run_json(tmp_path):
    (tmp_path / "run.json").write_text('{"variant": "B"}', encoding="utf-8")
    assert _render(tmp_path) == 0
    data = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert data["variant"] == "B" and data["entries"] == 2 and data["low_confidence_entries"] == 1
    assert data["skipped"] == 1 and data["action_required"] == 1 and data["render_finished"] == "T3"


def test_render_without_run_json_creates_none(tmp_path):
    assert _render(tmp_path) == 0
    assert not (tmp_path / "run.json").exists()


def test_render_ignores_corrupt_run_json(tmp_path):
    (tmp_path / "run.json").write_text("{nope", encoding="utf-8")
    assert _render(tmp_path) == 0
    assert (tmp_path / "notes.md").exists()
    assert (tmp_path / "run.json").read_text(encoding="utf-8") == "{nope"


def test_render_failure_leaves_run_json_untouched(tmp_path):
    (tmp_path / "run.json").write_text('{"variant": "B"}', encoding="utf-8")
    assert _render(tmp_path, {**LINES, "lines": []}) == 1
    assert (tmp_path / "run.json").read_text(encoding="utf-8") == '{"variant": "B"}'
