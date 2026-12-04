import copy, pytest
from validate import validate

PAT = [r"\bAL-\d+\b"]
REPOS = ["assemblyline-base", "assemblyline-rust"]
B = lambda n: f"assemblyline-base#{n}"
RU = "assemblyline-rust#4"
PRS = {"prs": [
    {"id": B(1), "skipped": None, "dependency": None},
    {"id": B(2), "skipped": None, "dependency": None},
    {"id": B(3), "skipped": {"reason": "fetch failed"}, "dependency": None},
    {"id": RU, "skipped": None, "dependency": None},
    {"id": B(5), "skipped": None, "dependency": {"package": "pillow", "from": "1", "to": "2"},
     "body": "Bumps pillow from 1 to 2. Fixes CVE-2026-1."},
]}
OK = {"highlights": [{"text": "Uploads are sent in chunks.", "prs": [B(1)]},
                     {"text": "PDFs are streamed from disk.", "prs": [RU]}],
      "action_required": [{"label": "Configuration", "text": "Rename `a` to `b` in config.yml.", "prs": [B(1)]}],
      "lines": [{"section": "changed", "label": "File uploads", "text": "Uploads are sent in chunks.", "prs": [B(1)]},
                {"section": "fixed", "label": "Identification", "text": "PDFs are streamed from disk.", "prs": [RU],
                 "confidence": "low"}],
      "skipped": [{"pr": B(2), "reason": "test-only change"}]}

def mutate(fn):
    doc = copy.deepcopy(OK); fn(doc); return doc

def v(doc, prs=PRS): return validate(prs, doc, PAT, REPOS)

def test_clean_pass():
    assert v(OK) == []

@pytest.mark.parametrize("code,fn", [
    ("schema:", lambda d: d["lines"][0].pop("label")),
    ("schema:", lambda d: d["lines"][0].update(credit=["ext"])),
    ("schema:", lambda d: d["lines"][0].update(prs=[1])),
    ("schema:", lambda d: d["lines"][0].update(confidence="high")),
    ("schema:", lambda d: d["action_required"][0].update(section="changed")),
    ("schema:", lambda d: d["highlights"][0].update(label="UI")),
    ("schema:", lambda d: d.pop("highlights")),
    ("schema:", lambda d: d["skipped"][0].update(pr=2)),
    ("id:", lambda d: d["lines"][0].update(prs=["base#1"])),
    ("id:", lambda d: d["lines"][0].update(prs=["assemblyline-ui#1"])),
    ("id:", lambda d: d["skipped"][0].update(pr="assemblyline#2")),
    ("section:", lambda d: d["lines"][0].update(section="fixes")),
    ("label:", lambda d: d["lines"][0].update(label=" ")),
    ("label:", lambda d: d["lines"][0].update(label="Very long component label")),
    ("label:", lambda d: d["action_required"][0].update(label="")),
    ("citation-missing:", lambda d: d["lines"][0].update(prs=[])),
    ("citation-missing:", lambda d: d["action_required"][0].update(prs=[])),
    ("citation-missing:", lambda d: d["highlights"][0].update(prs=[])),
    ("citation-unknown:", lambda d: d["lines"][0].update(prs=[B(99)])),
    ("citation-unknown:", lambda d: d["action_required"][0].update(prs=[B(99)])),
    ("citation-unknown:", lambda d: d["skipped"][0].update(pr=B(99))),
    ("coverage:", lambda d: d.update(skipped=[])),
    ("double-handled:", lambda d: d["lines"][0].update(prs=[B(1), B(2)])),
    ("highlights:", lambda d: d.update(highlights=d["highlights"][:1])),
    ("highlights:", lambda d: d.update(highlights=d["highlights"] * 3)),
    ("ungrounded:", lambda d: d["highlights"][0].update(prs=[B(5)])),
    ("scrub:", lambda d: d["lines"][0].update(text="Fixes AL-131.")),
    ("scrub:", lambda d: d["lines"][0].update(label="AL-131")),
    ("scrub:", lambda d: d["highlights"][0].update(text="AL-131 is fixed.")),
    ("scrub:", lambda d: d["skipped"][0].update(reason="covered by AL-131")),
    ("stray-ref:", lambda d: d["action_required"][0].update(text="See #12.")),
    ("length:", lambda d: d["highlights"][0].update(text="x" * 301)),
])
def test_each_rule(code, fn):
    errors = v(mutate(fn))
    assert any(e.startswith(code) for e in errors), errors

