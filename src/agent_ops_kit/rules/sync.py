"""Rules sync: copy rules/RULES.md into a managed block of each agent file.

Agents read different files (CLAUDE.md, AGENTS.md). Two hand-edited copies
drift, and then two agents behave differently. Here a human edits one
source, and everything between the two markers in each target is generated.
Text outside the markers belongs to the target and is kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

BEGIN = "<!-- aok:rules:begin -->"
END = "<!-- aok:rules:end -->"


class SyncConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Path
    targets: list[Path]


@dataclass(frozen=True)
class TargetState:
    path: Path
    in_sync: bool
    problem: str = ""


def load_config(path: Path) -> SyncConfig:
    return SyncConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def render_block(source_name: str, rules: str) -> str:
    return (
        f"{BEGIN}\n"
        f"<!-- Generated from {source_name} by `aok rules sync`. Do not edit this block. -->\n\n"
        f"{rules.strip()}\n\n"
        f"{END}"
    )


def _split(text: str) -> tuple[str, str, str] | None:
    """Return (before, block, after), or None when the target has no block."""
    start = text.find(BEGIN)
    end = text.find(END)
    if start == -1 or end == -1 or end < start:
        return None
    end += len(END)
    return text[:start], text[start:end], text[end:]


def merged(existing: str | None, block: str) -> str:
    if existing is None or not existing.strip():
        return block + "\n"
    parts = _split(existing)
    if parts is None:
        return existing.rstrip("\n") + "\n\n" + block + "\n"
    before, _, after = parts
    return before + block + after


def check(config: SyncConfig, root: Path) -> list[TargetState]:
    source = root / config.source
    block = render_block(config.source.as_posix(), source.read_text(encoding="utf-8"))
    states = []
    for target in config.targets:
        file = root / target
        if not file.exists():
            states.append(TargetState(target, False, "missing"))
            continue
        parts = _split(file.read_text(encoding="utf-8"))
        if parts is None:
            states.append(TargetState(target, False, "has no rules block"))
        elif parts[1] != block:
            states.append(TargetState(target, False, "differs from the source"))
        else:
            states.append(TargetState(target, True))
    return states


def sync(config: SyncConfig, root: Path) -> list[Path]:
    """Write the block into every target. Returns the targets that changed."""
    source = root / config.source
    block = render_block(config.source.as_posix(), source.read_text(encoding="utf-8"))
    changed = []
    for target in config.targets:
        file = root / target
        existing = file.read_text(encoding="utf-8") if file.exists() else None
        new = merged(existing, block)
        if new != existing:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(new, encoding="utf-8")
            changed.append(target)
    return changed
