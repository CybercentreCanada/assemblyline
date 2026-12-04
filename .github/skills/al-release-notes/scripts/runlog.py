from diffs import count_changed

VARIANTS = {"none": "A", "full": "B", "fallback": "C"}


def fetch_metrics(prs_doc, prs_text, diff_mode, started, finished, thin_ids):
    prs = prs_doc.get("prs", [])
    diffs = [pr["diff"] for pr in prs if isinstance(pr.get("diff"), str)]
    return {
        "variant": VARIANTS[diff_mode],
        "diff_mode": diff_mode,
        "window": {"base_tag": prs_doc.get("base_tag"), "end_ref": prs_doc.get("end_ref")},
        "fetch_started": started,
        "fetch_finished": finished,
        "prs_json_chars": len(prs_text),
        "approx_input_tokens": len(prs_text) // 4,
        "diff_lines_total": sum(count_changed(d) for d in diffs),
        "interface_lines_total": sum(len(pr.get("interface_changes", [])) for pr in prs),
        "prs_with_diff": len(diffs),
        "thin_prs": len(thin_ids),
        "thin_pr_ids": list(thin_ids),
    }


def render_metrics(lines_doc, finished):
    lines = lines_doc.get("lines", [])
    return {
        "entries": len(lines),
        "low_confidence_entries": sum(1 for line in lines if line.get("confidence") == "low"),
        "skipped": len(lines_doc.get("skipped", [])),
        "action_required": len(lines_doc.get("action_required", [])),
        "render_finished": finished,
    }
