"""Local state in SQLite: confirmation tokens and the create counter.

A confirmation token ties step 2 of a write (commit) to the exact payload
that was previewed in step 1 (propose). It is single use and short lived.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tokens (
    token TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    preview TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    closed_as TEXT
);
CREATE TABLE IF NOT EXISTS creates (created_at TEXT NOT NULL);
"""


@dataclass(frozen=True)
class PendingWrite:
    token: str
    kind: str
    payload: dict
    preview: str
    expires_at: datetime
    closed_as: str | None  # None while open, else "used" or "declined"


class StateStore:
    def __init__(self, path: Path | None = None):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path) if path else ":memory:", check_same_thread=False)
        self._db.executescript(_SCHEMA)

    def issue_token(self, kind: str, payload: dict, preview: str, expires_at: datetime) -> str:
        token = f"tok_{secrets.token_urlsafe(9)}"
        with self._db:
            self._db.execute(
                "INSERT INTO tokens VALUES (?, ?, ?, ?, ?, NULL)",
                (token, kind, json.dumps(payload), preview, expires_at.isoformat()),
            )
        return token

    def get_token(self, token: str) -> PendingWrite | None:
        row = self._db.execute(
            "SELECT token, kind, payload, preview, expires_at, closed_as FROM tokens "
            "WHERE token = ?",
            (token,),
        ).fetchone()
        if not row:
            return None
        return PendingWrite(
            row[0], row[1], json.loads(row[2]), row[3], datetime.fromisoformat(row[4]), row[5]
        )

    def close_token(self, token: str, closed_as: str) -> bool:
        """Close an open token. Returns False when it was already closed (lost race)."""
        with self._db:
            cursor = self._db.execute(
                "UPDATE tokens SET closed_as = ? WHERE token = ? AND closed_as IS NULL",
                (closed_as, token),
            )
        return cursor.rowcount == 1

    def record_create(self, at: datetime) -> None:
        with self._db:
            self._db.execute("INSERT INTO creates VALUES (?)", (at.isoformat(),))

    def creates_since(self, now: datetime, window: timedelta) -> int:
        row = self._db.execute(
            "SELECT COUNT(*) FROM creates WHERE created_at > ?", ((now - window).isoformat(),)
        ).fetchone()
        return row[0]
