"""Render a ticket draft: markdown for previews, ADF for Jira.

ADF (Atlassian Document Format) is the JSON document tree that Jira Cloud
expects for rich text fields instead of markdown.
"""

from __future__ import annotations

from .models import TicketDraft

DOD_HEADING = "Definition of done"


def render_markdown(draft: TicketDraft) -> str:
    lines = [f"# {draft.summary}", ""]
    for name, text in draft.sections().items():
        lines += [f"## {name}", "", text.strip(), ""]
    lines += [f"## {DOD_HEADING}", ""]
    lines += [f"- {item.strip()}" for item in draft.dod]
    return "\n".join(lines) + "\n"


def _text(text: str) -> dict:
    return {"type": "text", "text": text}


def _heading(text: str) -> dict:
    return {"type": "heading", "attrs": {"level": 2}, "content": [_text(text)]}


def _paragraphs(text: str) -> list[dict]:
    blocks = [block.strip() for block in text.split("\n\n")]
    return [{"type": "paragraph", "content": [_text(block)]} for block in blocks if block]


def render_adf(draft: TicketDraft) -> dict:
    content: list[dict] = []
    for name, text in draft.sections().items():
        content.append(_heading(name))
        content.extend(_paragraphs(text))
    content.append(_heading(DOD_HEADING))
    content.append(
        {
            "type": "bulletList",
            "content": [{"type": "listItem", "content": _paragraphs(item)} for item in draft.dod],
        }
    )
    return {"version": 1, "type": "doc", "content": content}