def test_credit_field_message():
    errors = v(mutate(lambda d: d["lines"][0].update(credit=["ext"])))
    assert "schema: lines[0] has a 'credit' field; credits are computed by render.py" in errors

def test_schema_errors_short_circuit():
    errors = v(mutate(lambda d: (d["lines"][0].update(prs=[1]), d.update(skipped=[]))))
    assert errors and all(e.startswith("schema:") for e in errors)

def test_group_bot_pr_without_dependency_needs_coverage():
    prs = {"prs": PRS["prs"] + [{"id": B(6), "skipped": None, "dependency": None}]}
    assert any(e.startswith("coverage:") and B(6) in e for e in v(OK, prs))

def test_dependency_bump_may_be_cited_and_otherwise_needs_no_coverage():
    doc = mutate(lambda d: d["lines"].append({"section": "security", "label": "Images", "text": "Updates pillow for CVE-2026-1.", "prs": [B(5)], "evidence": "Fixes CVE-2026-1."}))
    assert v(doc) == [] and v(OK) == []

def test_highlights_optional_below_two_body_entries():
    prs = {"prs": [{"id": B(1), "skipped": None, "dependency": None}]}
    doc = {"highlights": [], "action_required": [], "lines": [OK["lines"][0]], "skipped": []}
    assert v(doc, prs) == []

def test_non_schema_errors_are_all_collected():
    prs = {"prs": [{"id": B(1)}]}
    doc = {"highlights": [], "action_required": [], "skipped": [],
           "lines": [{"section": "fixed", "label": "UI", "text": "Fixes #1 AL-5.", "prs": [B(1), "nope"]}]}
    assert {e.split(":")[0] for e in v(doc, prs)} == {"id", "citation-unknown", "scrub", "stray-ref"}

def test_skipped_entry_schema():
    bad = mutate(lambda d: d["skipped"][0].update(reason=""))
    assert v(bad)[0].startswith("schema:")
    bad = mutate(lambda d: d["skipped"][0].update(pr=True))
    assert v(bad)[0].startswith("schema:")

def test_main_exit_codes(tmp_path, capsys):
    import json
    from validate import main
    (tmp_path / "p.json").write_text(json.dumps(PRS)); (tmp_path / "l.json").write_text(json.dumps(OK))
    assert main(["--prs", str(tmp_path / "p.json"), "--lines", str(tmp_path / "l.json")]) == 0
    (tmp_path / "l.json").write_text(json.dumps(mutate(lambda d: d.update(skipped=[]))))
    assert main(["--prs", str(tmp_path / "p.json"), "--lines", str(tmp_path / "l.json")]) == 1
    assert "coverage:" in capsys.readouterr().out


@pytest.mark.parametrize("setup", ["missing", "bad-json", "bad-utf8", "bad-config"])
def test_main_friendly_errors(setup, tmp_path, capsys):
    import json
    from validate import main
    (tmp_path / "p.json").write_text(json.dumps(PRS)); (tmp_path / "l.json").write_text(json.dumps(OK))
    args = ["--prs", str(tmp_path / "p.json"), "--lines", str(tmp_path / "l.json")]
    if setup == "missing":
        args[1] = str(tmp_path / "nope.json")
    elif setup == "bad-json":
        (tmp_path / "l.json").write_text("{nope")
    elif setup == "bad-utf8":
        (tmp_path / "l.json").write_bytes(b"\xff\xfe\x00bad")
    else:
        args += ["--config", str(tmp_path / "nope.json")]
    assert main(args) == 1
    cap = capsys.readouterr()
    assert cap.out == "" and cap.err.startswith("error:") and cap.err.count("\n") == 1


@pytest.mark.parametrize("code,reason", [("scrub:", "covered by AL-131"), ("stray-ref:", "same as #12")])
def test_skip_reason_is_scrub_checked(code, reason):
    errors = v(mutate(lambda d: d["skipped"][0].update(reason=reason)))
    assert any(e.startswith(code) and "skipped[0]" in e for e in errors), errors


