"""Jira Cloud adapter, REST API v3.

Only the Service may hold this adapter, so every write still passes the
policy engine first. Rich text fields use ADF, the JSON document format
Jira Cloud requires instead of markdown.

Tested against the mock server in this package. Not yet run against a real
Jira Cloud site.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
from opentelemetry import trace

from ..core.models import Comment, Ticket, WorklogEntry, project_of
from .base import TicketNotFound

_tracer = trace.get_tracer("agent_ops_kit.trackers.jira")
_FIELDS = "summary,status,description,reporter,created,project,comment,worklog"


def adf_text(text: str) -> dict:
    """Plain text as an ADF document, one paragraph per blank-line block."""
    blocks = [block.strip() for block in text.split("\n\n") if block.strip()]
    return {
        "version": 1,
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": block}]} for block in blocks
        ],
    }


def adf_to_text(node: dict | str | None) -> str:
    """Flatten ADF to readable text. Enough for an agent to read a ticket."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if node.get("type") == "text":
        return node.get("text", "")
    parts = [adf_to_text(child) for child in node.get("content", [])]
    kind = node.get("type")
    if kind == "heading":
        return f"## {''.join(parts)}\n\n"
    if kind == "paragraph":
        return f"{''.join(parts)}\n\n"
    if kind == "listItem":
        return f"- {''.join(parts).strip()}\n"
    if kind in ("bulletList", "orderedList"):
        return "".join(parts) + "\n"
    return "".join(parts)


def _time(value: str | None) -> datetime:
    # Jira sends 2026-11-30T12:00:00.000+0000
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z") if value else datetime.now(UTC)


def _jql_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class JiraCloudTracker:
    def __init__(
        self,
        base_url: str,
        email: str,
        api_token: str,
        *,
        issue_type: str,
        timeout_s: float,
        transport: httpx.BaseTransport | None = None,
    ):
        self._issue_type = issue_type
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            auth=httpx.BasicAuth(email, api_token),
            timeout=timeout_s,
            headers={"Accept": "application/json"},
            transport=transport,
        )

    def _request(self, method: str, path: str, **kwargs) -> dict:
        # One span per tracker request, so a slow or failing call is visible in a trace.
        with _tracer.start_as_current_span(f"jira {method} {path.split('?')[0]}") as span:
            response = self._http.request(method, path, **kwargs)
            span.set_attribute("http.response.status_code", response.status_code)
            if response.status_code == 404:
                raise TicketNotFound(path)
            response.raise_for_status()
            return response.json() if response.content else {}

    def _ticket(self, issue: dict) -> Ticket:
        fields = issue["fields"]
        comments = [
            Comment(
                id=item["id"],
                author=item.get("author", {}).get("displayName", ""),
                body=adf_to_text(item.get("body")).strip(),
                created=_time(item.get("created")),
            )
            for item in (fields.get("comment") or {}).get("comments", [])
        ]
        worklogs = [
            WorklogEntry(
                id=item["id"],
                author=item.get("author", {}).get("displayName", ""),
                seconds=item.get("timeSpentSeconds", 0),
                comment=adf_to_text(item.get("comment")).strip(),
                started=_time(item.get("started")),
            )
            for item in (fields.get("worklog") or {}).get("worklogs", [])
        ]
        description = fields.get("description")
        return Ticket(
            key=issue["key"],
            project=(fields.get("project") or {}).get("key") or project_of(issue["key"]),
            summary=fields.get("summary", ""),
            description=adf_to_text(description).strip(),
            description_adf=description if isinstance(description, dict) else None,
            status=(fields.get("status") or {}).get("name", ""),
            reporter=(fields.get("reporter") or {}).get("displayName", ""),
            created=_time(fields.get("created")),
            comments=comments,
            worklogs=worklogs,
        )

    def get_ticket(self, key: str) -> Ticket:
        try:
            return self._ticket(self._request("GET", f"/rest/api/3/issue/{key}?fields={_FIELDS}"))
        except TicketNotFound:
            raise TicketNotFound(key) from None

    def search(
        self,
        *,
        project: str | None = None,
        text: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[Ticket]:
        # The query is built here from three typed filters. Agents never send JQL.
        clauses = []
        if project:
            clauses.append(f"project = {_jql_string(project)}")
        if text:
            clauses.append(f"text ~ {_jql_string(text)}")
        if status:
            clauses.append(f"status = {_jql_string(status)}")
        jql = " AND ".join(clauses) + " ORDER BY created DESC"
        body = {"jql": jql.strip(), "maxResults": limit, "fields": _FIELDS.split(",")}
        found = self._request("POST", "/rest/api/3/search/jql", json=body)
        return [self._ticket(issue) for issue in found.get("issues", [])]

    def create_ticket(
        self, *, project: str, summary: str, description: str, description_adf: dict, reporter: str
    ) -> Ticket:
        fields = {
            "project": {"key": project},
            "summary": summary,
            "description": description_adf,
            "issuetype": {"name": self._issue_type},
        }
        created = self._request("POST", "/rest/api/3/issue", json={"fields": fields})
        return self.get_ticket(created["key"])

    def add_comment(self, key: str, *, body: str, author: str) -> Comment:
        try:
            item = self._request(
                "POST", f"/rest/api/3/issue/{key}/comment", json={"body": adf_text(body)}
            )
        except TicketNotFound:
            raise TicketNotFound(key) from None
        return Comment(
            id=item["id"],
            author=item.get("author", {}).get("displayName", author),
            body=body,
            created=_time(item.get("created")),
        )

    def add_worklog(
        self, key: str, *, seconds: int, comment: str, author: str, started: datetime
    ) -> WorklogEntry:
        body = {
            "timeSpentSeconds": seconds,
            "started": started.strftime("%Y-%m-%dT%H:%M:%S.000%z"),
            "comment": adf_text(comment),
        }
        try:
            item = self._request("POST", f"/rest/api/3/issue/{key}/worklog", json=body)
        except TicketNotFound:
            raise TicketNotFound(key) from None
        return WorklogEntry(
            id=item["id"],
            author=item.get("author", {}).get("displayName", author),
            seconds=item.get("timeSpentSeconds", seconds),
            comment=comment,
            started=started,
        )
