# agent-ops-kit: agent instructions

Loaded by Claude Code. `AGENTS.md` points here so opencode reads the same file.

## What this is

A portfolio project by Roko Grizelj: a policy-enforced MCP server for issue
tracking and time logging, one rules source for many agents, and a markdown
vault as agent memory, with evals of agent behaviour. It exists to show agent
tooling skills for AI Engineer roles.

Roko's background: system engineer on streaming platforms. Strong in Linux,
Docker, Python scripting, CI/CD and operations. Learning: MCP in depth, agent
frameworks (LangGraph, Google ADK), evals. Explain new concepts briefly when
they first appear in the code.

## Start of every session

1. `git pull`
2. Read `docs/STATUS.md`, then the current phase in `docs/PLAN.md`, then the
   relevant part of `docs/ARCHITECTURE.md`.
3. Work only on the current phase unless asked otherwise.

## End of every session

1. Update `docs/STATUS.md`: what was done, the next step, open decisions.
2. Run `make lint test`.
3. Do not commit or push unless Roko asks in that message. He works on two
   laptops, so remind him to push when the session ends with uncommitted work.

## Rules

- Everything in the repo is in English.
- Never use em dashes or en dashes in any text. Use a hyphen, colon or comma.
- Keep documents lean: short sentences, bullets, tables, commands. No filler.
- No hardcoded operational values. Arguments, environment variables (prefix
  `AOK_`), policy YAML.
- Secrets only in `.env` (git ignored). Keep `.env.example` in sync with
  placeholders.
- Never copy code, data, hostnames, IPs, ticket keys or customer names from
  any employer system. Sample data is synthetic: a fictional company.
- Write every file and commit message as if the repo were already public.
- Commits use a personal identity, never an employer email. On a new clone,
  check `git config user.email` before the first commit.
- Before writing MCP, LangGraph, ADK or provider code, read the current
  official docs. These SDKs change fast. Do not rely on memory.
- Every write path goes through the policy engine. No tool may call the
  tracker adapter directly.
- A feature is done when it has a test. From Phase 5 on, agent-facing changes
  (tool names, descriptions, schemas) also need a passing eval run.
- Report results as they are, with the output.

## Layout

```
src/agent_ops_kit/
  core/          domain models, no I/O
  policy/        policy YAML and decide()
  trackers/      adapter protocol, fake, Jira Cloud, mock server
  worklog/       active time store
  vault/         markdown notes, search, hub and case notes
  mcp_server/    MCP tools and resources
  cli/           aok command
rules/RULES.md   single rules source for agents using the kit
evals/           scenarios, runner, judge, reports
examples/        sample vault, policy, LangGraph and ADK agents
tests/           pytest, integration marker for the mock HTTP server
docs/            PLAN, ARCHITECTURE, STATUS
```

## Commands (from Phase 0)

```bash
make setup      # uv sync
make test       # unit tests
make test-int   # integration tests against the mock Jira server
make lint       # ruff check and format check
make fmt        # ruff fix and format
make mcp        # run the MCP server over stdio with the sample config
make evals      # deterministic eval suite (needs an API key)
```

## Related

- `Hercegman/ada-llm`: the RAG and model project. Separate repo.
