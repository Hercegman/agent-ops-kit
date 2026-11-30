# Status

Read this first on any machine. Update it at the end of every work session.

## Now

- Phase: 0 done. Next is Phase 1 (core, policy, fake tracker).
- Next step: domain models, policy YAML and `decide()`, fake tracker, CLI.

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
