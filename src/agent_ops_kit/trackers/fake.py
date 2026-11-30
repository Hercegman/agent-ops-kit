"""Fake tracker. In memory, with an optional JSON file so the CLI and the MCP
server see the same tickets across processes. Used by tests, demos and evals."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import yaml

from ..core.models import Comment, Ticket, WorklogEntry, project_of
from .base import TicketNotFound


def _now() -> datetime:
    return datetime.now(UTC)


class FakeTracker:
    def __init__(self, path: Path | None = None, clock: Callable[[], datetime] = _now):
        self._path = path
        self._clock = clock
        self._tickets: dict[str, Ticket] = {}
        self._load()

    def _load(self) -> None:
        # Read the file on every call: the CLI and the MCP server are separate
        # processes and must see each other's writes.
        if self._path and self._path.exists():
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            self._tickets = {item["key"]: Ticket.model_validate(item) for item in raw}

    @property
    def is_empty(self) -> bool:
        return not self._tickets

    def seed(self, seed_file: Path) -> int:
        """Load tickets from a YAML file. Existing keys are kept as they are."""
        data = yaml.safe_load(seed_file.read_text(encoding="utf-8")) or {}
        added = 0
        for item in data.get("tickets", []):
            if item["key"] in self._tickets:
                continue
            item.setdefault("project", project_of(item["key"]))
            item.setdefault("created", self._clock())
            self._tickets[item["key"]] = Ticket.model_validate(item)
            added += 1
        self._save()
        return added

    def _save(self) -> None:
        if not self._path:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = [ticket.model_dump(mode="json") for ticket in self._tickets.values()]
        self._path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _next_key(self, project: str) -> str:
        numbers = [
            int(ticket.key.rpartition("-")[2])
            for ticket in self._tickets.values()
            if ticket.project == project
        ]
        return f"{project}-{max(numbers, default=0) + 1}"

    def get_ticket(self, key: str) -> Ticket:
        self._load()
        try:
            return self._tickets[key]
        except KeyError:
            raise TicketNotFound(key) from None

    def search(
        self,
        *,
        project: str | None = None,
        text: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[Ticket]:
        self._load()
        needle = (text or "").lower()
        found = [
            ticket
            for ticket in self._tickets.values()
            if (project is None or ticket.project == project)
            and (status is None or ticket.status.lower() == status.lower())
            and (not needle or needle in f"{ticket.summary}\n{ticket.description}".lower())
        ]
        found.sort(key=lambda ticket: ticket.created, reverse=True)
        return found[:limit]

    def create_ticket(
        self, *, project: str, summary: str, description: str, description_adf: dict, reporter: str
    ) -> Ticket:
        self._load()
        ticket = Ticket(
            key=self._next_key(project),
            project=project,
            summary=summary,
            description=description,
            description_adf=description_adf,
            reporter=reporter,
            created=self._clock(),
        )
        self._tickets[ticket.key] = ticket
        self._save()
        return ticket

    def add_comment(self, key: str, *, body: str, author: str) -> Comment:
        ticket = self.get_ticket(key)
        comment = Comment(
            id=f"{key}-c{len(ticket.comments) + 1}", author=author, body=body, created=self._clock()
        )
        ticket.comments.append(comment)
        self._save()
        return comment

    def add_worklog(
        self, key: str, *, seconds: int, comment: str, author: str, started: datetime
    ) -> WorklogEntry:
        ticket = self.get_ticket(key)
        entry = WorklogEntry(
            id=f"{key}-w{len(ticket.worklogs) + 1}",
            author=author,
            seconds=seconds,
            comment=comment,
            started=started,
        )
        ticket.worklogs.append(entry)
        self._save()
        return entry
