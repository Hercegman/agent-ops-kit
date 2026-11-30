"""Tracker adapter protocol.

A Protocol is a structural interface: any class with these methods is a
Tracker, no inheritance needed. Only the service layer may hold a Tracker,
so no tool can reach the tracker without passing the policy engine.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..core.models import Comment, Ticket, WorklogEntry


class TicketNotFound(LookupError):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


class Tracker(Protocol):
    def get_ticket(self, key: str) -> Ticket: ...

    def search(
        self,
        *,
        project: str | None = None,
        text: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[Ticket]: ...

    def create_ticket(
        self, *, project: str, summary: str, description: str, description_adf: dict, reporter: str
    ) -> Ticket: ...

    def add_comment(self, key: str, *, body: str, author: str) -> Comment: ...

    def add_worklog(
        self, key: str, *, seconds: int, comment: str, author: str, started: datetime
    ) -> WorklogEntry: ...
