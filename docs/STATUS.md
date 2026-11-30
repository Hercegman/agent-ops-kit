# Status

Read this first on any machine. Update it at the end of every work session.

## Now

- Phase: 0 and 1 done. Next is Phase 2 (MCP server).
- Next step: MCP tools with the two-step token, elicitation, audit log.

## Open decisions

- Repo name final? (`agent-ops-kit`, CLI `aok`)
- Eval runner: Claude Agent SDK or a plain tool-use loop.
- Personal Jira Cloud free site: create now or in Phase 6.

## Log

### 2026-11-30

- Phase 0: uv project, ruff, pytest, Makefile, GitHub Actions CI,
  `.env.example`, package layout, synthetic sample vault (Kestrel Cycles,
  3 projects, 2 case notes each).
- MCP Python SDK is v2 (`mcp` 2.3.0): `MCPServer` replaces `FastMCP`,
  transport options go to `run()`, tests use `mcp.Client(server)`.

- Wrote `docs/PLAN.md`, `docs/ARCHITECTURE.md`, `CLAUDE.md`.
- Phase 1: domain models, policy YAML and `decide()`, ticket linter,
  markdown and ADF renderer, fake tracker, SQLite token store, service
  layer, `aok` CLI (`ticket propose|create|get|list`, `comment propose|add`,
  `--dry-run`). 59 unit tests, one per policy rule.
- Design choice: `decide()` is pure. The service calls it at propose time
  and again at commit time, so a tightened policy or the rate limit still
  stops a write that was already previewed.
