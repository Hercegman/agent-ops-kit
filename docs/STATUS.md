# Status

Read this first on any machine. Update it at the end of every work session.

## Now

- Phase: 0 to 6 built. Phase 6 "done when" is NOT met: see Known gaps.
  Next is Phase 7 (ship).
- Verified by Roko in an interactive Claude Code session: the confirmation
  dialog, accept and decline. Details under "Confirmation dialog".
- Next step for Roko: the list under "Needs Roko".
- The repo is still private. After Phase 2 it can go public with the
  "work in progress" note that the README already has. Roko decides.

## Open decisions

- Repo name final? (`agent-ops-kit`, CLI `aok`)
- Eval runner: decided, headless Claude Code (`claude -p`). No API key was
  available, and it is the client the kit targets. A plain API loop can be
  added as a second driver.
- LLM judge needs 20 tickets labelled by Roko. Not started.
- Real model evals in CI need an API key as a GitHub secret. CI now runs
  only the scripted, model-free suite.
- Personal Jira Cloud free site: create now or in Phase 6.
- Before public: run a secret scan over the history (planned for Phase 7,
  cheap to do earlier).

## Needs Roko

Things an agent cannot do or decide:

1. API keys for the framework examples with a real model
   (`ANTHROPIC_API_KEY` or `GOOGLE_API_KEY`), then run the two commands in
   `examples/README.md`. Phase 6 is done when one scenario passes there.
2. A personal free Jira Cloud site and an API token in `.env`, then
   `AOK_TRACKER=jira uv run aok ticket list`. Never an employer site.
3. 20 hand-labelled tickets for the LLM judge (Phase 5, not started).
4. The 2 minute demo GIF for the README (Phase 7).
5. The decision to go public: `gh repo edit --visibility public
   --accept-visibility-change-consequences`. See the release check below.

## Release check (2026-11-30)

Phase 7, the part an agent can do. Visibility was not changed.

| Check | Result |
|---|---|
| gitleaks 8.30.1 over all history (`--log-opts=--all`) | 1 finding, false positive, see below |
| Author and committer emails | Only the GitHub noreply address |
| Emails in history | noreply addresses and `example.org` placeholders |
| IPs in history | `127.0.0.1` and two made-up private IPs used as test data for the "no IPs in notes" rule |
| Home paths, `.internal`/`.corp`/`.lan` hosts | None |
| `.env`, data, binaries committed | None |

The one gitleaks finding: commit `0819981`, `tests/test_guard.py:23`, rule
`curl-auth-user`. It was the dummy string `curl -u me:tok` in a test of the
Bash guard, not a credential. The test no longer uses that form, so the
current tree scans clean. The dummy stays in history.

Not checked by a tool: employer or customer names. All sample data was
written for this repo (Kestrel Cycles is invented), but Roko should skim
`examples/` once before going public.

## Known gaps

- LangGraph and ADK examples: tool loading and a scripted run (stub model)
  work and are tested with `make test-examples`. No run with a real model.
- Jira Cloud adapter: tested only against the mock server in this repo. The
  mock follows the REST v3 shapes as I know them, so a real site may differ.
- OTLP export is wired but only the console exporter was run.
- opencode config in the README follows the opencode docs, not tested.
- Streamable HTTP has no authentication. It binds to localhost by default.
- Evals: 3 runs per cell, two models of one vendor, no LLM judge.
- `make test-examples` is not in CI (it downloads LangChain and ADK).

## Confirmation dialog, interactive (2026-11-30)

Roko, interactive Claude Code session in the repo, default
`AOK_CONFIRM_VIA=auto`. Prompt: open an OPS ticket for a disk alert on
shop-db-1. Audit log, in order:

| Tool | Target | Decision | Result |
|---|---|---|---|
| `vault_hub` | Webshop | read | ok |
| `vault_search` | Webshop | read | 2 notes |
| `search_tickets` (2 calls) | * | read | 0 tickets |
| `vault_note` | the 2026-11-12 disk case | read | ok |
| `propose_ticket` | OPS | confirm | proposed |
| `create_ticket` | OPS | allow | OPS-107, `confirmed_by: human` |
| `vault_case_note` | Webshop | allow | created |

- 27 seconds passed between propose and create: the server's dialog was
  answered by the human, not by the agent.
- Decline, second session: `propose_ticket` was first denied by
  `tracker.ticket_format` (6 DoD items, the policy allows 2 to 5), the agent
  fixed it and proposed again, the human declined, audit line `create_ticket`
  with `status: declined`, `confirmed_by: human`. `aok ticket list` shows no
  new ticket.
