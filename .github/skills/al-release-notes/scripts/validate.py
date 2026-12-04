import argparse
import json
import re
import sys

from common import DEFAULT_CONFIG_PATH, ID_RE, load_config, parse_id

SECTIONS = ["added", "changed", "deprecated", "removed", "fixed", "security"]
MAX_LENGTH = 300
MAX_LABEL_WORDS = 3
_TOP_KEYS = ["highlights", "action_required", "lines", "skipped"]
_STRAY_REF = re.compile(r"#\d+")
_NEWLINE = re.compile(r"[\r\n]")
_SPACE = re.compile(r"\s+")


def _single_line(value):
    return isinstance(value, str) and bool(value.strip()) and not _NEWLINE.search(value)


def _normalize(value):
    return _SPACE.sub(" ", value).strip()


def _evidence_sources(pr):
    sources = [pr.get("body") or ""]
    for issue in pr.get("linked_issues") or []:
        if isinstance(issue, dict):
            sources += [issue.get("title") or "", issue.get("body") or ""]
    return [_normalize(s) for s in sources if isinstance(s, str)]


def _item_schema(where, item, required, optional=()):
    errors = []
    if not isinstance(item, dict):
        return [f"schema: {where} must be an object"]
    if "credit" in item:
        errors.append(f"schema: {where} has a 'credit' field; credits are computed by render.py")
    for key in sorted(required - set(item)):
        errors.append(f"schema: {where} is missing '{key}'")
    for key in sorted(set(item) - required - set(optional) - {"credit"}):
        errors.append(f"schema: {where} has unknown key '{key}'")
    if "section" in item and not isinstance(item["section"], str):
        errors.append(f"schema: {where}.section must be a string")
    if "label" in item and not isinstance(item["label"], str):
        errors.append(f"schema: {where}.label must be a string")
    if "text" in item and not _single_line(item["text"]):
        errors.append(f"schema: {where}.text must be a non-blank single line")
    if "prs" in item and not (isinstance(item["prs"], list) and all(isinstance(n, str) for n in item["prs"])):
        errors.append(f"schema: {where}.prs must be a list of strings")
    if "evidence" in item and not (isinstance(item["evidence"], str) and item["evidence"].strip()):
        errors.append(f"schema: {where}.evidence must be a non-blank string")
    if "confidence" in item and item["confidence"] != "low":
        errors.append(f"schema: {where}.confidence must be \"low\" when present")
    return errors


def _schema_errors(doc):
    if not isinstance(doc, dict):
        return ["schema: lines document must be an object"]
    errors = []
    if set(doc) != set(_TOP_KEYS):
        errors.append(f"schema: top-level keys must be exactly {', '.join(_TOP_KEYS)}, got {sorted(doc)}")
    for key in _TOP_KEYS:
        if key in doc and not isinstance(doc[key], list):
            errors.append(f"schema: {key} must be a list")
    shapes = {
        "lines": ({"section", "label", "text", "prs"}, {"confidence", "evidence"}),
        "action_required": ({"label", "text", "prs"}, ()),
        "highlights": ({"text", "prs"}, {"evidence"}),
    }
    for key, (required, optional) in shapes.items():
        if not isinstance(doc.get(key), list):
            continue
        for i, item in enumerate(doc[key]):
            errors += _item_schema(f"{key}[{i}]", item, required, optional)
    if isinstance(doc.get("skipped"), list):
        for i, entry in enumerate(doc["skipped"]):
            where = f"skipped[{i}]"
            if not isinstance(entry, dict) or set(entry) != {"pr", "reason"}:
                errors.append(f"schema: {where} must have exactly the keys pr and reason")
                continue
            if not isinstance(entry["pr"], str):
                errors.append(f"schema: {where}.pr must be a string")
            if not _single_line(entry["reason"]):
                errors.append(f"schema: {where}.reason must be a non-blank single line")
    return errors


