"""Active time store.

Time is tracked as chunks: start opens one, stop closes it. Logging posts
the sum of the closed chunks of a ticket as ONE worklog entry, so a task
that was paused three times still shows up once in the tracker.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    started_at TEXT NOT NULL,
    stopped_at TEXT,
    stale INTEGER NOT NULL DEFAULT 0,
    logged_at TEXT
);
"""


@dataclass(frozen=True)
class Chunk:
    id: int
    key: str
    started_at: datetime
    stopped_at: datetime | None
    stale: bool

    def seconds(self, now: datetime) -> int:
        return int(((self.stopped_at or now) - self.started_at).total_seconds())


@dataclass(frozen=True)
class Unlogged:
    """Closed chunks of one ticket that were not posted yet."""

    chunk_ids: list[int]
    seconds: int
    first_start: datetime | None
    stale_chunks: int
    stale_seconds: int


def round_up(seconds: int, minutes: int) -> int:
    """Round up to a multiple of `minutes`. Any tracked time is at least one unit."""
    unit = max(minutes, 1) * 60
    return -(-seconds // unit) * unit


class WorklogStore:
    def __init__(self, path: Path | None = None):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path) if path else ":memory:", check_same_thread=False)
        self._db.executescript(_SCHEMA)

    @staticmethod
    def _chunk(row) -> Chunk:
        stopped = datetime.fromisoformat(row[3]) if row[3] else None
        return Chunk(row[0], row[1], datetime.fromisoformat(row[2]), stopped, bool(row[4]))

    def open_chunk(self) -> Chunk | None:
        row = self._db.execute(
            "SELECT id, key, started_at, stopped_at, stale FROM chunks WHERE stopped_at IS NULL"
        ).fetchone()
        return self._chunk(row) if row else None

    def start(self, key: str, now: datetime) -> Chunk:
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO chunks (key, started_at) VALUES (?, ?)", (key, now.isoformat())
            )
        return Chunk(cursor.lastrowid, key, now, None, False)

    def stop(self, now: datetime, max_open: timedelta) -> Chunk | None:
        """Close the open chunk. A chunk open longer than max_open is flagged stale:
        somebody forgot the timer, so the time is not trusted."""
        chunk = self.open_chunk()
        if chunk is None:
            return None
        stale = now - chunk.started_at > max_open
        with self._db:
            self._db.execute(
                "UPDATE chunks SET stopped_at = ?, stale = ? WHERE id = ?",
                (now.isoformat(), int(stale), chunk.id),
            )
        return Chunk(chunk.id, chunk.key, chunk.started_at, now, stale)

    def unlogged(self, key: str) -> Unlogged:
        rows = self._db.execute(
            "SELECT id, key, started_at, stopped_at, stale FROM chunks "
            "WHERE key = ? AND stopped_at IS NOT NULL AND logged_at IS NULL ORDER BY started_at",
            (key,),
        ).fetchall()
        chunks = [self._chunk(row) for row in rows]
        good = [chunk for chunk in chunks if not chunk.stale]
        stale = [chunk for chunk in chunks if chunk.stale]
        now = datetime.min  # unused: every chunk here is closed
        return Unlogged(
            chunk_ids=[chunk.id for chunk in good],
            seconds=sum(chunk.seconds(now) for chunk in good),
            first_start=good[0].started_at if good else None,
            stale_chunks=len(stale),
            stale_seconds=sum(chunk.seconds(now) for chunk in stale),
        )

    def unlogged_keys(self) -> list[str]:
        rows = self._db.execute(
            "SELECT DISTINCT key FROM chunks WHERE stopped_at IS NOT NULL AND logged_at IS NULL "
            "AND stale = 0 ORDER BY key"
        ).fetchall()
        return [row[0] for row in rows]

    def mark_logged(self, chunk_ids: list[int], now: datetime) -> None:
        with self._db:
            self._db.executemany(
                "UPDATE chunks SET logged_at = ? WHERE id = ?",
                [(now.isoformat(), chunk_id) for chunk_id in chunk_ids],
            )
