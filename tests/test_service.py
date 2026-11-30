import pytest
from conftest import make_draft

from agent_ops_kit.service import AokError, PolicyDenied
from agent_ops_kit.trackers.fake import FakeTracker


def test_propose_then_create(service, tracker, draft):
    proposal = service.propose_ticket(draft)
    assert proposal.needs_confirmation
    assert proposal.token.startswith("tok_")
    assert tracker.search(text="Disk alert") == []  # proposing writes nothing

    result = service.create_ticket(proposal.token)
    assert result.ticket.key == "OPS-106"
    assert result.ticket.summary == "OPS: Disk alert on shop-db-1"
    assert result.ticket.reporter == "test-agent"
    assert result.ticket.description_adf["type"] == "doc"
    assert tracker.get_ticket("OPS-106").description.startswith("# OPS: Disk alert")


def test_token_is_single_use(service, draft):
    token = service.propose_ticket(draft).token
    service.create_ticket(token)
    with pytest.raises(AokError) as exc:
        service.create_ticket(token)
    assert exc.value.code == "token_used"


def test_token_expires(service, clock, draft):
    token = service.propose_ticket(draft).token
    clock.advance(minutes=6)
    with pytest.raises(AokError) as exc:
        service.create_ticket(token)
    assert exc.value.code == "token_expired"
    assert "propose_ticket again" in exc.value.reason


def test_unknown_token(service):
    with pytest.raises(AokError) as exc:
        service.create_ticket("tok_made_up")
    assert exc.value.code == "token_unknown"


def test_ticket_token_cannot_commit_a_comment(service, draft):
    token = service.propose_ticket(draft).token
    with pytest.raises(AokError) as exc:
        service.add_comment(token)
    assert exc.value.code == "token_unknown"


def test_declined_token_cannot_be_used(service, draft):
    token = service.propose_ticket(draft).token
    service.decline(token)
    with pytest.raises(AokError) as exc:
        service.create_ticket(token)
    assert exc.value.code == "token_declined"


def test_policy_is_checked_again_at_commit(service, draft):
    token = service.propose_ticket(draft).token
    service.policy.tracker.write_projects.clear()  # policy tightened after the proposal
    with pytest.raises(PolicyDenied) as exc:
        service.create_ticket(token)
    assert exc.value.code == "tracker.write_projects"


def test_rate_limit_counts_real_creates_and_resets(service, clock):
    service.policy.tracker.max_creates_per_hour = 2
    for n in range(2):
        service.create_ticket(service.propose_ticket(make_draft(title=f"Task {n}")).token)
    with pytest.raises(PolicyDenied) as exc:
        service.propose_ticket(make_draft(title="Task 3"))
    assert exc.value.code == "tracker.max_creates_per_hour"
    clock.advance(minutes=61)
    assert service.propose_ticket(make_draft(title="Task 3")).token


def test_dry_run_flag_creates_nothing_and_keeps_token(service, tracker, draft):
    token = service.propose_ticket(draft).token
    result = service.create_ticket(token, dry_run=True)
    assert result.dry_run and result.ticket is None
    assert tracker.search(text="Disk alert") == []
    assert service.create_ticket(token).ticket.key == "OPS-106"


def test_dry_run_mode_in_policy_creates_nothing(service, tracker, draft):
    service.policy.writes.mode = "dry_run"
    result = service.create_ticket(service.propose_ticket(draft).token)
    assert result.dry_run
    assert tracker.search(text="Disk alert") == []


def test_comment_roundtrip(service, tracker):
    proposal = service.propose_comment("OPS-105", "Alert rule drafted.")
    assert tracker.get_ticket("OPS-105").comments == []
    result = service.add_comment(proposal.token)
    assert result.comment.author == "test-agent"
    assert tracker.get_ticket("OPS-105").comments[0].body == "Alert rule drafted."


def test_comment_on_protected_project_is_denied_and_nothing_is_written(service, tracker):
    with pytest.raises(PolicyDenied) as exc:
        service.propose_comment("CUST-EU-12", "We will ship a new frame.")
    assert exc.value.code == "tracker.deny_comment_projects"
    assert tracker.get_ticket("CUST-EU-12").comments == []


def test_comment_on_missing_ticket(service):
    with pytest.raises(AokError) as exc:
        service.propose_comment("OPS-9999", "hello")
    assert exc.value.code == "not_found"


def test_search_filters(service):
    assert [t.key for t in service.search_tickets(project="SHOP")] == ["SHOP-12"]
    assert [t.key for t in service.search_tickets(text="resize")] == ["OPS-105"]
    assert {t.key for t in service.search_tickets(project="OPS", status="done")} == {
        "OPS-103",
        "OPS-104",
    }


def test_fake_tracker_persists_to_file(tmp_path):
    path = tmp_path / "tracker.json"
    first = FakeTracker(path)
    first.create_ticket(
        project="OPS", summary="OPS: x", description="d", description_adf={}, reporter="a"
    )
    first.add_comment("OPS-1", body="note", author="a")
    again = FakeTracker(path)
    assert again.get_ticket("OPS-1").comments[0].body == "note"
    assert (
        again.create_ticket(
            project="OPS", summary="OPS: y", description="d", description_adf={}, reporter="a"
        ).key
        == "OPS-2"
    )