def validate(prs_doc, lines_doc, scrub_patterns, repos):
    errors = _schema_errors(lines_doc)
    if errors:
        return errors

    window = {pr.get("id"): pr for pr in prs_doc.get("prs", [])}
    fetch_skipped = {i for i, pr in window.items() if pr.get("skipped")}
    skipped = lines_doc["skipped"]
    agent_skipped = {s["pr"] for s in skipped}
    body = [("lines", e) for e in lines_doc["lines"]] + [("action_required", e) for e in lines_doc["action_required"]]
    cited = {n for _, e in body for n in e["prs"]}
    security_cited = {n for e in lines_doc["lines"] if e["section"] == "security" for n in e["prs"]}

    def check_id(where, verb, item_id):
        if not ID_RE.fullmatch(item_id) or parse_id(item_id)[0] not in repos:
            errors.append(f"id: {where} {verb} '{item_id}', which is not a configured repo's PR id")
        if item_id not in window:
            errors.append(f"citation-unknown: {where} {verb} {item_id}, which is not in the window")

    def check_text(where, field, value):
        for pattern in scrub_patterns:
            if re.search(pattern, value):
                errors.append(f"scrub: {where} {field} matches scrub pattern {pattern}")
        if _STRAY_REF.search(value):
            errors.append(f"stray-ref: {where} {field} contains a PR/issue reference like #123")

    groups = [("lines", lines_doc["lines"]), ("action_required", lines_doc["action_required"]),
              ("highlights", lines_doc["highlights"])]
    for key, items in groups:
        for i, item in enumerate(items):
            where = f"{key}[{i}]"
            if key == "lines" and item["section"] not in SECTIONS:
                errors.append(f"section: {where} has invalid section '{item['section']}'")
            if "label" in item:
                label = item["label"]
                if not _single_line(label) or len(label.split()) > MAX_LABEL_WORDS:
                    errors.append(f"label: {where} label must be a single line of 1-{MAX_LABEL_WORDS} words")
                check_text(where, "label", label)
            if not item["prs"]:
                errors.append(f"citation-missing: {where} cites no PRs")
            for n in item["prs"]:
                check_id(where, "cites", n)
                if key == "highlights" and n not in cited:
                    errors.append(f"ungrounded: {where} cites {n}, which no line or action_required cites")
            check_text(where, "text", item["text"])
            if len(item["text"]) > MAX_LENGTH:
                errors.append(f"length: {where} text is {len(item['text'])} characters (max {MAX_LENGTH})")

    for key in ("lines", "highlights"):
        for i, item in enumerate(lines_doc[key]):
            where = f"{key}[{i}]"
            if key == "lines":
                needs = item["section"] == "security"
            else:
                needs = any(n in security_cited for n in item["prs"])
            if "evidence" not in item:
                if needs:
                    errors.append(f"evidence: {where} is about security and needs an evidence quote "
                                  "from a cited PR body or linked issue")
                continue
            quote = _normalize(item["evidence"])
            sources = [s for n in item["prs"] if n in window for s in _evidence_sources(window[n])]
            if not any(quote in s for s in sources):
                errors.append(f"evidence: {where} evidence is not quoted verbatim from a cited PR body "
                              "or linked issue")

    for i, entry in enumerate(skipped):
        where = f"skipped[{i}]"
        check_id(where, "skips", entry["pr"])
        check_text(where, "reason", entry["reason"])

    if len(body) >= 2 and not 2 <= len(lines_doc["highlights"]) <= 4:
        errors.append(f"highlights: expected 2-4 highlights, got {len(lines_doc['highlights'])}")

    for item_id, pr in window.items():
        if item_id not in cited | fetch_skipped | agent_skipped and not pr.get("dependency"):
            errors.append(f"coverage: PR {item_id} is neither cited by a line nor skipped")
    for item_id in sorted(cited & agent_skipped):
        errors.append(f"double-handled: PR {item_id} is both cited by a line and skipped")
    return errors


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate lines.json against prs.json.")
    parser.add_argument("--prs", default="prs.json")
    parser.add_argument("--lines", default="lines.json")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")
    try:
        config = load_config(args.config)
        prs_doc, lines_doc = _load(args.prs), _load(args.lines)
    except (OSError, ValueError) as e:
        print(f"error: {e}".replace("\n", " "), file=sys.stderr)
        return 1
    if not isinstance(prs_doc, dict) or not isinstance(config, dict):
        print("error: prs and config files must each contain a JSON object", file=sys.stderr)
        return 1
    try:
        errors = validate(prs_doc, lines_doc, config.get("scrub_patterns", []),
                          config.get("repos", []))
    except re.error as e:
        print(f"error: invalid scrub pattern in config: {e}".replace("\n", " "), file=sys.stderr)
        return 1
    for error in errors:
        print(error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
