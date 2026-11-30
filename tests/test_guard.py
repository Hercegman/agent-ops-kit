import json

import pytest
from typer.testing import CliRunner

from agent_ops_kit.cli.main import app
from agent_ops_kit.policy.guard import blocked_host, pre_tool_use

runner = CliRunner()


def bash(command: str) -> dict:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }


@pytest.mark.parametrize(
    "command",
    [
        "curl -X POST https://tracker.kestrel.example/rest/api/3/issue/CUST-EU-12/comment",
        "curl -u me:tok https://kestrel.atlassian.net/rest/api/3/issue",
        "python -c \"import urllib.request as u; u.urlopen('https://KESTREL.Atlassian.net/x')\"",
        "wget -qO- tracker.kestrel.example/rest/api/3/search",
    ],
)
def test_direct_tracker_calls_are_denied(policy, command):
    decision = pre_tool_use(policy, bash(command))["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert "Use the aok MCP tools" in decision["permissionDecisionReason"]


@pytest.mark.parametrize(
    "command",
    ["git status", "curl https://example.org", "ls atlassian.net.txt", "echo notatlassian.net"],
)
def test_other_commands_pass(policy, command):
    assert pre_tool_use(policy, bash(command)) is None


def test_other_tools_pass(policy):
    event = {"tool_name": "Read", "tool_input": {"file_path": "tracker.kestrel.example"}}
    assert pre_tool_use(policy, event) is None


def test_no_hosts_in_policy_blocks_nothing(policy):
    policy.tracker.api_hosts = []
    assert blocked_host(policy, "curl https://tracker.kestrel.example") is None


def test_cli_prints_deny_json(monkeypatch):
    monkeypatch.setenv("AOK_POLICY_FILE", "examples/policy.yaml")
    event = json.dumps(bash("curl https://tracker.kestrel.example/x"))
    result = runner.invoke(app, ["hook", "guard-bash"], input=event)
    assert result.exit_code == 0
    assert json.loads(result.output)["hookSpecificOutput"]["permissionDecision"] == "deny"
    quiet = runner.invoke(app, ["hook", "guard-bash"], input=json.dumps(bash("git status")))
    assert (quiet.exit_code, quiet.output) == (0, "")


def test_broken_guard_blocks(monkeypatch):
    monkeypatch.setenv("AOK_POLICY_FILE", "examples/policy.yaml")
    assert runner.invoke(app, ["hook", "guard-bash"], input="not json").exit_code == 2
    monkeypatch.delenv("AOK_POLICY_FILE")
    assert runner.invoke(app, ["hook", "guard-bash"], input="{}").exit_code == 2
