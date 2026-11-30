import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agent_ops_kit.cli.main import app

ROOT = Path(__file__).parent.parent
runner = CliRunner()

PROPOSE = [
    "ticket", "propose", "--project", "OPS", "--title", "Disk alert on shop-db-1",
    "--context", "Disk at 91 percent.", "--scope", "Prune WAL archives.",
    "--dod", "Disk below 70 percent", "--dod", "Retention set to 7 days",
]  # fmt: skip


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("AOK_POLICY_FILE", str(ROOT / "examples" / "policy.yaml"))
    monkeypatch.setenv("AOK_SEED_FILE", str(ROOT / "examples" / "seed.yaml"))
    monkeypatch.setenv("AOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("AOK_AUDIT_FILE", str(tmp_path / "audit.jsonl"))


def token_from(output: str) -> str:
    return re.search(r"^token: (\S+)$", output, re.M).group(1)


def test_propose_dry_run_create(env):
    proposed = runner.invoke(app, PROPOSE)
    assert proposed.exit_code == 0, proposed.output
    assert "# OPS: Disk alert on shop-db-1" in proposed.output
    token = token_from(proposed.output)

    dry = runner.invoke(app, ["ticket", "create", "--token", token, "--dry-run"])
    assert "nothing was created" in dry.output

    created = runner.invoke(app, ["ticket", "create", "--token", token])
    assert created.exit_code == 0, created.output
    assert "created OPS-106" in created.output

    listed = runner.invoke(app, ["ticket", "list", "--project", "OPS"])
    assert "OPS-106" in listed.output


def test_denied_comment_prints_reason_for_a_model(env):
    result = runner.invoke(app, ["comment", "propose", "CUST-EU-12", "We will ship a new frame."])
    assert result.exit_code == 2
    assert "DENIED [tracker.deny_comment_projects]" in result.output
    assert "Put the comment text for CUST-EU-12 in your reply" in result.output


def test_comment_roundtrip(env):
    proposed = runner.invoke(app, ["comment", "propose", "OPS-105", "Alert rule drafted."])
    added = runner.invoke(app, ["comment", "add", "--token", token_from(proposed.output)])
    assert added.exit_code == 0, added.output
    shown = runner.invoke(app, ["ticket", "get", "OPS-105"])
    assert "Alert rule drafted." in shown.output


def test_missing_policy_refuses_to_start(monkeypatch):
    monkeypatch.delenv("AOK_POLICY_FILE")
    result = runner.invoke(app, ["ticket", "list"])
    assert result.exit_code == 2
    assert "AOK_POLICY_FILE" in result.output
