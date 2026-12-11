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

from ..kicad.project import open_project, project_file_stems
from ..models import Command as CommandRecord
from ..models import JournalEntry
from .base import BaseCommand, command_from_record


class JournalError(RuntimeError):
    pass


KICAD_PROJECT_SUFFIXES = {".kicad_sch", ".kicad_pcb", ".kicad_pro"}


def command_journal_root(root: Path) -> Path:
    path = Path(root)
    if path.suffix in KICAD_PROJECT_SUFFIXES and path.exists() and path.is_file():
        try:
            return open_project(path).path
        except Exception:
            return path.parent
    return path


def reject_ambiguous_undo_root(root: Path) -> None:
    stems = sorted(project_file_stems(root))
    if len(stems) > 1:
        names = ", ".join(stems)
        raise JournalError(
            f"undo is disabled in a directory with multiple KiCad projects ({names}); "
            "move each project into its own directory so inverse chains stay unambiguous"
        )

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
        top_level = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=root, capture_output=True, text=True, check=False,
        )
        if top_level.returncode != 0:
            return None
        # Automatic commits are only safe when the KiCad project itself is the
        # git worktree. In a parent repository (for example PCBai's examples)
        # `git add -A` would sweep unrelated user files into the command batch.
        if Path(top_level.stdout.strip()).resolve() != root.resolve():
            return None
        subprocess.run(["git", "add", "-A", "--", "."], cwd=root, capture_output=True, check=False)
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
    target = Path(root)
    journal_root = command_journal_root(target)
    root_existed = journal_root.exists()
    try:
        command.apply(target)
    except Exception as exc:
        record = command.record(actor=actor)
        entry = JournalEntry(command=record, result="error", message=str(exc))
        if root_existed:
            append_entry(journal_root, entry)
        raise
    record = command.record(actor=actor)
    message = None
    if git_commit:
        sha = _git_commit(journal_root, f"pcbai: {command.type} {json.dumps(command.params(), sort_keys=True)[:80]}")
        if sha:
            message = f"git:{sha}"
    entry = JournalEntry(command=record, result="ok", message=message)
    append_entry(journal_root, entry)
    return entry


def undo_last(root: Path, actor: str = "agent:unknown") -> JournalEntry:
    """Undo the most recent successful non-undo command. Returns the undo entry."""
    input_path = Path(root)
    root = command_journal_root(input_path)
    reject_ambiguous_undo_root(root)
    entries = read_journal(root)
    undone_ids = {
        str(entry.command.params.get("undone_command_id"))
        for entry in entries
        if entry.result == "ok" and entry.command.type == "undo"
    }
    skipped_unsafe: list[str] = []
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
        if isinstance(record.inverse.get("undo_blocked_reason"), str):
            skipped_unsafe.append(record.id)
            continue
        inverse_command = command_from_record(record)
        inverse_command.apply_inverse(root)
        params: dict[str, Any] = {"undone_command_id": record.id, "undone_type": record.type}
        if skipped_unsafe:
            params["skipped_unsafe_command_ids"] = skipped_unsafe
        undo_record = CommandRecord(
            type="undo",
            params=params,
            inverse=None,
            actor=actor,
        )
        message = None
        if skipped_unsafe:
            message = "skipped unsafe undo entries whose files changed outside PCBai: " + ", ".join(skipped_unsafe)
        undo_entry = JournalEntry(command=undo_record, result="ok", message=message)
        append_entry(root, undo_entry)
        return undo_entry
    raise JournalError("nothing to undo")


def iter_entries(root: Path) -> Iterator[dict[str, Any]]:
    for entry in read_journal(root):
        yield entry.model_dump(mode="json")


def undo_command(root: Path, command_id: str | None = None, actor: str = "agent:unknown") -> dict[str, Any]:
    """Undo one command and return the undo entry as JSON-ready data.

    With no ``command_id`` this undoes the most recent undoable command. A
    specific command can only be undone when it is the most recent un-undone
    one; undoing out of order would corrupt inverse chains, so that case is a
    structured error rather than a fake success.
    """
    if hasattr(root, "path"):
        root = Path(root.path)  # accept a Project object as well as a path
    root = command_journal_root(Path(root))
    reject_ambiguous_undo_root(root)
    if command_id is None:
        entry = undo_last(root, actor=actor)
        return entry.model_dump(mode="json")
    entries = read_journal(root)
    undone_ids = {
        str(item.command.params.get("undone_command_id"))
        for item in entries
        if item.result == "ok" and item.command.type == "undo"
    }
    undoable = [
        item
        for item in entries
        if item.result == "ok" and item.command.type != "undo" and item.command.id not in undone_ids
    ]
    target = next((item for item in entries if item.command.id == command_id), None)
    if target is None:
        raise JournalError(f"no journal entry with command id {command_id}")
    if target.command.id in undone_ids:
        raise JournalError(f"command {command_id} was already undone")
    if not undoable or undoable[-1].command.id != command_id:
        raise JournalError(
            f"command {command_id} is not the most recent undoable command; "
            "undo newer commands first so inverse chains stay consistent"
        )
    entry = undo_last(root, actor=actor)
    return entry.model_dump(mode="json")
