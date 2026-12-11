"""Build a derived DesignGraph from KiCad schematic and PCB files."""

from __future__ import annotations

import math
import threading
from pathlib import Path

from ..kicad.project import (
    footprint_name,
    footprint_reference,
    pcb_footprints,
    position,
    schematic_hierarchy_files,
    schematic_symbols,
    symbol_reference,
)
from ..kicad.sexpr import Node, child_value, children, first_child, parse_file
from ..models import Component, ComponentVariant, DesignGraph, Net, Pin, Placement, Project


def truthy(value: str) -> bool:
    return value.lower() in {"yes", "true", "1"}


def falsey(value: str) -> bool:
    return value.lower() in {"no", "false", "0"}


def _variant_bool(node: list[Node], name: str) -> bool | None:
    child = first_child(node, name)
    if child is None or len(child) < 2:
        return None
    return truthy(str(child[1]))


def schematic_variants(symbol: list[Node]) -> dict[str, ComponentVariant]:
    """Read KiCad 10 per-instance variant overrides embedded in a symbol."""
    variants: dict[str, ComponentVariant] = {}
    instances = first_child(symbol, "instances")
    if instances is None:
        return variants
    for project in children(instances, "project"):
        for path in children(project, "path"):
            for variant_node in children(path, "variant"):
                name = child_value(variant_node, "name")
                if not name:
                    continue
                fields: dict[str, str] = {}
                for field_node in children(variant_node, "field"):
                    field_name = child_value(field_node, "name")
                    field_value = child_value(field_node, "value")
                    if field_name is not None and field_value is not None:
                        fields[str(field_name)] = str(field_value)
                variants[str(name)] = ComponentVariant(
                    dnp=_variant_bool(variant_node, "dnp"),
                    in_bom=_variant_bool(variant_node, "in_bom"),
                    in_pos=_variant_bool(variant_node, "in_pos_files"),
                    fields=fields,
                )
    return variants


def _component_from_symbol(symbol: list[Node]) -> Component:
    ref = symbol_reference(symbol)
    fields: dict[str, str] = {}
    for prop in children(symbol, "property"):
        if len(prop) >= 3 and isinstance(prop[1], str) and isinstance(prop[2], str):
            fields[prop[1]] = prop[2]
    lib = child_value(symbol, "lib_id")
    uuid_node = first_child(symbol, "uuid")
    dnp_node = first_child(symbol, "dnp")
    in_bom_node = first_child(symbol, "in_bom")
    on_board_node = first_child(symbol, "on_board")
    return Component(
        ref=ref,
        value=fields.get("Value", ""),
        lib_id=lib,
        footprint=fields.get("Footprint", ""),
        schematic_footprint=fields.get("Footprint", ""),
        dnp=dnp_node is not None and not falsey(str(dnp_node[1] if len(dnp_node) > 1 else "yes")),
        in_bom=not (in_bom_node is not None and len(in_bom_node) > 1 and falsey(str(in_bom_node[1]))),
        in_pos=not (on_board_node is not None and len(on_board_node) > 1 and falsey(str(on_board_node[1]))),
        fields={k: v for k, v in fields.items() if k not in {"Reference", "Value", "Footprint"}},
        variants=schematic_variants(symbol),
        sch_uuid=str(uuid_node[1]) if uuid_node and len(uuid_node) > 1 else None,
    )


def _component_from_footprint(fp: list[Node]) -> Component:
    ref = footprint_reference(fp)
    fields: dict[str, str] = {}
    for prop in children(fp, "property"):
        if len(prop) >= 3 and isinstance(prop[1], str) and isinstance(prop[2], str):
            fields[prop[1]] = prop[2]
    uuid_node = first_child(fp, "uuid")
    attr = first_child(fp, "attr") or []
    attrs = {str(item) for item in attr[1:]}
    return Component(
        ref=ref,
        value=fields.get("Value", ""),
        footprint=footprint_name(fp),
        dnp=first_child(fp, "dnp") is not None or "dnp" in attrs,
        in_bom=not falsey(fields.get("in_bom", "yes")) and "exclude_from_bom" not in attrs,
        in_pos=not falsey(fields.get("in_pos", "yes")) and "exclude_from_pos_files" not in attrs,
        fields={k: v for k, v in fields.items() if k not in {"Reference", "Value"}},
        pcb_uuid=str(uuid_node[1]) if uuid_node and len(uuid_node) > 1 else None,
    )


