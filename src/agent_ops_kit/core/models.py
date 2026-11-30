"""Domain models. Plain data, no I/O."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


def project_of(key: str) -> str:
    """Return the project part of a ticket key: "CUST-EU-12" -> "CUST-EU"."""
    project, sep, number = key.rpartition("-")
    if not sep or not project or not number.isdigit():
        raise ValueError(f"'{key}' is not a ticket key. Expected the form PROJECT-123.")
    return project


class TicketDraft(BaseModel):
    """What an agent or human proposes. The policy lints it before any write."""

    project: str
    title: str
    context: str
    scope: str
    dod: list[str] = Field(default_factory=list)

    @property
    def summary(self) -> str:
        return f"{self.project}: {self.title}"

    def sections(self) -> dict[str, str]:
        return {"Context": self.context, "Scope": self.scope}

    def texts(self) -> dict[str, str]:
        """Every free-text field by name, for character checks."""
        fields = {"title": self.title, "context": self.context, "scope": self.scope}
        fields.update({f"dod[{i}]": item for i, item in enumerate(self.dod)})
        return fields


class Comment(BaseModel):
    id: str
    author: str
    body: str
    created: datetime


class WorklogEntry(BaseModel):
    id: str
    author: str
    seconds: int
    comment: str
    started: datetime


class Ticket(BaseModel):
    key: str
    project: str
    summary: str
    description: str = ""
    description_adf: dict | None = None
    status: str = "Open"
    reporter: str = ""
    created: datetime
    comments: list[Comment] = Field(default_factory=list)
    worklogs: list[WorklogEntry] = Field(default_factory=list)
