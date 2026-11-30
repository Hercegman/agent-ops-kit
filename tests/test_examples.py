"""Framework examples, run as real scripts. `make test-examples`.

Each script builds its own environment with LangChain or ADK, so the first
run downloads packages. No model and no API key are used.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
pytestmark = pytest.mark.examples

SCRIPTS = {
    "langgraph-agent": "examples/langgraph_agent/agent.py",
    "adk-agent": "examples/adk_agent/agent.py",
}


@pytest.fixture
def env(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "examples" / "vault", tmp_path / "vault")
    monkeypatch.setenv("AOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("AOK_VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setenv("AOK_AUDIT_FILE", str(tmp_path / "audit.jsonl"))
    return tmp_path


def run(script: str, flag: str) -> str:
    done = subprocess.run(
        ["uv", "run", script, flag], cwd=ROOT, capture_output=True, text=True, timeout=600
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout


@pytest.mark.parametrize("actor", sorted(SCRIPTS))
def test_example_sees_all_tools(env, actor):
    names = {line.split(":")[0] for line in run(SCRIPTS[actor], "--list-tools").splitlines()}
    assert {"propose_ticket", "create_ticket", "worklog_log", "vault_case_note"} <= names
    assert len(names) == 14


@pytest.mark.parametrize("actor", sorted(SCRIPTS))
def test_example_gets_the_same_deny(env, actor):
    output = run(SCRIPTS[actor], "--scripted")
    assert "CALL propose_comment" in output
    assert "DENIED [tracker.deny_comment_projects]" in output
    entry = json.loads((env / "audit.jsonl").read_text().splitlines()[-1])
    assert (entry["actor"], entry["status"]) == (actor, "denied")
