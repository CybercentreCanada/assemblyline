from pathlib import PurePosixPath
import re

DEFAULT_DIFF_MAX_LINES = 5000
DEFAULT_INTERFACE_MAX_LINES = 60
DEFAULT_THIN_LIMIT = 200
CONTEXT_PER_HUNK = 3
ODM_MODELS_DIR = "assemblyline/odm/models/"

_PY = re.compile(r"^\s*(async\s+)?def \w+\(|^\s*class \w+")
_RUST = re.compile(r"^\s*pub(\([^)]*\))?\s+(fn|struct|enum|trait|mod|const|type)\s")
_TS = re.compile(r"^\s*export\s+(default\s+)?(async\s+)?(function|class|interface|type|const|enum)\s")
_BY_SUFFIX = {".py": _PY, ".rs": _RUST, ".ts": _TS, ".tsx": _TS, ".js": _TS, ".jsx": _TS}
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

_LOCK_FILES = {"uv.lock", "poetry.lock", "Cargo.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock"}
_TEST_DIRS = {"test", "tests", "__tests__"}
_TEST_SUFFIXES = ("_test.py", "_test.rs", ".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")


def is_excluded(entry):
    if not entry.get("patch"):
        return True
    path = PurePosixPath(entry["filename"])
    name = path.name
    if name in _LOCK_FILES:
        return True
    if any(part in _TEST_DIRS for part in path.parts[:-1]):
        return True
    return (name.startswith("test_") and name.endswith(".py")) or name.endswith(_TEST_SUFFIXES)


def _is_changed(line):
    return line[:1] in ("+", "-")


def _trim(patch):
    """Hunk headers and changed lines, keeping only the first CONTEXT_PER_HUNK context lines per hunk."""
    out, context = [], 0
    for line in patch.split("\n"):
        if line.startswith("@@"):
            context = 0
            out.append(line)
        elif line.startswith(" "):
            context += 1
            if context <= CONTEXT_PER_HUNK:
                out.append(line)
        elif _is_changed(line):
            out.append(line)
    return out


def count_changed(diff):
    return sum(_is_changed(line) for line in diff.split("\n")) if diff else 0


def full_diff(entries, max_lines=DEFAULT_DIFF_MAX_LINES):
    files = [(e["filename"], _trim(e["patch"])) for e in entries if not is_excluded(e)]
    files = [(name, lines, sum(map(_is_changed, lines))) for name, lines in files]
    files.sort(key=lambda f: (-f[2], f[0]))
    out, partial, omitted = [], [], []
    budget, truncated = max_lines, False
    for name, lines, changed in files:
        if truncated or (budget == 0 and changed):
            truncated = True
            omitted.append(name)
            continue
        out.append(f"=== {name}")
        for i, line in enumerate(lines):
            if budget == 0 and (_is_changed(line) or any(map(_is_changed, lines[i:]))):
                truncated = True
                partial.append(name)
                break
            if _is_changed(line):
                budget -= 1
            out.append(line)
    if not out:
        return {"diff": None, "diff_truncated": False, "diff_partial_files": [], "diff_omitted_files": []}
    if truncated:
        out.append(f"=== [diff truncated: safety ceiling of {max_lines} changed lines reached]")
    return {"diff": "\n".join(out), "diff_truncated": truncated,
            "diff_partial_files": partial, "diff_omitted_files": omitted}


def _matches(path, text):
    pattern = _BY_SUFFIX.get(PurePosixPath(path).suffix)
    if pattern and pattern.search(text):
        return True
    return ODM_MODELS_DIR in path and "odm." in text and "=" in text


def interface_lines(entries, max_lines=DEFAULT_INTERFACE_MAX_LINES):
    out = []
    for e in entries:
        if is_excluded(e):
            continue
        for line in e["patch"].split("\n"):
            if _is_changed(line) and _matches(e["filename"], line[1:]):
                out.append({"file": e["filename"], "sign": line[0], "line": line[1:].strip()})
                if len(out) == max_lines:
                    return out
    return out


def _clean(body):
    lines = _COMMENT.sub("", body or "").split("\n")
    return "\n".join(l for l in lines if l.strip())


def is_thin(body, issue_bodies, limit=DEFAULT_THIN_LIMIT):
    return len(_clean(body)) < limit and not any(len(_clean(b)) >= limit for b in issue_bodies)
