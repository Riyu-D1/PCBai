"""Netlist, component, and placement diffs between git revisions."""

from __future__ import annotations

import posixpath
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .graph.build import build_design_graph
from .kicad.cli import KiCadCli, KiCadError
from .kicad.project import open_project
from .kicad.sexpr import child_value, children, first_child, parse, parse_file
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


def _git_show_file(project_root: Path, revision: str, repo_relative: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(project_root), "show", f"{revision}:{repo_relative}"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise DiffError(f"{revision} does not contain {repo_relative}")
    return proc.stdout


def _sheet_files(schematic_text: str) -> list[str]:
    try:
        roots = parse(schematic_text)
    except Exception:
        return []
    root = roots[0] if len(roots) == 1 and isinstance(roots[0], list) else roots
    files: list[str] = []
    for sheet in children(root, "sheet"):
        for prop in children(sheet, "property"):
            if len(prop) >= 3 and prop[1] == "Sheetfile" and isinstance(prop[2], str):
                files.append(prop[2])
    return files


def _resolve_sheet_path(parent_repo_relative: str, sheet_file: str) -> str | None:
    """Resolve a KiCad Sheetfile path inside the git tree, when possible."""
    sheet_file = sheet_file.replace("${PROJECTDIR}/", "").replace("${PROJECTDIR}", "")
    if not sheet_file or sheet_file.startswith(("/", "~")) or "${" in sheet_file:
        return None
    base = posixpath.dirname(parent_repo_relative)
    resolved = posixpath.normpath(posixpath.join(base, sheet_file))
    if resolved == ".." or resolved.startswith("../"):
        return None
    return resolved


def _graph_at_revision(project_root: Path, revision: str) -> tuple[DesignGraph, dict[str, set[tuple[str, str]]]]:
    current = open_project(project_root)
    repo_root = Path(_git(current.path, ["rev-parse", "--show-toplevel"]).strip()).resolve()
    files = [current.sch_path, current.pcb_path, current.pro_path]
    contents: dict[str, bytes] = {}
    for file in files:
        rel = file.resolve().relative_to(repo_root).as_posix()
        contents[rel] = _git_show_file(current.path, revision, rel)

    # KiCad hierarchical netlists include child sheets. Mirror the repository
    # layout in the temporary tree and recursively fetch every sheet reachable
    # through Sheetfile properties, so historical and worktree exports cover
    # the same design rather than only the root sheet.
    root_sch_rel = current.sch_path.resolve().relative_to(repo_root).as_posix()
    queue = [(root_sch_rel, contents[root_sch_rel])]
    seen = {root_sch_rel}
    while queue:
        parent_rel, data = queue.pop(0)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for sheet_file in _sheet_files(text):
            child_rel = _resolve_sheet_path(parent_rel, sheet_file)
            if child_rel is None or child_rel in seen:
                continue
            child_data = _git_show_file(current.path, revision, child_rel)
            contents[child_rel] = child_data
            seen.add(child_rel)
            queue.append((child_rel, child_data))

    with tempfile.TemporaryDirectory(prefix="pcbai-diff-") as tmp:
        tmp_path = Path(tmp)
        for rel, data in contents.items():
            target = tmp_path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        revision_project = open_project(tmp_path / root_sch_rel)
        return build_design_graph(revision_project), schematic_netlist_pinsets(revision_project.sch_path)


@dataclass(frozen=True)
class SchematicNetlistData:
    pinsets: dict[str, set[tuple[str, str]]]
    reference_links: dict[str, tuple[str, str, str]]
    symbol_links: dict[str, list[tuple[str, str, str]]]


def _netlist_property(component: list[Any], name: str) -> str:
    for prop in children(component, "property"):
        if child_value(prop, "name") == name:
            return child_value(prop, "value")
    return ""


def _netlist_component_links(root: list[Any], schematic_path: Path) -> tuple[dict[str, tuple[str, str, str]], dict[str, list[tuple[str, str, str]]]]:
    components_node = first_child(root, "components")
    reference_links: dict[str, tuple[str, str, str]] = {}
    symbol_links: dict[str, list[tuple[str, str, str]]] = {}
    if components_node is None:
        return reference_links, symbol_links
    for component in children(components_node, "comp"):
        ref = child_value(component, "ref")
        tstamps = first_child(component, "tstamps")
        uuids = [str(item) for item in tstamps[1:] if isinstance(item, str)] if tstamps is not None else []
        if not ref or not uuids:
            continue
        symbol_uuid = uuids[-1]
        sheetpath = first_child(component, "sheetpath")
        sheet_uuid_path = child_value(sheetpath, "tstamps", "/") if sheetpath is not None else "/"
        if not sheet_uuid_path.startswith("/"):
            sheet_uuid_path = "/" + sheet_uuid_path
        if not sheet_uuid_path.endswith("/"):
            sheet_uuid_path += "/"
        sheetname = child_value(sheetpath, "names", "/") if sheetpath is not None else "/"
        sheetfile = _netlist_property(component, "Sheetfile") or schematic_path.name
        link = (sheet_uuid_path + symbol_uuid, sheetfile, sheetname or "/")
        reference_links.setdefault(ref, link)
        symbol_links.setdefault(symbol_uuid, []).append(link)
    return reference_links, symbol_links


def schematic_netlist_data(schematic: str | Path) -> SchematicNetlistData:
    """Export and parse KiCad's authoritative flat schematic netlist."""
    schematic_path = Path(schematic)
    with tempfile.TemporaryDirectory(prefix="pcbai-netlist-") as tmp:
        output = Path(tmp) / "netlist.kicad_net"
        try:
            KiCadCli.discover().export_netlist(schematic_path, output)
        except KiCadError as exc:
            raise DiffError(f"could not export schematic netlist: {exc}") from exc
        roots = parse_file(output)
    root = roots[0] if len(roots) == 1 and isinstance(roots[0], list) else roots
    reference_links, symbol_links = _netlist_component_links(root, schematic_path) if isinstance(root, list) else ({}, {})
    nets_node = first_child(root, "nets") if isinstance(root, list) else None
    result: dict[str, set[tuple[str, str]]] = {}
    if nets_node is not None:
        for net_node in children(nets_node, "net"):
            name = child_value(net_node, "name")
            if not name:
                continue
            pins: set[tuple[str, str]] = set()
            for node in children(net_node, "node"):
                ref = child_value(node, "ref")
                pin = child_value(node, "pin")
                if ref and pin:
                    pins.add((ref, pin))
            result[name] = pins
    return SchematicNetlistData(pinsets=result, reference_links=reference_links, symbol_links=symbol_links)


def schematic_netlist_pinsets(schematic: str | Path) -> dict[str, set[tuple[str, str]]]:
    """Export and parse KiCad's authoritative flat schematic netlist connectivity."""
    return schematic_netlist_data(schematic).pinsets


def _diff_pinsets(
    old: dict[str, set[tuple[str, str]]], new: dict[str, set[tuple[str, str]]]
) -> dict[str, Any]:
    changes: dict[str, Any] = {"added": [], "removed": [], "changed": []}
    for name in sorted(new.keys() - old.keys()):
        changes["added"].append({"net": name, "pins": sorted(list(pin) for pin in new[name])})
    for name in sorted(old.keys() - new.keys()):
        changes["removed"].append({"net": name, "pins": sorted(list(pin) for pin in old[name])})
    for name in sorted(new.keys() & old.keys()):
        before = old[name]
        after = new[name]
        if before != after:
            changes["changed"].append(
                {
                    "net": name,
                    "pins_added": sorted(list(pin) for pin in after - before),
                    "pins_removed": sorted(list(pin) for pin in before - after),
                }
            )
    return changes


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
    old, old_schematic_nets = _graph_at_revision(supplied, revision)
    new = build_design_graph(current_project)
    new_schematic_nets = schematic_netlist_pinsets(current_project.sch_path)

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

    net_changes = _diff_pinsets(old_schematic_nets, new_schematic_nets)
    pcb_net_changes = _diff_pinsets(
        {name: _pinset(old, name) for name in old.nets},
        {name: _pinset(new, name) for name in new.nets},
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
        "pcb_nets": pcb_net_changes,
        "placements": placement_changes,
        "summary": {
            "components_added": len(component_changes["added"]),
            "components_removed": len(component_changes["removed"]),
            "components_changed": len(component_changes["changed"]),
            "nets_added": len(net_changes["added"]),
            "nets_removed": len(net_changes["removed"]),
            "nets_changed": len(net_changes["changed"]),
            "pcb_nets_added": len(pcb_net_changes["added"]),
            "pcb_nets_removed": len(pcb_net_changes["removed"]),
            "pcb_nets_changed": len(pcb_net_changes["changed"]),
            "placements_added": len(placement_changes["added"]),
            "placements_removed": len(placement_changes["removed"]),
            "placements_moved": len(placement_changes["moved"]),
        },
    }
