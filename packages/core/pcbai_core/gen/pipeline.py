"""End-to-end generation pipeline: spec -> schematic + pcb + report."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..kicad.project import (
    footprint_path_for_symbol,
    project_file_template,
    project_local_template,
    property_value,
)
from ..kicad.sexpr import Node, child_value, children, first_child, parse_file, write_file
from ..models import DesignGraph, RouterResult
from ..resources import resource_root
from .expand import ExpandedDesign, expand_spec
from .freerouting import run_freerouting
from .kicad_python import pcbnew_python_executable
from .pcb import Placement as GenPlacement
from .pcb import (
    PlacementError,
    add_stitching_vias,
    apply_traces,
    build_pcb,
    expand_copper_keepout_layers,
    fit_auto_board_size,
    generated_copper_layer_names,
    gnd_stitching_positions,
    plan_placement,
)
from .router_bridge import run_router
from .schematic import build_schematic_files
from .spec import FAB_PRESETS, safe_project_filename_stem, validate_spec_text
from .symbols import FOOTPRINT_DIR, SYMBOL_LIB, load_footprint, transform_footprint_local_point


def _write_text_atomically(path: Path, text: str) -> None:
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


@dataclass
class GenerateResult:
    ok: bool
    project_dir: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unrouted_nets: list[str] = field(default_factory=list)
    router: RouterResult | None = None
    files: list[str] = field(default_factory=list)
    mutated: bool = False


def _outline_bbox(pcb: list[Node]) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for node in children(pcb, "gr_rect") + children(pcb, "gr_line"):
        layer = child_value(node, "layer")
        if layer != "Edge.Cuts":
            continue
        for endpoint_name in ("start", "end"):
            endpoint = first_child(node, endpoint_name)
            if endpoint and len(endpoint) >= 3:
                try:
                    xs.append(float(str(endpoint[1])))
                    ys.append(float(str(endpoint[2])))
                except (TypeError, ValueError):
                    pass
    if not xs or not ys:
        raise ValueError("no rectangular Edge.Cuts outline found; routing existing arbitrary outlines is not supported")
    return min(xs), min(ys), max(xs), max(ys)


def require_spec_board_connectivity(design: ExpandedDesign, graph: DesignGraph) -> None:
    """Refuse rerouting when the stored spec belongs to different wiring.

    ``pcbai.yaml`` is directory-scoped, so sibling boards can otherwise reuse
    one spec even when their pads are wired differently. Pin numbers and net
    names are both deterministic in generated projects, making an exact
    connectivity comparison cheap and decisive.
    """
    refs = {component.ref for component in design.components}
    expected = dict(design.pin_net)
    actual: dict[tuple[str, str], str] = {}
    for net in graph.nets.values():
        for pin in net.pins:
            if pin.component_ref in refs:
                actual[(pin.component_ref, pin.number)] = net.name

    interchangeable_esd: set[tuple[str, str]] = set()
    for comp in design.components:
        if comp.lib_id != "pcbai:ESD_Array_4CH":
            continue
        pin1 = (comp.ref, "1")
        pin3 = (comp.ref, "3")
        # USBLC6 pins 1 and 3 are interchangeable I/O channels. Run-1 boards
        # used the opposite channel order; either order is the same circuit
        # electrically, so do not orphan those generated projects when the
        # deterministic block improves its schematic wire order.
        if (
            expected.get(pin1) != expected.get(pin3)
            and actual.get(pin1) == expected.get(pin3)
            and actual.get(pin3) == expected.get(pin1)
        ):
            interchangeable_esd.update((pin1, pin3))

    mismatches = [
        (ref, pin, net, actual.get((ref, pin)))
        for (ref, pin), net in expected.items()
        if actual.get((ref, pin)) != net and (ref, pin) not in interchangeable_esd
    ]
    unexpected = [
        (ref, pin, net)
        for (ref, pin), net in actual.items()
        if (ref, pin) not in expected and not net.startswith("unconnected-")
    ]
    if mismatches or unexpected:
        details = [f"{ref}.{pin}: expected {want}, board has {got}" for ref, pin, want, got in mismatches[:3]]
        details.extend(f"{ref}.{pin}: unexpected connection to {net}" for ref, pin, net in unexpected[:3])
        raise ValueError(
            "stored generation spec does not match the selected board connectivity ("
            + "; ".join(details)
            + "); refusing to reroute with the wrong netlist"
        )


def route_project(project_path: str | Path, timeout_s: int = 300, router: str = "auto") -> dict[str, object]:
    """Route or re-route a generated project using its stored spec.

    The default timeout is sized for the densest committed gallery starter
    (RP2040, roughly two minutes on the validation VM). Existing generated
    copper is removed before routing. If the router is
    unavailable or incomplete, the board is left as an honest ratsnest rather
    than pretending partial copper is a finished route.
    """
    from ..graph.build import build_design_graph
    from ..kicad.project import open_project

    project = open_project(project_path)
    spec_data = project.pcbai_yaml.get("spec")
    if not isinstance(spec_data, dict):
        raise ValueError("project has no stored generation spec in pcbai.yaml; only generated projects can be rerouted")
    block_paths = [project.path / "blocks"]
    validated, errors = validate_spec_text(yaml.safe_dump(spec_data, sort_keys=False), search_paths=[str(path) for path in block_paths])
    if validated is None or errors:
        raise ValueError("stored generation spec is invalid: " + "; ".join(errors))
    design = expand_spec(validated, search_paths=[str(path) for path in block_paths])

    parsed = parse_file(project.pcb_path)
    if len(parsed) != 1 or not isinstance(parsed[0], list):
        raise ValueError("unexpected PCB file structure")
    pcb = parsed[0]
    x0, y0, x1, y1 = _outline_bbox(pcb)
    width = x1 - x0
    height = y1 - y0
    pcb[:] = [node for node in pcb if not (isinstance(node, list) and node and node[0] in {"segment", "via"})]

    graph = build_design_graph(project)
    require_spec_board_connectivity(design, graph)
    write_design_rules(project.path, project.pcb_path.stem, validated.board.get("stackup_preset"), overwrite=False)
    comp_by_ref = {comp.ref: comp for comp in design.components}
    placements: dict[str, GenPlacement] = {}
    for ref in sorted(comp_by_ref):
        placement = graph.placements.get(ref)
        if placement is None:
            raise ValueError(f"generated component {ref} is missing from the PCB")
        footprint = load_footprint(comp_by_ref[ref].footprint.split(":")[-1])
        center_x, center_y = transform_footprint_local_point(
            footprint.center_x,
            footprint.center_y,
            placement.rotation_deg,
            placement.side,
        )
        placements[ref] = GenPlacement(
            ref=ref,
            x=round(placement.x_mm + center_x - x0, 4),
            y=round(placement.y_mm + center_y - y0, 4),
            rotation=placement.rotation_deg,
            side=placement.side,
        )

    if router not in {"auto", "tscircuit", "freerouting"}:
        raise ValueError("router must be auto, tscircuit, or freerouting")

    # Write the stripped ratsnest before invoking either backend. Freerouting
    # needs a real board file; tscircuit still edits the in-memory node below.
    write_file(project.pcb_path, [pcb])
    result = None
    added = 0
    if router in {"auto", "tscircuit"}:
        outcome = run_router(design, placements, width, height, timeout_s=timeout_s)
        result = outcome.result
        if outcome.result.ok and outcome.traces:
            added = apply_traces(pcb, outcome.traces, outcome.vias)
            write_file(project.pcb_path, [pcb])

    should_fallback = router == "freerouting" or (router == "auto" and (result is None or not result.ok))
    if should_fallback:
        freerouting_result = run_freerouting(project.pcb_path, sorted(design.nets.keys()), timeout_s=timeout_s)
        if freerouting_result.ok or router == "freerouting" or result is None:
            result = freerouting_result
            if freerouting_result.ok:
                parsed_routed = parse_file(project.pcb_path)
                added = sum(
                    1
                    for node in parsed_routed[0]
                    if isinstance(node, list) and node and node[0] in {"segment", "via"}
                )
        elif result is not None:
            detail = freerouting_result.message or "freerouting unavailable"
            result.message = (result.message + "; " if result.message else "") + "freerouting fallback: " + detail

    if result is None:
        raise ValueError("no router result produced")
    parsed_final = parse_file(project.pcb_path)
    if parsed_final and isinstance(parsed_final[0], list):
        final_pcb = parsed_final[0]
        stitching_positions = [
            (x + x0, y + y0)
            for x, y in gnd_stitching_positions(design, placements, width, height)
        ]
        added_stitching = add_stitching_vias(final_pcb, stitching_positions)
        if added_stitching:
            write_file(project.pcb_path, parsed_final)
    filled, fill_message = refill_zones(project.pcb_path)
    messages = [result.message] if result.message else []
    messages.append(fill_message)
    if result.ok and added:
        messages.append(f"router wrote {added} trace segments/vias")
    report_result = GenerateResult(
        ok=result.ok,
        project_dir=str(project.path),
        warnings=messages,
        unrouted_nets=list(result.unrouted_nets),
        router=result,
    )
    write_generation_report(project.path, project.pcb_path.stem, design, placements, report_result)
    return {
        "ok": result.ok,
        "router": result.router,
        "routed_nets": result.routed_nets,
        "unrouted_nets": result.unrouted_nets,
        "segments_and_vias": added,
        "zones_refilled": filled,
        "messages": messages,
    }


def refill_zones(pcb_path: Path) -> tuple[bool, str]:
    """Refill copper zones through KiCad in a separate process.

    pcbnew is GPL-licensed KiCad code, so PCBai invokes it as an external
    process rather than importing it into the Python package.
    """
    script = (
        "import sys, pcbnew; "
        "p=sys.argv[1]; b=pcbnew.LoadBoard(p); "
        "pcbnew.ZONE_FILLER(b).Fill(b.Zones()); "
        "pcbnew.SaveBoard(p, b)"
    )
    try:
        proc = subprocess.run(
            [pcbnew_python_executable(), "-c", script, str(pcb_path)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"zone refill failed: {exc}"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        message = detail[-1] if detail else f"exit {proc.returncode}"
        if "No module named 'pcbnew'" in message or "No module named \"pcbnew\"" in message:
            return False, "zone refill unavailable: Python module pcbnew is not installed"
        return False, "zone refill failed: " + message
    return True, "copper zones refilled"


def project_file_for_design(board_name: str, design: ExpandedDesign) -> dict[str, object]:
    """Project settings with explicit generated-net classes.

    Signal nets stay on KiCad's Default class. Power nets get a wider track
    class and explicit exact-net assignments; generated names are deterministic,
    so no wildcard pattern ambiguity is needed.
    """
    project = project_file_template(board_name)
    net_settings = project["net_settings"]
    if not isinstance(net_settings, dict):
        return project
    classes = net_settings.setdefault("classes", [])
    if isinstance(classes, list):
        classes.append({
            "bus_width": 12,
            "clearance": 0.1,
            "diff_pair_gap": 0.25,
            "diff_pair_via_gap": 0.25,
            "diff_pair_width": 0.2,
            "line_style": 0,
            "microvia_diameter": 0.3,
            "microvia_drill": 0.1,
            "name": "Power",
            "pcb_color": "rgba(0, 0, 0, 0.000)",
            "priority": 10,
            "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": 0.3,
            "tuning_profile": "",
            "via_diameter": 0.6,
            "via_drill": 0.3,
            "wire_width": 6,
        })
    assignments = net_settings.setdefault("netclass_assignments", {})
    if isinstance(assignments, dict):
        for net in sorted(design.power_nets):
            assignments[net] = ["Power"]
    return project


def fab_rule_source(preset: str) -> Path | None:
    """Locate a repository rules file without treating install layout as magic."""
    candidates = [
        resource_root() / "rules" / f"{preset}.kicad_dru",
        Path.cwd() / "rules" / f"{preset}.kicad_dru",
    ]
    return next((path for path in candidates if path.exists()), None)


def schematic_instance_links(schematic_files: dict[str, list[Node]]) -> dict[str, tuple[str, str, str]]:
    """Map generated component references to board symbol path, sheet file, and sheet name."""
    sheet_names: dict[str, str] = {}
    for sheet in schematic_files.values():
        for sheet_node in children(sheet, "sheet"):
            filename = property_value(sheet_node, "Sheetfile")
            sheet_name = property_value(sheet_node, "Sheetname")
            if filename and sheet_name:
                sheet_names[filename] = f"/{sheet_name}/"
    links: dict[str, tuple[str, str, str]] = {}
    for filename, sheet in schematic_files.items():
        for symbol in children(sheet, "symbol"):
            instances = first_child(symbol, "instances")
            uuid_node = first_child(symbol, "uuid")
            if instances is None or uuid_node is None or len(uuid_node) < 2:
                continue
            for project_node in children(instances, "project"):
                for path_node in children(project_node, "path"):
                    ref = child_value(path_node, "reference")
                    if ref and len(path_node) > 1:
                        links[ref] = (
                            footprint_path_for_symbol(str(path_node[1]), str(uuid_node[1])),
                            filename,
                            sheet_names.get(filename, "/"),
                        )
    return links


def write_design_rules(out: Path, board_name: str, preset: object, overwrite: bool = True) -> Path | None:
    """Copy the selected fabrication house rules as KiCad's board sidecar."""
    if not isinstance(preset, str) or not preset:
        return None
    if preset not in FAB_PRESETS:
        raise ValueError(f"unknown fabrication preset {preset!r}; valid: {', '.join(FAB_PRESETS)}")
    source = fab_rule_source(preset)
    if source is None:
        raise ValueError(f"fabrication rule file for {preset!r} is missing from rules/")
    target = out / f"{board_name}.kicad_dru"
    if overwrite or not target.exists():
        shutil.copyfile(source, target)
    return target


