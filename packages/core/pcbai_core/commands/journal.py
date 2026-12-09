"""JSONL command journal with undo support and optional git integration.

The journal lives in ``<project>/.pcbai/journal.jsonl``. Every applied command
is appended as one JSON line carrying the command, its pre-computed inverse, and
the outcome. Undo replays the last successful entry's inverse and records the
undo as a new journal line rather than rewriting history.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ..models import Command as CommandRecord
from ..models import JournalEntry
from .base import BaseCommand, command_from_record


class JournalError(RuntimeError):
    pass


def journal_path(root: Path) -> Path:
    return Path(root) / ".pcbai" / "journal.jsonl"


def read_journal(root: Path) -> list[JournalEntry]:
    path = journal_path(root)
    if not path.exists():
        return []
    entries: list[JournalEntry] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entries.append(JournalEntry.model_validate(json.loads(line)))
        except Exception as exc:
            raise JournalError(f"corrupt journal line {lineno} in {path}: {exc}") from exc
    return entries


def append_entry(root: Path, entry: JournalEntry) -> None:
    path = journal_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry.model_dump(mode="json"), sort_keys=True) + "\n")


def _git_commit(root: Path, message: str) -> str | None:
    """Commit project files if root is inside a git repo. Returns commit hash or None."""
    try:
        inside = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=root, capture_output=True, text=True, check=False,
        )
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True, check=False)
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=False
        )
        if not status.stdout.strip():
            return None
        commit = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=root, capture_output=True, text=True, check=False,
        )
        if commit.returncode != 0:
            return None
        rev = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
        )
        return rev.stdout.strip() or None
    except FileNotFoundError:
        return None


def apply_command(
    root: Path,
    command: BaseCommand,
    actor: str = "agent:unknown",
    git_commit: bool = False,
) -> JournalEntry:
    root = Path(root)
    try:
        command.apply(root)
    except Exception as exc:
        record = command.record(actor=actor)
        entry = JournalEntry(command=record, result="error", message=str(exc))
        append_entry(root, entry)
        raise
    record = command.record(actor=actor)
    message = None
    if git_commit:
        sha = _git_commit(root, f"pcbai: {command.type} {json.dumps(command.params(), sort_keys=True)[:80]}")
        if sha:
            message = f"git:{sha}"
    entry = JournalEntry(command=record, result="ok", message=message)
    append_entry(root, entry)
    return entry


def undo_last(root: Path, actor: str = "agent:unknown") -> JournalEntry:
    """Undo the most recent successful non-undo command. Returns the undo entry."""
    root = Path(root)
    entries = read_journal(root)
    undone_ids = {
        str(entry.command.params.get("undone_command_id"))
        for entry in entries
        if entry.result == "ok" and entry.command.type == "undo"
    }
    for entry in reversed(entries):
        if entry.result != "ok":
            continue
        if entry.command.type == "undo":
            continue
        record = entry.command
        if record.id in undone_ids:
            continue
        if record.inverse is None:
            raise JournalError(f"command {record.id} ({record.type}) has no inverse; cannot undo")
        target = command_from_record(record)
        target.apply_inverse(root)
        undo_record = CommandRecord(
            type="undo",
            params={"undone_command_id": record.id, "undone_type": record.type},
            inverse=None,
            actor=actor,
        )
        undo_entry = JournalEntry(command=undo_record, result="ok")
        append_entry(root, undo_entry)
        return undo_entry
    raise JournalError("nothing to undo")


def iter_entries(root: Path) -> Iterator[dict[str, Any]]:
    for entry in read_journal(root):
        yield entry.model_dump(mode="json")
