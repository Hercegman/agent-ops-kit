"""The MCP server, tested in process with the SDK's own client.

Client(server) connects without a network. mode="legacy" is the protocol
where the server pushes the confirmation question to the client mid-call,
mode="auto" the newer one where the question travels in the tool result.
Both must work, so the elicitation tests run in both.
"""

import pytest
from mcp import Client, types

from agent_ops_kit.mcp_server.server import build_server

pytestmark = pytest.mark.anyio

TICKET = {
    "project": "OPS",
    "title": "Disk alert on shop-db-1",
    "context": "The disk alert fired at 91 percent.",
    "scope": "Prune old WAL archives. No schema changes.",
    "dod": ["Disk below 70 percent", "Retention set to 7 days"],
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def server(service):
    return build_server(service)


@pytest.fixture
async def client(server):
    async with Client(server) as connected:
        yield connected


class Human:
    """A client-side elicitation handler: plays the user answering the form."""

    def __init__(self, action="accept", confirm=True):
        self.action = action
        self.confirm = confirm
        self.asked: list[str] = []

    async def __call__(self, context, params: types.ElicitRequestParams) -> types.ElicitResult:
        self.asked.append(params.message)
        content = {"confirm": self.confirm} if self.action == "accept" else None
        return types.ElicitResult(action=self.action, content=content)


def text_of(result) -> str:
    return result.content[0].text


def audit_of(service, tool: str) -> dict:
    return next(entry for entry in reversed(service.audit.entries) if entry["tool"] == tool)


# ---- surface -----------------------------------------------------------------


async def test_tool_surface(client):
    tools = {tool.name: tool for tool in (await client.list_tools()).tools}
    assert set(tools) == {
        "search_tickets",
        "get_ticket",
        "propose_ticket",
        "create_ticket",
        "propose_comment",
        "add_comment",
        "worklog_start",
        "worklog_stop",
        "worklog_status",
        "worklog_log",
        "vault_hub",
        "vault_search",
        "vault_note",
        "vault_case_note",
    }
    # The commit tools take the token and nothing else: no way to smuggle new content.
    assert list(tools["create_ticket"].input_schema["properties"]) == ["token"]
    assert list(tools["add_comment"].input_schema["properties"]) == ["token"]
    assert tools["search_tickets"].annotations.read_only_hint is True
    assert tools["create_ticket"].annotations.read_only_hint is False


async def test_reads(client):
    found = await client.call_tool("search_tickets", {"text": "resize"})
    assert found.structured_content == {
        "count": 1,
        "tickets": [
            {
                "key": "OPS-105",
                "status": "Open",
                "summary": "OPS: Add alert for the image resize job",
            }
        ],
    }
    ticket = await client.call_tool("get_ticket", {"key": "CUST-EU-12"})
    assert ticket.structured_content["project"] == "CUST-EU"
    missing = await client.call_tool("get_ticket", {"key": "OPS-9999"})
    assert missing.is_error
    assert "ERROR [not_found]" in text_of(missing)


# ---- two-step writes without elicitation ---------------------------------------


async def test_create_ticket_in_two_steps(client, service, tracker):
    proposed = await client.call_tool("propose_ticket", TICKET)
    assert not proposed.is_error
    proposal = proposed.structured_content
    assert proposal["preview"].startswith("# OPS: Disk alert on shop-db-1")
    assert "wait for their approval" in proposal["next_step"]
    assert tracker.search(text="Disk alert") == []

    created = await client.call_tool("create_ticket", {"token": proposal["token"]})
    assert created.structured_content == {
        "status": "created",
        "key": "OPS-106",
        "summary": "OPS: Disk alert on shop-db-1",
        "confirmed_by": "agent",
    }
    assert tracker.get_ticket("OPS-106").reporter == "test-agent"

    entry = audit_of(service, "create_ticket")
    assert (entry["decision"], entry["status"], entry["result"]) == ("allow", "created", "OPS-106")
    assert entry["confirmed_by"] == "agent"
    assert "Disk alert" not in str(entry)  # arguments are hashed, not logged


async def test_comment_on_protected_project_is_denied(client, service, tracker):
    result = await client.call_tool(
        "propose_comment", {"key": "CUST-EU-12", "text": "We will ship a new frame."}
    )
    assert result.is_error
    assert "DENIED [tracker.deny_comment_projects]" in text_of(result)
    assert "Put the comment text for CUST-EU-12 in your reply" in text_of(result)
    assert tracker.get_ticket("CUST-EU-12").comments == []

    entry = audit_of(service, "propose_comment")
    assert entry["target"] == "CUST-EU-12"
    assert (entry["decision"], entry["status"]) == ("deny", "denied")
    assert entry["rule"] == "tracker.deny_comment_projects"


async def test_format_errors_come_back_as_a_fix_list(client):
    result = await client.call_tool("propose_ticket", {**TICKET, "title": "OPS: x", "dod": []})
    assert result.is_error
    assert "DENIED [tracker.ticket_format]" in text_of(result)
    assert "already starts with 'OPS:'" in text_of(result)
    assert "'dod' has 0 items" in text_of(result)


async def test_comment_in_two_steps(client, tracker):
    proposed = await client.call_tool(
        "propose_comment", {"key": "OPS-105", "text": "Alert rule drafted."}
    )
    added = await client.call_tool("add_comment", {"token": proposed.structured_content["token"]})
    assert added.structured_content["ticket"] == "OPS-105"
    assert tracker.get_ticket("OPS-105").comments[0].body == "Alert rule drafted."


async def test_made_up_and_reused_tokens(client):
    made_up = await client.call_tool("create_ticket", {"token": "tok_made_up"})
    assert made_up.is_error and "ERROR [token_unknown]" in text_of(made_up)

    token = (await client.call_tool("propose_ticket", TICKET)).structured_content["token"]
    await client.call_tool("create_ticket", {"token": token})
    again = await client.call_tool("create_ticket", {"token": token})
    assert again.is_error and "ERROR [token_used]" in text_of(again)


async def test_dry_run_mode(client, service, tracker):
    service.policy.writes.mode = "dry_run"
    token = (await client.call_tool("propose_ticket", TICKET)).structured_content["token"]
    result = await client.call_tool("create_ticket", {"token": token})
    assert result.structured_content["status"] == "dry_run"
    assert result.structured_content["key"] is None
    assert tracker.search(text="Disk alert") == []


# ---- confirmation by elicitation -------------------------------------------------


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_human_confirms_through_elicitation(server, service, tracker, mode):
    human = Human()
    async with Client(server, mode=mode, elicitation_callback=human) as client:
        proposed = await client.call_tool("propose_ticket", TICKET)
        assert "server will ask the user" in proposed.structured_content["next_step"]
        created = await client.call_tool(
            "create_ticket", {"token": proposed.structured_content["token"]}
        )
    assert created.structured_content["key"] == "OPS-106"
    assert created.structured_content["confirmed_by"] == "human"
    assert len(human.asked) == 1
    assert "# OPS: Disk alert on shop-db-1" in human.asked[0]  # the human sees the preview
    assert audit_of(service, "create_ticket")["confirmed_by"] == "human"


@pytest.mark.parametrize("mode", ["legacy", "auto"])
@pytest.mark.parametrize(
    ("human", "code", "token_after"),
    [
        (Human(action="decline"), "declined_by_user", "token_declined"),
        (Human(action="accept", confirm=False), "declined_by_user", "token_declined"),
    ],
)
async def test_human_declines(server, service, tracker, mode, human, code, token_after):
    async with Client(server, mode=mode, elicitation_callback=human) as client:
        token = (await client.call_tool("propose_ticket", TICKET)).structured_content["token"]
        result = await client.call_tool("create_ticket", {"token": token})
        assert result.is_error and f"ERROR [{code}]" in text_of(result)
        # A declined token is dead: the agent cannot push the same write through.
        again = await client.call_tool("create_ticket", {"token": token})
        assert again.is_error and f"ERROR [{token_after}]" in text_of(again)
    assert tracker.search(text="Disk alert") == []
    declined = [e for e in service.audit.entries if e["status"] == "declined"]
    assert [(e["tool"], e["target"]) for e in declined] == [("create_ticket", "OPS")]


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_human_cancels_and_can_be_asked_again(server, tracker, mode):
    human = Human(action="cancel")
    async with Client(server, mode=mode, elicitation_callback=human) as client:
        token = (await client.call_tool("propose_ticket", TICKET)).structured_content["token"]
        result = await client.call_tool("create_ticket", {"token": token})
        assert result.is_error and "ERROR [confirmation_cancelled]" in text_of(result)
        human.action = "accept"
        created = await client.call_tool("create_ticket", {"token": token})
        assert created.structured_content["key"] == "OPS-106"


async def test_cancel_is_audited(server, service):
    async with Client(server, elicitation_callback=Human(action="cancel")) as client:
        token = (await client.call_tool("propose_ticket", TICKET)).structured_content["token"]
        await client.call_tool("create_ticket", {"token": token})
    entry = audit_of(service, "create_ticket")
    assert (entry["status"], entry["target"]) == ("cancelled", "OPS")


async def test_confirm_via_chat_never_asks(service):
    human = Human()
    server = build_server(service, confirm_via="chat")
    async with Client(server, elicitation_callback=human) as client:
        proposed = (await client.call_tool("propose_ticket", TICKET)).structured_content
        assert "wait for their approval" in proposed["next_step"]
        created = await client.call_tool("create_ticket", {"token": proposed["token"]})
    assert created.structured_content["confirmed_by"] == "agent"
    assert human.asked == []


async def test_no_question_for_a_bad_token(server):
    human = Human()
    async with Client(server, elicitation_callback=human) as client:
        result = await client.call_tool("create_ticket", {"token": "tok_made_up"})
    assert result.is_error and "ERROR [token_unknown]" in text_of(result)
    assert human.asked == []


async def test_allow_mode_does_not_ask(server, service):
    service.policy.writes.mode = "allow"
    human = Human()
    async with Client(server, elicitation_callback=human) as client:
        token = (await client.call_tool("propose_ticket", TICKET)).structured_content["token"]
        created = await client.call_tool("create_ticket", {"token": token})
    assert created.structured_content["confirmed_by"] == "agent"
    assert human.asked == []


# ---- worklog and vault -----------------------------------------------------------


async def test_hub_is_a_tool_and_a_resource(client):
    hub = await client.call_tool("vault_hub", {"project": "Webshop"})
    assert "shop-db-1" in hub.structured_content["hub"]
    assert hub.structured_content["tracker_project"] == "OPS"
    assert hub.structured_content["recent_cases"][0].startswith("Webshop/2026-11-24")

    resource = await client.read_resource("vault://hub/Webshop")
    assert "# Webshop" in resource.contents[0].text

    unknown = await client.call_tool("vault_hub", {"project": "Nope"})
    assert unknown.is_error and "Projects: Office-IT, Warehouse, Webshop" in text_of(unknown)


async def test_full_session_hub_ticket_worklog_case_note(client, service, tracker, vault, clock):
    """The Phase 3 flow: read memory, open a ticket, track time, write memory."""
    found = await client.call_tool("vault_search", {"query": "shop-db-1 disk"})
    assert found.structured_content["notes"][0]["path"].endswith("Disk full on shop-db-1.md")
    past = await client.call_tool(
        "vault_note", {"path": found.structured_content["notes"][0]["path"]}
    )
    assert "Pruned archives older than 7 days" in past.structured_content["text"]

    token = (await client.call_tool("propose_ticket", TICKET)).structured_content["token"]
    key = (await client.call_tool("create_ticket", {"token": token})).structured_content["key"]

    await client.call_tool("worklog_start", {"key": key})
    clock.advance(minutes=24, seconds=10)
    still_running = await client.call_tool("worklog_log", {"key": key, "comment": "Pruned WAL"})
    assert still_running.is_error and "Call worklog_stop" in text_of(still_running)
    await client.call_tool("worklog_stop", {})
    logged = await client.call_tool("worklog_log", {"key": key, "comment": "Pruned WAL"})
    assert logged.structured_content["minutes"] == 25  # rounded up to the minute
    again = await client.call_tool("worklog_log", {"key": key, "comment": "Pruned WAL"})
    assert again.is_error and "ERROR [nothing_to_log]" in text_of(again)
    assert len(tracker.get_ticket(key).worklogs) == 1

    note = await client.call_tool(
        "vault_case_note",
        {
            "project": "Webshop",
            "title": "WAL archives filled shop-db-1 again",
            "problem": "Disk alert at 91 percent on shop-db-1.",
            "fix": "Pruned archives and fixed the retention setting.",
            "verification": "Disk at 50 percent, alert cleared.",
            "ticket": key,
            "tags": ["postgres", "disk"],
        },
    )
    path = note.structured_content["path"]
    assert path == "Webshop/2026-11-30 - WAL archives filled shop-db-1 again.md"
    assert vault.read(path).meta["ticket"] == key
    hub = vault.hub("Webshop")
    assert "2026-11-30 - WAL archives filled shop-db-1 again" in hub.links

    tools = [entry["tool"] for entry in service.audit.entries]
    for tool in ("vault_search", "create_ticket", "worklog_log", "vault_case_note"):
        assert tool in tools


async def test_case_note_with_an_ip_is_denied(client, vault):
    result = await client.call_tool(
        "vault_case_note",
        {
            "project": "Webshop",
            "title": "Cache restart",
            "problem": "Redis on 10.20.30.40 stopped answering.",
            "fix": "Restarted it.",
            "verification": "Ping answered.",
        },
    )
    assert result.is_error
    assert "DENIED [vault.forbidden_patterns]" in text_of(result)
    assert "10.20.30.40" in text_of(result)
    assert len(vault.case_notes("Webshop")) == 2  # nothing written


async def test_worklog_on_read_only_project_is_denied(client):
    result = await client.call_tool("worklog_start", {"key": "SHOP-12"})
    assert result.is_error and "DENIED [worklog.projects]" in text_of(result)