def merge_component(base: Component, other: Component) -> Component:
    return Component(
        ref=base.ref or other.ref,
        value=other.value or base.value,
        lib_id=base.lib_id or other.lib_id,
        footprint=base.footprint or other.footprint,
        schematic_footprint=base.schematic_footprint or other.schematic_footprint,
        dnp=base.dnp or other.dnp,
        in_bom=base.in_bom and other.in_bom,
        in_pos=base.in_pos and other.in_pos,
        fields={**base.fields, **other.fields},
        variants={**base.variants, **other.variants},
        sch_uuid=base.sch_uuid or other.sch_uuid,
        pcb_uuid=base.pcb_uuid or other.pcb_uuid,
    )


def pad_position(fp: list[Node], pad: list[Node]) -> tuple[float, float] | None:
    fp_x, fp_y, fp_rot = position(fp)
    at = first_child(pad, "at")
    if not at or len(at) < 3:
        return None
    try:
        px = float(str(at[1]))
        py = float(str(at[2]))
    except (TypeError, ValueError):
        return None
    angle = math.radians(fp_rot)
    x = fp_x + px * math.cos(angle) + py * math.sin(angle)
    y = fp_y - px * math.sin(angle) + py * math.cos(angle)
    return (round(x, 6), round(y, 6))


def schematic_pin_names(sch_path: str | Path) -> dict[tuple[str, str], str]:
    """Read pin names embedded in lib_symbols tables across a sheet hierarchy."""
    names: dict[tuple[str, str], str] = {}
    for path in schematic_hierarchy_files(Path(sch_path)):
        roots = parse_file(path)
        root = roots[0] if len(roots) == 1 and isinstance(roots[0], list) else roots
        libs = first_child(root, "lib_symbols")
        if libs is None:
            continue
        for symbol in children(libs, "symbol"):
            if len(symbol) < 2:
                continue
            lib_id = str(symbol[1])
            for unit in children(symbol, "symbol"):
                for pin in children(unit, "pin"):
                    number_node = first_child(pin, "number")
                    name_node = first_child(pin, "name")
                    if number_node and len(number_node) > 1 and name_node and len(name_node) > 1:
                        names[(lib_id, str(number_node[1]))] = str(name_node[1])
    return names


def schematic_component_map(project: Project) -> dict[str, Component]:
    """Physical components exactly as authored in the schematic hierarchy."""
    result: dict[str, Component] = {}
    for symbol in schematic_symbols(project.sch_path):
        comp = _component_from_symbol(symbol)
        if comp.ref and not comp.ref.startswith("#"):
            result[comp.ref] = comp
    return result


