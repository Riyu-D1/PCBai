"""Deterministic PCB generation: footprints, placement, outline, zones.

Routing is *not* done here — see router_bridge.py. Nets that are not routed
are honestly reported as unrouted; a board with an unrouted ratsnest is a
valid draft, a fake one is not.
"""

from __future__ import annotations

import math
import uuid as uuidlib
from copy import deepcopy
from dataclasses import dataclass
from typing import cast

from ..kicad.sexpr import Node, first_child, node_name
from .expand import ExpandedDesign
from .schematic import B, Q
from .symbols import load_footprint


def _uuid() -> str:
    return str(uuidlib.uuid4())


@dataclass
class Placement:
    ref: str
    x: float
    y: float
    rotation: float
    side: str = "Top"


def plan_placement(
    design: ExpandedDesign, width: float, height: float
) -> dict[str, Placement]:
    """Simple deterministic placement heuristics.

    edge connectors on the left/right/bottom edges, the module roughly
    centered, small parts tiled in a grid inside the board, mounting holes in
    the corners. Overlap-free is not guaranteed for dense designs; DRC will
    say so honestly.
    """
    placements: dict[str, Placement] = {}
    margin = 5.0

    corners = [
        (margin, margin),
        (width - margin, margin),
        (margin, height - margin),
        (width - margin, height - margin),
    ]
    corner_idx = 0
    edge_left_y = margin + 5.0
    edge_right_y = margin + 5.0
    edge_bottom_x = margin + 8.0
    grid_x = margin + 4.0
    grid_y = margin + 4.0
    grid_row_height = 0.0

    # order: corners first, then edges, then center modules, then free parts
    def sort_key(comp: object) -> int:
        order = {"corner": 0, "edge_left": 1, "edge_right": 2, "edge_bottom": 3, "center": 4, "near_module": 5, "free": 6}
        return order.get(getattr(comp, "placement", "free"), 6)

    comps = sorted(design.components, key=sort_key)
    sizes: dict[str, tuple[float, float]] = {}
    for comp in comps:
        fp = load_footprint(comp.footprint.split(":")[-1])
        sizes[comp.ref] = (max(fp.width_mm, 2.0), max(fp.height_mm, 2.0))

    # reserve horizontal bands so free parts never collide with edge connectors
    left_band = margin
    for comp in comps:
        if comp.placement == "edge_left":
            w, h = sizes[comp.ref]
            left_band = max(left_band, margin + h + 2.0)  # rotated 90deg: height becomes depth
    right_band = width - margin
    for comp in comps:
        if comp.placement == "edge_right":
            w, h = sizes[comp.ref]
            right_band = min(right_band, width - margin - h - 2.0)

    grid_x = left_band + 2.0
    grid_y = margin + 4.0

    # reserve the centred module's bounding box so free parts route around it
    reserved: list[tuple[float, float, float, float]] = []
    for comp in comps:
        if comp.placement == "center":
            w, h = sizes[comp.ref]
            cx = (left_band + right_band) / 2
            cy = height / 2
            reserved.append((cx - w / 2 - 1.5, cy - h / 2 - 1.5, cx + w / 2 + 1.5, cy + h / 2 + 1.5))

    def collides(px: float, py: float, w: float, h: float) -> bool:
        x0, y0, x1, y1 = px - w / 2, py - h / 2, px + w / 2, py + h / 2
        for rx0, ry0, rx1, ry1 in reserved:
            if x0 < rx1 and x1 > rx0 and y0 < ry1 and y1 > ry0:
                return True
        return False

    for comp in comps:
        w, h = sizes[comp.ref]
        kind = comp.placement
        if kind == "corner":
            cx, cy = corners[corner_idx % len(corners)]
            corner_idx += 1
            placements[comp.ref] = Placement(comp.ref, round(cx, 3), round(cy, 3), 0.0)
        elif kind == "edge_left":
            placements[comp.ref] = Placement(comp.ref, round(margin + h / 2, 3), round(edge_left_y + w / 2, 3), 90.0)
            edge_left_y += w + 2.5
        elif kind == "edge_right":
            placements[comp.ref] = Placement(comp.ref, round(width - margin - h / 2, 3), round(edge_right_y + w / 2, 3), 270.0)
            edge_right_y += w + 2.5
        elif kind == "edge_bottom":
            placements[comp.ref] = Placement(comp.ref, round(edge_bottom_x + w / 2, 3), round(height - margin - h / 2, 3), 0.0)
            edge_bottom_x += w + 2.5
        elif kind == "center":
            placements[comp.ref] = Placement(comp.ref, round((left_band + right_band) / 2, 3), round(height / 2, 3), 0.0)
        else:
            placed = False
            for _attempt in range(200):
                if grid_x + w > right_band - 1.0:
                    grid_x = left_band + 2.0
                    grid_y += grid_row_height + 2.0
                    grid_row_height = 0.0
                px, py = grid_x + w / 2, grid_y + h / 2
                if not collides(px, py, w, h):
                    placements[comp.ref] = Placement(comp.ref, round(px, 3), round(py, 3), 0.0)
                    grid_x += w + 2.0
                    grid_row_height = max(grid_row_height, h)
                    placed = True
                    break
                grid_x += 2.0
            if not placed:
                # give up gracefully at the bottom of the board; DRC will say so
                placements[comp.ref] = Placement(comp.ref, round(grid_x + w / 2, 3), round(height - margin - h / 2, 3), 0.0)
    return placements


