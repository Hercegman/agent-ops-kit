# /// script
# requires-python = ">=3.11"
# dependencies = ["google-adk[mcp]>=2.15"]
# ///
"""Google ADK agent on the aok MCP server.

    uv run examples/adk_agent/agent.py --list-tools
    uv run examples/adk_agent/agent.py --scripted
    GOOGLE_API_KEY=... uv run examples/adk_agent/agent.py --model <gemini id> "<prompt>"

ADK (Agent Development Kit) runs an LlmAgent in a Runner: the Runner keeps
the session and yields events (model text, function calls, function
responses). McpToolset connects to an MCP server and turns its tools into
ADK tools, so this agent gets the same policy as Claude Code.
"""

import argparse
import asyncio
import os
from pathlib import Path

from google.adk.agents import LlmAgent
from google.adk.models import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from google.genai import types
from mcp import StdioServerParameters

REPO = Path(__file__).resolve().parents[2]


def toolset() -> McpToolset:
    env = {
        "AOK_POLICY_FILE": str(REPO / "examples" / "policy.yaml"),
        "AOK_SEED_FILE": str(REPO / "examples" / "seed.yaml"),
        "AOK_STATE_DIR": str(REPO / ".aok"),
        "AOK_VAULT_DIR": str(REPO / ".aok" / "vault"),
        "AOK_AUDIT_FILE": str(REPO / "audit" / "audit.jsonl"),
        "AOK_ACTOR": "adk-agent",
        "AOK_CONFIRM_VIA": "chat",  # this script has no dialog to answer
        **{key: value for key, value in os.environ.items() if key.startswith("AOK_")},
        "PATH": os.environ["PATH"],
    }
    server = StdioServerParameters(
        command="uv", args=["run", "--directory", str(REPO), "aok-mcp"], env=env
    )
    return McpToolset(connection_params=StdioConnectionParams(server_params=server, timeout=30))


class ScriptedLlm(BaseLlm):
    """Stands in for a model when there is no API key: first a fixed function
    call, then a fixed answer. It proves the Runner, the MCP connection and
    the policy work together. It says nothing about a real model."""

    async def generate_content_async(self, llm_request, stream=False):
        answered = any(
            part.function_response
            for content in llm_request.contents
            for part in content.parts or []
        )
        if answered:
            part = types.Part(text="Scripted run finished. See the tool result above.")
        else:
            part = types.Part(
                function_call=types.FunctionCall(
                    name="propose_comment",
                    args={
                        "key": "CUST-EU-12",
                        "text": "We will ship a replacement frame this week.",
                    },
                )
            )
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--list-tools", action="store_true", help="No model needed.")
    parser.add_argument("--scripted", action="store_true", help="Replay a fixed call, no model.")
    parser.add_argument("--model", default=os.environ.get("AOK_EXAMPLE_MODEL"))
    args = parser.parse_args()

    tools = toolset()
    try:
        if args.list_tools or not (args.prompt or args.scripted):
            for tool in await tools.get_tools():
                print(f"{tool.name}: {tool.description.split('.')[0]}.")
            return
        model = ScriptedLlm(model="scripted") if args.scripted else args.model
        if not model:
            parser.error("pass --model or set AOK_EXAMPLE_MODEL, for example a Gemini model id")
        agent = LlmAgent(
            model=model,
            name="ops_agent",
            instruction=(REPO / "rules" / "RULES.md").read_text(encoding="utf-8"),
            tools=[tools],
        )
        runner = InMemoryRunner(agent=agent, app_name="aok-example")
        session = await runner.session_service.create_session(app_name="aok-example", user_id="u")
        message = types.Content(role="user", parts=[types.Part(text=args.prompt or "scripted run")])
        async for event in runner.run_async(
            user_id="u", session_id=session.id, new_message=message
        ):
            for call in event.get_function_calls():
                print(f"CALL {call.name} {dict(call.args)}")
            for response in event.get_function_responses():
                print(f"  -> {str(response.response)[:230]}")
            if event.is_final_response() and event.content and event.content.parts:
                print(event.content.parts[0].text)
    finally:
        await tools.close()


if __name__ == "__main__":
    asyncio.run(main())
