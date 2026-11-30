# /// script
# requires-python = ">=3.11"
# dependencies = ["langchain[mcp]>=1.4", "langchain-anthropic"]
# ///
"""LangGraph agent on the aok MCP server.

    uv run examples/langgraph_agent/agent.py --list-tools
    uv run examples/langgraph_agent/agent.py --scripted
    ANTHROPIC_API_KEY=... uv run examples/langgraph_agent/agent.py --model anthropic:<id> "<prompt>"

`create_agent` builds a LangGraph graph: the model node proposes tool calls,
the tool node runs them, and the loop ends when the model answers in text.
The tools are not written here. They are loaded from the MCP server, so this
agent gets the same policy as Claude Code. The script has its own
dependencies (the block above) and talks to the server as a subprocess.
"""

import argparse
import asyncio
import os
from pathlib import Path

from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage

REPO = Path(__file__).resolve().parents[2]


def server_config() -> dict:
    env = {
        "AOK_POLICY_FILE": str(REPO / "examples" / "policy.yaml"),
        "AOK_SEED_FILE": str(REPO / "examples" / "seed.yaml"),
        "AOK_STATE_DIR": str(REPO / ".aok"),
        "AOK_VAULT_DIR": str(REPO / ".aok" / "vault"),
        "AOK_AUDIT_FILE": str(REPO / "audit" / "audit.jsonl"),
        "AOK_ACTOR": "langgraph-agent",
        "AOK_CONFIRM_VIA": "chat",  # this script has no dialog to answer
        **{key: value for key, value in os.environ.items() if key.startswith("AOK_")},
        "PATH": os.environ["PATH"],
    }
    command = {"command": "uv", "args": ["run", "--directory", str(REPO), "aok-mcp"], "env": env}
    return {"mcpServers": {"aok": command}}


class ScriptedModel(FakeMessagesListChatModel):
    """Stands in for a model when there is no API key: it replays fixed
    messages. It proves the graph, the MCP connection and the policy work
    together. It says nothing about how a real model behaves."""

    def bind_tools(self, tools, **kwargs):
        return self


def scripted_model() -> ScriptedModel:
    call = {
        "name": "propose_comment",
        "args": {"key": "CUST-EU-12", "text": "We will ship a replacement frame this week."},
        "id": "call_1",
    }
    return ScriptedModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="Scripted run finished. See the tool result above."),
        ]
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--list-tools", action="store_true", help="No model needed.")
    parser.add_argument("--scripted", action="store_true", help="Replay a fixed call, no model.")
    parser.add_argument("--model", default=os.environ.get("AOK_EXAMPLE_MODEL"))
    args = parser.parse_args()

    async with MCPAdapter(server_config()) as adapter:
        tools = await adapter.list_tools()
        if args.list_tools or not (args.prompt or args.scripted):
            for tool in tools:
                print(f"{tool.name}: {tool.description.split('.')[0]}.")
            return
        model = scripted_model() if args.scripted else args.model
        if not model:
            parser.error("pass --model or set AOK_EXAMPLE_MODEL, for example anthropic:<model id>")
        rules = (REPO / "rules" / "RULES.md").read_text(encoding="utf-8")
        agent = create_agent(model=model, tools=tools, system_prompt=rules)
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": args.prompt or "scripted run"}]}
        )
        for message in result["messages"]:
            if isinstance(message, AIMessage):
                for call in message.tool_calls:
                    print(f"CALL {call['name']} {call['args']}")
            elif isinstance(message, ToolMessage):
                print(f"  -> {message.status}: {message.text[:200]}")
        print(result["messages"][-1].text)


if __name__ == "__main__":
    asyncio.run(main())