def auto_board_size(design: ExpandedDesign) -> tuple[float, float]:
    """Estimate a board size from footprint areas when the spec says auto."""
    area = 0.0
    for comp in design.components:
        try:
            fp = load_footprint(comp.footprint.split(":")[-1])
            area += fp.width_mm * fp.height_mm
        except Exception:
            area += 25.0
    side = math.sqrt(area * 2.2) + 12.0
    w = min(max(round(side / 5) * 5.0, 25.0), 100.0)
    h = min(max(round(side * 0.75 / 5) * 5.0, 20.0), 100.0)
    return (w, h)


def embed_footprint(
    comp_ref: str,
    value: str,
    footprint_name: str,
    placement: Placement,
    pad_nets: dict[str, str],
    sheet_path: str,
    sheetfile: str,
) -> list[Node]:
    fp = load_footprint(footprint_name)
    node = deepcopy(fp.node)
    out: list[Node] = ["footprint", Q(fp.name)]

    for child in node[1:]:
        if not isinstance(child, list):
            continue
        name = node_name(child)
        if name in ("version", "generator", "layer", "embedded_fonts"):
            continue
        if name == "property" and len(child) > 2:
            key = str(child[1])
            if key == "Reference":
                child[2] = Q(comp_ref)
            elif key == "Value":
                child[2] = Q(value)
        if name == "pad":
            padnum = str(child[1])
            # strip any existing net, then assign ours
            child[:] = [c for c in child if not (isinstance(c, list) and node_name(c) == "net")]
            net = pad_nets.get(padnum)
            if net:
                child.append(["net", Q(net)])
            # In .kicad_pcb files the pad rotation is stored in the board
            # frame (footprint rotation + library pad rotation), unlike in
            # .kicad_mod where it is footprint-local. Verified against
            # KiCad-written boards: without this, rotated footprints keep
            # unrotated pads and adjacent fine-pitch pads overlap in DRC.
            if placement.rotation:
                at = first_child(child, "at")
                if at is not None:
                    existing = 0.0
                    if len(at) > 3:
                        try:
                            existing = float(str(at[3]))
                            del at[3]
                        except (TypeError, ValueError):
                            del at[3]
                            existing = 0.0
                    total = (existing + placement.rotation) % 360.0
                    if total:
                        at.append(str(total))
            if not any(isinstance(c, list) and node_name(c) == "uuid" for c in child):
                child.append(["uuid", Q(_uuid())])
        if name in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly", "fp_text", "fp_curve") and not any(
            isinstance(c, list) and node_name(c) == "uuid" for c in child
        ):
            child.append(["uuid", Q(_uuid())])
        out.append(child)

    # insert required placement nodes right after the footprint name
    insert_at = 2
    at_node: list[Node] = ["at", str(placement.x), str(placement.y)]
    if placement.rotation:
        at_node.append(str(placement.rotation))
    header: list[Node] = [
        ["layer", Q("F.Cu" if placement.side == "Top" else "B.Cu")],
        ["uuid", Q(_uuid())],
        at_node,
    ]
    out[insert_at:insert_at] = header

    # schematic linkage before graphics: append near the end, order is not
    # strict in KiCad 10 for these nodes.
    out.append(["path", Q(sheet_path)])
    out.append(["sheetname", Q("/")])
    out.append(["sheetfile", Q(sheetfile)])
    out.append(["embedded_fonts", B("no")])
    return out


