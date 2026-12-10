"""Human-recorded real-world project events."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pcbai_core.kicad.project import project_file_stems, read_pcbai_yaml, write_pcbai_yaml
from pcbai_core.models import Project

PROJECT_EVENT_TYPES = {"ordered", "received", "powered", "working", "dfm_preview_checked"}


def record_project_event(project: Project, event_type: str, note: str) -> dict[str, Any]:
    """Append an explicit human-recorded project event to pcbai.yaml and README.md."""
    event_type = event_type.strip().lower()
    note = note.strip()
    if event_type not in PROJECT_EVENT_TYPES:
        raise ValueError(f"event type must be one of: {', '.join(sorted(PROJECT_EVENT_TYPES))}")
    if not note:
        raise ValueError("event note must not be empty")
    stems = sorted(project_file_stems(project.path))
    if len(stems) > 1:
        names = ", ".join(stems)
        raise ValueError(
            f"events are disabled in a directory with multiple KiCad projects ({names}); "
            "move each project into its own directory before recording board-specific evidence"
        )
    event = {
        "type": event_type,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": note,
        "recorded_by": "human",
    }
    data = read_pcbai_yaml(project.path)
    events = data.setdefault("events", [])
    if not isinstance(events, list):
        raise ValueError("pcbai.yaml events must be a list")
    events.append(event)
    write_pcbai_yaml(project.path, data)

    readme = project.path / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.exists() else f"# {project.name}\n"
    if "## Hardware events" not in text:
        if not text.endswith("\n"):
            text += "\n"
        text += "\n## Hardware events\n\n"
    entry = f"- {event['at']} — {event_type} — {note}\n"
    lines = text.splitlines(keepends=True)
    heading = lines.index(next(line for line in lines if line.strip() == "## Hardware events"))
    insert_at = len(lines)
    for index in range(heading + 1, len(lines)):
        if lines[index].startswith("## "):
            insert_at = index
            break
    if insert_at > heading + 1 and lines[insert_at - 1].strip():
        entry = "\n" + entry
    lines.insert(insert_at, entry)
    readme.write_text("".join(lines), encoding="utf-8")
    return {"event": event, "pcbai_yaml": project.path / "pcbai.yaml", "readme": readme}
