"""Netlist, component, and placement diffs between git revisions."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .graph.build import build_design_graph
from .kicad.project import open_project
from .models import DesignGraph


class DiffError(RuntimeError):
    pass


def _git(project_root: Path, args: list[str]) -> str:
    proc = subprocess.run(
        ["git", "-C", str(project_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise DiffError(proc.stderr.strip() or proc.stdout.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def _graph_at_revision(project_root: Path, revision: str) -> DesignGraph:
    current = open_project(project_root)
    repo_root = Path(_git(current.path, ["rev-parse", "--show-toplevel"]).strip())
    files = [current.sch_path, current.pcb_path, current.pro_path]
    contents: dict[Path, bytes] = {}
    for file in files:
        rel = file.resolve().relative_to(repo_root.resolve()).as_posix()
        proc = subprocess.run(
            ["git", "-C", str(current.path), "show", f"{revision}:{rel}"],
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise DiffError(f"{revision} does not contain {rel}")
        contents[file] = proc.stdout

    with tempfile.TemporaryDirectory(prefix="pcbai-diff-") as tmp:
        tmp_path = Path(tmp)
        for file, data in contents.items():
            (tmp_path / file.name).write_bytes(data)
        return build_design_graph(open_project(tmp_path))


def _pinset(graph: DesignGraph, net: str) -> set[tuple[str, str]]:
    item = graph.nets.get(net)
    if item is None:
        return set()
    return {(pin.component_ref, pin.number) for pin in item.pins}


def diff_project(project_root: str | Path, revision: str) -> dict[str, Any]:
    """Compare the current project with the same schematic/PCB at a git revision."""
    supplied = Path(project_root).expanduser().resolve()
    current_project = open_project(supplied)
    root = current_project.path
    old = _graph_at_revision(supplied, revision)
    new = build_design_graph(current_project)

    component_changes: dict[str, list[dict[str, Any]]] = {"added": [], "removed": [], "changed": []}
    for ref in sorted(new.components.keys() - old.components.keys()):
        added_comp = new.components[ref]
        component_changes["added"].append({"ref": ref, "value": added_comp.value, "footprint": added_comp.footprint})
    for ref in sorted(old.components.keys() - new.components.keys()):
        removed_comp = old.components[ref]
        component_changes["removed"].append({"ref": ref, "value": removed_comp.value, "footprint": removed_comp.footprint})
    for ref in sorted(new.components.keys() & old.components.keys()):
        before_comp = old.components[ref]
        after_comp = new.components[ref]
        fields: dict[str, dict[str, Any]] = {}
        for name, old_value, new_value in [
            ("value", before_comp.value, after_comp.value),
            ("footprint", before_comp.footprint, after_comp.footprint),
            ("lcsc", before_comp.lcsc, after_comp.lcsc),
            ("dnp", before_comp.dnp, after_comp.dnp),
        ]:
            if old_value != new_value:
                fields[name] = {"before": old_value, "after": new_value}
        if fields:
            component_changes["changed"].append({"ref": ref, "fields": fields})

    net_changes: dict[str, Any] = {"added": [], "removed": [], "changed": []}
    for name in sorted(new.nets.keys() - old.nets.keys()):
        net_changes["added"].append({"net": name, "pins": sorted(list(pin) for pin in _pinset(new, name))})
    for name in sorted(old.nets.keys() - new.nets.keys()):
        net_changes["removed"].append({"net": name, "pins": sorted(list(pin) for pin in _pinset(old, name))})
    for name in sorted(new.nets.keys() & old.nets.keys()):
        before = _pinset(old, name)
        after = _pinset(new, name)
        if before != after:
            net_changes["changed"].append(
                {
                    "net": name,
                    "pins_added": sorted(list(pin) for pin in after - before),
                    "pins_removed": sorted(list(pin) for pin in before - after),
                }
            )

    placement_changes: dict[str, list[dict[str, Any]]] = {"added": [], "removed": [], "moved": []}
    for ref in sorted(new.placements.keys() - old.placements.keys()):
        added_placement = new.placements[ref]
        placement_changes["added"].append({"ref": ref, "x_mm": added_placement.x_mm, "y_mm": added_placement.y_mm, "rotation_deg": added_placement.rotation_deg, "side": added_placement.side})
    for ref in sorted(old.placements.keys() - new.placements.keys()):
        removed_placement = old.placements[ref]
        placement_changes["removed"].append({"ref": ref, "x_mm": removed_placement.x_mm, "y_mm": removed_placement.y_mm, "rotation_deg": removed_placement.rotation_deg, "side": removed_placement.side})
    for ref in sorted(new.placements.keys() & old.placements.keys()):
        before_placement = old.placements[ref]
        after_placement = new.placements[ref]
        delta = {
            "dx_mm": round(after_placement.x_mm - before_placement.x_mm, 4),
            "dy_mm": round(after_placement.y_mm - before_placement.y_mm, 4),
            "drotation_deg": round(after_placement.rotation_deg - before_placement.rotation_deg, 4),
        }
        if delta["dx_mm"] or delta["dy_mm"] or delta["drotation_deg"] or before_placement.side != after_placement.side:
            placement_changes["moved"].append(
                {
                    "ref": ref,
                    **delta,
                    "before": {"x_mm": before_placement.x_mm, "y_mm": before_placement.y_mm, "rotation_deg": before_placement.rotation_deg, "side": before_placement.side},
                    "after": {"x_mm": after_placement.x_mm, "y_mm": after_placement.y_mm, "rotation_deg": after_placement.rotation_deg, "side": after_placement.side},
                }
            )


    return {
        "revision": revision,
        "project": str(root),
        "components": component_changes,
        "nets": net_changes,
        "placements": placement_changes,
        "summary": {
            "components_added": len(component_changes["added"]),
            "components_removed": len(component_changes["removed"]),
            "components_changed": len(component_changes["changed"]),
            "nets_added": len(net_changes["added"]),
            "nets_removed": len(net_changes["removed"]),
            "nets_changed": len(net_changes["changed"]),
            "placements_added": len(placement_changes["added"]),
            "placements_removed": len(placement_changes["removed"]),
            "placements_moved": len(placement_changes["moved"]),
        },
    }
