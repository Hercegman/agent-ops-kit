"""Service layer. The MCP server and the CLI both call this and nothing else.

It is the only place that holds a tracker adapter, and every write passes
decide() twice: once when proposed, again when committed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .core.models import Comment, Ticket, TicketDraft
from .core.render import render_adf, render_markdown
from .policy import (
    Action,
    AddComment,
    Allow,
    CreateTicket,
    DecisionContext,
    Deny,
    Policy,
    decide,
    load_policy,
)
from .settings import Settings
from .state import PendingWrite, StateStore
from .trackers.base import TicketNotFound, Tracker
from .trackers.fake import FakeTracker

KIND_TICKET = "create_ticket"
KIND_COMMENT = "add_comment"


class AokError(Exception):
    """An error with a reason written for the model. Never a stack trace."""

    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


class PolicyDenied(AokError):
    def __init__(self, deny: Deny):
        super().__init__(deny.rule, deny.reason)


@dataclass(frozen=True)
class Proposal:
    token: str
    preview: str
    expires_at: datetime
    needs_confirmation: bool


@dataclass(frozen=True)
class WriteResult:
    dry_run: bool
    preview: str
    ticket: Ticket | None = None
    comment: Comment | None = None


def _now() -> datetime:
    return datetime.now(UTC)


class Service:
    def __init__(
        self,
        policy: Policy,
        tracker: Tracker,
        state: StateStore,
        *,
        actor: str = "agent",
        token_ttl: timedelta = timedelta(minutes=5),
        clock: Callable[[], datetime] = _now,
    ):
        self.policy = policy
        self.actor = actor
        self._tracker = tracker
        self._state = state
        self._ttl = token_ttl
        self._clock = clock

    # ---- reads -------------------------------------------------------------

    def get_ticket(self, key: str) -> Ticket:
        try:
            return self._tracker.get_ticket(key)
        except TicketNotFound:
            raise AokError(
                "not_found",
                f"Ticket {key} does not exist. Check the key or use search_tickets.",
            ) from None

    def search_tickets(
        self,
        *,
        project: str | None = None,
        text: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[Ticket]:
        return self._tracker.search(project=project, text=text, status=status, limit=limit)

    # ---- writes, step 1 ----------------------------------------------------

    def _context(self, *, confirmed: bool) -> DecisionContext:
        return DecisionContext(
            actor=self.actor,
            confirmed=confirmed,
            creates_last_hour=self._state.creates_since(self._clock(), timedelta(hours=1)),
        )

    def _propose(self, kind: str, action: Action, payload: dict) -> Proposal:
        decision = decide(self.policy, action, self._context(confirmed=False))
        if isinstance(decision, Deny):
            raise PolicyDenied(decision)
        preview = self._preview(action) if isinstance(decision, Allow) else decision.preview
        expires_at = self._clock() + self._ttl
        token = self._state.issue_token(kind, payload, preview, expires_at)
        return Proposal(
            token, preview, expires_at, needs_confirmation=not isinstance(decision, Allow)
        )

    @staticmethod
    def _preview(action: Action) -> str:
        if isinstance(action, CreateTicket):
            return render_markdown(action.draft)
        return f"Comment on {action.key}:\n\n{action.text.strip()}\n"

    def propose_ticket(self, draft: TicketDraft) -> Proposal:
        return self._propose(KIND_TICKET, CreateTicket(draft), draft.model_dump())

    def propose_comment(self, key: str, text: str) -> Proposal:
        self.get_ticket(key)  # a comment on a missing ticket fails early
        return self._propose(KIND_COMMENT, AddComment(key, text), {"key": key, "text": text})

    # ---- writes, step 2 ----------------------------------------------------

    def pending(self, token: str, kind: str) -> PendingWrite:
        """Look up an open token. Raises with a next step when it cannot be used."""
        propose = "propose_ticket" if kind == KIND_TICKET else "propose_comment"
        pending = self._state.get_token(token)
        if pending is None or pending.kind != kind:
            raise AokError(
                "token_unknown",
                f"Unknown confirmation token. Call {propose} first and pass the token it "
                "returns, unchanged.",
            )
        if pending.closed_as == "used":
            raise AokError(
                "token_used",
                "This token was already used, the write is done. Do not repeat it.",
            )
        if pending.closed_as == "declined":
            raise AokError(
                "token_declined",
                "The user declined this write. Do not retry. Ask the user what to change.",
            )
        if pending.expires_at <= self._clock():
            raise AokError(
                "token_expired",
                f"The confirmation token expired. Call {propose} again, show the new "
                "preview to the user, then commit with the new token.",
            )
        return pending

    def decline(self, token: str) -> None:
        self._state.close_token(token, "declined")

    def _commit(self, token: str, kind: str, action_of, dry_run: bool):
        pending = self.pending(token, kind)
        action = action_of(pending.payload)
        # The policy is checked again: it, or the rate limit, may have changed.
        decision = decide(self.policy, action, self._context(confirmed=True))
        if isinstance(decision, Deny):
            raise PolicyDenied(decision)
        if dry_run or self.policy.writes.mode == "dry_run":
            return pending, action, True
        if not self._state.close_token(token, "used"):
            raise AokError("token_used", "This token was already used. Do not repeat the write.")
        return pending, action, False

    def create_ticket(self, token: str, *, dry_run: bool = False) -> WriteResult:
        pending, action, dry = self._commit(
            token, KIND_TICKET, lambda p: CreateTicket(TicketDraft.model_validate(p)), dry_run
        )
        if dry:
            return WriteResult(dry_run=True, preview=pending.preview)
        draft = action.draft
        ticket = self._tracker.create_ticket(
            project=draft.project,
            summary=draft.summary,
            description=render_markdown(draft),
            description_adf=render_adf(draft),
            reporter=self.actor,
        )
        self._state.record_create(self._clock())
        return WriteResult(dry_run=False, preview=pending.preview, ticket=ticket)

    def add_comment(self, token: str, *, dry_run: bool = False) -> WriteResult:
        pending, action, dry = self._commit(
            token, KIND_COMMENT, lambda p: AddComment(p["key"], p["text"]), dry_run
        )
        if dry:
            return WriteResult(dry_run=True, preview=pending.preview)
        comment = self._tracker.add_comment(action.key, body=action.text.strip(), author=self.actor)
        return WriteResult(dry_run=False, preview=pending.preview, comment=comment)


def build_service(settings: Settings | None = None) -> Service:
    """Wire a Service from settings. Used by the CLI and the MCP server."""
    settings = settings or Settings()
    if settings.policy_file is None:
        raise AokError(
            "no_policy",
            "No policy file. Set AOK_POLICY_FILE (see .env.example). Without a policy "
            "every write is denied, so the kit refuses to start.",
        )
    policy = load_policy(settings.policy_file)
    state_dir = Path(settings.state_dir)
    tracker = FakeTracker(state_dir / "fake_tracker.json")
    if tracker.is_empty and settings.seed_file:
        tracker.seed(settings.seed_file)
    return Service(
        policy,
        tracker,
        StateStore(state_dir / "state.db"),
        actor=settings.actor,
        token_ttl=timedelta(seconds=settings.token_ttl_seconds),
    )