def write_project_libraries(out: Path, design: ExpandedDesign, copper_layers: int = 2) -> list[Path]:
    """Copy the vendored symbol/footprint libraries into a generated project.

    KiCad ERC checks library configuration even when symbol definitions are
    embedded in the schematic. Project-local libraries keep the generated
    project self-contained and make the footprint links resolvable.
    """
    components = design.components
    sym_out = out / "pcbai.kicad_sym"
    shutil.copyfile(SYMBOL_LIB, sym_out)
    fp_dir = out / "pcbai.pretty"
    fp_dir.mkdir(exist_ok=True)
    footprint_files: list[Path] = []
    copper_layer_names = generated_copper_layer_names(copper_layers)
    for name in sorted({str(comp.footprint).split(":")[-1] for comp in components}):
        src = FOOTPRINT_DIR / f"{name}.kicad_mod"
        if src.exists():
            target = fp_dir / src.name
            parsed = parse_file(src)
            footprint_root = parsed[0] if parsed else None
            if isinstance(footprint_root, list) and expand_copper_keepout_layers(footprint_root, copper_layer_names):
                write_file(target, parsed)
            else:
                shutil.copyfile(src, target)
            footprint_files.append(target)
    sym_table = out / "sym-lib-table"
    fp_table = out / "fp-lib-table"
    sym_table.write_text(
        '(sym_lib_table\n  (version 7)\n'
        '  (lib (name "pcbai") (type "KiCad") (uri "${KIPRJMOD}/pcbai.kicad_sym") (options "") (descr "PCBai vendored symbols"))\n)\n',
        encoding="utf-8",
    )
    fp_table.write_text(
        '(fp_lib_table\n  (version 7)\n'
        '  (lib (name "pcbai") (type "KiCad") (uri "${KIPRJMOD}/pcbai.pretty") (options "") (descr "PCBai vendored footprints"))\n)\n',
        encoding="utf-8",
    )
    return [sym_out, *footprint_files, sym_table, fp_table]


