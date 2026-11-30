"""Audit log: one JSON line per operation.

Arguments are stored as a hash, not as text, so the log can be shared without
leaking ticket content. The target (project or ticket key), the policy
decision and the result are stored in clear.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import Counter
from pathlib import Path


def args_hash(args: dict) -> str:
    canonical = json.dumps(args, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


class AuditLog:
    """Appends JSONL to a file. With no path it only keeps entries in memory."""

    def __init__(self, path: Path | None = None):
        self._path = path
        self._lock = threading.Lock()
        self.entries: list[dict] = []
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, entry: dict) -> None:
        with self._lock:
            self.entries.append(entry)
            if self._path:
                with self._path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry) + "\n")


def read_entries(path: Path) -> list[dict]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def summarise(entries: list[dict]) -> dict[str, Counter]:
    """Per day: calls, proposals, writes, denies (also per rule), declines, errors."""
    days: dict[str, Counter] = {}
    for entry in entries:
        day = days.setdefault(entry["ts"][:10], Counter())
        day["calls"] += 1
        status = entry.get("status")
        if status == "proposed":
            day["proposed"] += 1
        elif status == "created":
            day["written"] += 1
            day[f"written:{entry['tool']}"] += 1
        elif status == "denied":
            day["denied"] += 1
            day[f"denied:{entry.get('rule')}"] += 1
        elif status in ("declined", "cancelled"):
            day["declined"] += 1
        elif status == "error":
            day["errors"] += 1
    return days


def render_summary(days: dict[str, Counter]) -> str:
    lines = ["| Day | Calls | Proposed | Written | Denied | Declined | Errors |"]
    lines.append("|---|---|---|---|---|---|---|")
    details = []
    for day in sorted(days):
        count = days[day]
        lines.append(
            f"| {day} | {count['calls']} | {count['proposed']} | {count['written']} | "
            f"{count['denied']} | {count['declined']} | {count['errors']} |"
        )
        for key in sorted(count):
            if ":" in key:
                kind, _, name = key.partition(":")
                details.append(f"- {day} {kind} {name}: {count[key]}")
    return "\n".join(lines + (["", *details] if details else [])) + "\n"
