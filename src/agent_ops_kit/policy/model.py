"""Policy file schema. Everything defaults to the most restrictive value."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

KNOWN_SECTIONS = ("Context", "Scope")


class _Strict(BaseModel):
    # A typo in a policy key must fail loudly, not silently disable a rule.
    model_config = ConfigDict(extra="forbid")


class DodItems(_Strict):
    min: int = 1
    max: int = 10


class TrackerPolicy(_Strict):
    write_projects: list[str] = Field(default_factory=list)
    comment_projects: list[str] = Field(default_factory=list)
    deny_comment_projects: list[str] = Field(default_factory=list)
    summary_prefix: Literal["required", "none"] = "required"
    required_sections: list[str] = Field(default_factory=lambda: list(KNOWN_SECTIONS))
    dod_items: DodItems = Field(default_factory=DodItems)
    max_title_chars: int = 80
    max_creates_per_hour: int = 10
    # Hosts of the tracker API. The Bash guard hook blocks shell commands that name one.
    api_hosts: list[str] = Field(default_factory=list)

    @field_validator("required_sections")
    @classmethod
    def _known_sections(cls, value: list[str]) -> list[str]:
        unknown = [name for name in value if name not in KNOWN_SECTIONS]
        if unknown:
            raise ValueError(f"unknown sections {unknown}, known: {list(KNOWN_SECTIONS)}")
        return value


class WritesPolicy(_Strict):
    mode: Literal["confirm", "allow", "dry_run"] = "confirm"


class WorklogPolicy(_Strict):
    projects: list[str] = Field(default_factory=list)  # time may be logged only here
    round_to_minutes: int = 1
    max_open_chunk_hours: float = 4


class VaultPolicy(_Strict):
    writable_dirs: list[str] = Field(default_factory=list)
    forbidden_patterns: list[str] = Field(default_factory=list)


class TextPolicy(_Strict):
    forbid_chars: list[str] = Field(default_factory=list)


class Policy(_Strict):
    tracker: TrackerPolicy = Field(default_factory=TrackerPolicy)
    writes: WritesPolicy = Field(default_factory=WritesPolicy)
    worklog: WorklogPolicy = Field(default_factory=WorklogPolicy)
    vault: VaultPolicy = Field(default_factory=VaultPolicy)
    text: TextPolicy = Field(default_factory=TextPolicy)


def load_policy(path: str | Path) -> Policy:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Policy.model_validate(data)
