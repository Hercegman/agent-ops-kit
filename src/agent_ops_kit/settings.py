"""Runtime settings from environment variables (prefix AOK_) or a .env file."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AOK_", env_file=".env", extra="ignore")

    policy_file: Path | None = None
    seed_file: Path | None = None
    state_dir: Path = Path(".aok")
    audit_file: Path = Path("audit/audit.jsonl")
    actor: str = "agent"
    token_ttl_seconds: int = 300
    tracker: Literal["fake"] = "fake"
    http_host: str = "127.0.0.1"
    http_port: int = 8765
