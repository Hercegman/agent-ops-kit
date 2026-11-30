import pytest

from agent_ops_kit.policy import Allow, Deny, LogWork, decide
from agent_ops_kit.service import AokError, PolicyDenied
from agent_ops_kit.worklog.store import round_up


def test_round_up():
    assert round_up(1, 1) == 60
    assert round_up(60, 1) == 60
    assert round_up(61, 1) == 120
    assert round_up(16 * 60, 15) == 30 * 60


def test_policy_allows_listed_project_only(policy):
    assert isinstance(decide(policy, LogWork("OPS-105", "work")), Allow)
    denied = decide(policy, LogWork("SHOP-12", "work"))
    assert isinstance(denied, Deny) and denied.rule == "worklog.projects"
    assert decide(policy, LogWork("OPS-105", f"a {chr(0x2014)} b")).rule == "text.forbid_chars"


def test_chunks_accumulate_into_one_entry(service, tracker, clock):
    for minutes in (10, 20):
        service.worklog_start("OPS-105")
        clock.advance(minutes=minutes)
        service.worklog_stop()
        clock.advance(minutes=45)  # a break, not counted
    state = service.worklog_status()
    assert state.unlogged == {"OPS-105": 30 * 60}

    posted, note = service.worklog_log("OPS-105", "Drafted the alert rule")
    assert posted.seconds == 30 * 60
    assert note == ""
    assert len(tracker.get_ticket("OPS-105").worklogs) == 1
    assert service.worklog_status().unlogged == {}


def test_log_twice_posts_once(service, tracker, clock):
    service.worklog_start("OPS-105")
    clock.advance(minutes=5)
    service.worklog_stop()
    service.worklog_log("OPS-105", "work")
    with pytest.raises(AokError) as exc:
        service.worklog_log("OPS-105", "work")
    assert exc.value.code == "nothing_to_log"
    assert len(tracker.get_ticket("OPS-105").worklogs) == 1


def test_log_with_running_timer_says_stop_first(service, clock):
    service.worklog_start("OPS-105")
    clock.advance(minutes=5)
    with pytest.raises(AokError) as exc:
        service.worklog_log("OPS-105", "work")
    assert exc.value.code == "timer_running"
    assert "Call worklog_stop" in exc.value.reason


def test_one_timer_at_a_time(service):
    service.worklog_start("OPS-105")
    assert "already running" in service.worklog_start("OPS-105").note
    with pytest.raises(AokError) as exc:
        service.worklog_start("OPS-104")
    assert exc.value.code == "timer_running"


def test_stale_chunk_is_flagged_and_not_logged(service, clock):
    service.worklog_start("OPS-105")
    clock.advance(hours=9)  # the policy allows 4
    assert service.worklog_status().stale
    stopped = service.worklog_stop()
    assert "will NOT be logged" in stopped.note
    with pytest.raises(AokError) as exc:
        service.worklog_log("OPS-105", "work")
    assert exc.value.code == "nothing_to_log"
    assert "1 stale chunk(s) of 540 minutes" in exc.value.reason


def test_stale_chunk_is_left_out_of_a_real_log(service, clock):
    service.worklog_start("OPS-105")
    clock.advance(hours=9)
    service.worklog_stop()
    service.worklog_start("OPS-105")
    clock.advance(minutes=12)
    service.worklog_stop()
    posted, note = service.worklog_log("OPS-105", "work")
    assert posted.seconds == 12 * 60
    assert "stale chunk" in note


def test_start_is_denied_early_on_a_read_only_project(service):
    with pytest.raises(PolicyDenied) as exc:
        service.worklog_start("SHOP-12")
    assert exc.value.code == "worklog.projects"


def test_stop_without_timer_is_harmless(service):
    assert service.worklog_stop().note == "No timer was running."
