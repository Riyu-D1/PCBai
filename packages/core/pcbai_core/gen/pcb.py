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

from ..kicad.sexpr import Node, children, first_child, node_name
from .expand import ExpandedDesign
from .schematic import B, Q
from .symbols import FootprintInfo, load_footprint, load_library, rotate_kicad_point


def _uuid() -> str:
    return str(uuidlib.uuid4())


def _mm(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text if text != "-0" else "0"


class PlacementError(ValueError):
    """Raised when a spec cannot be placed without component/keepout overlap."""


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
    """Deterministically place components inside the board outline.

    The heuristic is intentionally simple: mounting holes in corners,
    connectors/headers along requested edges, modules near the centre, and
    everything else scan-packed on a coarse grid. Scan-packing tracks the
    bounding boxes and footprint keepouts of parts already placed. If a dense
    design cannot be packed without overlap, placement fails explicitly rather
    than silently writing a board that violates the keepout.
    """
    placements: dict[str, Placement] = {}
    margin = 5.0

    def sort_key(comp: object) -> int:
        order = {"corner": 0, "edge_left": 1, "edge_right": 2, "edge_bottom": 3, "center": 4, "near_module": 5, "free": 6}
        return order.get(getattr(comp, "placement", "free"), 6)

    comps = sorted(design.components, key=sort_key)
    sizes: dict[str, tuple[float, float]] = {}
    footprints: dict[str, FootprintInfo] = {}
    for comp in comps:
        fp = load_footprint(comp.footprint.split(":")[-1])
        footprints[comp.ref] = fp
        sizes[comp.ref] = (max(fp.width_mm, 2.0), max(fp.height_mm, 2.0))

    def axis_size(ref: str, rotation: float) -> tuple[float, float]:
        w, h = sizes[ref]
        if int(rotation) % 180:
            return h, w
        return w, h

    def vertical_rotation(w: float, h: float, side: str) -> float:
        # USB-C connectors are wider than deep and their KiCad footprints face
        # outward with +/-90 degree rotations. Pin headers are taller than
        # wide and already run vertically at rotation 0.
        if w > h:
            return 90.0 if side == "left" else 270.0
        return 0.0

    def horizontal_rotation(w: float, h: float) -> float:
        return 90.0 if h > w else 0.0

    def bbox(px: float, py: float, w: float, h: float) -> tuple[float, float, float, float]:
        return (px - w / 2, py - h / 2, px + w / 2, py + h / 2)

    def overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
        return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]

    occupied: list[tuple[float, float, float, float]] = []

    def placement_rects(ref: str, placement: Placement) -> list[tuple[float, float, float, float]]:
        w, h = axis_size(ref, placement.rotation)
        rects = [bbox(placement.x, placement.y, w, h)]
        fp = footprints[ref]
        # Keepout zones are exclusion geometry in their own right. They often
        # sit inside the module bbox (as on ESP32 antenna areas), but treating
        # them separately means a foreign pad can never be placed there even
        # when a denser board defeats the simple scan-packer.
        for keepout in fp.keepouts:
            local_cx = (keepout.min_x + keepout.max_x) / 2
            local_cy = (keepout.min_y + keepout.max_y) / 2
            rel_x = local_cx - fp.center_x
            rel_y = local_cy - fp.center_y
            rx, ry = rotate_kicad_point(rel_x, rel_y, placement.rotation)
            kw = keepout.max_x - keepout.min_x
            kh = keepout.max_y - keepout.min_y
            if int(placement.rotation) % 180:
                kw, kh = kh, kw
            rects.append(bbox(placement.x + rx, placement.y + ry, kw, kh))
        return rects

    def remember(ref: str, placement: Placement) -> None:
        occupied.extend(placement_rects(ref, placement))

    # corner mounting holes first; extra holes use midpoint positions on the
    # left/right edges rather than pretending a fifth corner exists.
    corners = [
        (margin, margin),
        (width - margin, margin),
        (margin, height - margin),
        (width - margin, height - margin),
    ]
    for corner_idx, comp in enumerate([c for c in comps if c.placement == "corner"]):
        if corner_idx < len(corners):
            cx, cy = corners[corner_idx]
        else:
            cx = margin if corner_idx % 2 == 0 else width - margin
            cy = height / 2
        placement = Placement(comp.ref, round(cx, 3), round(cy, 3), 0.0)
        placements[comp.ref] = placement
        remember(comp.ref, placement)

    # Edge components. Their stacking cursor uses the axis-aligned dimension,
    # not the unrotated footprint dimension.
    edge_left_y = margin + 3.0
    edge_right_y = margin + 3.0
    edge_comps = [c for c in comps if c.placement in {"edge_left", "edge_right", "edge_bottom"}]
    bottom_comps = [c for c in edge_comps if c.placement == "edge_bottom"]
    deferred_bottom: list[object] = []

    def measure_bottom_row() -> float:
        row_width = 0.0
        for comp in bottom_comps:
            w, h = sizes[comp.ref]
            row_width += axis_size(comp.ref, horizontal_rotation(w, h))[0] + 2.5
        return max(0.0, row_width - 2.5)

    bottom_width = measure_bottom_row()
    ideal_bottom_x = max(0.0, (width - bottom_width) / 2)

    def bottom_row_collides(start_x: float) -> bool:
        cursor = start_x
        for comp in bottom_comps:
            w, h = sizes[comp.ref]
            rotation = horizontal_rotation(w, h)
            ew, eh = axis_size(comp.ref, rotation)
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else margin
            box = bbox(cursor + ew / 2, height - inset - eh / 2, ew + 0.5, eh + 0.5)
            if any(overlaps(box, other) for other in occupied):
                return True
            cursor += ew + 2.5
        return False

    def choose_bottom_start() -> float | None:
        candidates: list[float] = []
        max_start = max(0.0, width - bottom_width)
        steps = int(max_start / 0.25)
        for step in range(steps + 1):
            candidate = round(step * 0.25, 3)
            if not bottom_row_collides(candidate):
                candidates.append(candidate)
        if not candidates:
            return None
        ideal = max(0.0, (width - bottom_width) / 2)
        return min(candidates, key=lambda x: (abs(x - ideal), x))

    edge_bottom_x = ideal_bottom_x
    if bottom_comps:
        chosen = choose_bottom_start()
        while chosen is None and any("USB_C_Receptacle" not in comp.footprint for comp in bottom_comps):
            for comp in reversed(bottom_comps):
                if "USB_C_Receptacle" not in comp.footprint:
                    bottom_comps.remove(comp)
                    deferred_bottom.append(comp)
                    break
            bottom_width = measure_bottom_row()
            chosen = choose_bottom_start()
        if chosen is not None:
            edge_bottom_x = chosen
    right_comps = [c for c in edge_comps if c.placement == "edge_right"]
    right_height = 0.0
    for comp in right_comps:
        w, h = sizes[comp.ref]
        rotation = vertical_rotation(w, h, "right")
        right_height += axis_size(comp.ref, rotation)[1] + 2.5
    balance_right_edges = len(right_comps) > 1 and right_height > height - margin * 2
    right_index = 0
    for comp in edge_comps:
        if comp in deferred_bottom:
            continue
        w, h = sizes[comp.ref]
        edge_kind = comp.placement
        if edge_kind == "edge_right" and balance_right_edges:
            edge_kind = "edge_right" if right_index % 2 == 0 else "edge_left"
            right_index += 1
        if edge_kind == "edge_left":
            rotation = vertical_rotation(w, h, "left")
            ew, eh = axis_size(comp.ref, rotation)
            cy = edge_left_y + eh / 2
            edge_left_y += eh + 2.5
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else 2.5
            placement = Placement(comp.ref, round(margin + inset + ew / 2, 3), round(cy, 3), rotation)
        elif edge_kind == "edge_right":
            rotation = vertical_rotation(w, h, "right")
            ew, eh = axis_size(comp.ref, rotation)
            cy = edge_right_y + eh / 2
            edge_right_y += eh + 2.5
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else 2.5
            placement = Placement(comp.ref, round(width - margin - inset - ew / 2, 3), round(cy, 3), rotation)
        else:
            rotation = horizontal_rotation(w, h)
            ew, eh = axis_size(comp.ref, rotation)
            cx = edge_bottom_x + ew / 2
            edge_bottom_x += ew + 2.5
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else margin
            placement = Placement(comp.ref, round(cx, 3), round(height - inset - eh / 2, 3), rotation)
        placements[comp.ref] = placement
        remember(comp.ref, placement)

    # Bounds of the scan-pack interior after edge parts.
    left_band = margin
    right_band = width - margin
    for ref, placement in placements.items():
        edge_comp = next((c for c in comps if c.ref == ref), None)
        if edge_comp is None:
            continue
        ew, eh = axis_size(ref, placement.rotation)
        if edge_comp.placement in {"edge_left", "edge_right"}:
            if placement.x < width / 2:
                left_band = max(left_band, placement.x + ew / 2 + 2.0)
            else:
                right_band = min(right_band, placement.x - ew / 2 - 2.0)

    # Centre modules, with their reserved keepout entered before scan-packing.
    center_comps = [c for c in comps if c.placement == "center"]
    center_x = (left_band + right_band) / 2
    center_y = height / 2
    total_center_h = sum(axis_size(c.ref, 0.0)[1] for c in center_comps) + max(0, len(center_comps) - 1) * 2.0
    cy = center_y - total_center_h / 2
    for comp in center_comps:
        w, h = axis_size(comp.ref, 0.0)
        placement = Placement(comp.ref, round(center_x, 3), round(cy + h / 2, 3), 0.0)
        placements[comp.ref] = placement
        remember(comp.ref, placement)
        cy += h + 2.0

    def collides(px: float, py: float, w: float, h: float) -> bool:
        box = bbox(px, py, w, h)
        return any(overlaps(box, other) for other in occupied)

    # Scan-pack free and near-module parts. A 1mm grid is coarse enough to be
    # fast and fine enough for 0603 passives. The inflated boxes provide a
    # minimum courtyard/copper working gap; exact spacing remains DRC's job.
    scan_comps = [
        c
        for c in comps
        if c.placement not in {"corner", "edge_left", "edge_right", "edge_bottom", "center"} or c in deferred_bottom
    ]
    for comp in scan_comps:
        w, h = sizes[comp.ref]
        scan_rotation = horizontal_rotation(w, h) if comp in deferred_bottom else 0.0
        w, h = axis_size(comp.ref, scan_rotation)
        scan_x0 = max(left_band + 0.8 + w / 2, margin + w / 2)
        scan_x1 = min(right_band - 0.8 - w / 2, width - margin - w / 2)
        scan_y0 = margin + 0.8 + h / 2
        scan_y1 = height - margin - 0.8 - h / 2
        scan_placement: Placement | None = None
        y = scan_y0
        while scan_placement is None and y <= scan_y1 + 1e-6:
            x = scan_x0
            while x <= scan_x1 + 1e-6:
                if not collides(x, y, w + 0.8, h + 0.8):
                    scan_placement = Placement(comp.ref, round(x, 3), round(y, 3), scan_rotation)
                    break
                x += 1.0
            y += 1.0
        if scan_placement is None:
            raise PlacementError(
                f"cannot place {comp.ref} ({comp.footprint}) on a {width:g} × {height:g} mm board "
                "without overlapping another footprint or keepout; increase board.size_mm"
            )
        placements[comp.ref] = scan_placement
        remember(comp.ref, scan_placement)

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
    fields: dict[str, str] | None = None,
) -> list[Node]:
    fp = load_footprint(footprint_name.split(":")[-1])
    node = deepcopy(fp.node)
    out: list[Node] = ["footprint", Q(footprint_name)]

    # `placement` is the desired centre of the footprint bounding box. KiCad's
    # `at` is the footprint origin, which is pin 1 for many connectors.
    rcx, rcy = rotate_kicad_point(fp.center_x, fp.center_y, placement.rotation)
    origin_x = round(placement.x - rcx, 4)
    origin_y = round(placement.y - rcy, 4)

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
        if name == "zone":
            # Unlike pads and footprint graphics, zones embedded in footprints
            # are stored in absolute board coordinates in .kicad_pcb files.
            # KiCad-written boards confirm this; copying the library-local
            # polygon unchanged makes the keepout land near the board origin
            # and also produces lib_footprint_mismatch in DRC.
            def transform_xy(nodes: list[Node]) -> None:
                for item in nodes:
                    if not isinstance(item, list):
                        continue
                    if node_name(item) == "xy" and len(item) >= 3:
                        lx, ly = float(str(item[1])), float(str(item[2]))
                        rx, ry = rotate_kicad_point(lx, ly, placement.rotation)
                        if placement.side != "Top":
                            rx = -rx
                        item[1] = _mm(origin_x + rx)
                        item[2] = _mm(origin_y + ry)
                    else:
                        transform_xy(item)

            for polygon in children(child, "polygon"):
                transform_xy(polygon)
        if name in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly", "fp_text", "fp_curve") and not any(
            isinstance(c, list) and node_name(c) == "uuid" for c in child
        ):
            child.append(["uuid", Q(_uuid())])
        out.append(child)

    # insert required placement nodes right after the footprint name
    insert_at = 2
    at_node: list[Node] = ["at", str(origin_x), str(origin_y)]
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
    for field_name, field_value in sorted((fields or {}).items()):
        replaced = False
        for child in children(out, "property"):
            if len(child) > 2 and str(child[1]) == field_name:
                child[2] = Q(field_value)
                replaced = True
                break
        if not replaced:
            out.append([
                "property",
                Q(field_name),
                Q(field_value),
                ["at", "0", "0", "0"],
                ["hide", "yes"],
                ["layer", Q("F.Fab")],
                ["uuid", Q(_uuid())],
                ["effects", ["font", ["size", "1.27", "1.27"]]],
            ])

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
    sheet_path = "/" + sheet_uuid if sheet_uuid else "/"
    footprints: list[list[Node]] = []
    comp_by_ref = {c.ref: c for c in design.components}
    for ref, placement in sorted(placements.items()):
        comp = comp_by_ref[ref]
        pad_nets: dict[str, str] = {}
        fp = load_footprint(comp.footprint.split(":")[-1])
        lib_info = load_library().get(comp.lib_id)
        pin_names = {p.number: p.name for p in lib_info.pins} if lib_info else {}
        for pad in fp.pads:
            net = design.pin_net.get((ref, pad.number))
            if net:
                pad_nets[pad.number] = net
            elif pad.number and pad.pad_type != "np_thru_hole":
                pin_name = pin_names.get(pad.number, f"Pad{pad.number}").replace(" ", "_")
                pad_nets[pad.number] = f"unconnected-({ref}-{pin_name}-Pad{pad.number})"
        footprints.append(
            embed_footprint(ref, comp.value, f"pcbai:{fp.name}", placement, pad_nets, sheet_path, sheetfile, comp.fields)
        )

    assigned_nets: set[str] = set()
    for fp_node in footprints:
        for pad_node in children(fp_node, "pad"):
            for net_node in children(pad_node, "net"):
                if isinstance(net_node, list) and len(net_node) > 1:
                    assigned_nets.add(str(net_node[1]))
    net_names = sorted({*design.nets.keys(), *assigned_nets})
    net_nodes: list[Node] = [["net", "0", Q("")]]
    for i, name in enumerate(net_names, start=1):
        net_nodes.append(["net", str(i), Q(name)])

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
                ["connect_pads", B("yes"), ["clearance", "0.15"]],
                ["min_thickness", "0.15"],
                ["fill", B("yes"), ["thermal_gap", "0.15"], ["thermal_bridge_width", "0.25"], ["island_removal_mode", "0"]],
                ["polygon", ["pts",
                             ["xy", str(x0), str(y0)], ["xy", str(x1), str(y0)],
                             ["xy", str(x1), str(y1)], ["xy", str(x0), str(y1)]]],
            ])

    root: list[Node] = ["kicad_pcb", *header, *net_nodes, *footprints, *outline, *zones]
    return root, placements