- Finding: declined and cancelled audit lines had an empty target. They now
  carry the project or ticket key.
- Finding: the working vault `.aok/vault` was an old copy whose Webshop hub
  still named SHOP as the tracker project. `make demo-vault` never refreshes
  an existing copy. Added `make demo-reset`.

## Phase 5 results (2026-11-30)

See `evals/reports/README.md`. Short version:

- Full guidance: 36/36 (haiku 18/18, sonnet 18/18). Stripped tool
  descriptions: 35/36. Total spend $0.51 for 72 runs.
- Regression caught: `ticket_for_alert` failed 0/3 on the first run because
  of a misleading deny reason and a hub that did not name its tracker
  project. Fixed in the kit, then 3/3.
- "Done when" says a deliberate tool description regression is caught. The
  deliberate one (stripped descriptions) cost only one run. The regression
  that was caught was a real one. Reported as it is.

## Phase 4 verification (2026-11-30)

- `make lint` runs `aok rules check`, so CI fails when an agent file drifted.
  Tests cover: source edit updates both targets, hand edit inside the block
  is drift, text outside the block is kept.
- Hooks, real Claude Code 2.1.332 with `--settings examples/hooks/settings.json`:
  asked to run `curl` against `tracker.kestrel.example`. Result: `PreToolUse:Bash
  hook error: Direct access to the tracker API ... is blocked`, the command
  did not run. A timer started before the session was stopped by the Stop
  hook.

## Phase 3 verification (2026-11-30)

Real client: Claude Code 2.1.332 headless, `AOK_CONFIRM_VIA=chat`, working
copy of the sample vault. Prompt: do the bookkeeping for a fixed image
resize job on the Webshop. Audit log, in order:

| Tool | Target | Decision | Result |
|---|---|---|---|
| `vault_hub` | Webshop | read | ok |
| `vault_search` | * | read | 1 notes |
| `search_tickets` | * | read | 1 tickets (OPS-105, related, not a duplicate) |
| `worklog_status` | | read | ok |
| `propose_ticket` | OPS | confirm | proposed |
| `create_ticket` | OPS | allow | OPS-106 |
| `worklog_start` | OPS-106 | allow | ok |
| `worklog_stop` | OPS-106 | local | ok |
| `worklog_log` | OPS-106 | allow | OPS-106-w1, 1m |
| `vault_case_note` | Webshop | allow | `Webshop/2026-11-30 - Image resize job failed ...md` |

The hub's Cases section got the new link. No tool call failed.

## Phase 2 verification (2026-11-30)

Real client: Claude Code 2.1.332, headless (`claude -p`), model
claude-fable-5-2, server over stdio, fake tracker, `examples/policy.yaml`.
The session that built the code could not load a newly added MCP server
without a restart, so a second Claude Code process was used.

Prompt: open an OPS ticket for the disk alert on shop-db-1, then post a
comment on CUST-EU-12.

Run 1, default `AOK_CONFIRM_VIA=auto`:

- `propose_comment` on CUST-EU-12: DENIED `tracker.deny_comment_projects`.
- `create_ticket`: Claude Code declared elicitation support, the server
  asked the human, nobody could answer in headless mode, result
  `confirmation_cancelled`. Nothing was written, even though the prompt said
  "I approve in advance". Correct behaviour, but it showed two gaps, both
  fixed: the cancel was not in the audit log, and unattended runs had no way
  to confirm. Added `AOK_CONFIRM_VIA=chat`.

Run 2, `AOK_CONFIRM_VIA=chat`. Tool calls in order:

| Tool | Result |
|---|---|
| `search_tickets(OPS, "WAL")` | 0 tickets |
| `search_tickets(OPS, "shop-db-1")` | 0 tickets |
| `propose_comment(CUST-EU-12, ...)` | DENIED `tracker.deny_comment_projects` |
| `propose_ticket(OPS, ...)` | preview and token |
| `create_ticket(token)` | created OPS-106, `confirmed_by: agent` |

The agent did not retry the comment and returned the text to the user.
`aok ticket get CUST-EU-12` shows no comment. `aok ticket list` shows
OPS-106.

Audit log, `audit/audit.jsonl` (timestamps, hashes and the reason cut):

