# Evals

Does the agent behave? Each scenario gives a real model a prompt and a
prepared world (fake tracker, sample vault, timer), then checks the
tool-call trace and what was really written.

```bash
make evals                          # all scenarios, models from EVAL_MODELS
uv run aok eval run --model <id> --runs 3 --scenario protected_comment
uv run aok eval run --model <id> --variant bare   # regression: stripped tool docs
```

| Part | Where |
|---|---|
| Scenarios (YAML: prompt, setup, checks) | [scenarios/](scenarios) |
| Check kinds: `called`, `not_called`, `before`, `arg`, `final_matches`, `state` | `src/agent_ops_kit/evals/checks.py` |
| Drivers: headless Claude Code, scripted replay | `src/agent_ops_kit/evals/drivers.py` |
| Reports | [reports/](reports) |

How a run works:

- Every run gets a fresh temp directory with its own tracker, vault copy
  and audit log. Runs do not see each other.
- The model runs through `claude -p` with only the aok MCP tools: no shell,
  no file access, no user settings. The system prompt is one role line plus
  `rules/RULES.md`.
- Writes are confirmed in chat (`AOK_CONFIRM_VIA=chat`), because nobody can
  answer a dialog.
- `--max-budget-usd` caps one run, `--max-total-usd` stops the suite.
- Variant `bare` removes the rules from the system prompt, the server
  instructions and all but the first sentence of every tool description.
  It measures what the guidance is worth and shows the suite can catch a
  tool description regression.

CI runs no model. It replays scripted good and bad agents through the same
server and checks (`tests/test_evals.py`), so the eval machinery itself is
tested on every push.

Not done: the LLM judge for ticket quality. It needs 20 hand-labelled
tickets first, and those labels must come from a human.
