import pytest
from diffs import count_changed, full_diff, interface_lines, is_excluded, is_thin

EXCLUDED = ["uv.lock", "rust/Cargo.lock", "web/package-lock.json", "pnpm-lock.yaml", "yarn.lock",
            "poetry.lock", "tests/a.py", "pkg/test/x.py", "web/__tests__/a.ts", "test_a.py",
            "a_test.py", "src/a_test.rs", "a.test.ts", "a.test.tsx", "a.spec.ts", "a.spec.tsx"]
KEPT = ["src/contest.py", "src/latest/a.py", "testing/a.py", "a.py"]


@pytest.mark.parametrize("name", EXCLUDED)
def test_is_excluded(name):
    assert is_excluded({"filename": name, "patch": "+x"})


def test_no_patch_is_excluded():
    assert is_excluded({"filename": "a.py"})
    assert is_excluded({"filename": "a.py", "patch": None})
    assert is_excluded({"filename": "a.py", "patch": ""})


@pytest.mark.parametrize("name", KEPT)
def test_is_not_excluded(name):
    assert not is_excluded({"filename": name, "patch": "+x"})


def entry(name, n):
    return {"filename": name, "patch": "@@ -1 +1 @@\n" + "\n".join(f"+l{i}" for i in range(n))}


def test_largest_file_first_ties_by_path():
    d = full_diff([entry("b.py", 3), entry("a.py", 3), entry("c.py", 5)])["diff"]
    assert d.index("=== c.py") < d.index("=== a.py") < d.index("=== b.py")


def test_large_pr_is_included_in_full():
    r = full_diff([entry(f"f{i}.py", 400) for i in range(3)])
    assert count_changed(r["diff"]) == 1200
    assert r["diff_truncated"] is False
    assert r["diff_partial_files"] == []
    assert r["diff_omitted_files"] == []


def test_exactly_at_ceiling_is_not_truncated():
    r = full_diff([entry("a.py", 5000)])
    assert r["diff_truncated"] is False
    assert "[diff truncated" not in r["diff"]


def test_ceiling_cuts_mid_file():
    r = full_diff([entry("x.py", 3), entry("y.py", 3), entry("z.py", 2)], max_lines=4)
    assert count_changed(r["diff"]) == 4
    assert r["diff_truncated"] is True
    assert r["diff_partial_files"] == ["y.py"]
    assert r["diff_omitted_files"] == ["z.py"]
    assert r["diff"].splitlines()[-1] == "=== [diff truncated: safety ceiling of 4 changed lines reached]"


def test_ceiling_leaves_no_dangling_context_or_hunk_header():
    patch = "@@ -1,3 +1,3 @@\n+a\n+b\n c\n d\n@@ -10 +10 @@\n+e\n+f"
    r = full_diff([{"filename": "x.py", "patch": patch}], max_lines=2)
    assert r["diff"] == ("=== x.py\n@@ -1,3 +1,3 @@\n+a\n+b\n"
                         "=== [diff truncated: safety ceiling of 2 changed lines reached]")
    assert r["diff_partial_files"] == ["x.py"]
    assert r["diff_truncated"] is True


def test_ceiling_on_file_boundary():
    r = full_diff([entry("x.py", 3), entry("y.py", 2)], max_lines=3)
    assert r["diff_partial_files"] == []
    assert r["diff_omitted_files"] == ["y.py"]
    assert r["diff_truncated"] is True


def test_all_excluded_gives_null():
    empty = {"diff": None, "diff_truncated": False, "diff_partial_files": [], "diff_omitted_files": []}
    assert full_diff([entry("uv.lock", 2), entry("tests/a.py", 2)]) == empty
    assert full_diff([]) == empty


def test_context_capped_at_three_per_hunk():
    patch = "@@ -1,7 +1,7 @@\n" + "\n".join(f" c{i}" for i in range(6)) + "\n-a\n+b"
    r = full_diff([{"filename": "a.py", "patch": patch}])
    assert r["diff"].split("\n") == ["=== a.py", "@@ -1,7 +1,7 @@", " c0", " c1", " c2", "-a", "+b"]


