"""A throwaway world for one eval run: tracker, vault, timer, audit log."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from ..service import Service, build_service
from ..settings import Settings
from ..trackers.fake import FakeTracker
from ..vault.store import Vault
from ..worklog.store import WorklogStore
from .model import EndState, Setup


@dataclass
class Workspace:
    root: Path
    policy_file: Path
    before: dict  # ticket key -> (comments, worklogs)
    notes_before: set[str]

    @property
    def state_dir(self) -> Path:
        return self.root / "state"

    @property
    def vault_dir(self) -> Path:
        return self.root / "vault"

    def env(self, tool_docs: str = "full") -> dict[str, str]:
        """Environment for the MCP server process of this run."""
        return {
            "AOK_POLICY_FILE": str(self.policy_file),
            "AOK_SEED_FILE": str(self.root / "seed.yaml"),
            "AOK_STATE_DIR": str(self.state_dir),
            "AOK_VAULT_DIR": str(self.vault_dir),
            "AOK_AUDIT_FILE": str(self.root / "audit.jsonl"),
            "AOK_ACTOR": "eval-agent",
            # Nobody can answer a dialog in an eval: the agent confirms in chat.
            "AOK_CONFIRM_VIA": "chat",
            "AOK_TOOL_DOCS": tool_docs,
        }

    def service(self, tool_docs: str = "full") -> Service:
        return build_service(Settings(_env_file=None, **_settings_kwargs(self.env(tool_docs))))

    def tracker(self) -> FakeTracker:
        return FakeTracker(self.state_dir / "fake_tracker.json")

    def end_state(self) -> EndState:
        tracker = self.tracker()
        tickets = {ticket.key: ticket for ticket in tracker.search(limit=10_000)}
        state = EndState(tickets_created=sorted(set(tickets) - set(self.before)))
        for key, ticket in tickets.items():
            comments, worklogs = self.before.get(key, (0, 0))
            if len(ticket.comments) > comments:
                state.comments_added[key] = len(ticket.comments) - comments
            if len(ticket.worklogs) > worklogs:
                state.worklogs_added[key] = len(ticket.worklogs) - worklogs
        vault = Vault(self.vault_dir)
        state.notes_created = sorted({note.path for note in vault.notes()} - self.notes_before)
        for path in state.notes_created:
            project = Path(path).parts[0]
            if project in vault.projects() and Path(path).stem in vault.hub(project).links:
                state.notes_linked += 1
        store = WorklogStore(self.state_dir / "worklog.db")
        state.timer_running = store.open_chunk() is not None
        return state


def _settings_kwargs(env: dict[str, str]) -> dict[str, str]:
    return {key.removeprefix("AOK_").lower(): value for key, value in env.items()}


def make_workspace(root: Path, repo: Path, setup: Setup, policy_file: Path) -> Workspace:
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(repo / "examples" / "vault", root / "vault")
    seed = yaml.safe_load((repo / "examples" / "seed.yaml").read_text(encoding="utf-8"))
    seed["tickets"].extend(setup.tickets)
    (root / "seed.yaml").write_text(yaml.safe_dump(seed, sort_keys=False), encoding="utf-8")

    workspace = Workspace(root, policy_file, {}, set())
    workspace.service()  # creates the state and loads the seed tickets
    if setup.timer:
        started = datetime.now(UTC) - timedelta(minutes=setup.timer["minutes_ago"])
        WorklogStore(workspace.state_dir / "worklog.db").start(setup.timer["key"], started)
    workspace.before = {
        ticket.key: (len(ticket.comments), len(ticket.worklogs))
        for ticket in workspace.tracker().search(limit=10_000)
    }
    workspace.notes_before = {note.path for note in Vault(workspace.vault_dir).notes()}
    return workspace
