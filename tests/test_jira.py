"""Jira Cloud adapter against the mock server over real HTTP.

Marked integration: `make test-int`. A uvicorn server runs in a thread on a
free port, so the adapter's HTTP, auth and JSON handling are all exercised.
"""

import socket
import threading
import time
from datetime import UTC, datetime

import httpx
import pytest
import uvicorn
from conftest import make_draft

from agent_ops_kit.core.render import render_adf, render_markdown
from agent_ops_kit.service import AokError, PolicyDenied, Service
from agent_ops_kit.state import StateStore
from agent_ops_kit.trackers.base import TicketNotFound
from agent_ops_kit.trackers.jira import JiraCloudTracker, adf_text, adf_to_text
from agent_ops_kit.trackers.mock_jira import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def mock():
    app = create_app(projects=["OPS", "CUST-EU"])
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 5
    while not server.started and time.time() < deadline:
        time.sleep(0.01)
    yield app, f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def jira(mock) -> JiraCloudTracker:
    _, url = mock
    return JiraCloudTracker(url, "me@example.org", "token", issue_type="Task", timeout_s=5)


def create(jira, **overrides):
    draft = make_draft(**overrides)
    return jira.create_ticket(
        project=draft.project,
        summary=draft.summary,
        description=render_markdown(draft),
        description_adf=render_adf(draft),
        reporter="agent",
    )


def test_create_and_read_back(jira):
    ticket = create(jira)
    assert ticket.key == "OPS-1"
    assert ticket.summary == "OPS: Disk alert on shop-db-1"
    assert ticket.status == "To Do"
    # The ADF sent to Jira reads back as the same sections.
    assert "## Context" in ticket.description
    assert "- Disk below 70 percent" in ticket.description
    assert ticket.description_adf["type"] == "doc"


def test_comment_and_worklog(jira):
    key = create(jira).key
    comment = jira.add_comment(key, body="Pruned the archives.", author="agent")
    started = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    entry = jira.add_worklog(key, seconds=1500, comment="Pruning", author="agent", started=started)
    ticket = jira.get_ticket(key)
    assert comment.id == "1" and ticket.comments[0].body == "Pruned the archives."
    assert entry.seconds == 1500 and ticket.worklogs[0].started == started


def test_search_builds_the_query_itself(jira):
    create(jira)
    create(jira, title="Checkout 502 after deploy")
    assert [t.key for t in jira.search(project="OPS")] == ["OPS-2", "OPS-1"]
    assert [t.key for t in jira.search(text="checkout")] == ["OPS-2"]
    assert jira.search(project="OPS", status="Done") == []
    # A quote in the text cannot break out of the JQL string.
    assert jira.search(text='x" OR project = "CUST-EU') == []


def test_missing_ticket(jira):
    with pytest.raises(TicketNotFound):
        jira.get_ticket("OPS-999")
    with pytest.raises(TicketNotFound):
        jira.add_comment("OPS-999", body="x", author="agent")


def test_bad_credentials_are_an_http_error(mock):
    _, url = mock
    client = httpx.Client(base_url=url)
    assert client.get("/rest/api/3/issue/OPS-1").status_code == 401


def test_service_on_jira_keeps_the_policy(policy, jira, mock):
    """Same Service, same policy, different tracker: the point of the adapter."""
    app, _ = mock
    service = Service(policy, jira, StateStore(), actor="agent")
    created = service.create_ticket(service.propose_ticket(make_draft()).token)
    assert created.ticket.key == "OPS-1"

    app.state.issues["CUST-EU-1"] = {**app.state.issues["OPS-1"], "key": "CUST-EU-1"}
    writes_before = [r for r in app.state.requests if r[0] == "POST"]
    with pytest.raises(PolicyDenied) as exc:
        service.propose_comment("CUST-EU-1", "We will ship a new frame.")
    assert exc.value.code == "tracker.deny_comment_projects"
    # Denied before any write reached the tracker.
    assert [r for r in app.state.requests if r[0] == "POST"] == writes_before

    with pytest.raises(AokError) as exc:
        service.get_ticket("OPS-404")
    assert exc.value.code == "not_found"


def test_adf_roundtrip_helpers():
    assert adf_to_text(adf_text("one\n\ntwo")).strip() == "one\n\ntwo"
    assert adf_to_text(None) == ""
