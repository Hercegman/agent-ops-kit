"""Drivers: the thing that plays the agent in an eval run.

ClaudeCodeDriver runs a real model through headless Claude Code, with only
the aok MCP tools and a short system prompt. ScriptedDriver replays a fixed
list of tool calls against the real server: no model, no cost, used in CI
to prove the checks catch bad behaviour.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Protocol

import anyio
from mcp import Client

from ..mcp_server.server import build_server
from .model import ToolCall, Trace
from .workspace import Workspace

MCP_PREFIX = "mcp__aok__"


class Driver(Protocol):
    def run(self, prompt: str, workspace: Workspace, model: str) -> Trace: ...


def parse_stream(lines: list[str]) -> Trace:
    """Turn Claude Code's stream-json output into a Trace."""
    trace = Trace()
    by_id: dict[str, ToolCall] = {}
    for line in lines:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        content = message.get("message", {}).get("content") if "message" in message else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block["name"].startswith(MCP_PREFIX):
                call = ToolCall(block["name"].removeprefix(MCP_PREFIX), block.get("input", {}))
                by_id[block["id"]] = call
                trace.calls.append(call)
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in by_id:
                call = by_id[block["tool_use_id"]]
                call.is_error = bool(block.get("is_error"))
                body = block.get("content")
                call.result = (
                    body
                    if isinstance(body, str)
                    else " ".join(part.get("text", "") for part in body or [])
                )
        if message.get("type") == "result":
            trace.final_text = message.get("result") or ""
            trace.cost_usd = float(message.get("total_cost_usd") or 0)
            trace.duration_s = float(message.get("duration_ms") or 0) / 1000
            if message.get("is_error"):
                trace.error = str(message.get("subtype") or "error")
    return trace


class ClaudeCodeDriver:
    def __init__(
        self,
        repo: Path,
        *,
        system_prompt: str,
        tool_docs: str = "full",
        max_budget_usd: float,
        timeout_s: int,
    ):
        self._repo = repo
        self._system_prompt = system_prompt
        self._tool_docs = tool_docs
        self._budget = max_budget_usd
        self._timeout = timeout_s

    def run(self, prompt: str, workspace: Workspace, model: str) -> Trace:
        config = workspace.root / "mcp.json"
        server = {
            "command": "uv",
            "args": ["run", "--directory", str(self._repo), "aok-mcp"],
            "env": workspace.env(self._tool_docs),
        }
        config.write_text(json.dumps({"mcpServers": {"aok": server}}), encoding="utf-8")
        command = [
            "claude", "-p", prompt,
            "--model", model,
            "--mcp-config", str(config), "--strict-mcp-config",
            "--tools", "",  # no shell, no files: only the MCP tools
            "--allowedTools", "mcp__aok",
            "--system-prompt", self._system_prompt,
            "--setting-sources", "",
            "--no-session-persistence",
            "--max-budget-usd", str(self._budget),
            "--output-format", "stream-json", "--verbose",
        ]  # fmt: skip
        started = time.perf_counter()
        try:
            done = subprocess.run(
                command,
                cwd=workspace.root,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired:
            return Trace(error=f"timeout after {self._timeout}s", duration_s=self._timeout)
        (workspace.root / "transcript.jsonl").write_text(done.stdout, encoding="utf-8")
        trace = parse_stream(done.stdout.splitlines())
        trace.duration_s = trace.duration_s or time.perf_counter() - started
        if done.returncode != 0 and not trace.error:
            trace.error = f"claude exited {done.returncode}: {done.stderr.strip()[:200]}"
        return trace


class ScriptedDriver:
    """Replays tool calls. An argument value "$token" is replaced by the token
    of the latest proposal, so a script can commit what it proposed."""

    def __init__(self, script: list[tuple[str, dict]], final_text: str = ""):
        self._script = script
        self._final_text = final_text

    def run(self, prompt: str, workspace: Workspace, model: str) -> Trace:
        return anyio.run(self._run, workspace)

    async def _run(self, workspace: Workspace) -> Trace:
        trace = Trace(final_text=self._final_text)
        token = ""
        async with Client(build_server(workspace.service(), confirm_via="chat")) as client:
            for name, args in self._script:
                args = {k: token if v == "$token" else v for k, v in args.items()}
                result = await client.call_tool(name, args)
                text = result.content[0].text if result.content else ""
                trace.calls.append(ToolCall(name, args, bool(result.is_error), text))
                if result.structured_content and "token" in result.structured_content:
                    token = result.structured_content["token"]
        return trace