def build_design_graph(project: Project) -> DesignGraph:
    graph = DesignGraph(source_files=[str(project.sch_path), str(project.pcb_path)])
    pin_names = schematic_pin_names(project.sch_path)

    # KiCad power symbols (#PWR..., #FLG...) are net labels, not physical
    # BOM/placement components. Excluding them keeps validation and BOMs
    # from reporting impossible missing footprints.
    graph.components.update(schematic_component_map(project))

    for fp in pcb_footprints(project.pcb_path):
        comp = _component_from_footprint(fp)
        if not comp.ref:
            continue
        comp = merge_component(comp, graph.components.get(comp.ref, Component(ref=comp.ref)))
        graph.components[comp.ref] = comp
        x, y, rot = position(fp)
        layer = child_value(fp, "layer", "F.Cu")
        side = "Bottom" if layer.startswith("B.") else "Top"
        pad_centers: list[tuple[float, float]] = []
        for pad in children(fp, "pad"):
            number = str(pad[1]) if len(pad) > 1 else ""
            net_node = first_child(pad, "net")
            net_name = None
            if net_node and len(net_node) >= 3:
                net_name = str(net_node[2])
            elif net_node and len(net_node) == 2:
                net_name = str(net_node[1])
            pos = pad_position(fp, pad)
            if pos:
                pad_centers.append(pos)
            pin = Pin(
                component_ref=comp.ref,
                number=number,
                name=pin_names.get((comp.lib_id, number), ""),
                net=net_name,
                position_mm=pos,
                layer=layer,
            )
            if net_name:
                net = graph.nets.setdefault(net_name, Net(name=net_name))
                net.pins.append(pin)
        centroid = None
        if pad_centers:
            centroid = (
                round(sum(p[0] for p in pad_centers) / len(pad_centers), 6),
                round(sum(p[1] for p in pad_centers) / len(pad_centers), 6),
            )
        graph.placements[comp.ref] = Placement(
            ref=comp.ref,
            x_mm=x,
            y_mm=y,
            rotation_deg=rot,
            side=side,  # type: ignore[arg-type]
            pads_centroid=centroid,
        )

    return graph


def load_graph(path: str | Path) -> DesignGraph:
    from ..kicad.project import open_project

    return build_design_graph(open_project(path))

# Long-running servers (API, MCP) recompute the same graph for every request
# while nothing on disk changed; on slower machines a single parse of even a
# small hierarchy costs hundreds of milliseconds. KiCad files are the source of
# truth and every mutation path writes through them, so (mtime_ns, size) is a
# sound invalidation key. The hierarchy file list is cached under the same key
# discipline: sheet references live inside those files, so the discovered set
# cannot change while every known file is unchanged.
_graph_lock = threading.RLock()
_graph_cache: dict[tuple[str, str], tuple[tuple[tuple[str, int, int], ...], DesignGraph]] = {}
_hierarchy_cache: dict[str, tuple[tuple[tuple[str, int, int], ...], list[Path]]] = {}
_GRAPH_CACHE_LIMIT = 32


def _file_signature(path: Path) -> tuple[str, int, int]:
    try:
        stat = path.stat()
        return (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return (str(path), -1, -1)


def _hierarchy_files_cached(sch_path: Path) -> list[Path]:
    key = str(sch_path)
    with _graph_lock:
        entry = _hierarchy_cache.get(key)
    if entry is not None:
        signatures, files = entry
        if tuple(_file_signature(path) for path in files) == signatures:
            return list(files)
    files = schematic_hierarchy_files(sch_path)
    signatures = tuple(_file_signature(path) for path in files)
    with _graph_lock:
        _hierarchy_cache[key] = (signatures, files)
    return files


def cached_design_graph(project: Project) -> DesignGraph:
    """Return a memoized design graph, recomputed only when source files change.

    The returned object is shared; callers must treat it as read-only.
    Computation happens under the lock: after a file change invalidates an
    entry, the request wave that arrives together would otherwise all miss and
    redundantly re-parse the same files (the parse is GIL-bound, so nothing
    parallelizes anyway).
    """
    key = (str(project.sch_path), str(project.pcb_path))
    with _graph_lock:
        files = [*_hierarchy_files_cached(project.sch_path), project.pcb_path]
        signature = tuple(_file_signature(path) for path in files)
        entry = _graph_cache.get(key)
        if entry is not None and entry[0] == signature:
            return entry[1]
        graph = build_design_graph(project)
        while len(_graph_cache) >= _GRAPH_CACHE_LIMIT:
            oldest = next(iter(_graph_cache))
            del _graph_cache[oldest]
        _graph_cache[key] = (signature, graph)
        return graph


def invalidate_design_graph_cache() -> None:
    """Drop all memoized graphs and hierarchy file lists (used by tests)."""
    with _graph_lock:
        _graph_cache.clear()
        _hierarchy_cache.clear()

