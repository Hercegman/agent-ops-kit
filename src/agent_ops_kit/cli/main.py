"""The aok command. A thin layer over the same Service the MCP server uses."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from ..audit import read_entries, render_summary, summarise
from ..core.models import Ticket, TicketDraft
from ..policy import load_policy
from ..policy.guard import pre_tool_use
from ..rules import sync as rules
from ..service import AokError, PolicyDenied, Proposal, Service, TimerState, build_service
from ..settings import Settings

app = typer.Typer(
    no_args_is_help=True, help="Policy-enforced tracker access for agents and humans."
)
ticket_app = typer.Typer(no_args_is_help=True, help="Read and create tickets.")
comment_app = typer.Typer(no_args_is_help=True, help="Comment on tickets.")
app.add_typer(ticket_app, name="ticket")
app.add_typer(comment_app, name="comment")
worklog_app = typer.Typer(no_args_is_help=True, help="Track active time, log it once per task.")
vault_app = typer.Typer(no_args_is_help=True, help="Read the markdown vault.")
rules_app = typer.Typer(no_args_is_help=True, help="One rules source for every agent.")
app.add_typer(worklog_app, name="worklog")
app.add_typer(rules_app, name="rules")
audit_app = typer.Typer(no_args_is_help=True, help="Read the audit log.")
app.add_typer(audit_app, name="audit")
eval_app = typer.Typer(no_args_is_help=True, help="Agent behaviour evals.")
app.add_typer(eval_app, name="eval")
hook_app = typer.Typer(no_args_is_help=True, help="Entry points for agent hooks.")
app.add_typer(hook_app, name="hook")
app.add_typer(vault_app, name="vault")

EXIT_DENIED = 2


@app.callback()
def main(
    ctx: typer.Context,
    policy: Annotated[
        Path | None, typer.Option("--policy", help="Policy YAML. Default: AOK_POLICY_FILE.")
    ] = None,
) -> None:
    settings = Settings()
    if policy:
        settings.policy_file = policy
    ctx.obj = settings


def _service(ctx: typer.Context) -> Service:
    try:
        return build_service(ctx.obj)
    except AokError as exc:
        _fail(exc)


def _fail(exc: AokError) -> None:
    label = "DENIED" if isinstance(exc, PolicyDenied) else "ERROR"
    print(f"{label} [{exc.code}]\n{exc.reason}", file=sys.stderr)
    raise typer.Exit(EXIT_DENIED)


def _show_proposal(proposal: Proposal, commit_command: str) -> None:
    print(proposal.preview)
    print(f"token: {proposal.token}")
    print(f"expires: {proposal.expires_at.isoformat(timespec='seconds')}")
    print(f"commit with: {commit_command} --token {proposal.token}")


def _show_ticket(ticket: Ticket) -> None:
    print(f"{ticket.key}  [{ticket.status}]  {ticket.summary}")


@ticket_app.command("propose")
def ticket_propose(
    ctx: typer.Context,
    project: Annotated[str, typer.Option(help="Project key, for example OPS.")],
    title: Annotated[str, typer.Option(help="Short title without the project prefix.")],
    context: Annotated[str, typer.Option(help="Why the work is needed.")],
    scope: Annotated[str, typer.Option(help="What is in and out of scope.")],
    dod: Annotated[list[str], typer.Option(help="Definition of done item. Repeat it.")],
) -> None:
    """Step 1: lint the ticket, print the preview and a confirmation token."""
    draft = TicketDraft(project=project, title=title, context=context, scope=scope, dod=dod)
    try:
        proposal = _service(ctx).propose_ticket(draft)
    except AokError as exc:
        _fail(exc)
    _show_proposal(proposal, "aok ticket create")


@ticket_app.command("create")
def ticket_create(
    ctx: typer.Context,
    token: Annotated[str, typer.Option(help="Token from 'aok ticket propose'.")],
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Render, call nothing.")] = False,
) -> None:
    """Step 2: create the proposed ticket. The policy is checked again."""
    try:
        result = _service(ctx).create_ticket(token, dry_run=dry_run, confirmed_by="human")
    except AokError as exc:
        _fail(exc)
    if result.dry_run:
        print(result.preview)
        print("dry run: nothing was created, the token is still valid")
        return
    print(f"created {result.ticket.key}: {result.ticket.summary}")


@ticket_app.command("get")
def ticket_get(ctx: typer.Context, key: str) -> None:
    """Show one ticket with its comments."""
    try:
        ticket = _service(ctx).get_ticket(key)
    except AokError as exc:
        _fail(exc)
    _show_ticket(ticket)
    print()
    print(ticket.description)
    for comment in ticket.comments:
        print(f"\n[{comment.created.isoformat(timespec='seconds')}] {comment.author}:")
        print(comment.body)


@ticket_app.command("list")
def ticket_list(
    ctx: typer.Context,
    project: Annotated[str | None, typer.Option(help="Project key.")] = None,
    text: Annotated[str | None, typer.Option(help="Words in summary or description.")] = None,
    status: Annotated[str | None, typer.Option(help="Exact status name.")] = None,
) -> None:
    """Search tickets."""
    for ticket in _service(ctx).search_tickets(project=project, text=text, status=status):
        _show_ticket(ticket)


@comment_app.command("propose")
def comment_propose(ctx: typer.Context, key: str, text: str) -> None:
    """Step 1: check the comment against the policy, print preview and token."""
    try:
        proposal = _service(ctx).propose_comment(key, text)
    except AokError as exc:
        _fail(exc)
    _show_proposal(proposal, "aok comment add")


@comment_app.command("add")
def comment_add(
    ctx: typer.Context,
    token: Annotated[str, typer.Option(help="Token from 'aok comment propose'.")],
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Render, call nothing.")] = False,
) -> None:
    """Step 2: post the proposed comment."""
    try:
        result = _service(ctx).add_comment(token, dry_run=dry_run, confirmed_by="human")
    except AokError as exc:
        _fail(exc)
    if result.dry_run:
        print(result.preview)
        print("dry run: nothing was posted, the token is still valid")
        return
    print(f"comment {result.comment.id} added")


def _show_timer(state: TimerState) -> None:
    if state.note:
        print(state.note)
    if state.running:
        stale = " (stale)" if state.stale else ""
        print(f"running: {state.running} {state.running_seconds // 60}m{stale}")
    for key, seconds in state.unlogged.items():
        print(f"unlogged: {key} {seconds // 60}m")


@worklog_app.command("start")
def worklog_start(ctx: typer.Context, key: str) -> None:
    """Start the timer on a ticket."""
    try:
        _show_timer(_service(ctx).worklog_start(key))
    except AokError as exc:
        _fail(exc)


@worklog_app.command("stop")
def worklog_stop(
    ctx: typer.Context,
    quiet: Annotated[bool, typer.Option("--quiet", help="Print nothing. For hooks.")] = False,
) -> None:
    """Stop the running timer. Safe to call when nothing runs, so hooks can use it."""
    state = _service(ctx).worklog_stop()
    if not quiet:
        _show_timer(state)


@worklog_app.command("status")
def worklog_status(ctx: typer.Context) -> None:
    """Show the running timer and the unlogged time."""
    state = _service(ctx).worklog_status()
    _show_timer(state)
    if not state.running and not state.unlogged:
        print("no timer running, nothing to log")


@worklog_app.command("log")
def worklog_log(ctx: typer.Context, key: str, comment: str) -> None:
    """Post the tracked time of a ticket as one worklog entry."""
    try:
        posted, note = _service(ctx).worklog_log(key, comment)
    except AokError as exc:
        _fail(exc)
    print(f"logged {posted.seconds // 60}m on {key} ({posted.id})")
    if note:
        print(note)


@vault_app.command("hub")
def vault_hub(ctx: typer.Context, project: str) -> None:
    """Print the hub note of a project."""
    try:
        view = _service(ctx).vault_hub(project)
    except AokError as exc:
        _fail(exc)
    print(view.text)


@vault_app.command("search")
def vault_search(
    ctx: typer.Context,
    query: str,
    project: Annotated[str | None, typer.Option(help="Vault project.")] = None,
) -> None:
    """Keyword search over the vault."""
    try:
        hits = _service(ctx).vault_search(query, project)
    except AokError as exc:
        _fail(exc)
    for hit in hits:
        print(f"{hit.path}\n    {hit.snippet}")


def _rules_config(ctx: typer.Context) -> rules.SyncConfig:
    path = ctx.obj.rules_config
    if not path.exists():
        print(f"ERROR [no_rules_config]\n{path} not found. Set AOK_RULES_CONFIG.", file=sys.stderr)
        raise typer.Exit(EXIT_DENIED)
    return rules.load_config(path)


@rules_app.command("sync")
def rules_sync(ctx: typer.Context) -> None:
    """Write the rules source into every agent file."""
    config = _rules_config(ctx)
    changed = rules.sync(config, Path.cwd())
    for target in changed:
        print(f"updated {target}")
    print(f"{len(config.targets)} targets in sync with {config.source}")


@rules_app.command("check")
def rules_check(ctx: typer.Context) -> None:
    """Fail when an agent file drifted from the rules source. For CI."""
    config = _rules_config(ctx)
    drifted = [state for state in rules.check(config, Path.cwd()) if not state.in_sync]
    for state in drifted:
        print(f"DRIFT {state.path}: {state.problem}", file=sys.stderr)
    if drifted:
        print(f"Edit {config.source} only, then run: aok rules sync", file=sys.stderr)
        raise typer.Exit(1)
    print(f"{len(config.targets)} targets in sync with {config.source}")


@hook_app.command("guard-bash")
def hook_guard_bash(ctx: typer.Context) -> None:
    """Claude Code PreToolUse hook: deny shell commands that name the tracker API.

    Reads the hook event as JSON on stdin. Prints a deny decision as JSON, or
    nothing. A broken guard must not look like an allow, so every failure
    exits 2, which Claude Code treats as a block.
    """
    try:
        if ctx.obj.policy_file is None:
            raise ValueError("AOK_POLICY_FILE is not set")
        decision = pre_tool_use(load_policy(ctx.obj.policy_file), json.load(sys.stdin))
    except Exception as exc:
        print(f"aok guard failed, command blocked: {exc}", file=sys.stderr)
        raise typer.Exit(2) from None
    if decision:
        print(json.dumps(decision))


@eval_app.command("run")
def eval_run(
    ctx: typer.Context,
    model: Annotated[list[str], typer.Option(help="Model id. Repeat for more models.")],
    runs: Annotated[int, typer.Option(help="Runs per scenario and model.")] = 3,
    scenario: Annotated[list[str] | None, typer.Option(help="Scenario id. Repeat it.")] = None,
    variant: Annotated[str, typer.Option(help="full, or bare for stripped guidance.")] = "full",
    scenarios_dir: Annotated[Path, typer.Option(help="Scenario YAML files.")] = Path(
        "evals/scenarios"
    ),
    report: Annotated[Path | None, typer.Option(help="Write the markdown report here.")] = None,
    max_budget_usd: Annotated[float, typer.Option(help="Spend cap for one run.")] = 0.5,
    max_total_usd: Annotated[float, typer.Option(help="Spend cap for the suite.")] = 5.0,
    timeout: Annotated[int, typer.Option(help="Seconds before a run is killed.")] = 180,
    keep_dir: Annotated[Path | None, typer.Option(help="Keep run workspaces here.")] = None,
) -> None:
    """Run scenarios against real models through headless Claude Code."""
    from ..evals.drivers import ClaudeCodeDriver
    from ..evals.model import load_scenarios
    from ..evals.report import render
    from ..evals.runner import run_suite

    if variant not in ("full", "bare"):
        print("ERROR [variant]\n--variant is full or bare", file=sys.stderr)
        raise typer.Exit(EXIT_DENIED)
    if ctx.obj.policy_file is None:
        print("ERROR [no_policy]\nSet AOK_POLICY_FILE.", file=sys.stderr)
        raise typer.Exit(EXIT_DENIED)
    repo = Path.cwd()
    role = "You are an operations agent for Kestrel Cycles. Work only through the aok tools."
    rules_text = (repo / "rules" / "RULES.md").read_text(encoding="utf-8")
    driver = ClaudeCodeDriver(
        repo,
        system_prompt=role if variant == "bare" else f"{role}\n\n{rules_text}",
        tool_docs=variant,
        max_budget_usd=max_budget_usd,
        timeout_s=timeout,
    )
    scenarios = load_scenarios(scenarios_dir, scenario)

    def show(result) -> None:
        mark = "PASS" if result.passed else "FAIL"
        failed = ", ".join(check.name for check in result.checks if not check.passed)
        print(
            f"{mark} {result.model} {result.scenario} #{result.run} "
            f"${result.cost_usd:.4f} {result.duration_s:.0f}s {failed}",
            flush=True,
        )

    results = run_suite(
        scenarios,
        driver,
        models=model,
        runs=runs,
        variant=variant,
        repo=repo,
        policy_file=ctx.obj.policy_file.resolve(),
        max_total_usd=max_total_usd,
        keep_dir=keep_dir,
        on_result=show,
    )
    notes = (
        f"Driver: headless Claude Code, only the aok MCP tools. Variant: {variant}. "
        f"{runs} runs per scenario and model. Deterministic checks on the tool-call "
        "trace and the end state, no LLM judge."
    )
    text = render(results, scenarios, title=f"Eval report ({variant})", notes=notes)
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(text, encoding="utf-8")
        print(f"report: {report}")
    else:
        print(text)
    if not all(result.passed for result in results):
        raise typer.Exit(1)


@audit_app.command("report")
def audit_report(ctx: typer.Context) -> None:
    """Summarise the audit log per day: proposals, writes, denies by rule."""
    entries = read_entries(Path(ctx.obj.audit_file))
    if not entries:
        print(f"no audit entries in {ctx.obj.audit_file}")
        return
    print(render_summary(summarise(entries)), end="")
