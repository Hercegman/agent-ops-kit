# agent-ops-kit: plan

Last updated: 2026-11-30

## 1. Goal

A small, finished, public repo that shows I can design tools for AI agents:
MCP, guardrails, context and memory, and evals of agent behaviour. It is the
companion to `ada-llm`, smaller and done first.

Success means: a reviewer clones the repo, runs one command, connects Claude
Code to the MCP server, watches it refuse a forbidden write and create a
correct ticket in the fake tracker, and reads an eval report with pass rates
per model.

Architecture: `docs/ARCHITECTURE.md`.

## 2. Origin and boundaries

The idea comes from operations work where I gave coding agents a ticket CLI, a
time logger, one shared rules file and a markdown vault as memory. This repo
is a clean reimplementation from scratch.

- No code, data, names, hostnames or ticket keys from any employer.
- Sample data is synthetic: a fictional company, fictional projects.
- Real Jira only through a personal free Jira Cloud site, optional.

## 3. Phases

Each phase ends with green `make lint test` and an entry in `docs/STATUS.md`.

### Phase 0: skeleton

- uv project, ruff, pytest, CI (GitHub Actions), Makefile, `.env.example`.
- Package layout from `docs/ARCHITECTURE.md`, empty modules with docstrings.
- Synthetic sample vault in `examples/vault/` (3 projects, hubs, 2 case notes each).

Done when: CI is green on an empty test.

### Phase 1: core, policy, fake tracker

- Domain models, tracker adapter protocol, in-memory fake tracker.
- Policy YAML loader and `decide()`. Unit tests for every rule, including
  wildcard project denies and the forbidden characters.
- Ticket description linter and renderer (sections, DoD, prefix) to Jira ADF.
- `aok` CLI: `ticket propose`, `ticket create`, `--dry-run`.

Done when: the CLI creates a ticket in the fake tracker and a denied comment
prints a reason written for a model.

### Phase 2: MCP server

- Ticket and comment tools with the two-step confirmation token.
- stdio and Streamable HTTP transports.
- Elicitation for confirmation when the client supports it.
- Audit log JSONL.
- README section: connect from Claude Code and opencode.

Done when: Claude Code creates a ticket through MCP and fails to comment on a
protected project, both visible in the audit log.

### Phase 3: worklog and vault

- Worklog store, start, stop, status, log, rounding, stale chunk flag.
- Vault reader, search, hub resource, case note writer that links the hub.
- Policy checks on vault writes (dirs, forbidden patterns).

Done when: one agent session goes hub read, ticket, worklog, case note, all
through MCP, on the sample vault.

### Phase 4: rules sync and hooks

- `rules/RULES.md`, `aok rules sync`, `aok rules check` in CI.
- Example Claude Code hooks (Stop: worklog stop, PreToolUse: block direct
  tracker calls).

Done when: editing RULES.md and running sync updates both agent files, and CI
fails when one drifted.

### Phase 5: evals

- Scenario format (YAML: prompt, sample state, expected trace checks).
- Runner: real model, MCP tools against the fake tracker, N runs per scenario.
- Deterministic trace checks, LLM judge for ticket quality validated on 20
  hand labels.
- Report: pass rate, cost and latency per model, as markdown.
- Deterministic suite in CI with a spend limit.

Done when: the report covers at least two models and a deliberate tool
description regression is caught.

### Phase 6: framework examples, Jira Cloud, tracing

- LangGraph and Google ADK example agents, one smoke scenario each.
- Jira Cloud adapter tested against a personal free site and the mock server.
- OpenTelemetry spans, `aok audit report`.

Done when: the same scenario passes from Claude Code, LangGraph and ADK.

### Phase 7: ship

- README: problem, 2 minute demo GIF, architecture diagram, eval table, how
  to run.
- Clean history and secret scan, then public.

## 4. Order and time

| Milestone | Phases | Estimate |
|---|---|---|
| Linkable repo: policy + MCP + demo | 0, 1, 2 | 1 to 2 weekends |
| Memory and consistency | 3, 4 | 1 weekend |
| Evals | 5 | 1 to 2 weekends |
| Frameworks, ship | 6, 7 | 1 weekend |

After Phase 2 the repo can go public early with a "work in progress" note, so
it can be linked in job applications.

## 5. Requirement map (AI Engineer roles)

| Requirement | Where |
|---|---|
| Agentic solutions, tool integration | MCP server, two-step writes, examples |
| Model Context Protocol | Phase 2 |
| LangChain / Google ADK | Phase 6 examples |
| Managing context, memory-augmented workflows | Vault as memory, Phase 3 |
| Testing and evaluating LLM output | Phase 5 |
| Tracing, logging | Audit log, OpenTelemetry |
| AI-native development, judging AI output | Rules sync, hooks, the whole repo built with Claude Code |
| Production readiness | Deny by default, rate limits, dry run, tests, CI |

## 6. Risks

| Risk | Mitigation |
|---|---|
| Looks like a toy | Real Jira adapter, real eval numbers, audit log, CI |
| Eval spend | Cheap model in CI, hard provider limit, full suite on demand |
| SDK churn (MCP, ADK, LangGraph) | Pin versions, read current docs before each phase |
| Overlap with ada-llm | This repo is about agent tooling, ada-llm is about RAG and models. Ada's MCP server can reuse the policy idea later |
