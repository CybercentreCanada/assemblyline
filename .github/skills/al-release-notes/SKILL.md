---
name: al-release-notes
description: Draft public release notes for an Assemblyline umbrella release across its 8 component repos, from the last shared stable tag to master, with every entry cited to a merged PR. Use when asked for release notes, a changelog, or "what changed" for an Assemblyline release.
---

# Assemblyline release notes

All script paths are relative to this skill folder. Run the scripts from here.

## Workflow

1. Fetch the merged PRs for every configured repo:
   `python scripts/fetch.py --release <LABEL> [--base <TAG>] [--end <TAG>]`
   Optional: `--config PATH`, `--out PATH` (default `prs.json`). `--base` defaults to the newest stable tag that exists in every repo; `--end` defaults to each repo's mainline branch (`master`, or `main` for repos listed in `branch_overrides` in `config.json`). An explicit tag must exist in every repo.
2. Read `TONE.md` and `prs.json`.
3. **Map.** For each PR whose `dependency` and `skipped` are both null, write exactly one of:
   - a line: `section`, `label`, `text`, `prs: ["<repo>#<n>"]`, optional `confidence: "low"`, and `evidence` for `security` lines (see below); or
   - a skip: `{"pr": "<repo>#<n>", "reason": "<short reason>"}` for changes with no user-facing effect (CI, tests, refactors with no behaviour change, internal tooling). Do not write entries for PRs with `skipped` set (for example "fetch failed"); render lists them automatically.

   Process windows with many PRs in batches of about 15.
4. **Reduce.** Merge entries that describe the same user-facing change, including across repos (for example a Python change and its Rust port), combining their `prs` lists. Order entries within each section by importance to someone upgrading. Reduce may only cite PRs from the input.
5. **Security bumps.** If a dependency bump fixes a vulnerability (stated in the PR, its linked issue, or a CVE ID in the title or body), write a `security` entry citing it, with `evidence` quoted from that PR or its linked issue. Leave every other bump alone; `render.py` rolls them into one Dependencies line.
6. **Action required.** Add an `action_required` item only when a cited PR, issue or changed file shows that operators must act: a removed or renamed config key, a removed endpoint, a required migration, or a changed default. If you suspect such a change but cannot confirm it, write a normal entry with `confidence: "low"`.
7. **Highlights.** Pick 2–4 of the most important changes and write each as a short outcome summary, following `TONE.md`, not a copy of its body entry. Each highlight may cite only PRs that are also cited in the body. A highlight that cites a PR cited by a `security` line needs `evidence` too.
8. Write `lines.json`, then run
   `python scripts/validate.py --prs prs.json --lines lines.json`
   Fix every reported error and re-run until it exits 0.
9. Render:
   `python scripts/render.py --prs prs.json --lines lines.json --model <your model name>`
   This writes `notes.md` (override with `--out`). It exits 1 and writes nothing if validation fails.

## Rules

- Every claim must be supported by the PR title, body, linked issue, changed file paths, `dependency_changes` (the added and removed lines of the PR's dependency manifests) or, when present, `diff` and `interface_changes`. If the source is too thin to describe the change confidently, write a conservative line based on the title and set `confidence: "low"`. **Never guess.**
- Issues describe problems and proposals; PRs, their changed files and their `dependency_changes` (the diff) describe what was done. Use an issue for context and the user-facing problem, but when it and the PR disagree, or the PR does not confirm a step the issue proposes, describe the PR.
- Never name people. Never write credits; `render.py` computes Contributors.
- Never include ticket keys, internal hostnames or internal discussion, even if a pattern missed them.
- Do not write PR numbers in `text`; `render.py` adds the citations.
- `prs` hold repo-qualified IDs like `"assemblyline-base#2230"`, not numbers.

## Diffs and interface changes

**If a PR includes `diff` or `interface_changes`:** use them to confirm **what** changed. Use the PR description and issues for **why** and **what it means for users**. If the description and the diff disagree about what changed, describe the diff. Describe the user-facing effect only; never describe internal refactoring, renamed private functions or test changes. A changed public signature or config default in `interface_changes` is a candidate for **Action required**.

## Exit codes

`scripts/fetch.py`:

- `0`: success. If it also printed `warning: newest stable tags differ`, some repos have no tag at the newest stable version yet. Tell the user which repos are behind; the draft's banner repeats the warning.
- `1`: other failure (git missing or failing, bad config, GitHub API error). One `error:` line is printed to stderr; relay it to the user.
- `2`: window problem. Show the user the newest-tag-per-repo list the script printed, and ask for `--base`/`--end`.
- `3`: GitHub rate limit or access denied. Tell the user to check that `AL_NOTES_GITHUB_TOKEN` is a valid fine-grained personal access token, wait if needed, and retry.
- `4`: the window is incomplete because it is too large. Suggest a narrower window (a closer `--base` tag) and retry.
- `5`: no `AL_NOTES_GITHUB_TOKEN`. Tell the user to create a fine-grained personal access token with **Public repositories (read-only)** and no other permissions, set it, and retry.

`scripts/validate.py`: `0` clean; `1` errors printed one per line to stdout. Fix them and re-run. Exit `1` with a single `error:` line on stderr (nothing on stdout) is an input/IO problem (unreadable or malformed file, bad config), not a validation error; relay it to the user.

`scripts/render.py`: `0` written; `1` validation errors on stdout, nothing written. Exit `1` with a single `error:` line on stderr is an input/IO problem (including an unwritable `--out`), distinct from validation errors.

## `lines.json` shape

```json
{
  "highlights": [
    {"text": "Large PDFs are identified without loading them into memory.", "prs": ["assemblyline-base#2230"]},
    {"text": "Large files no longer have to upload in a single request.", "prs": ["assemblyline-ui#1438"]}
  ],
  "action_required": [
    {"label": "Configuration", "text": "Rename the `old_key` setting to `new_key` in your configuration before upgrading.", "prs": ["assemblyline-base#2234"]}
  ],
  "lines": [
    {"section": "changed", "label": "Identification", "text": "PDFs are streamed from disk during specialized identification.", "prs": ["assemblyline-base#2230", "assemblyline-rust#221"]},
    {"section": "added", "label": "File uploads", "text": "Uploads are sent in chunks instead of all at once.", "prs": ["assemblyline-ui#1438"], "confidence": "low"},
    {"section": "security", "label": "OpenAPI", "text": "Fixes path containment in OpenAPI handling.", "prs": ["assemblyline-ui#1450"], "evidence": "Resolve spec paths and reject any outside the OpenAPI directory."}
  ],
  "skipped": [{"pr": "assemblyline-base#2227", "reason": "test-only change"}]
}
```

`section` is one of `added`, `changed`, `deprecated`, `removed`, `fixed`, `security`. `label` is a component name of three words or fewer. `confidence` is optional and may only be `"low"`.

`evidence` is a quote copied verbatim from the body of a cited PR, or the title or body of one of its `linked_issues`, in `prs.json` (whitespace may differ). It is required on every `security` line and on any highlight that cites a PR cited by a `security` line, and optional elsewhere; `validate.py` checks the quote. It is not rendered.
