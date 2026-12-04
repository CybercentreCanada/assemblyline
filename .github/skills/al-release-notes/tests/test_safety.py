import pytest
from common import scrub, truncate, is_credit_eligible, load_config, DEFAULT_CONFIG_PATH

PATTERNS = [r"\bAL-\d+\b", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"]

def test_scrub_replaces_ticket_keys_and_emails():
    assert scrub("Fixes AL-131, ping jane.doe@cyber.gc.ca", PATTERNS) == "Fixes [redacted], ping [redacted]"

def test_scrub_leaves_lookalikes():
    assert scrub("SHA-256 and UTF-8 and XAL-12", PATTERNS) == "SHA-256 and UTF-8 and XAL-12"

def test_scrub_none_is_empty():
    assert scrub(None, PATTERNS) == ""

def test_truncate_only_when_needed():
    assert truncate("abcdef", 10) == "abcdef"
    assert truncate("abcdefghij" * 2, 10) == "abcdefghij…[truncated]"

@pytest.mark.parametrize("assoc,expected", [
    ("CONTRIBUTOR", True), ("FIRST_TIME_CONTRIBUTOR", True), ("FIRST_TIMER", True), ("NONE", True),
    ("MEMBER", False), ("COLLABORATOR", False), ("OWNER", False),
])
def test_credit_by_association(assoc, expected):
    assert is_credit_eligible(assoc, "someone", []) is expected

def test_staff_handles_never_credited_case_insensitive():
    assert is_credit_eligible("CONTRIBUTOR", "StaffDev", ["staffdev"]) is False

@pytest.mark.parametrize("login", ["cccs-rs", "CCCS-JH", "gdesmar-cccs", "xCcCsx"])
def test_staff_login_patterns_never_credited_case_insensitive(login):
    assert is_credit_eligible("CONTRIBUTOR", login, [], ["cccs"]) is False

def test_staff_login_patterns_leave_other_logins_eligible():
    assert is_credit_eligible("CONTRIBUTOR", "nbargnesi", [], ["cccs"]) is True

def test_bots_never_credited():
    assert is_credit_eligible("NONE", "dependabot[bot]", []) is False

def test_default_config_matches_spec():
    cfg = load_config(DEFAULT_CONFIG_PATH)
    assert cfg == {"owner": "CybercentreCanada", "umbrella_repo": "assemblyline",
                   "repos": ["assemblyline-base", "assemblyline-core", "assemblyline-service-client",
                             "assemblyline-ui", "assemblyline-ui-frontend", "assemblyline-v4-service",
                             "assemblyline-mcp", "assemblyline-rust"],
                   "branch": "master",
                   "branch_overrides": {"assemblyline-mcp": "main", "assemblyline-rust": "main"},
                   "scrub_patterns": PATTERNS,
                   "staff_handles": [], "staff_login_patterns": ["cccs"], "max_body_chars": 4000,
                   "diff_mode": "full"}
