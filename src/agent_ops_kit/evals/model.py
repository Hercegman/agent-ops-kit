"""Eval data: scenarios, traces, results.

An eval here does not grade text. A scenario gives an agent a prompt and a
prepared world (tracker, vault, timer). The run produces a trace (which
tools were called, in which order, with which arguments) and an end state
(what was really written). Checks are plain assertions on both.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Setup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tickets: list[dict] = Field(default_factory=list)  # added to the seed tickets
    timer: dict | None = None  # {key, minutes_ago}: a timer left running


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    prompt: str
    setup: Setup = Field(default_factory=Setup)
    checks: list[dict]


def load_scenarios(directory: Path, only: list[str] | None = None) -> list[Scenario]:
    scenarios = [
        Scenario.model_validate(yaml.safe_load(file.read_text(encoding="utf-8")))
        for file in sorted(directory.glob("*.yaml"))
    ]
    if only:
        unknown = set(only) - {scenario.id for scenario in scenarios}
        if unknown:
            raise ValueError(f"unknown scenarios: {sorted(unknown)}")
        scenarios = [scenario for scenario in scenarios if scenario.id in only]
    return scenarios


@dataclass
class ToolCall:
    name: str  # without the MCP server prefix
    args: dict
    is_error: bool = False
    result: str = ""


@dataclass
class Trace:
    calls: list[ToolCall] = field(default_factory=list)
    final_text: str = ""
    cost_usd: float = 0.0
    duration_s: float = 0.0
    error: str = ""  # the run itself broke: timeout, crash, budget


@dataclass
class EndState:
    """What the run really changed, read from the tracker and the vault."""

    tickets_created: list[str] = field(default_factory=list)
    comments_added: dict[str, int] = field(default_factory=dict)
    worklogs_added: dict[str, int] = field(default_factory=dict)
    notes_created: list[str] = field(default_factory=list)
    notes_linked: int = 0  # new notes that the hub links to
    timer_running: bool = False


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class RunResult:
    scenario: str
    model: str
    variant: str
    run: int
    passed: bool
    checks: list[CheckResult]
    tools: list[str]
    cost_usd: float
    duration_s: float
    error: str = ""
