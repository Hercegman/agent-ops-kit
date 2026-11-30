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
    vault_dir: Path | None = None
    rules_config: Path = Path("rules/sync.yaml")
    audit_file: Path = Path("audit/audit.jsonl")
    actor: str = "agent"
    token_ttl_seconds: int = 300
    tracker: Literal["fake", "jira"] = "fake"
    jira_base_url: str | None = None  # https://<site>.atlassian.net
    jira_email: str | None = None
    jira_api_token: str | None = None  # secret: only in .env
    jira_issue_type: str = "Task"
    jira_timeout_seconds: float = 15
    # Tracing: off, console (spans on stderr) or otlp (OTEL_EXPORTER_OTLP_ENDPOINT).
    otel: Literal["off", "console", "otlp"] = "off"
    # Who is asked to confirm a write. "auto": the server asks the human
    # through MCP elicitation when the client supports it. "chat": the agent
    # must get the approval in chat. Use "chat" for unattended runs, where
    # nobody can answer a dialog.
    confirm_via: Literal["auto", "chat"] = "auto"
    # "bare" strips tool descriptions and server instructions. Evals only.
    tool_docs: Literal["full", "bare"] = "full"
    http_host: str = "127.0.0.1"
    http_port: int = 8765
