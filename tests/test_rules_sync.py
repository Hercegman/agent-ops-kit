from pathlib import Path

import pytest
from typer.testing import CliRunner

from agent_ops_kit.cli.main import app
from agent_ops_kit.rules.sync import BEGIN, END, SyncConfig, check, load_config, sync

ROOT = Path(__file__).parent.parent
runner = CliRunner()


@pytest.fixture
def repo(tmp_path) -> tuple[SyncConfig, Path]:
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "RULES.md").write_text("# Rules\n\n- Rule one.\n")
    (tmp_path / "CLAUDE.md").write_text("# My notes\n\nKeep this.\n")
    config = SyncConfig(source="rules/RULES.md", targets=["CLAUDE.md", "sub/AGENTS.md"])
    return config, tmp_path


def test_sync_creates_and_fills_targets(repo):
    config, root = repo
    assert [state.problem for state in check(config, root)] == ["has no rules block", "missing"]
    assert sync(config, root) == config.targets
    assert all(state.in_sync for state in check(config, root))

    claude = (root / "CLAUDE.md").read_text()
    assert claude.startswith("# My notes\n\nKeep this.\n")  # text outside the block is kept
    assert "- Rule one." in claude
    agents = (root / "sub" / "AGENTS.md").read_text()
    assert agents.startswith(BEGIN) and agents.rstrip().endswith(END)


def test_sync_is_idempotent(repo):
    config, root = repo
    sync(config, root)
    assert sync(config, root) == []


def test_editing_the_source_updates_both_targets(repo):
    config, root = repo
    sync(config, root)
    (root / "rules" / "RULES.md").write_text("# Rules\n\n- Rule one.\n- Rule two.\n")
    assert not any(state.in_sync for state in check(config, root))
    assert len(sync(config, root)) == 2
    for target in config.targets:
        text = (root / target).read_text()
        assert "- Rule two." in text
        assert text.count(BEGIN) == 1


def test_hand_edit_inside_the_block_is_drift(repo):
    config, root = repo
    sync(config, root)
    file = root / "CLAUDE.md"
    file.write_text(file.read_text().replace("- Rule one.", "- Rule one, but softer."))
    states = check(config, root)
    assert (states[0].in_sync, states[0].problem) == (False, "differs from the source")
    assert states[1].in_sync


def test_edit_outside_the_block_is_not_drift(repo):
    config, root = repo
    sync(config, root)
    file = root / "CLAUDE.md"
    file.write_text(file.read_text() + "\n## Agent specific\n\nExtra note.\n")
    assert all(state.in_sync for state in check(config, root))
    sync(config, root)
    assert "Extra note." in file.read_text()


def test_cli_check_fails_on_drift(repo, monkeypatch):
    _, root = repo
    (root / "sync.yaml").write_text("source: rules/RULES.md\ntargets: [CLAUDE.md, sub/AGENTS.md]\n")
    monkeypatch.chdir(root)
    monkeypatch.setenv("AOK_RULES_CONFIG", "sync.yaml")
    drift = runner.invoke(app, ["rules", "check"])
    assert drift.exit_code == 1
    assert "DRIFT CLAUDE.md" in drift.output
    assert runner.invoke(app, ["rules", "sync"]).exit_code == 0
    assert runner.invoke(app, ["rules", "check"]).exit_code == 0


def test_repo_agent_files_are_in_sync():
    """The same check CI runs: the sample agent files match rules/RULES.md."""
    config = load_config(ROOT / "rules" / "sync.yaml")
    assert [state for state in check(config, ROOT) if not state.in_sync] == []
