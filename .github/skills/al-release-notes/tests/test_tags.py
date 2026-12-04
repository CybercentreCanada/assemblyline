from common import parse_stable_tag, parse_ls_remote, latest_stable, repos_behind

LS = (
    "aaa\trefs/tags/v4.7.4.stable9\n"
    "bbb\trefs/tags/v4.7.4.stable10\n"
    "t11\trefs/tags/v4.7.4.stable11\n"
    "bbb\trefs/tags/v4.7.4.stable11^{}\n"
    "ccc\trefs/tags/4.8.0.stable0\n"
    "ddd\trefs/tags/4.7.5.dev155\n"
)

def test_parse_stable_tag_accepts_v_and_bare():
    assert parse_stable_tag("v4.7.4.stable11") == (4, 7, 4, 11)
    assert parse_stable_tag("4.8.0.stable0") == (4, 8, 0, 0)

def test_parse_stable_tag_rejects_dev_and_junk():
    assert parse_stable_tag("4.7.5.dev155") is None
    assert parse_stable_tag("latest") is None

def test_parse_ls_remote_returns_tag_names_once():
    assert parse_ls_remote(LS) == {"v4.7.4.stable9", "v4.7.4.stable10", "v4.7.4.stable11",
                                   "4.8.0.stable0", "4.7.5.dev155"}

def test_latest_stable_is_the_newest_stable_tag():
    assert latest_stable(parse_ls_remote(LS)) == "4.8.0.stable0"
    assert latest_stable({"4.7.5.dev155"}) is None


from common import normalize_tag, find_tag, shared_base_tag


def test_normalize_tag_strips_one_leading_v():
    assert normalize_tag("v4.8.0.stable1") == "4.8.0.stable1"
    assert normalize_tag("4.8.0.stable1") == "4.8.0.stable1"


def test_find_tag_ignores_leading_v():
    tags = {"v4.7.4.stable11": "a", "4.8.0.stable1": "b"}
    assert find_tag("4.7.4.stable11", tags) == "v4.7.4.stable11"
    assert find_tag("v4.8.0.stable1", tags) == "4.8.0.stable1"
    assert find_tag("4.9.0.stable0", tags) is None


BY_REPO = {"base": {"4.8.0.stable1": "a", "4.8.0.stable0": "b", "v4.7.4.stable11": "c", "4.7.4.stable9": "x"},
           "rust": {"4.8.0.stable0": "d", "4.7.4.stable11": "e", "4.7.4.stable9": "y"},
           "ui": {"v4.8.0.stable0": "f", "4.8.0.stable2": "g", "4.8.1.dev3": "h", "4.7.4.stable11": "i", "4.7.4.stable9": "z"}}


def test_shared_base_tag_is_newest_in_every_repo():
    assert shared_base_tag(BY_REPO) == "4.8.0.stable0"


def test_shared_base_tag_before_an_end_tag():
    assert shared_base_tag(BY_REPO, before="4.8.0.stable0") == "4.7.4.stable11"
    assert shared_base_tag(BY_REPO, before="v4.7.4.stable11") == "4.7.4.stable9"


def test_shared_base_tag_none_when_nothing_shared():
    assert shared_base_tag({"a": {"4.8.0.stable1": "x"}, "b": {"4.8.0.stable0": "y"}}) is None

def test_repos_behind_names_repos_whose_newest_stable_tag_is_older():
    tags = {"base": {"4.8.0.stable2", "4.8.1.dev3"}, "rust": {"v4.8.0.stable2"},
            "mcp": {"4.8.0.stable1"}, "new": {"4.8.1.dev1"}}
    assert repos_behind(tags) == ("4.8.0.stable2", {"mcp": "4.8.0.stable1", "new": None})
    assert repos_behind({"base": {"4.8.0.stable1"}, "rust": {"v4.8.0.stable1"}}) == ("4.8.0.stable1", {})
