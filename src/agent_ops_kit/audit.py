"""Audit log: one JSON line per operation.

Arguments are stored as a hash, not as text, so the log can be shared without
leaking ticket content. The target (project or ticket key), the policy
decision and the result are stored in clear.
"""

from __future__ import annotations

import hashlib
import json
import threading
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