def build_pcb(
    design: ExpandedDesign,
    width: float,
    height: float,
    shape: str = "rect",
    project: str = "pcbai",
    sheetfile: str = "pcbai.kicad_sch",
    sheet_uuid: str = "",
) -> tuple[list[Node], dict[str, Placement]]:
    placements = plan_placement(design, width, height)

    header: list[Node] = [
        ["version", "20260206"],
        ["generator", "pcbnew"],
        ["generator_version", Q("10.0")],
        ["general", ["thickness", "1.6"], ["legacy_teardrops", B("no")]],
        ["paper", Q("A4")],
        ["layers",
         ["0", Q("F.Cu"), B("signal")],
         ["2", Q("B.Cu"), B("signal")],
         ["13", Q("F.Paste"), B("user")],
         ["15", Q("B.Paste"), B("user")],
         ["5", Q("F.SilkS"), B("user"), Q("F.Silkscreen")],
         ["7", Q("B.SilkS"), B("user"), Q("B.Silkscreen")],
         ["1", Q("F.Mask"), B("user")],
         ["3", Q("B.Mask"), B("user")],
         ["17", Q("Dwgs.User"), B("user"), Q("User.Drawings")],
         ["19", Q("Cmts.User"), B("user"), Q("User.Comments")],
         ["25", Q("Edge.Cuts"), B("user")],
         ["27", Q("Margin"), B("user")],
         ["31", Q("F.CrtYd"), B("user"), Q("F.Courtyard")],
         ["29", Q("B.CrtYd"), B("user"), Q("B.Courtyard")],
         ["35", Q("F.Fab"), B("user")],
         ["33", Q("B.Fab"), B("user")]],
        ["setup",
         ["pad_to_mask_clearance", "0"],
         ["allow_soldermask_bridges_in_footprints", B("no")],
         ["grid_origin", "0", "0"],
         ["pcbplotparams", ["layerselection", "0x00000000_00000000_55555555_5755f5ff"]],
        ],
    ]

    # net declarations: 0 is always the empty net
    net_names = sorted(design.nets.keys())
    net_nodes: list[Node] = [["net", "0", Q("")]]
    for i, name in enumerate(net_names, start=1):
        net_nodes.append(["net", str(i), Q(name)])

    sheet_path = "/" + sheet_uuid if sheet_uuid else "/"
    footprints: list[Node] = []
    comp_by_ref = {c.ref: c for c in design.components}
    for ref, placement in sorted(placements.items()):
        comp = comp_by_ref[ref]
        pad_nets: dict[str, str] = {}
        fp = load_footprint(comp.footprint.split(":")[-1])
        for pad in fp.pads:
            net = design.pin_net.get((ref, pad.number))
            if net:
                pad_nets[pad.number] = net
        footprints.append(
            embed_footprint(ref, comp.value, fp.name, placement, pad_nets, sheet_path, sheetfile)
        )

    # board outline
    x0, y0, x1, y1 = 0.0, 0.0, round(width, 3), round(height, 3)
    stroke = ["stroke", ["width", "0.05"], ["type", B("solid")]]
    start_node: list[Node] = ["start", str(x0), str(y0)]
    end_node: list[Node] = ["end", str(x1), str(y1)]
    rect: list[Node] = ["gr_rect", start_node, end_node, cast(Node, stroke), ["layer", Q("Edge.Cuts")], ["uuid", Q(_uuid())]]
    outline: list[Node] = [rect]

    # GND zones on both copper layers covering the whole outline
    zones: list[Node] = []
    if "GND" in design.nets:
        for layer in ("F.Cu", "B.Cu"):
            zones.append([
                "zone",
                ["net", Q("GND")],
                ["layer", Q(layer)],
                ["uuid", Q(_uuid())],
                ["name", Q(f"GND.{layer}.1")],
                ["hatch", B("none"), "0.508"],
                ["connect_pads", ["clearance", "0.2"]],
                ["min_thickness", "0.15"],
                ["fill", B("yes"), ["thermal_gap", "0.2"], ["thermal_bridge_width", "0.25"], ["island_removal_mode", "1"]],
                ["polygon", ["pts",
                             ["xy", str(x0), str(y0)], ["xy", str(x1), str(y0)],
                             ["xy", str(x1), str(y1)], ["xy", str(x0), str(y1)]]],
            ])

    root: list[Node] = ["kicad_pcb", *header, *net_nodes, *footprints, *outline, *zones]
    return root, placements

def apply_traces(pcb: list[Node], traces: list[dict[str, object]]) -> int:
    """Write routed traces into the board as segment nodes.

    Returns the number of segments added. Only point-to-point polyline
    segments are emitted; anything malformed is skipped so a partial router
    response can never corrupt the board file.
    """
    added = 0
    segments: list[Node] = []
    for trace in traces:
        net = str(trace.get("net", ""))
        width = trace.get("width_mm", 0.25)
        layer = str(trace.get("layer", "F.Cu"))
        points = trace.get("points")
        if not net or not isinstance(points, list) or len(points) < 2:
            continue
        pts: list[tuple[float, float]] = []
        try:
            for pt in points:
                x, y = pt
                pts.append((round(float(x), 4), round(float(y), 4)))
        except (TypeError, ValueError):
            continue
        for a, b in zip(pts, pts[1:], strict=False):
            if a == b:
                continue
            seg: list[Node] = [
                "segment",
                ["start", str(a[0]), str(a[1])],
                ["end", str(b[0]), str(b[1])],
                ["width", str(width)],
                ["layer", Q(layer)],
                ["net", Q(net)],
                ["uuid", Q(_uuid())],
            ]
            segments.append(seg)
            added += 1
    if not segments:
        return 0
    # insert before the first zone so the file keeps the conventional ordering
    insert_at = len(pcb)
    for i, node in enumerate(pcb):
        if isinstance(node, list) and node and node[0] == "zone":
            insert_at = i
            break
    pcb[insert_at:insert_at] = segments
    return added

