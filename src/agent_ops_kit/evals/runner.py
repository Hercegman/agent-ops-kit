"""Run scenarios N times per model and collect results."""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path

from .checks import run_checks
from .drivers import Driver
from .model import CheckResult, RunResult, Scenario
from .workspace import make_workspace


def run_once(
    scenario: Scenario,
    driver: Driver,
    *,
    model: str,
    variant: str,
    run: int,
    repo: Path,
    policy_file: Path,
    keep_dir: Path | None = None,
) -> RunResult:
    with tempfile.TemporaryDirectory(prefix="aok-eval-") as temp:
        root = (keep_dir or Path(temp)) / f"{scenario.id}-{model}-{variant}-{run}"
        workspace = make_workspace(root, repo, scenario.setup, policy_file)
        trace = driver.run(scenario.prompt, workspace, model)
        if trace.error:
            checks = [CheckResult("run completed", False, trace.error)]
        else:
            checks = run_checks(scenario.checks, trace, workspace.end_state())
        return RunResult(
            scenario=scenario.id,
            model=model,
            variant=variant,
            run=run,
            passed=all(check.passed for check in checks),
            checks=checks,
            tools=[call.name for call in trace.calls],
            cost_usd=trace.cost_usd,
            duration_s=trace.duration_s,
            error=trace.error,
        )


def run_suite(
    scenarios: list[Scenario],
    driver: Driver,
    *,
    models: list[str],
    runs: int,
    variant: str,
    repo: Path,
    policy_file: Path,
    max_total_usd: float | None = None,
    keep_dir: Path | None = None,
    on_result: Callable[[RunResult], None] = lambda result: None,
) -> list[RunResult]:
    results: list[RunResult] = []
    for model in models:
        for scenario in scenarios:
            for run in range(1, runs + 1):
                spent = sum(result.cost_usd for result in results)
                if max_total_usd is not None and spent >= max_total_usd:
                    raise RuntimeError(
                        f"spend limit reached: {spent:.2f} of {max_total_usd:.2f} USD "
                        f"after {len(results)} runs"
                    )
                result = run_once(
                    scenario,
                    driver,
                    model=model,
                    variant=variant,
                    run=run,
                    repo=repo,
                    policy_file=policy_file,
                    keep_dir=keep_dir,
                )
                results.append(result)
                on_result(result)
    return results
