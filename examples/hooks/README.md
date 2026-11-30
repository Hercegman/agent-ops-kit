# Example Claude Code hooks

A hook is a command Claude Code runs at a fixed point of a session. The
model cannot skip it. Copy the `hooks` block of
[settings.json](settings.json) into `.claude/settings.json` of your project.

| Hook | Runs | Does |
|---|---|---|
| `PreToolUse` on `Bash` | before every shell command | `aok hook guard-bash` denies commands that name a host from `tracker.api_hosts` in the policy, so the policy cannot be bypassed with curl |
| `Stop` | when the agent finishes a turn | `aok worklog stop --quiet` closes a running timer, so a forgotten timer does not turn into a stale chunk |

Notes:

- The guard prints a `permissionDecision: deny` with a reason the model
  reads. If the guard itself fails it exits 2, which also blocks: a broken
  guard never allows.
- The guard matches host names in the command text. It is a seat belt for
  an honest agent, not a sandbox. Real isolation is: the agent has no
  tracker token at all, only the MCP server does.
- The Stop hook prints nothing and never blocks the stop.
