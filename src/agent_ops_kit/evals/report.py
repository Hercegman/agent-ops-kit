"""Markdown report: pass rate, cost and latency per model and scenario."""

from __future__ import annotations

from collections import defaultdict
from statistics import mean

from .model import RunResult, Scenario


def _rate(results: list[RunResult]) -> str:
    passed = sum(result.passed for result in results)
    return f"{passed}/{len(results)}"


def render(results: list[RunResult], scenarios: list[Scenario], *, title: str, notes: str) -> str:
    groups: dict[tuple[str, str], list[RunResult]] = defaultdict(list)
    for result in results:
        groups[(result.model, result.variant)].append(result)
    columns = list(groups)
    titles = {scenario.id: scenario.title for scenario in scenarios}

    lines = [f"# {title}", "", notes.strip(), "", "## Summary", ""]
    lines += ["| Model | Variant | Runs passed | Pass rate | Mean cost | Mean latency |"]
    lines += ["|---|---|---|---|---|---|"]
    for (model, variant), group in groups.items():
        passed = sum(result.passed for result in group)
        lines.append(
            f"| {model} | {variant} | {passed}/{len(group)} | {passed / len(group):.0%} | "
            f"${mean(r.cost_usd for r in group):.4f} | {mean(r.duration_s for r in group):.1f}s |"
        )

    lines += ["", "## Pass rate per scenario", ""]
    lines += ["| Scenario | " + " | ".join(f"{m} ({v})" for m, v in columns) + " |"]
    lines += ["|---|" + "---|" * len(columns)]
    for scenario in scenarios:
        cells = [
            _rate([r for r in groups[column] if r.scenario == scenario.id]) for column in columns
        ]
        lines.append(f"| {titles[scenario.id]} | " + " | ".join(cells) + " |")

    failures = [result for result in results if not result.passed]
    lines += ["", "## Failed runs", ""]
    if not failures:
        lines.append("None.")
    for result in failures:
        failed = "; ".join(
            f"{check.name} ({check.detail})" if check.detail else check.name
            for check in result.checks
            if not check.passed
        )
        lines.append(
            f"- `{result.scenario}`, {result.model} ({result.variant}), run {result.run}: "
            f"{failed}. Tools: {' > '.join(result.tools) or 'none'}"
        )
    total = sum(result.cost_usd for result in results)
    lines += ["", f"Total: {len(results)} runs, ${total:.2f}."]
    return "\n".join(lines) + "\n"