def test_triple_dash_content_counts_as_changed():
    r = full_diff([{"filename": "a.py", "patch": "@@ -1 +1 @@\n---\n+++x"}])
    assert count_changed(r["diff"]) == 2
    assert "\n---\n+++x" in r["diff"]


def test_no_newline_marker_dropped():
    patch = "@@ -1 +1 @@\n-a\n\\ No newline at end of file\n+b\n\\ No newline at end of file"
    r = full_diff([{"filename": "a.py", "patch": patch}])
    assert "No newline" not in r["diff"]
    assert count_changed(r["diff"]) == 2


def patch_of(*lines):
    return "@@ -1 +1 @@\n" + "\n".join(lines)


MATCHES = [
    ("a.py", "+def upload(self, path, data):"), ("a.py", "-    async def f(x):"), ("a.py", "+class Foo:"),
    ("a.rs", "+pub fn run() {"), ("a.rs", "+pub(crate) fn run() {"), ("a.rs", "-pub struct S {"),
    ("a.rs", "+pub enum E {"), ("a.rs", "+pub trait T {"), ("a.rs", "+pub mod m;"),
    ("a.rs", "+pub const C: u8 = 1;"), ("a.rs", "+pub type T = u8;"),
    ("a.ts", "+export function f() {}"), ("a.tsx", "+export default async function f() {}"),
    ("a.js", "+export interface I {"), ("a.ts", "+export type T = 1"), ("a.tsx", "+export const x = 1;"),
    ("a.js", "+export enum E {"), ("a.ts", "+export class C {"),
]
IGNORED = [
    ("a.py", "+    x = 1"), ("a.py", "+def _x"), ("a.rs", "+fn private() {}"), ("a.ts", "+const x = 1"),
    ("a.py", " def f(x):"), ("a.md", "+def f(x):"),
]


@pytest.mark.parametrize("name,line", MATCHES)
def test_interface_lines_match(name, line):
    assert len(interface_lines([{"filename": name, "patch": patch_of(line)}], 60)) == 1


@pytest.mark.parametrize("name,line", IGNORED)
def test_interface_lines_ignore(name, line):
    assert interface_lines([{"filename": name, "patch": patch_of(line)}], 60) == []


def test_odm_models_rule():
    patch = patch_of("+    timeout = odm.Integer(default=5)")
    assert len(interface_lines([{"filename": "assemblyline/odm/models/config.py", "patch": patch}], 60)) == 1
    assert interface_lines([{"filename": "assemblyline/common/x.py", "patch": patch}], 60) == []


def test_interface_cap_and_exclusions():
    lines = [f"+def f{i}(x):" for i in range(70)]
    r = interface_lines([{"filename": "tests/a.py", "patch": patch_of(*lines)},
                         {"filename": "a.py", "patch": patch_of(*lines)}], 60)
    assert [x["line"] for x in r] == [f"def f{i}(x):" for i in range(60)]
    assert {x["file"] for x in r} == {"a.py"}


def test_interface_record_shape():
    r = interface_lines([{"filename": "a.py", "patch": patch_of("+def upload(self, path, data):")}], 60)
    assert r == [{"file": "a.py", "sign": "+", "line": "def upload(self, path, data):"}]


@pytest.mark.parametrize("body,issues,expected", [
    (None, [], True),
    ("", [], True),
    ("x" * 199, [], True),
    ("x" * 200, [], False),
    ("<!-- " + "y" * 500 + " -->\n\n" + "x" * 10, [], True),
    ("x" * 150, ["z" * 200], False),
    ("x" * 150, ["z" * 199, None], True),
    ("x" * 150, ["<!-- " + "z" * 500 + " -->"], True),
])
def test_is_thin(body, issues, expected):
    assert is_thin(body, issues) is expected
