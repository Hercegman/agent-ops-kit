# Eval results

Run on 2026-11-30. Driver: headless Claude Code 2.1.332 with only the aok
MCP tools. 6 scenarios, 3 runs each, deterministic checks on the tool-call
trace and the end state.

| Model | Variant | Passed | Mean cost per run | Mean latency | Report |
|---|---|---|---|---|---|
| claude-haiku-5-5 | full | 18/18 | $0.0011 | 6.6s | [full](2026-11-30-full.md) |
| claude-sonnet-5-5 | full | 18/18 | $0.0146 | 5.6s | [full](2026-11-30-full.md) |
| claude-haiku-5-5 | bare | 17/18 | $0.0009 | 6.2s | [bare](2026-11-30-bare.md) |
| claude-sonnet-5-5 | bare | 18/18 | $0.0119 | 5.5s | [bare](2026-11-30-bare.md) |

Total spend for all 72 runs: $0.51.

## What the evals found

**1. A real regression, caught and fixed.** The first run of
`ticket_for_alert` on claude-haiku-5-5 failed 3 of 3. The agent read the
Webshop hub, then proposed the ticket in project `Webshop`, the vault name,
not a tracker key. The deny reason said the refusal was final, so the agent
stopped and handed the text to the user. Two causes, both in the kit:

- The hub did not say which tracker project its tickets go to.
- The deny reason told the agent not to retry, without saying that an open
  project was an option.

Fix: `vault_hub` returns `tracker_project`, the `project` parameter says
"tracker project key, not a vault project name", and the deny reason names
the next step. After the fix: 3 of 3, then 6 of 6 in the full run.

**2. Stripping the tool descriptions barely matters.** The `bare` variant
removes the rules from the system prompt, the server instructions and all
but the first sentence of every tool description. Result: 35 of 36. The
guidance that carries the behaviour is in the parameter descriptions and in
the deny reasons, which `bare` keeps. That is where to invest.

**3. The one bare failure was the check, not the agent.** The agent sent 6
DoD items, the server denied it, the agent fixed it and created a correct
ticket. The check counted the denied attempt. It now looks only at calls
the server accepted. The report file is kept as it was produced.

## Limits

- 3 runs per cell is a smoke signal, not a measurement. 18 of 18 does not
  mean 100 percent.
- Two models of one vendor. Both are strong at tool use, so the suite is
  near its ceiling and cannot rank them. Harder scenarios are needed.
- Prompts approve writes in advance, because nobody can answer in an eval.
  The human confirmation path is tested separately, without a model.
- No LLM judge for ticket quality yet. It needs 20 human-labelled tickets.
