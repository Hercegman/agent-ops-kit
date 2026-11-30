# agent-ops-kit

Guardrails, memory and evals for coding agents doing operations work.

- **Policy-enforced MCP server** for issue tracking and time logging: deny by
  default, two-step writes with confirmation, protected projects, audit log.
- **One rules source** synced to Claude Code, opencode and other agents.
- **Markdown vault as agent memory**: read the project hub before acting,
  write a case note after.
- **Agent behaviour evals**: scenarios run against real models, scored on the
  tool-call trace.

Status: in design. See [docs/PLAN.md](docs/PLAN.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

License: MIT.