def write_generation_report(
    out: Path,
    board_name: str,
    design: ExpandedDesign,
    placements: dict[str, GenPlacement],
    result: GenerateResult,
) -> Path:
    """Write the human-readable generation evidence file required in every generated project."""
    from ..fab.gate import routing_metrics_for_board

    metrics = routing_metrics_for_board(out / f"{board_name}.kicad_pcb")
    lines = [
        "# Generation report",
        "",
        f"Project: `{board_name}`",
        "Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.",
        "",
        "## Quality metrics",
        "",
        f"- Routed copper segments: {metrics.segments}",
        f"- Vias: {metrics.vias}",
        f"- Total track length: {metrics.track_length_mm} mm",
        f"- Longest routed net: {metrics.longest_net or 'none'} ({metrics.longest_net_length_mm} mm)",
        f"- Nets using both copper layers: {metrics.nets_on_both_layers}",
        f"- Unrouted logical nets reported by generation: {len(result.unrouted_nets)}",
    ]
    if result.unrouted_nets:
        lines.append(f"- Unrouted net names: {', '.join(result.unrouted_nets)}")
    lines.extend(["", "## Placement", "", "| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |", "|---|---|---|---|---:|---:|---:|---|---|"])
    for comp in design.components:
        placement = placements.get(comp.ref)
        if placement is None:
            continue
        lines.append(
            f"| {comp.ref} | {comp.value} | {comp.footprint} | {comp.block_id} | {placement.x:.2f} | {placement.y:.2f} | {placement.rotation:g} | {placement.side} | `{comp.placement}` layout hint |"
        )
    lines.extend(["", "## Parts chosen", "", "| Ref | Value | LCSC | MPN | DNP |", "|---|---|---|---|---|"])
    for comp in design.components:
        lines.append(f"| {comp.ref} | {comp.value} | {comp.fields.get('LCSC', '')} | {comp.fields.get('MPN', '')} | {'yes' if comp.dnp else 'no'} |")
    lines.extend(["", "## Warnings", ""])
    warnings = [*design.warnings, *result.warnings]
    if warnings:
        lines.extend(f"- {warning}" for warning in warnings)
    else:
        lines.append("- None")
    lines.extend(["", "## Human review required", "", "Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering."])
    path = out / "GENERATION_REPORT.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def generate(
    spec_text: str,
    out_dir: str | Path,
    route: bool = True,
    name: str | None = None,
    overwrite: bool = False,
    block_paths: list[str | Path] | None = None,
) -> GenerateResult:
    out = Path(out_dir)
    search_paths: list[str | Path] = [str(path) for path in (block_paths or [out / "blocks"])]
    spec, errors = validate_spec_text(spec_text, search_paths=search_paths)
    if spec is None:
        return GenerateResult(ok=False, project_dir=str(out), errors=errors)

    board = spec.board
    board_name = name or str(board.get("name") or "pcbai-board")
    if not safe_project_filename_stem(board_name):
        return GenerateResult(
            ok=False,
            project_dir=str(out),
            errors=["board.name must be a plain file-name stem without path separators or ':'"],
        )
    design = expand_spec(spec, search_paths=search_paths)

    size = board.get("size_mm", "auto")
    auto_size = size == "auto"
    if auto_size:
        try:
            width, height = fit_auto_board_size(design)
        except PlacementError as exc:
            return GenerateResult(ok=False, project_dir=str(out), errors=[str(exc)])
    else:
        width, height = float(size[0]), float(size[1])

    out.mkdir(parents=True, exist_ok=True)
    sch_path = out / f"{board_name}.kicad_sch"
    pcb_path = out / f"{board_name}.kicad_pcb"
    pro_path = out / f"{board_name}.kicad_pro"
    prl_path = out / f"{board_name}.kicad_prl"
    yaml_path = out / "pcbai.yaml"
    dru_path = out / f"{board_name}.kicad_dru"
    generated_paths = [sch_path, pcb_path, pro_path, yaml_path]
    if board.get("stackup_preset"):
        generated_paths.append(dru_path)
    existing = [path for path in generated_paths if path.exists()]
    if existing and not overwrite:
        return GenerateResult(
            ok=False,
            project_dir=str(out),
            errors=[
                "refusing to overwrite existing generated project files: "
                + ", ".join(path.name for path in existing)
                + "; choose an empty output directory or pass overwrite=True"
            ],
        )

    normalized_spec_text = spec_text if spec_text.endswith("\n") else spec_text + "\n"
    spec_path = out / "spec.yaml"
    existing_spec_text: str | None = None
    spec_exists = spec_path.exists() or spec_path.is_symlink()
    if spec_exists:
        if spec_path.exists() and not spec_path.is_file():
            return GenerateResult(ok=False, project_dir=str(out), errors=["spec.yaml exists and is not a regular file"])
        if spec_path.exists():
            try:
                existing_spec_text = spec_path.read_text(encoding="utf-8")
            except OSError as exc:
                return GenerateResult(ok=False, project_dir=str(out), errors=[f"cannot read existing spec.yaml: {exc}"])
        if existing_spec_text is not None and existing_spec_text not in {spec_text, normalized_spec_text} and not overwrite:
            return GenerateResult(
                ok=False,
                project_dir=str(out),
                errors=["refusing to overwrite existing spec.yaml; choose an empty output directory or pass overwrite=True"],
            )

    placement_error: PlacementError | None = None
    try:
        plan_placement(design, width, height)
    except PlacementError as exc:
        placement_error = exc
    if placement_error is not None:
        return GenerateResult(ok=False, project_dir=str(out), errors=[str(placement_error)])

    schematic_files = build_schematic_files(design, project=board_name)
    existing_sheets = [out / filename for filename in schematic_files if (out / filename).exists()]
    if existing_sheets and not overwrite:
        return GenerateResult(
            ok=False,
            project_dir=str(out),
            errors=[
                "refusing to overwrite existing generated schematic files: "
                + ", ".join(path.name for path in existing_sheets)
                + "; choose an empty output directory or pass overwrite=True"
            ],
        )
    sch = schematic_files[sch_path.name]
    sheet_uuid = child_value(sch, "uuid")
    schematic_paths: list[Path] = []
    for filename, sheet in schematic_files.items():
        path = out / filename
        write_file(path, [sheet])
        schematic_paths.append(path)

    copper_layers = int(board.get("layers", 2))
    pcb, placements = build_pcb(
        design,
        width,
        height,
        shape=str(board.get("shape", "rect")),
        project=board_name,
        sheetfile=sch_path.name,
        sheet_uuid=sheet_uuid,
        copper_layers=copper_layers,
        sheet_instances=schematic_instance_links(schematic_files),
    )

    raw_spec = yaml.safe_load(spec_text)
    pcbai_yaml = {
        "version": 1,
        "name": board_name,
        "spec": raw_spec,
        "generated": True,
        "generator": "pcbai_core.gen",
    }
    if isinstance(raw_spec, dict) and isinstance(raw_spec.get("parts"), dict):
        pcbai_yaml["parts"] = raw_spec["parts"]
    (out / "pcbai.yaml").write_text(yaml.safe_dump(pcbai_yaml, sort_keys=False), encoding="utf-8")
    if not spec_exists or existing_spec_text not in {spec_text, normalized_spec_text}:
        _write_text_atomically(spec_path, normalized_spec_text)
    library_files = write_project_libraries(out, design, copper_layers=copper_layers)
    rule_file = write_design_rules(out, board_name, spec.board.get("stackup_preset"))
    generated_files = [
        *(str(path) for path in schematic_paths),
        str(pcb_path),
        str(pro_path),
        str(prl_path),
        str(yaml_path),
        str(spec_path),
        *(str(path) for path in library_files),
    ]
    if rule_file is not None:
        generated_files.append(str(rule_file))

    result = GenerateResult(
        ok=True,
        project_dir=str(out),
        warnings=list(design.warnings),
        files=generated_files,
        mutated=True,
    )

    pro_path.write_text(json.dumps(project_file_for_design(board_name, design), indent=2) + "\n", encoding="utf-8")
    if not prl_path.exists():
        prl_path.write_text(json.dumps(project_local_template(board_name), indent=2) + "\n", encoding="utf-8")

    if route:
        outcome = run_router(design, placements, width, height)
        router = outcome.result
        if not router.ok:
            # Freerouting is an optional external fallback. It needs the
            # unrouted board on disk for Specctra DSN export; if it fails the
            # same ratsnest remains, exactly as the primary failure requires.
            write_file(pcb_path, [pcb])
            fallback = run_freerouting(pcb_path, sorted(design.nets.keys()))
            if fallback.ok:
                router = fallback
                parsed_routed = parse_file(pcb_path)
                if parsed_routed and isinstance(parsed_routed[0], list):
                    pcb = parsed_routed[0]
                added = sum(
                    1
                    for node in pcb
                    if isinstance(node, list) and node and node[0] in {"segment", "via"}
                )
                if added:
                    result.warnings.append(f"freerouting wrote {added} trace segments/vias")
            else:
                detail = fallback.message or "freerouting unavailable"
                router.message = (router.message + "; " if router.message else "") + "freerouting fallback: " + detail
        result.router = router
        result.unrouted_nets = router.unrouted_nets
        if router.message:
            result.warnings.append(router.message)
        # traces are written back only when the router actually produced
        # them; an honest unrouted ratsnest is better than invented copper.
        if router.router == "tscircuit" and router.ok and outcome.traces:
            added = apply_traces(pcb, outcome.traces, outcome.vias)
            result.warnings.append(f"router wrote {added} trace segments/vias")
            result.warnings.append(
                "tscircuit fallback uses uniform 0.25 mm generated copper; "
                "the Power net class remains 0.3 mm for netclass-aware external routing"
            )
    else:
        result.unrouted_nets = sorted(design.nets.keys())

    added_stitching = add_stitching_vias(pcb, gnd_stitching_positions(design, placements, width, height))
    if added_stitching:
        result.warnings.append(f"inserted {added_stitching} GND stitching vias")
    write_file(pcb_path, [pcb])
    filled, fill_message = refill_zones(pcb_path)
    result.warnings.append(fill_message)
    if not filled and not fill_message.startswith("zone refill unavailable:"):
        result.ok = False
        result.errors.append(fill_message)
    report_path = write_generation_report(out, board_name, design, placements, result)
    if str(report_path) not in result.files:
        result.files.append(str(report_path))
    return result