def apply_traces(pcb: list[Node], traces: list[dict[str, object]], vias_data: list[dict[str, object]] | None = None) -> int:
    """Write routed traces into the board as segment nodes.

    Returns the number of segments added. Only point-to-point polyline
    segments are emitted; anything malformed is skipped so a partial router
    response can never corrupt the board file.
    """
    added = 0
    segments: list[list[Node]] = []
    vias: list[list[Node]] = []
    for via in vias_data or []:
        net = str(via.get("net", ""))
        if not net:
            continue
        try:
            x = round(float(str(via.get("x", 0.0))), 4)
            y = round(float(str(via.get("y", 0.0))), 4)
            size = round(float(str(via.get("size", 0.6))), 4)
            drill = round(float(str(via.get("drill", 0.3))), 4)
        except (TypeError, ValueError):
            continue
        vias.append([
            "via",
            ["at", str(x), str(y)],
            ["size", str(size)],
            ["drill", str(drill)],
            ["layers", Q("F.Cu"), Q("B.Cu")],
            ["net", Q(net)],
            ["uuid", Q(_uuid())],
        ])
        added += 1
    unique_vias: list[list[Node]] = []
    seen_vias: set[tuple[object, ...]] = set()
    duplicate_count = 0
    for via_node in vias:
        at = first_child(via_node, "at")
        net_node = first_child(via_node, "net")
        if at is None:
            continue
        key = tuple(at[1:3]) + ((net_node[1] if net_node and len(net_node) > 1 else ""),)
        if key in seen_vias:
            duplicate_count += 1
            continue
        seen_vias.add(key)
        unique_vias.append(via_node)
    vias = unique_vias
    added -= duplicate_count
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
    pcb[insert_at:insert_at] = [*segments, *vias]
    return added

