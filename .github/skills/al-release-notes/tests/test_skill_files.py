import re
from pathlib import Path
SKILL = Path(__file__).resolve().parent.parent

def test_frontmatter():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    fm = text.split("---")[1]
    assert re.search(r"^name: al-release-notes$", fm, re.M)
    desc = re.search(r"^description: (.+)$", fm, re.M).group(1)
    assert 0 < len(desc) <= 1024

def test_referenced_scripts_exist():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    refs = set(re.findall(r"scripts/(\w+\.py)", text))
    assert refs == {"fetch.py", "validate.py", "render.py"}
    assert all((SKILL / "scripts" / r).exists() for r in refs)

def test_tone_guide_present():
    assert "Never include" in (SKILL / "TONE.md").read_text(encoding="utf-8")

import json
from validate import _schema_errors

def test_documented_lines_example_is_schema_valid():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    block = re.search(r"## `lines.json` shape\s+```json\n(.+?)```", text, re.S).group(1)
    assert _schema_errors(json.loads(block)) == []

def test_skill_documents_v2_cli_and_token():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "--release" in text and "`5`" in text and "falls back to `GITHUB_TOKEN`" not in text


def test_documented_lines_example_shows_security_evidence():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    block = re.search(r"## `lines.json` shape\s+```json\n(.+?)```", text, re.S).group(1)
    security = [e for e in json.loads(block)["lines"] if e["section"] == "security"]
    assert security and all(e.get("evidence") for e in security)


def test_skill_rules_prefer_the_pr_over_its_issue():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    rules = text.split("## Rules", 1)[1].split("\n## ", 1)[0]
    rule = next((line for line in rules.splitlines() if "proposal" in line), "")
    assert "issue" in rule and "diff" in rule and "describe the PR" in rule


def test_rule_1_allows_diff_and_interface_changes():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    rules = text.split("## Rules", 1)[1].split("\n## ", 1)[0]
    rule_1 = next(line for line in rules.splitlines() if line.startswith("- "))
    assert "`diff`" in rule_1 and "`interface_changes`" in rule_1


def test_documented_highlights_are_not_copies_of_body_entries():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    doc = json.loads(re.search(r"## `lines.json` shape\s+```json\n(.+?)```", text, re.S).group(1))
    body = {line["text"].lower() for line in doc["lines"]}
    assert doc["highlights"] and all(h["text"].lower() not in body for h in doc["highlights"])


def test_tone_covers_highlights_and_replaced_libraries():
    tone = (SKILL / "TONE.md").read_text(encoding="utf-8")
    highlights = re.search(r"\*\*Highlights\*\*(.+?)\n\n", tone, re.S).group(1)
    assert "outcome" in highlights and "copy" in highlights
    assert re.search(r"replaced.+name", tone, re.I)


def test_tone_security_entries_say_what_was_fixed():
    tone = (SKILL / "TONE.md").read_text(encoding="utf-8")
    bullet = next(line for line in tone.splitlines() if line.startswith("- **Security:**"))
    assert "evidence" in bullet and "fixes path containment in OpenAPI handling" in bullet
    assert "includes security fixes" in bullet


def test_shipped_config_diff_mode_is_full():
    assert json.loads((SKILL / "config.json").read_text())["diff_mode"] == "full"
