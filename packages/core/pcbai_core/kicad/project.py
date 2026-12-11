"""KiCad project discovery, creation, and lightweight file access."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import yaml

from ..models import Project as Project
from .sexpr import child_value, children, first_child, parse_file

TEMPLATE_DIR = Path(__file__).parent / "templates"


class ProjectError(RuntimeError):
    pass


def project_file_template(name: str) -> dict[str, Any]:
    return {
        "board": {
            "design_settings": {
                "defaults": {},
                "diff_pair_dimensions": [],
                "drc_exclusions": [],
                "rules": {
                    "max_error": 0.005,
                    "min_clearance": 0.1,
                    "min_connection": 0.0,
                    "min_copper_edge_clearance": 0.2,
                    "min_groove_width": 0.0,
                    "min_hole_clearance": 0.15,
                    "min_hole_to_hole": 0.15,
                    "min_microvia_diameter": 0.2,
                    "min_microvia_drill": 0.1,
                    "min_resolved_spokes": 2,
                    "min_silk_clearance": 0.0,
                    "min_text_height": 0.8,
                    "min_text_thickness": 0.08,
                    "min_through_hole_diameter": 0.15,
                    "min_track_width": 0.15,
                    "min_via_annular_width": 0.1,
                    "min_via_diameter": 0.5,
                    "solder_mask_to_copper_clearance": 0.0,
                    "use_height_for_length_calcs": True,
                },
                "track_widths": [],
                "via_dimensions": [],
            }
        },
        "boards": [],
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": f"{name}.kicad_pro", "version": 1},
        "net_settings": {
            "classes": [
                {
                    "bus_width": 12,
                    "clearance": 0.1,
                    "diff_pair_gap": 0.25,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.2,
                    "line_style": 0,
                    "microvia_diameter": 0.3,
                    "microvia_drill": 0.1,
                    "name": "Default",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "priority": 2147483647,
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.15,
                    "tuning_profile": "",
                    "via_diameter": 0.6,
                    "via_drill": 0.3,
                    "wire_width": 6,
                }
            ],
            "meta": {"version": 5},
            "net_colors": {},
            "netclass_assignments": {},
            "netclass_patterns": [],
        },
        "pcbnew": {"page_layout_descr_file": ""},
        "sheets": [],
        "text_variables": {},
    }


def project_local_template(name: str) -> dict[str, Any]:
    return {"meta": {"filename": f"{name}.kicad_prl", "version": 5}, "project": {"files": []}}


def default_pcbai_yaml(name: str) -> dict[str, Any]:
    return {
        "version": 1,
        "name": name,
        "intent": "",
        "spec": None,
        "fab": {
            "vendor": "jlcpcb",
            "layers": 2,
            "thickness": 1.6,
            "surface_finish": "HASL",
            "assembly_sides": "top",
        },
        "gate": {"signed_off_by": None, "at": None, "artifact_sha256": None},
        "blocks": [],
    }


def init_project(path: str | Path, name: str | None = None, overwrite: bool = False) -> Project:
    root = Path(path).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    board_name = name or root.name
    sch = root / f"{board_name}.kicad_sch"
    pcb = root / f"{board_name}.kicad_pcb"
    pro = root / f"{board_name}.kicad_pro"
    pcbai_yaml = root / "pcbai.yaml"
    for target in (sch, pcb, pro, pcbai_yaml):
        if target.exists() and not overwrite:
            raise ProjectError(f"refusing to overwrite existing file: {target}")
    shutil.copyfile(TEMPLATE_DIR / "blank.kicad_sch", sch)
    shutil.copyfile(TEMPLATE_DIR / "blank.kicad_pcb", pcb)
    pro.write_text(json.dumps(project_file_template(board_name), indent=2) + "\n", encoding="utf-8")
    (root / f"{board_name}.kicad_prl").write_text(
        json.dumps(project_local_template(board_name), indent=2) + "\n", encoding="utf-8"
    )
    (root / "pcbai.yaml").write_text(
        yaml.safe_dump(default_pcbai_yaml(board_name), sort_keys=False), encoding="utf-8"
    )
    (root / ".pcbai").mkdir(exist_ok=True)
    return open_project(root)



def project_file_stems(root: Path) -> set[str]:
    """Return plausible KiCad project stems without counting child sheets.

    A hierarchical child sheet is only a ``.kicad_sch`` file. Treat a stem as
    a project when it has a project file or a matching schematic/board pair.
    """
    path = Path(root)
    pros = {item.name[: -len(".kicad_pro")] for item in path.glob("*.kicad_pro")}
    schematics = {item.name[: -len(".kicad_sch")] for item in path.glob("*.kicad_sch")}
    boards = {item.name[: -len(".kicad_pcb")] for item in path.glob("*.kicad_pcb")}
    return pros | (schematics & boards)

def find_project_files(root: Path, hint: Path | None = None) -> tuple[Path, Path, Path]:
    if hint is not None and hint.suffix in {".kicad_sch", ".kicad_pcb", ".kicad_pro"}:
        suffix = hint.suffix
        stem = hint.name[: -len(suffix)]
        return root / f"{stem}.kicad_sch", root / f"{stem}.kicad_pcb", root / f"{stem}.kicad_pro"
    pros = sorted(root.glob("*.kicad_pro"))
    if pros:
        pro = pros[0]
        stem = pro.name[: -len(".kicad_pro")]
        return root / f"{stem}.kicad_sch", root / f"{stem}.kicad_pcb", pro
    schs = {path.name[: -len(".kicad_sch")]: path for path in sorted(root.glob("*.kicad_sch"))}
    pcbs = {path.name[: -len(".kicad_pcb")]: path for path in sorted(root.glob("*.kicad_pcb"))}
    matches = sorted(set(schs) & set(pcbs))
    if len(matches) == 1:
        stem = matches[0]
        return schs[stem], pcbs[stem], root / f"{stem}.kicad_pro"
    if len(matches) > 1:
        names = ", ".join(matches)
        raise ProjectError(f"ambiguous KiCad projects in {root}: {names}; pass a project file path")
    raise ProjectError(f"no KiCad project with matching schematic and board filenames found in {root}")


def read_pcbai_yaml(root: Path) -> dict[str, Any]:
    path = root / "pcbai.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def write_pcbai_yaml(root: Path, data: dict[str, Any]) -> None:
    (root / "pcbai.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def open_project(path: str | Path) -> Project:
    # abspath normalizes relative segments without following symlinks. The
    # selected filename is part of the KiCad project identity in directories
    # containing sibling projects; resolving a symlinked schematic here would
    # silently switch zeta.kicad_sch to alpha.kicad_sch on refresh.
    supplied = Path(os.path.abspath(Path(path).expanduser()))
    hint = supplied if supplied.suffix in {".kicad_sch", ".kicad_pcb", ".kicad_pro"} else None
    root = supplied.parent if hint is not None else supplied
    sch, pcb, pro = find_project_files(root, hint)
    if not sch.exists() or not pcb.exists():
        resolved = supplied.resolve()
        if resolved != supplied:
            resolved_hint = resolved if resolved.suffix in {".kicad_sch", ".kicad_pcb", ".kicad_pro"} else None
            resolved_root = resolved.parent if resolved_hint is not None else resolved
            resolved_sch, resolved_pcb, resolved_pro = find_project_files(resolved_root, resolved_hint)
            if resolved_sch.exists() and resolved_pcb.exists():
                root, hint = resolved_root, resolved_hint
                sch, pcb, pro = resolved_sch, resolved_pcb, resolved_pro
    if not sch.exists() or not pcb.exists():
        raise ProjectError(f"incomplete KiCad project in {root}: expected {sch.name} and {pcb.name}")
    version = None
    try:
        root_node = parse_file(sch)[0]
        if isinstance(root_node, list):
            raw = child_value(root_node, "version")
            version = int(raw) if raw.isdigit() else None
    except Exception:
        version = None
    return Project(
        path=root,
        name=sch.name[: -len(".kicad_sch")],
        kicad_version=version,
        sch_path=sch,
        pcb_path=pcb,
        pro_path=pro,
        pcbai_yaml=read_pcbai_yaml(root),
    )


def root_node(path: Path) -> list[Any]:
    parsed = parse_file(path)
    if not parsed or not isinstance(parsed[0], list):
        raise ProjectError(f"{path} does not contain a root S-expression node")
    return parsed[0]


def schematic_hierarchy_files(sch_path: Path) -> list[Path]:
    """Return a root-first list of readable schematic files in a sheet hierarchy.

    Generated PCBai hierarchies use one file per block. For reused or missing
    child files this function deliberately returns unique readable files only;
    full instance-aware expansion of reused sheets is a separate KiCad problem.
    """
    out: list[Path] = []
    seen: set[Path] = set()

    def visit(path: Path) -> None:
        resolved = path.resolve()
        if resolved in seen or not resolved.exists():
            return
        try:
            root = root_node(resolved)
        except Exception:
            return
        seen.add(resolved)
        out.append(resolved)
        for sheet in children(root, "sheet"):
            filename = property_value(sheet, "Sheetfile")
            if filename:
                visit((resolved.parent / filename).resolve())

    visit(Path(sch_path))
    return out


def schematic_hierarchy_instances(sch_path: Path) -> list[tuple[Path, str]]:
    """Return readable schematic files with each active sheet-instance path.

    Unlike ``schematic_hierarchy_files``, reused sheet files can appear more
    than once. The instance path is the KiCad annotation path for symbols in
    that sheet occurrence: the root sheet is ``/<root-uuid>`` and each child
    appends the placing sheet symbol's UUID.
    """
    out: list[tuple[Path, str]] = []
    seen: set[tuple[Path, str]] = set()
    visiting: set[Path] = set()

    def visit(path: Path, instance_path: str) -> None:
        resolved = path.resolve()
        key = (resolved, instance_path)
        if key in seen or resolved in visiting or not resolved.exists():
            return
        try:
            root = root_node(resolved)
        except Exception:
            return
        seen.add(key)
        out.append((resolved, instance_path))
        visiting.add(resolved)
        for sheet in children(root, "sheet"):
            filename = property_value(sheet, "Sheetfile")
            uuid_node = first_child(sheet, "uuid")
            if not filename or uuid_node is None or len(uuid_node) < 2:
                continue
            child_path = f"{instance_path}/{uuid_node[1]}"
            visit((resolved.parent / filename).resolve(), child_path)
        visiting.remove(resolved)

    try:
        root = root_node(Path(sch_path))
    except Exception:
        return out
    root_uuid_node = first_child(root, "uuid")
    root_path = f"/{root_uuid_node[1]}" if root_uuid_node is not None and len(root_uuid_node) > 1 else "/"
    visit(Path(sch_path), root_path)
    return out


def schematic_hierarchy_sheet_infos(sch_path: Path) -> list[tuple[Path, str, str]]:
    """Return readable sheets with instance UUID path and display sheet-name path."""
    out: list[tuple[Path, str, str]] = []
    seen: set[tuple[Path, str]] = set()
    visiting: set[Path] = set()

    def visit(path: Path, instance_path: str, sheetname_path: str) -> None:
        resolved = path.resolve()
        key = (resolved, instance_path)
        if key in seen or resolved in visiting or not resolved.exists():
            return
        try:
            root = root_node(resolved)
        except Exception:
            return
        seen.add(key)
        out.append((resolved, instance_path, sheetname_path))
        visiting.add(resolved)
        for sheet in children(root, "sheet"):
            filename = property_value(sheet, "Sheetfile")
            uuid_node = first_child(sheet, "uuid")
            if not filename or uuid_node is None or len(uuid_node) < 2:
                continue
            child_path = f"{instance_path}/{uuid_node[1]}"
            sheet_name = property_value(sheet, "Sheetname") or Path(filename).stem
            child_sheetname_path = f"{sheetname_path}{sheet_name}/" if sheetname_path.endswith("/") else f"{sheetname_path}/{sheet_name}/"
            visit((resolved.parent / filename).resolve(), child_path, child_sheetname_path)
        visiting.remove(resolved)

    try:
        root = root_node(Path(sch_path))
    except Exception:
        return out
    root_uuid_node = first_child(root, "uuid")
    root_path = f"/{root_uuid_node[1]}" if root_uuid_node is not None and len(root_uuid_node) > 1 else "/"
    visit(Path(sch_path), root_path, "/")
    return out


def footprint_path_for_symbol(sheet_instance_path: str, symbol_uuid: str) -> str:
    """Return KiCad's board-side path for a schematic symbol instance.

    Schematic instance paths lead with the root sheet UUID. KiCad board paths
    omit that root UUID and end with the symbol UUID: ``/sheet/symbol`` for a
    child sheet and ``/symbol`` for the root sheet.
    """
    segments = [segment for segment in sheet_instance_path.split("/") if segment]
    board_segments = [*segments[1:], symbol_uuid]
    return "/" + "/".join(board_segments)


def symbol_instance_references(symbol: list[Any], project_name: str, sheet_paths: set[str]) -> set[str]:
    """Return active instance annotations for a symbol on selected sheet paths."""
    references: set[str] = set()
    instances = first_child(symbol, "instances")
    if instances is None:
        return references
    del project_name  # Renamed projects can carry stale embedded project names; active paths are authoritative.
    for project_node in children(instances, "project"):
        for path_node in children(project_node, "path"):
            if len(path_node) < 2 or str(path_node[1]) not in sheet_paths:
                continue
            reference = first_child(path_node, "reference")
            if reference is not None and len(reference) > 1:
                references.add(str(reference[1]))
    return references


def schematic_symbols(sch_path: Path) -> list[list[Any]]:
    symbols: list[list[Any]] = []
    for path in schematic_hierarchy_files(sch_path):
        symbols.extend(children(root_node(path), "symbol"))
    return symbols


def pcb_footprints(pcb_path: Path) -> list[list[Any]]:
    return children(root_node(pcb_path), "footprint")


def property_value(node: list[Any], key: str, default: str = "") -> str:
    for prop in children(node, "property"):
        if len(prop) >= 3 and prop[1] == key and isinstance(prop[2], str):
            return prop[2]
    return default


def symbol_reference(symbol: list[Any]) -> str:
    return property_value(symbol, "Reference")


def footprint_reference(footprint: list[Any]) -> str:
    value = property_value(footprint, "Reference")
    if value:
        return value
    # Older/newer files can use fp_text rather than property.
    for text in children(footprint, "fp_text"):
        if len(text) >= 3 and text[1] == "reference" and isinstance(text[2], str):
            return text[2]
    return ""


def footprint_name(footprint: list[Any]) -> str:
    return str(footprint[1]) if len(footprint) > 1 and isinstance(footprint[1], str) else ""


def position(node: list[Any]) -> tuple[float, float, float]:
    at = first_child(node, "at")
    if not at or len(at) < 3:
        return (0.0, 0.0, 0.0)
    try:
        x = float(str(at[1]))
        y = float(str(at[2]))
        rot = float(str(at[3])) if len(at) > 3 else 0.0
        return (x, y, rot)
    except (TypeError, ValueError):
        return (0.0, 0.0, 0.0)
