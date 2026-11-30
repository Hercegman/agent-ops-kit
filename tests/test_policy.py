"""One test per policy rule. decide() is pure, so these need no fixtures but the policy."""

import pytest
from conftest import EM_DASH, EN_DASH, make_draft
from pydantic import ValidationError

from agent_ops_kit.policy import (
    AddComment,
    Allow,
    Confirm,
    CreateTicket,
    DecisionContext,
    Deny,
    Policy,
    decide,
    lint_ticket,
)

CONFIRMED = DecisionContext(confirmed=True)


def deny(policy, action, ctx=None) -> Deny:
    decision = decide(policy, action, ctx)
    assert isinstance(decision, Deny), decision
    return decision


# ---- deny by default ---------------------------------------------------------


def test_empty_policy_denies_every_write():
    empty = Policy()
    assert deny(empty, CreateTicket(make_draft())).rule == "tracker.write_projects"
    assert deny(empty, AddComment("OPS-1", "hello")).rule == "tracker.comment_projects"


def test_unknown_action_is_denied(policy):
    assert deny(policy, object()).rule == "unknown_action"


def test_policy_file_rejects_unknown_keys():
    with pytest.raises(ValidationError):
        Policy.model_validate({"tracker": {"write_project": ["OPS"]}})


def test_policy_file_rejects_unknown_section_names():
    with pytest.raises(ValidationError):
        Policy.model_validate({"tracker": {"required_sections": ["Background"]}})


# ---- create ticket -------------------------------------------------------------


def test_valid_ticket_needs_confirmation_first(policy, draft):
    decision = decide(policy, CreateTicket(draft))
    assert isinstance(decision, Confirm)
    assert "# OPS: Disk alert on shop-db-1" in decision.preview


def test_valid_ticket_is_allowed_once_confirmed(policy, draft):
    assert isinstance(decide(policy, CreateTicket(draft), CONFIRMED), Allow)


def test_allow_mode_skips_confirmation(policy, draft):
    policy.writes.mode = "allow"
    assert isinstance(decide(policy, CreateTicket(draft)), Allow)


def test_ticket_in_unlisted_project_is_denied(policy):
    decision = deny(policy, CreateTicket(make_draft(project="SHOP")), CONFIRMED)
    assert decision.rule == "tracker.write_projects"
    assert "OPS" in decision.reason  # the reason names where tickets may go


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"title": ""}, "'title' is empty"),
        ({"title": "x" * 81}, "the limit is 80"),
        ({"title": "OPS: Disk alert"}, "already starts with 'OPS:'"),
        ({"context": "  "}, "Section 'Context' is required"),
        ({"scope": ""}, "Section 'Scope' is required"),
        ({"dod": ["only one"]}, "'dod' has 1 items"),
        ({"dod": ["a", "b", "c", "d", "e", "f"]}, "'dod' has 6 items"),
        ({"dod": ["a", "b", " "]}, "'dod' contains an empty item"),
    ],
)
def test_ticket_format_rules(policy, overrides, expected):
    decision = deny(policy, CreateTicket(make_draft(**overrides)))
    assert decision.rule == "tracker.ticket_format"
    assert expected in decision.reason


@pytest.mark.parametrize("char", [EM_DASH, EN_DASH])
@pytest.mark.parametrize("field", ["title", "context", "scope"])
def test_forbidden_chars_in_ticket_fields(policy, char, field):
    decision = deny(policy, CreateTicket(make_draft(**{field: f"before {char} after"})))
    assert decision.rule == "tracker.ticket_format"
    assert f"'{field}' contains the forbidden character U+{ord(char):04X}" in decision.reason


def test_forbidden_chars_in_dod_item(policy):
    draft = make_draft(dod=["fine", f"not {EM_DASH} fine"])
    assert "'dod[1]' contains the forbidden character" in deny(policy, CreateTicket(draft)).reason


def test_lint_reports_all_issues_at_once(policy):
    issues = lint_ticket(policy, make_draft(title="", context="", dod=[]))
    assert len(issues) == 3


def test_prefix_check_is_off_when_not_required(policy):
    policy.tracker.summary_prefix = "none"
    assert lint_ticket(policy, make_draft(title="OPS: Disk alert")) == []


def test_rate_limit(policy, draft):
    under = DecisionContext(confirmed=True, creates_last_hour=9)
    at = DecisionContext(confirmed=True, creates_last_hour=10)
    assert isinstance(decide(policy, CreateTicket(draft), under), Allow)
    assert deny(policy, CreateTicket(draft), at).rule == "tracker.max_creates_per_hour"


# ---- comments ----------------------------------------------------------------


def test_comment_on_allowed_project(policy):
    assert isinstance(decide(policy, AddComment("OPS-103", "Fixed.")), Confirm)
    assert isinstance(decide(policy, AddComment("OPS-103", "Fixed."), CONFIRMED), Allow)


@pytest.mark.parametrize("key", ["CUST-12", "CUST-EU-12", "CUST-US-WEST-7"])
def test_comment_on_wildcard_protected_project_is_denied(policy, key):
    decision = deny(policy, AddComment(key, "We will ship a new frame."), CONFIRMED)
    assert decision.rule == "tracker.deny_comment_projects"
    # Written for the model: no retry, and what to do instead.
    assert "Do not retry" in decision.reason
    assert f"Put the comment text for {key} in your reply" in decision.reason


def test_explicit_deny_wins_over_allow_list(policy):
    policy.tracker.comment_projects.append("CUST-EU")
    assert deny(policy, AddComment("CUST-EU-12", "hi")).rule == "tracker.deny_comment_projects"


def test_wildcard_does_not_match_lookalike_project(policy):
    # CUSTOM is not CUST-*: it falls through to the allow list, which also says no.
    assert deny(policy, AddComment("CUSTOM-1", "hi")).rule == "tracker.comment_projects"


def test_comment_on_unlisted_project_is_denied(policy):
    assert deny(policy, AddComment("SHOP-12", "hi")).rule == "tracker.comment_projects"


def test_comment_with_bad_key_is_denied(policy):
    assert deny(policy, AddComment("not a key", "hi")).rule == "tracker.ticket_key"


def test_empty_comment_is_denied(policy):
    assert deny(policy, AddComment("OPS-103", "  ")).rule == "tracker.comment_format"


@pytest.mark.parametrize("char", [EM_DASH, EN_DASH])
def test_forbidden_chars_in_comment(policy, char):
    decision = deny(policy, AddComment("OPS-103", f"done {char} verified"))
    assert decision.rule == "text.forbid_chars"
