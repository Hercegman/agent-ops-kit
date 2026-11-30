"""Markdown vault: the agent's memory between sessions.

Convention, not a database:

    Home.md                               index
    <Project>/<Project>.md                hub: systems, access, open items, Cases
    <Project>/<date> - <what was done>.md case note

Frontmatter is the YAML block between the first two "---" lines of a note.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

CASES_HEADING = "## Cases"
_LINK = re.compile(r"\[\[([^\]|#]+)")
_WORD = re.compile(r"[a-z0-9][a-z0-9_.-]*")


class VaultError(Exception):
    pass


@dataclass(frozen=True)
class Note:
    path: str  # relative to the vault root, posix style
    title: str
    meta: dict
    body: str
    links: list[str] = field(default_factory=list)

    @property
    def project(self) -> str | None:
        return self.meta.get("project")

    @property
    def is_hub(self) -> bool:
        return self.meta.get("type") == "hub"


@dataclass(frozen=True)
class Hit:
    path: str
    title: str
    project: str | None
    date: str | None
    score: int
    snippet: str


def parse_note(path: str, text: str) -> Note:
    meta: dict = {}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            meta = yaml.safe_load(text[4:end]) or {}
            body = text[end + 4 :].lstrip("\n")
    heading = next((line[2:].strip() for line in body.splitlines() if line.startswith("# ")), None)
    title = heading or Path(path).stem
    return Note(path, title, meta, body, _LINK.findall(body))


def render_case_note(
    *,
    project: str,
    title: str,
    on: date,
    problem: str,
    fix: str,
    verification: str,
    ticket: str | None,
    tags: list[str],
) -> str:
    meta = {"project": project, "date": on.isoformat(), "tags": tags}
    if ticket:
        meta["ticket"] = ticket
    front = yaml.safe_dump(meta, sort_keys=False, default_flow_style=None).strip()
    return (
        f"---\n{front}\n---\n\n# {title}\n\nHub: [[{project}]]\n\n"
        f"## Problem\n\n{problem.strip()}\n\n## Fix\n\n{fix.strip()}\n\n"
        f"## Verification\n\n{verification.strip()}\n"
    )


class Vault:
    def __init__(self, root: Path):
        self.root = Path(root)
        if not self.root.is_dir():
            raise VaultError(f"vault directory {root} does not exist")

    def _read(self, file: Path) -> Note:
        relative = file.relative_to(self.root).as_posix()
        return parse_note(relative, file.read_text(encoding="utf-8"))

    def notes(self) -> list[Note]:
        return [self._read(file) for file in sorted(self.root.rglob("*.md"))]

    def projects(self) -> list[str]:
        return sorted(
            child.name
            for child in self.root.iterdir()
            if child.is_dir() and (child / f"{child.name}.md").is_file()
        )

    def hub(self, project: str) -> Note:
        if project not in self.projects():
            raise VaultError(project)
        return self._read(self.root / project / f"{project}.md")

    def case_notes(self, project: str) -> list[Note]:
        """Case notes of a project, newest first. The file name starts with the date."""
        files = sorted((self.root / project).glob("*.md"), reverse=True)
        return [self._read(file) for file in files if file.stem != project]

    def read(self, path: str) -> Note:
        file = (self.root / path).resolve()
        if (
            not file.is_relative_to(self.root.resolve())
            or file.suffix != ".md"
            or not file.is_file()
        ):
            raise VaultError(path)
        return self._read(file)

    def search(self, query: str, *, project: str | None = None, limit: int = 5) -> list[Hit]:
        """Keyword search. Every query word must appear. Title hits count more."""
        terms = _WORD.findall(query.lower())
        if not terms:
            return []
        hits = []
        for note in self.notes():
            if project and note.project != project:
                continue
            title, body = note.title.lower(), note.body.lower()
            counts = [title.count(term) * 5 + body.count(term) for term in terms]
            if not all(counts):
                continue
            hits.append(
                Hit(
                    path=note.path,
                    title=note.title,
                    project=note.project,
                    date=str(note.meta["date"]) if "date" in note.meta else None,
                    score=sum(counts),
                    snippet=_snippet(note.body, terms[0]),
                )
            )
        hits.sort(key=lambda hit: (hit.score, hit.date or ""), reverse=True)
        return hits[:limit]

    def case_note_path(self, project: str, title: str, on: date) -> str:
        return f"{project}/{on.isoformat()} - {title}.md"

    def write_case_note(self, path: str, text: str) -> None:
        """Write the note and link it from the hub's Cases section."""
        file = self.root / path
        project = Path(path).parts[0]
        if file.exists():
            raise VaultError(f"{path} already exists")
        file.write_text(text, encoding="utf-8")
        hub_file = self.root / project / f"{project}.md"
        hub = hub_file.read_text(encoding="utf-8").rstrip("\n")
        link = f"- [[{file.stem}]]"
        if CASES_HEADING not in hub:
            hub += f"\n\n{CASES_HEADING}\n"
        lines = hub.split("\n")
        start = lines.index(CASES_HEADING)
        # The Cases section ends at the next heading or at the end of the file.
        end = next(
            (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines)
        )
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        if end == start + 1:
            lines.insert(end, "")
            end += 1
        lines.insert(end, link)
        hub_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _snippet(body: str, term: str, width: int = 160) -> str:
    flat = " ".join(body.split())
    at = flat.lower().find(term)
    if at == -1:
        return flat[:width]
    start = max(at - width // 3, 0)
    return ("..." if start else "") + flat[start : start + width].strip()
