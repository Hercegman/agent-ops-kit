"""Bash guard: stop an agent from reaching the tracker API around the policy.

The MCP tools are policy checked, a shell is not. An agent that is denied a
comment could try curl instead. A Claude Code PreToolUse hook runs before
every tool call, receives the call as JSON and may deny it. This module is
the decision for that hook.
"""

from __future__ import annotations

import re
from fnmatch import fnmatchcase

from .model import Policy

_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")


def blocked_host(policy: Policy, command: str) -> str | None:
    """Return the tracker host a shell command names, or None."""
    for host in _HOST.findall(command.lower()):
        if any(fnmatchcase(host, pattern.lower()) for pattern in policy.tracker.api_hosts):
            return host
    return None


def pre_tool_use(policy: Policy, event: dict) -> dict | None:
    """Answer a Claude Code PreToolUse event. None means: no objection."""
    if event.get("tool_name") != "Bash":
        return None
    host = blocked_host(policy, str(event.get("tool_input", {}).get("command", "")))
    if host is None:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"Direct access to the tracker API ({host}) from the shell is blocked. "
                "Use the aok MCP tools, they are policy checked. If a tool returned "
                "DENIED, that answer is final: do not work around it, tell the user."
            ),
        }
    }
