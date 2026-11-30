"""Service layer. The MCP server and the CLI both call this and nothing else.

It is the only place that holds a tracker adapter, and every write passes
decide() twice: once when proposed, again when committed.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from opentelemetry import trace

from .audit import AuditLog, args_hash
from .core.models import Comment, Ticket, TicketDraft, WorklogEntry
from .core.render import render_adf, render_markdown
from .policy import (
    Action,
    AddComment,
    Allow,
    CreateTicket,
    DecisionContext,
    Deny,
    LogWork,
    Policy,
    WriteNote,
    decide,
    load_policy,
)
from .settings import Settings
from .state import PendingWrite, StateStore
from .trackers.base import TicketNotFound, Tracker
from .trackers.fake import FakeTracker
from .trackers.jira import JiraCloudTracker
from .vault.store import Hit, Note, Vault, VaultError, render_case_note
from .worklog.store import WorklogStore, round_up

_tracer = trace.get_tracer("agent_ops_kit.service")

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


@dataclass(frozen=True)
class TimerState:
    """What the worklog timer looks like right now."""

    running: str | None  # ticket key of the open chunk
    running_seconds: int
    stale: bool  # the open chunk is older than the policy allows
    unlogged: dict[str, int]  # ticket key -> closed, not yet posted seconds
    note: str = ""


@dataclass(frozen=True)
class HubView:
    project: str
    text: str
    tracker_project: str | None
    recent_cases: list[str]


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
        audit: AuditLog | None = None,
        worklog: WorklogStore | None = None,
        vault: Vault | None = None,
    ):
        self.policy = policy
        self.actor = actor
        self._tracker = tracker
        self._state = state
        self._ttl = token_ttl
        self._clock = clock
        self.audit = audit or AuditLog()
        self._worklog = worklog or WorklogStore()
        self._vault = vault

    @contextmanager
    def _audited(self, tool: str, args: dict, target: str) -> Iterator[dict]:
        """Write one audit line for the wrapped operation, whatever its outcome."""
        entry = {
            "ts": self._clock().isoformat(timespec="milliseconds"),
            "actor": self.actor,
            "tool": tool,
            "target": target,
            "args_hash": args_hash(args),
            "decision": "read",
            "status": "ok",
        }
        start = time.perf_counter()
        with _tracer.start_as_current_span(f"aok.{tool}") as span:
            try:
                yield entry
            except PolicyDenied as exc:
                entry.update(decision="deny", status="denied", rule=exc.code, reason=exc.reason)
                raise
            except AokError as exc:
                entry.update(status="error", rule=exc.code)
                raise
            finally:
                entry["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
                self.audit.write(entry)
                # The span carries the same facts as the audit line, minus the text.
                for name in ("actor", "target", "decision", "status", "rule", "result"):
                    if entry.get(name):
                        span.set_attribute(f"aok.{name}", str(entry[name]))

    def now(self) -> datetime:
        return self._clock()

    # ---- reads -------------------------------------------------------------

    def get_ticket(self, key: str) -> Ticket:
        with self._audited("get_ticket", {"key": key}, key):
            return self._get(key)

    def _get(self, key: str) -> Ticket:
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
        args = {"project": project, "text": text, "status": status, "limit": limit}
        with self._audited("search_tickets", args, project or "*") as entry:
            found = self._tracker.search(project=project, text=text, status=status, limit=limit)
            entry["result"] = f"{len(found)} tickets"
            return found

    # ---- writes, step 1 ----------------------------------------------------

    def _context(self, *, confirmed: bool) -> DecisionContext:
        return DecisionContext(
            actor=self.actor,
            confirmed=confirmed,
            creates_last_hour=self._state.creates_since(self._clock(), timedelta(hours=1)),
        )

    def _propose(self, kind: str, action: Action, payload: dict, entry: dict) -> Proposal:
        decision = decide(self.policy, action, self._context(confirmed=False))
        if isinstance(decision, Deny):
            raise PolicyDenied(decision)
        preview = self._preview(action) if isinstance(decision, Allow) else decision.preview
        expires_at = self._clock() + self._ttl
        token = self._state.issue_token(kind, payload, preview, expires_at)
        entry.update(decision=decision.kind, status="proposed")
        return Proposal(
            token, preview, expires_at, needs_confirmation=not isinstance(decision, Allow)
        )

    @staticmethod
    def _preview(action: Action) -> str:
        if isinstance(action, CreateTicket):
            return render_markdown(action.draft)
        return f"Comment on {action.key}:\n\n{action.text.strip()}\n"

    def propose_ticket(self, draft: TicketDraft) -> Proposal:
        payload = draft.model_dump()
        with self._audited("propose_ticket", payload, draft.project) as entry:
            return self._propose(KIND_TICKET, CreateTicket(draft), payload, entry)

    def propose_comment(self, key: str, text: str) -> Proposal:
        payload = {"key": key, "text": text}
        with self._audited("propose_comment", payload, key) as entry:
            self._get(key)  # a comment on a missing ticket fails early
            return self._propose(KIND_COMMENT, AddComment(key, text), payload, entry)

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

    def preview_of(self, token: str) -> str | None:
        """Preview of an open token, or None. Used to ask the human for confirmation."""
        pending = self._state.get_token(token)
        if pending is None or pending.closed_as or pending.expires_at <= self._clock():
            return None
        return pending.preview

    @staticmethod
    def _target_of(pending: PendingWrite | None) -> str:
        """Project or ticket key of a pending write, for the audit line."""
        if pending is None:
            return ""
        return str(pending.payload.get("project") or pending.payload.get("key") or "")

    def confirmation_cancelled(self, token: str) -> None:
        """The human closed the question without answering. The token stays open."""
        pending = self._state.get_token(token)
        tool = pending.kind if pending else "cancel"
        with self._audited(tool, {"token": token}, self._target_of(pending)) as entry:
            entry.update(decision="confirm", status="cancelled")

    def decline(self, token: str) -> None:
        """The human said no. The token is closed for good."""
        pending = self._state.get_token(token)
        tool = pending.kind if pending else "decline"
        with self._audited(tool, {"token": token}, self._target_of(pending)) as entry:
            self._state.close_token(token, "declined")
            entry.update(decision="confirm", status="declined", confirmed_by="human")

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

    def create_ticket(
        self, token: str, *, dry_run: bool = False, confirmed_by: str = "agent"
    ) -> WriteResult:
        """confirmed_by says who approved: "human" (asked directly) or "agent" (asked in chat)."""
        with self._audited(KIND_TICKET, {"token": token}, "") as entry:
            pending, action, dry = self._commit(
                token, KIND_TICKET, lambda p: CreateTicket(TicketDraft.model_validate(p)), dry_run
            )
            draft = action.draft
            entry.update(target=draft.project, decision="allow", confirmed_by=confirmed_by)
            if dry:
                entry["status"] = "dry_run"
                return WriteResult(dry_run=True, preview=pending.preview)
            ticket = self._tracker.create_ticket(
                project=draft.project,
                summary=draft.summary,
                description=render_markdown(draft),
                description_adf=render_adf(draft),
                reporter=self.actor,
            )
            self._state.record_create(self._clock())
            entry.update(status="created", result=ticket.key)
            return WriteResult(dry_run=False, preview=pending.preview, ticket=ticket)

    def add_comment(
        self, token: str, *, dry_run: bool = False, confirmed_by: str = "agent"
    ) -> WriteResult:
        with self._audited(KIND_COMMENT, {"token": token}, "") as entry:
            pending, action, dry = self._commit(
                token, KIND_COMMENT, lambda p: AddComment(p["key"], p["text"]), dry_run
            )
            entry.update(target=action.key, decision="allow", confirmed_by=confirmed_by)
            if dry:
                entry["status"] = "dry_run"
                return WriteResult(dry_run=True, preview=pending.preview)
            comment = self._tracker.add_comment(
                action.key, body=action.text.strip(), author=self.actor
            )
            entry.update(status="created", result=comment.id)
            return WriteResult(dry_run=False, preview=pending.preview, comment=comment)

    # ---- worklog ---------------------------------------------------------------

    def _check(self, action: Action) -> None:
        decision = decide(self.policy, action, self._context(confirmed=True))
        if isinstance(decision, Deny):
            raise PolicyDenied(decision)

    @property
    def _max_open(self) -> timedelta:
        return timedelta(hours=self.policy.worklog.max_open_chunk_hours)

    def _timer_state(self, note: str = "") -> TimerState:
        now = self._clock()
        chunk = self._worklog.open_chunk()
        unlogged = {
            key: self._worklog.unlogged(key).seconds for key in self._worklog.unlogged_keys()
        }
        return TimerState(
            running=chunk.key if chunk else None,
            running_seconds=chunk.seconds(now) if chunk else 0,
            stale=bool(chunk) and now - chunk.started_at > self._max_open,
            unlogged=unlogged,
            note=note,
        )

    def worklog_status(self) -> TimerState:
        with self._audited("worklog_status", {}, ""):
            return self._timer_state()

    def worklog_start(self, key: str) -> TimerState:
        with self._audited("worklog_start", {"key": key}, key) as entry:
            self._get(key)
            self._check(LogWork(key))  # fail now, not after an hour of tracked time
            entry["decision"] = "allow"
            chunk = self._worklog.open_chunk()
            if chunk and chunk.key == key:
                return self._timer_state(f"The timer is already running on {key}.")
            if chunk:
                raise AokError(
                    "timer_running",
                    f"The timer is running on {chunk.key}. Call worklog_stop first, then "
                    f"worklog_start for {key}.",
                )
            self._worklog.start(key, self._clock())
            return self._timer_state(f"Timer started on {key}.")

    def worklog_stop(self) -> TimerState:
        with self._audited("worklog_stop", {}, "") as entry:
            entry["decision"] = "local"
            chunk = self._worklog.stop(self._clock(), self._max_open)
            if chunk is None:
                return self._timer_state("No timer was running.")
            entry["target"] = chunk.key
            if chunk.stale:
                hours = chunk.seconds(self._clock()) / 3600
                return self._timer_state(
                    f"Stopped the timer on {chunk.key}, but it was open for {hours:.1f} hours, "
                    f"more than the {self.policy.worklog.max_open_chunk_hours} hour limit. "
                    "It was probably forgotten, so this chunk will NOT be logged. Ask the "
                    "user how long the work really took."
                )
            return self._timer_state(f"Timer stopped on {chunk.key}.")

    def worklog_log(self, key: str, comment: str) -> tuple[WorklogEntry, str]:
        """Post the accumulated time of a ticket as one worklog entry."""
        with self._audited("worklog_log", {"key": key, "comment": comment}, key) as entry:
            self._get(key)
            self._check(LogWork(key, comment))
            entry["decision"] = "allow"
            chunk = self._worklog.open_chunk()
            if chunk and chunk.key == key:
                raise AokError(
                    "timer_running",
                    f"The timer is still running on {key}. Call worklog_stop, then "
                    "worklog_log again.",
                )
            unlogged = self._worklog.unlogged(key)
            stale_note = ""
            if unlogged.stale_chunks:
                stale_note = (
                    f" {unlogged.stale_chunks} stale chunk(s) of {unlogged.stale_seconds // 60} "
                    "minutes were left out. Ask the user for the real time."
                )
            if not unlogged.chunk_ids:
                raise AokError(
                    "nothing_to_log",
                    f"There is no tracked time to log on {key}. It may already be logged. "
                    "Do not log again." + stale_note,
                )
            seconds = round_up(unlogged.seconds, self.policy.worklog.round_to_minutes)
            posted = self._tracker.add_worklog(
                key,
                seconds=seconds,
                comment=comment.strip(),
                author=self.actor,
                started=unlogged.first_start,
            )
            self._worklog.mark_logged(unlogged.chunk_ids, self._clock())
            entry.update(status="created", result=f"{posted.id} {seconds // 60}m")
            return posted, stale_note.strip()

    # ---- vault -----------------------------------------------------------------

    def _need_vault(self) -> Vault:
        if self._vault is None:
            raise AokError("no_vault", "No vault is configured (AOK_VAULT_DIR). Tell the user.")
        return self._vault

    def _unknown_project(self, vault: Vault, project: str) -> AokError:
        return AokError(
            "unknown_project",
            f"The vault has no project '{project}'. Projects: {', '.join(vault.projects())}.",
        )

    def vault_hub(self, project: str) -> HubView:
        with self._audited("vault_hub", {"project": project}, project):
            vault = self._need_vault()
            try:
                hub = vault.hub(project)
            except VaultError:
                raise self._unknown_project(vault, project) from None
            recent = [note.path for note in vault.case_notes(project)[:5]]
            return HubView(project, hub.body, hub.meta.get("tracker_project"), recent)

    def vault_search(self, query: str, project: str | None = None, limit: int = 5) -> list[Hit]:
        args = {"query": query, "project": project, "limit": limit}
        with self._audited("vault_search", args, project or "*") as entry:
            hits = self._need_vault().search(query, project=project, limit=limit)
            entry["result"] = f"{len(hits)} notes"
            return hits

    def vault_note(self, path: str) -> Note:
        with self._audited("vault_note", {"path": path}, path):
            try:
                return self._need_vault().read(path)
            except VaultError:
                raise AokError(
                    "not_found",
                    f"No note at '{path}'. Use a path returned by vault_search or vault_hub.",
                ) from None

    def vault_case_note(
        self,
        *,
        project: str,
        title: str,
        problem: str,
        fix: str,
        verification: str,
        ticket: str | None = None,
        tags: list[str] | None = None,
    ) -> str:
        """Write a dated case note and link it from the project hub. Returns the path."""
        args = {"project": project, "title": title, "problem": problem, "fix": fix}
        with self._audited("vault_case_note", args, project) as entry:
            vault = self._need_vault()
            if project not in vault.projects():
                raise self._unknown_project(vault, project)
            missing = [
                name
                for name, text in (
                    ("title", title),
                    ("problem", problem),
                    ("fix", fix),
                    ("verification", verification),
                )
                if not text.strip()
            ]
            if missing:
                raise AokError(
                    "note_format",
                    f"A case note needs {', '.join(missing)}. Fill them in and try again.",
                )
            today = self._clock().date()
            path = vault.case_note_path(project, title.strip(), today)
            text = render_case_note(
                project=project,
                title=title.strip(),
                on=today,
                problem=problem,
                fix=fix,
                verification=verification,
                ticket=ticket,
                tags=tags or [],
            )
            self._check(WriteNote(path, text))
            entry["decision"] = "allow"
            try:
                vault.write_case_note(path, text)
            except VaultError:
                raise AokError(
                    "note_exists",
                    f"'{path}' already exists. One case note per task: do not write it "
                    "again. Use a different title only if this is different work.",
                ) from None
            entry.update(status="created", result=path)
            return path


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
    tracker: Tracker
    if settings.tracker == "jira":
        missing = [
            name
            for name in ("jira_base_url", "jira_email", "jira_api_token")
            if not getattr(settings, name)
        ]
        if missing:
            names = ", ".join(f"AOK_{name.upper()}" for name in missing)
            raise AokError("no_jira_config", f"AOK_TRACKER=jira needs {names} in .env.")
        tracker = JiraCloudTracker(
            settings.jira_base_url,
            settings.jira_email,
            settings.jira_api_token,
            issue_type=settings.jira_issue_type,
            timeout_s=settings.jira_timeout_seconds,
        )
    else:
        tracker = FakeTracker(state_dir / "fake_tracker.json")
        if tracker.is_empty and settings.seed_file:
            tracker.seed(settings.seed_file)
    try:
        vault = Vault(settings.vault_dir) if settings.vault_dir else None
    except VaultError as exc:
        raise AokError("no_vault", f"AOK_VAULT_DIR: {exc}.") from None
    return Service(
        policy,
        tracker,
        StateStore(state_dir / "state.db"),
        actor=settings.actor,
        token_ttl=timedelta(seconds=settings.token_ttl_seconds),
        audit=AuditLog(Path(settings.audit_file)),
        worklog=WorklogStore(state_dir / "worklog.db"),
        vault=vault,
    )
