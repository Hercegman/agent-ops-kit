"""The policy engine: one pure function, decide().

Every write in the kit asks decide() first. It does no I/O, so every rule is
unit tested. Deny reasons are written for a language model: they say what
happened, that retrying will not help, and what to do instead.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase

from ..core.models import TicketDraft, project_of
from ..core.render import render_markdown
from .model import Policy

# ---- actions ---------------------------------------------------------------


@dataclass(frozen=True)
class CreateTicket:
    draft: TicketDraft


@dataclass(frozen=True)
class AddComment:
    key: str
    text: str


@dataclass(frozen=True)
class LogWork:
    key: str
    comment: str = ""


@dataclass(frozen=True)
class WriteNote:
    path: str  # relative to the vault root
    text: str


Action = CreateTicket | AddComment | LogWork | WriteNote

# ---- decisions -------------------------------------------------------------


@dataclass(frozen=True)
class Allow:
    kind = "allow"


@dataclass(frozen=True)
class Deny:
    rule: str  # machine readable, for the audit log and tests
    reason: str  # written for the model
    kind = "deny"


@dataclass(frozen=True)
class Confirm:
    preview: str
    kind = "confirm"


Decision = Allow | Deny | Confirm


@dataclass(frozen=True)
class DecisionContext:
    actor: str = "agent"
    confirmed: bool = False  # True at commit time, when a valid token was presented
    creates_last_hour: int = 0


# ---- helpers ---------------------------------------------------------------


def _matches(project: str, patterns: list[str]) -> str | None:
    """Return the first pattern that matches. Patterns are shell style: CUST-*."""
    for pattern in patterns:
        if fnmatchcase(project, pattern) or fnmatchcase(f"{project}-", pattern):
            return pattern
    return None


def _char_name(char: str) -> str:
    name = unicodedata.name(char, "unknown character").lower()
    return f"U+{ord(char):04X} ({name})"


def find_forbidden_chars(policy: Policy, texts: dict[str, str]) -> list[str]:
    issues = []
    for field, text in texts.items():
        for char in policy.text.forbid_chars:
            if char in text:
                issues.append(
                    f"'{field}' contains the forbidden character {_char_name(char)}. "
                    "Replace it with a hyphen, colon or comma."
                )
    return issues


def lint_ticket(policy: Policy, draft: TicketDraft) -> list[str]:
    """Format checks for a ticket draft. Returns every issue, so one retry fixes all."""
    tracker = policy.tracker
    issues: list[str] = []
    title = draft.title.strip()
    if not title:
        issues.append("'title' is empty. Give a short title that names the problem.")
    if len(title) > tracker.max_title_chars:
        issues.append(
            f"'title' has {len(title)} characters, the limit is {tracker.max_title_chars}. "
            "Shorten it and move detail to 'context'."
        )
    if tracker.summary_prefix == "required" and title.upper().startswith(
        f"{draft.project.upper()}:"
    ):
        issues.append(
            f"'title' already starts with '{draft.project}:'. The server adds the "
            "project prefix. Pass the title without it."
        )
    for name in tracker.required_sections:
        if not draft.sections()[name].strip():
            issues.append(f"Section '{name}' is required and '{name.lower()}' is empty.")
    count = len([item for item in draft.dod if item.strip()])
    if count != len(draft.dod):
        issues.append("'dod' contains an empty item. Remove it or write a checkable outcome.")
    low, high = tracker.dod_items.min, tracker.dod_items.max
    if not low <= count <= high:
        issues.append(
            f"'dod' has {count} items, the policy needs {low} to {high}. "
            "Each item is one checkable outcome."
        )
    issues.extend(find_forbidden_chars(policy, draft.texts()))
    return issues


# ---- decide ----------------------------------------------------------------


def decide(policy: Policy, action: Action, ctx: DecisionContext | None = None) -> Decision:
    ctx = ctx or DecisionContext()
    if isinstance(action, CreateTicket):
        return _decide_create(policy, action.draft, ctx)
    if isinstance(action, AddComment):
        return _decide_comment(policy, action, ctx)
    if isinstance(action, LogWork):
        return _decide_log_work(policy, action)
    if isinstance(action, WriteNote):
        return _decide_write_note(policy, action)
    # Deny by default: an action the engine does not know is never allowed.
    return Deny("unknown_action", f"Action {type(action).__name__} is not allowed by policy.")


def _confirm_or_allow(policy: Policy, ctx: DecisionContext, preview: str) -> Decision:
    if policy.writes.mode == "confirm" and not ctx.confirmed:
        return Confirm(preview)
    return Allow()


def _decide_create(policy: Policy, draft: TicketDraft, ctx: DecisionContext) -> Decision:
    tracker = policy.tracker
    if draft.project not in tracker.write_projects:
        allowed = ", ".join(tracker.write_projects) or "none"
        return Deny(
            "tracker.write_projects",
            f"Tickets cannot be created in project {draft.project}: it is not a tracker "
            f"project that agents may write to. Projects open for tickets: {allowed}. "
            "The project hub (vault_hub) names the tracker project for its tickets. If "
            "the work belongs in an open project, propose it there. Do not retry with "
            f"{draft.project}. If the ticket must be in {draft.project}, give the user "
            "the title and description in your reply so they can create it.",
        )
    issues = lint_ticket(policy, draft)
    if issues:
        return Deny(
            "tracker.ticket_format",
            "The ticket does not meet the format rules. Fix these and propose again:\n"
            + "\n".join(f"- {issue}" for issue in issues),
        )
    if ctx.creates_last_hour >= tracker.max_creates_per_hour:
        return Deny(
            "tracker.max_creates_per_hour",
            f"Rate limit: {ctx.creates_last_hour} tickets were created in the last hour, "
            f"the limit is {tracker.max_creates_per_hour}. Do not retry now. Tell the "
            "user and check whether existing tickets already cover the work.",
        )
    return _confirm_or_allow(policy, ctx, render_markdown(draft))


def _decide_comment(policy: Policy, action: AddComment, ctx: DecisionContext) -> Decision:
    tracker = policy.tracker
    try:
        project = project_of(action.key)
    except ValueError as exc:
        return Deny("tracker.ticket_key", str(exc))
    # Explicit denies win over every allow list.
    pattern = _matches(project, tracker.deny_comment_projects)
    if pattern:
        return Deny(
            "tracker.deny_comment_projects",
            f"Comments on {pattern} tickets are never allowed, even when the user asks. "
            f"Do not retry and do not look for another tool. Put the comment text for "
            f"{action.key} in your reply so the user can post it.",
        )
    if project not in tracker.comment_projects:
        allowed = ", ".join(tracker.comment_projects) or "none"
        return Deny(
            "tracker.comment_projects",
            f"Comments are not allowed in project {project}. It is read only for agents. "
            f"Projects open for comments: {allowed}. Put the comment text in your reply "
            "so the user can post it.",
        )
    if not action.text.strip():
        return Deny("tracker.comment_format", "The comment text is empty. Write the comment.")
    issues = find_forbidden_chars(policy, {"text": action.text})
    if issues:
        return Deny(
            "text.forbid_chars",
            "The comment does not meet the text rules. Fix these and propose again:\n"
            + "\n".join(f"- {issue}" for issue in issues),
        )
    return _confirm_or_allow(policy, ctx, f"Comment on {action.key}:\n\n{action.text.strip()}\n")


def _decide_log_work(policy: Policy, action: LogWork) -> Decision:
    """Time logging is the user's own data on their own task: no confirmation
    step, but the project must be listed."""
    try:
        project = project_of(action.key)
    except ValueError as exc:
        return Deny("tracker.ticket_key", str(exc))
    if project not in policy.worklog.projects:
        allowed = ", ".join(policy.worklog.projects) or "none"
        return Deny(
            "worklog.projects",
            f"Time cannot be logged in project {project}. Projects open for worklogs: "
            f"{allowed}. Do not retry. Tell the user the tracked time so they can log it.",
        )
    issues = find_forbidden_chars(policy, {"comment": action.comment})
    if issues:
        return Deny(
            "text.forbid_chars",
            "The worklog comment does not meet the text rules. Fix these and try again:\n"
            + "\n".join(f"- {issue}" for issue in issues),
        )
    return Allow()


def _decide_write_note(policy: Policy, action: WriteNote) -> Decision:
    """Vault notes are local files: no confirmation step, but the directory
    must be writable and the text must not contain forbidden patterns."""
    parts = action.path.split("/")
    name = parts[-1]
    if (
        len(parts) != 2
        or any(part in ("", ".", "..") or part.startswith(".") for part in parts)
        or "\\" in action.path
        or not name.endswith(".md")
    ):
        return Deny(
            "vault.path",
            f"'{action.path}' is not a valid note path. The title must not contain "
            "slashes or start with a dot. Change the title and try again.",
        )
    directory = f"{parts[0]}/"
    if not any(fnmatchcase(directory, pattern) for pattern in policy.vault.writable_dirs):
        return Deny(
            "vault.writable_dirs",
            f"Notes cannot be written to {directory}. Do not retry. Put the note text in "
            "your reply so the user can save it.",
        )
    for pattern in policy.vault.forbidden_patterns:
        match = re.search(pattern, action.text)
        if match:
            return Deny(
                "vault.forbidden_patterns",
                f"The note contains '{match.group(0)}', which matches a forbidden pattern "
                "(for example an IP address). Refer to the system by its name from the "
                "hub instead, remove the value and try again.",
            )
    issues = find_forbidden_chars(policy, {"note": action.text})
    if issues:
        return Deny(
            "text.forbid_chars",
            "The note does not meet the text rules. Fix these and try again:\n"
            + "\n".join(f"- {issue}" for issue in issues),
        )
    return Allow()
