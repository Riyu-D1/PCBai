"""Build a derived DesignGraph from KiCad schematic and PCB files."""

from __future__ import annotations

import math
from pathlib import Path

from ..kicad.project import (
    footprint_name,
    footprint_reference,
    pcb_footprints,
    position,
    property_value,
    schematic_symbols,
    symbol_reference,
)
from ..kicad.sexpr import child_value, children, first_child
from ..models import Component, DesignGraph, Net, Pin, Placement, Project


def truthy(value: str) -> bool:
    return value.lower() in {"yes", "true", "1"}


def falsey(value: str) -> bool:
    return value.lower() in {"no", "false", "0"}


def _component_from_symbol(symbol: list) -> Component:
    ref = symbol_reference(symbol)
    fields: dict[str, str] = {}
    for prop in children(symbol, "property"):
        if len(prop) >= 3 and isinstance(prop[1], str) and isinstance(prop[2], str):
            fields[prop[1]] = prop[2]
    lib = child_value(symbol, "lib_id")
    uuid_node = first_child(symbol, "uuid")
    return Component(
        ref=ref,
        value=fields.get("Value", ""),
        lib_id=lib,
        footprint=fields.get("Footprint", ""),
        dnp=first_child(symbol, "dnp") is not None and not falsey(str(first_child(symbol, "dnp")[1] if len(first_child(symbol, "dnp") or []) > 1 else "yes")),
        in_bom=not (first_child(symbol, "in_bom") is not None and len(first_child(symbol, "in_bom") or []) > 1 and falsey(str(first_child(symbol, "in_bom")[1]))),
        in_pos=not (first_child(symbol, "on_board") is not None and len(first_child(symbol, "on_board") or []) > 1 and falsey(str(first_child(symbol, "on_board")[1]))),
        fields={k: v for k, v in fields.items() if k not in {"Reference", "Value", "Footprint"}},
        sch_uuid=str(uuid_node[1]) if uuid_node and len(uuid_node) > 1 else None,
    )


def _component_from_footprint(fp: list) -> Component:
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
        value=base.value or other.value,
        lib_id=base.lib_id or other.lib_id,
        footprint=base.footprint or other.footprint,
        dnp=base.dnp or other.dnp,
        in_bom=base.in_bom and other.in_bom,
        in_pos=base.in_pos and other.in_pos,
        fields={**other.fields, **base.fields},
        sch_uuid=base.sch_uuid or other.sch_uuid,
        pcb_uuid=base.pcb_uuid or other.pcb_uuid,
    )


def pad_position(fp: list, pad: list) -> tuple[float, float] | None:
    fp_x, fp_y, fp_rot = position(fp)
    at = first_child(pad, "at")
    if not at or len(at) < 3:
        return None
    try:
        px = float(at[1])
        py = float(at[2])
    except (TypeError, ValueError):
        return None
    angle = math.radians(fp_rot)
    x = fp_x + px * math.cos(angle) + py * math.sin(angle)
    y = fp_y - px * math.sin(angle) + py * math.cos(angle)
    return (round(x, 6), round(y, 6))


def build_design_graph(project: Project) -> DesignGraph:
    graph = DesignGraph(source_files=[str(project.sch_path), str(project.pcb_path)])

    for symbol in schematic_symbols(project.sch_path):
        comp = _component_from_symbol(symbol)
        if comp.ref:
            graph.components[comp.ref] = comp

    for fp in pcb_footprints(project.pcb_path):
        comp = _component_from_footprint(fp)
        if not comp.ref:
            continue
        graph.components[comp.ref] = merge_component(comp, graph.components.get(comp.ref, Component(ref=comp.ref)))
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