def test_skip_of_pr_outside_window_is_reported():
    errors = v(mutate(lambda d: d["skipped"].append({"pr": B(99), "reason": "internal"})))
    assert any(e.startswith("citation-unknown:") and "skipped[1]" in e and B(99) in e for e in errors), errors


def _setup_main(tmp_path, prs=PRS, cfg=None):
    import json
    (tmp_path / "p.json").write_text(json.dumps(prs)); (tmp_path / "l.json").write_text(json.dumps(OK))
    args = ["--prs", str(tmp_path / "p.json"), "--lines", str(tmp_path / "l.json")]
    if cfg is not None:
        (tmp_path / "c.json").write_text(json.dumps(cfg)); args += ["--config", str(tmp_path / "c.json")]
    return args

@pytest.mark.parametrize("prs,cfg", [(PRS, {"scrub_patterns": ["("]}), ([1, 2], None), (PRS, ["x"])])
def test_main_bad_shapes_and_patterns_exit_1(prs, cfg, tmp_path, capsys):
    from validate import main
    assert main(_setup_main(tmp_path, prs, cfg)) == 1
    cap = capsys.readouterr()
    assert cap.out == "" and cap.err.startswith("error:") and cap.err.count("\n") == 1


@pytest.mark.parametrize("text", ["", "   ", "Fixes it.\n## Security\n- fake", "Fixes it.\rmore"])
def test_line_text_must_be_single_nonblank_line(text):
    errors = v(mutate(lambda d: d["lines"][0].update(text=text)))
    assert any(e.startswith("schema:") and "lines[0].text" in e for e in errors), errors

def test_skip_reason_must_be_single_line():
    errors = v(mutate(lambda d: d["skipped"][0].update(reason="internal\n## Security")))
    assert any(e.startswith("schema:") and "skipped[0].reason" in e for e in errors), errors

SEC_PRS = {"prs": [
    {"id": B(1), "skipped": None, "dependency": None, "body": "Bound the\n  default patterns so look-alike hosts fail.",
     "linked_issues": [{"id": "assemblyline#444", "title": "Default tag safelist catches non-private IPs",
                        "body": "The regex matches any part of the IP."}]},
    {"id": RU, "skipped": None, "dependency": None, "body": "Streams PDFs from disk.", "linked_issues": []},
]}
SEC = {"highlights": [{"text": "Public IPs are no longer safelisted.", "prs": [B(1)],
                       "evidence": "catches non-private IPs"},
                      {"text": "Large PDFs use less memory.", "prs": [RU]}],
       "action_required": [],
       "lines": [{"section": "security", "label": "Tag safelist", "text": "Patterns match whole values.", "prs": [B(1)],
                  "evidence": "Bound the default patterns so look-alike hosts fail."},
                 {"section": "changed", "label": "Identification", "text": "PDFs are streamed.", "prs": [RU]}],
       "skipped": []}

def sec(fn=lambda d: None):
    doc = copy.deepcopy(SEC); fn(doc); return validate(SEC_PRS, doc, PAT, REPOS)

def test_security_evidence_quoted_from_pr_body_or_linked_issue_passes():
    assert sec() == []
    assert sec(lambda d: d["lines"][0].update(evidence="The regex matches any part of the IP.")) == []

@pytest.mark.parametrize("code,fn", [
    ("evidence:", lambda d: d["lines"][0].pop("evidence")),
    ("evidence:", lambda d: d["highlights"][0].pop("evidence")),
    ("evidence:", lambda d: d["lines"][0].update(evidence="includes upstream security fixes")),
    ("evidence:", lambda d: d["lines"][0].update(evidence="Streams PDFs from disk.")),
    ("evidence:", lambda d: d["lines"][1].update(evidence="not in the PR")),
    ("schema:", lambda d: d["lines"][0].update(evidence=" ")),
    ("schema:", lambda d: d["lines"][0].update(evidence=["Bound the"])),
    ("schema:", lambda d: d["action_required"].append({"label": "Configuration", "text": "Do x.", "prs": [RU], "evidence": "Streams"})),
])
def test_security_evidence_errors(code, fn):
    errors = sec(fn)
    assert errors and all(e.startswith(code) for e in errors), errors