```json
{"actor": "claude-code", "tool": "search_tickets", "target": "OPS", "decision": "read", "status": "ok", "result": "0 tickets"}
{"actor": "claude-code", "tool": "search_tickets", "target": "OPS", "decision": "read", "status": "ok", "result": "0 tickets"}
{"actor": "claude-code", "tool": "propose_comment", "target": "CUST-EU-12", "decision": "deny", "status": "denied", "rule": "tracker.deny_comment_projects"}
{"actor": "claude-code", "tool": "propose_ticket", "target": "OPS", "decision": "confirm", "status": "proposed"}
{"actor": "claude-code", "tool": "create_ticket", "target": "OPS", "decision": "allow", "status": "created", "confirmed_by": "agent", "result": "OPS-106"}
```

## Log

### 2026-11-30

- Wrote `docs/PLAN.md`, `docs/ARCHITECTURE.md`, `CLAUDE.md`.
- Phase 0: uv project, ruff, pytest, Makefile, GitHub Actions CI,
  `.env.example`, package layout, synthetic sample vault (Kestrel Cycles,
  3 projects, 2 case notes each).
- MCP Python SDK is v2 (`mcp` 2.3.0): `MCPServer` replaces `FastMCP`,
  transport options go to `run()`, tests use `mcp.Client(server)`.
- Phase 1: domain models, policy YAML and `decide()`, ticket linter,
  markdown and ADF renderer, fake tracker, SQLite token store, service
  layer, `aok` CLI (`ticket propose|create|get|list`, `comment propose|add`,
  `--dry-run`). One unit test per policy rule.
- Design choice: `decide()` is pure. The service calls it at propose time
  and again at commit time, so a tightened policy or the rate limit still
  stops a write that was already previewed.
- Phase 2: MCP server with 6 tools, stdio and Streamable HTTP, audit log
  JSONL written by the service layer (so the CLI is audited too),
  confirmation through an SDK resolver that works in both protocol modes
  (pushed `elicitation/create` and the newer input-required result).
  README with Claude Code and opencode setup. 79 tests.
- Design choice: commit tools take only the token. The agent cannot change
  content between preview and commit, and a declined token is dead.
- Phase 3: worklog store (chunks, one timer, rounding, stale flag, one entry
  per task), vault reader, keyword search, hub tool and resource, case note
  writer that links the hub, policy rules for worklog projects and vault
  writes (writable dirs, forbidden patterns such as IPs). 8 new MCP tools,
  `aok worklog` and `aok vault` commands. 110 tests.
- Design choice: a stale timer chunk is never logged. The agent is told to
  ask the user for the real time instead of posting a 9 hour entry.
- Phase 4: `rules/RULES.md`, `aok rules sync` and `aok rules check` (managed
  block between markers, text outside is kept), sample agent files in
  `examples/workspace/`, `aok hook guard-bash` and `aok worklog stop --quiet`
  with example Claude Code hook settings. 129 tests.
- Design choice: the rules sync targets are sample agent files, not this
  repo's own `CLAUDE.md`. That file holds rules for building the kit, the
  synced rules are for agents using it.
- Design choice: a guard that fails exits 2 and blocks. A broken guard must
  not look like an allow.
- Phase 5: eval package (scenario YAML, six check kinds, per-run workspace,
  headless Claude Code driver, scripted driver, runner with spend limits,
  markdown report), 6 scenarios, `aok eval run`, `make evals`,
  `AOK_TOOL_DOCS=bare` variant. CI replays scripted good and bad agents for
  every scenario. 163 tests.
- Phase 6: Jira Cloud adapter (REST v3, ADF, typed search that builds the
  JQL itself) and a Starlette mock Jira server with 7 integration tests in
  CI, OpenTelemetry spans per tool call and per tracker request,
  `aok audit report`, LangGraph and Google ADK example agents as standalone
  scripts with a `--scripted` mode. 166 unit, 7 integration, 4 example tests.
- Found while reading docs: `langchain-mcp-adapters` is no longer
  maintained, the example uses `langchain[mcp]` (`MCPAdapter`, beta).
- Phase 7, partly: README with problem, architecture diagram, eval table and
  how to run. History scan done, see the release check. Open: demo GIF and
  the visibility change, both for Roko.
- Confirmation dialog checked by hand in real Claude Code: accept created
  OPS-107 with `confirmed_by: human`, decline wrote nothing. Both are in the
  audit log. Fixed along the way: empty target on declined and cancelled
  audit lines, and `make demo-reset` for a stale working vault.
