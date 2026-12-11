"""Deterministic PCB generation: footprints, placement, outline, zones.

Routing is *not* done here — see router_bridge.py. Nets that are not routed
are honestly reported as unrouted; a board with an unrouted ratsnest is a
valid draft, a fake one is not.
"""

from __future__ import annotations

import contextlib
import math
import uuid as uuidlib
from copy import deepcopy
from dataclasses import dataclass
from typing import cast

from ..kicad.sexpr import Node, SAtom, children, first_child, node_name
from .blocks import GenComponent
from .expand import ExpandedDesign
from .flip import flip_footprint_node_in_place
from .schematic import B, Q
from .symbols import (
    FootprintInfo,
    load_footprint,
    load_library,
    rotate_kicad_point,
    transform_footprint_local_point,
)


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


@dataclass(frozen=True)
class ReferenceLabel:
    """Planned board-frame position for a footprint reference, or an explicit hidden label."""

    x: float = 0.0
    y: float = 0.0
    hidden: bool = False


Rect = tuple[float, float, float, float]


def _rect(cx: float, cy: float, width: float, height: float) -> Rect:
    return (cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)


def _rects_overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _expand_rect(rect: Rect, amount: float) -> Rect:
    return (rect[0] - amount, rect[1] - amount, rect[2] + amount, rect[3] + amount)


def footprint_body_geometry(fp: FootprintInfo) -> tuple[float, float, float, float]:
    """Physical body width, height, and centre offset from the footprint bbox centre."""
    if not fp.keepouts:
        return fp.width_mm, fp.height_mm, 0.0, 0.0
    fab_points: list[tuple[float, float]] = []
    for shape in children(fp.node, "fp_line"):
        layer = first_child(shape, "layer")
        if not (layer and len(layer) > 1 and str(layer[1]) == "F.Fab"):
            continue
        for endpoint_name in ("start", "end"):
            endpoint = first_child(shape, endpoint_name)
            if endpoint and len(endpoint) >= 3:
                with contextlib.suppress(TypeError, ValueError):
                    fab_points.append((float(str(endpoint[1])), float(str(endpoint[2]))))
    if fab_points:
        # Fab geometry is the physical component outline. Add the usual
        # courtyard margin so scan-packing does not depend on zero-width
        # fabrication lines or under-size the ESP32 module body.
        margin_mm = 0.75
        min_x = min(x for x, _y in fab_points) - margin_mm
        max_x = max(x for x, _y in fab_points) + margin_mm
        min_y = min(y for _x, y in fab_points) - margin_mm
        max_y = max(y for _x, y in fab_points) + margin_mm
    else:
        numbered = [pad for pad in fp.pads if pad.number]
        if not numbered:
            return fp.width_mm, fp.height_mm, 0.0, 0.0
        min_x = min(pad.x - pad.width / 2 for pad in numbered) - 0.25
        max_x = max(pad.x + pad.width / 2 for pad in numbered) + 0.25
        min_y = min(pad.y - pad.height / 2 for pad in numbered) - 0.25
        max_y = max(pad.y + pad.height / 2 for pad in numbered) + 0.25
    return (
        max_x - min_x,
        max_y - min_y,
        (min_x + max_x) / 2 - fp.center_x,
        (min_y + max_y) / 2 - fp.center_y,
    )


def footprint_body_rect(fp: FootprintInfo, placement: Placement) -> Rect:
    width, height, body_cx, body_cy = footprint_body_geometry(fp)
    rx, ry = rotate_kicad_point(body_cx, body_cy, placement.rotation)
    if int(placement.rotation) % 180:
        width, height = height, width
    return _rect(placement.x + rx, placement.y + ry, width, height)


def plan_reference_labels(
    design: ExpandedDesign,
    placements: dict[str, Placement],
    width: float,
    height: float,
) -> dict[str, ReferenceLabel]:
    """Place reference designators in free silkscreen space, hiding labels that cannot fit.

    KiCad's silk clearance check compares legends with neighbouring silkscreen,
    courtyards, and solder-mask openings. The exact font/outline geometry is not
    available without pcbnew, so this planner is deliberately conservative: a
    reference must fit outside every component body rectangle plus clearance.
    If no nearby position survives, the reference is hidden rather than emitted
    as illegible or clipped silkscreen.
    """
    footprints = {comp.ref: load_footprint(comp.footprint.split(":")[-1]) for comp in design.components}
    body_rects = {ref: footprint_body_rect(footprints[ref], placement) for ref, placement in placements.items()}
    component_obstacles = [_expand_rect(rect, 0.05) for rect in body_rects.values()]
    labels: dict[str, ReferenceLabel] = {}
    occupied: list[Rect] = list(component_obstacles)
    directions = [
        (0.0, -1.0), (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0),
        (1.0, -1.0), (-1.0, -1.0), (1.0, 1.0), (-1.0, 1.0),
    ]

    for comp in sorted(design.components, key=lambda item: item.ref):
        own = body_rects[comp.ref]
        own_cx = (own[0] + own[2]) / 2
        own_cy = (own[1] + own[3]) / 2
        own_w = own[2] - own[0]
        own_h = own[3] - own[1]
        text_w = max(2.0, len(comp.ref) * 0.85)
        text_h = 1.0
        chosen: ReferenceLabel | None = None
        chosen_rect: Rect | None = None
        # Try all directions at one distance before moving farther away. The
        # 0.25 mm starting gap plus the 0.15 mm expanded label box is
        # intentionally conservative for KiCad's 0.15 mm silk clearance.
        for step in range(15):
            gap = 0.25 + step * 0.5
            for dx, dy in directions:
                norm = math.hypot(dx, dy)
                ux, uy = dx / norm, dy / norm
                tx = (own_w / 2) / abs(ux) if ux else float("inf")
                ty = (own_h / 2) / abs(uy) if uy else float("inf")
                exit_distance = min(tx, ty)
                radius = exit_distance + max(text_w, text_h) / 2 + gap
                cx = own_cx + ux * radius
                cy = own_cy + uy * radius
                candidate_rect = _expand_rect(_rect(cx, cy, text_w, text_h), 0.15)
                if candidate_rect[0] < 0.3 or candidate_rect[1] < 0.3 or candidate_rect[2] > width - 0.3 or candidate_rect[3] > height - 0.3:
                    continue
                if any(_rects_overlap(candidate_rect, obstacle) for obstacle in occupied):
                    continue
                chosen = ReferenceLabel(round(cx, 4), round(cy, 4), False)
                chosen_rect = candidate_rect
                break
            if chosen is not None:
                break
        if chosen is None or chosen_rect is None:
            labels[comp.ref] = ReferenceLabel(hidden=True)
        else:
            labels[comp.ref] = chosen
            occupied.append(chosen_rect)
    return labels


def plan_placement(
    design: ExpandedDesign, width: float, height: float
) -> dict[str, Placement]:
    """Deterministically place components inside the board outline.

    The heuristic is intentionally simple: mounting holes in corners,
    connectors/headers along requested edges, modules near the centre, and
    everything else scan-packed near its electrical anchors. Scan-packing tracks
    the physical body boxes and footprint keepouts of parts already placed; for
    RF modules the module body and antenna keepout are separate obstacles so
    scan-packing follows the real L-shaped exclusion rather than the oversized
    rectangular bounding box. If a dense design cannot be packed without
    overlap, placement fails explicitly rather than silently writing a board
    that violates the keepout.
    """
    placements: dict[str, Placement] = {}
    margin = 5.0

    def sort_key(comp: GenComponent) -> int:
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
        fp = footprints[ref]
        bw, bh, body_cx, body_cy = footprint_body_geometry(fp)
        rx, ry = rotate_kicad_point(body_cx, body_cy, placement.rotation)
        if int(placement.rotation) % 180:
            bw, bh = bh, bw
        rects = [bbox(placement.x + rx, placement.y + ry, bw, bh)]
        # RF keepout zones are exclusion geometry in their own right. For
        # footprints without a large keepout the body geometry above is the
        # full courtyard bbox; for RF modules body and antenna keepout stay
        # separate so scan-packing follows the real L-shaped exclusion rather
        # than the much larger rectangular bounding box.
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

    def collides(px: float, py: float, w: float, h: float) -> bool:
        box = bbox(px, py, w, h)
        return any(overlaps(box, other) for other in occupied)

    def round_inward(value: float, direction: float, digits: int = 4) -> float:
        """Round toward the board interior so a flush edge never moves outside."""
        scale = float(10**digits)
        if direction > 0:
            return float(math.ceil((value - 1e-9) * scale)) / scale
        if direction < 0:
            return float(math.floor((value + 1e-9) * scale)) / scale
        return round(value, digits)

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
    edge_comps = [c for c in comps if c.placement in {"edge_left", "edge_right", "edge_bottom"}]
    bottom_comps = [c for c in edge_comps if c.placement == "edge_bottom"]
    deferred_bottom: list[GenComponent] = []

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
    def planned_bottom_rects() -> list[tuple[float, float, float, float]]:
        rects: list[tuple[float, float, float, float]] = []
        cursor = edge_bottom_x
        for comp in bottom_comps:
            w, h = sizes[comp.ref]
            rotation = horizontal_rotation(w, h)
            ew, eh = axis_size(comp.ref, rotation)
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else margin
            hypothetical = Placement(comp.ref, round(cursor + ew / 2, 4), round_inward(height - inset - eh / 2, -1.0), rotation)
            rects.extend(placement_rects(comp.ref, hypothetical))
            cursor += ew + 2.5
        return rects

    right_comps = [c for c in edge_comps if c.placement == "edge_right"]
    right_height = 0.0
    for comp in right_comps:
        w, h = sizes[comp.ref]
        rotation = vertical_rotation(w, h, "right")
        right_height += axis_size(comp.ref, rotation)[1] + 2.5
    balance_right_edges = len(right_comps) > 1 and right_height > height - margin * 2
    edge_assignment: dict[str, str] = {}
    right_index = 0
    for comp in edge_comps:
        edge_kind = comp.placement
        if edge_kind == "edge_right" and balance_right_edges:
            edge_kind = "edge_right" if right_index % 2 == 0 else "edge_left"
            right_index += 1
        edge_assignment[comp.ref] = edge_kind

    def stacked_height(edge: str) -> float:
        total = 0.0
        for item in edge_comps:
            if edge_assignment[item.ref] != edge:
                continue
            item_w, item_h = sizes[item.ref]
            rotation = vertical_rotation(item_w, item_h, edge)
            total += axis_size(item.ref, rotation)[1] + 2.5
        return max(0.0, total - 2.5)

    def edge_items(edge: str) -> list[tuple[GenComponent, float, float, float, float]]:
        items: list[tuple[GenComponent, float, float, float, float]] = []
        for item in edge_comps:
            if edge_assignment[item.ref] != edge:
                continue
            item_w, item_h = sizes[item.ref]
            rotation = vertical_rotation(item_w, item_h, edge)
            ew, eh = axis_size(item.ref, rotation)
            inset = 0.0 if "USB_C_Receptacle" in item.footprint else 2.5
            if edge == "edge_left":
                x = round_inward(margin + inset + ew / 2, 1.0)
            else:
                x = round_inward(width - margin - inset - ew / 2, -1.0)
            items.append((item, x, rotation, ew, eh))
        return items

    def edge_stack_collides(edge: str, start: float) -> bool:
        cursor = start
        bottom_rects = planned_bottom_rects()
        for item, x, rotation, _ew, eh in edge_items(edge):
            hypothetical = Placement(item.ref, x, round(cursor + eh / 2, 4), rotation)
            candidate_rects = placement_rects(item.ref, hypothetical)
            if any(overlaps(candidate, existing) for candidate in candidate_rects for existing in occupied):
                return True
            if any(overlaps(candidate, bottom) for candidate in candidate_rects for bottom in bottom_rects):
                return True
            cursor += eh + 2.5
        return False

    def edge_stack_start(edge: str) -> float:
        # Prefer a centred vertical connector stack, but slide it on a fixed
        # 0.25 mm grid when corner holes or other already-fixed edge hardware
        # occupy the centred interval. If no interval fits, return the centred
        # position and let the final overlap/bounds checks fail honestly (or
        # let auto-size grow the board).
        total_height = stacked_height(edge)
        inset = 1.0
        ideal = inset + max(0.0, (height - inset * 2 - total_height) / 2)
        min_start = inset
        max_start = height - inset - total_height
        if max_start < min_start:
            return ideal
        first = math.ceil((min_start - 1e-9) / 0.25) * 0.25
        candidates: list[float] = []
        candidate = first
        while candidate <= max_start + 1e-9:
            if not edge_stack_collides(edge, candidate):
                candidates.append(round(candidate, 4))
            candidate += 0.25
        if candidates:
            return min(candidates, key=lambda start: (abs(start - ideal), start))
        return ideal

    edge_left_y = edge_stack_start("edge_left")
    edge_right_y = edge_stack_start("edge_right")
    for comp in edge_comps:
        if comp in deferred_bottom:
            continue
        w, h = sizes[comp.ref]
        edge_kind = edge_assignment[comp.ref]
        if edge_kind == "edge_left":
            rotation = vertical_rotation(w, h, "left")
            ew, eh = axis_size(comp.ref, rotation)
            cy = edge_left_y + eh / 2
            edge_left_y += eh + 2.5
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else 2.5
            placement = Placement(comp.ref, round_inward(margin + inset + ew / 2, 1.0), round(cy, 4), rotation)
        elif edge_kind == "edge_right":
            rotation = vertical_rotation(w, h, "right")
            ew, eh = axis_size(comp.ref, rotation)
            cy = edge_right_y + eh / 2
            edge_right_y += eh + 2.5
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else 2.5
            placement = Placement(comp.ref, round_inward(width - margin - inset - ew / 2, -1.0), round(cy, 4), rotation)
        else:
            rotation = horizontal_rotation(w, h)
            ew, eh = axis_size(comp.ref, rotation)
            cx = edge_bottom_x + ew / 2
            edge_bottom_x += ew + 2.5
            inset = 0.0 if "USB_C_Receptacle" in comp.footprint else margin
            placement = Placement(comp.ref, round(cx, 4), round_inward(height - inset - eh / 2, -1.0), rotation)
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
        py = cy + h / 2
        fp = footprints[comp.ref]
        # RF modules with an asymmetric antenna keepout belong at a board
        # edge, not buried in the middle of the copper area. The vendored
        # ESP32 footprint stores the antenna keepout on negative Y, so align
        # that keepout near the top edge and let the module body hang below
        # it. The normal centred stack remains the fallback for non-RF or
        # multi-module designs.
        if len(center_comps) == 1 and fp.keepouts:
            antenna_edge = min((keepout.min_y for keepout in fp.keepouts), default=0.0)
            if antenna_edge < fp.center_y - 5.0:
                edge_py = 1.0 - (antenna_edge - fp.center_y)
                if edge_py + h / 2 <= height - margin:
                    py = edge_py
        placement = Placement(comp.ref, round(center_x, 3), round(py, 3), 0.0)
        placements[comp.ref] = placement
        remember(comp.ref, placement)
        cy += h + 2.0

    # Connectivity model used to seed scan-packing. Power nets are deliberately
    # not treated as global affinity: everything connects to them, so naive
    # averaging pulls decoupling parts toward headers and connectors instead of
    # the powered module in their own block.
    net_to_pins: dict[str, list[tuple[str, str]]] = {}
    comp_pins: dict[str, list[tuple[str, str]]] = {}
    for (pin_ref, pin_number), net_name in design.pin_net.items():
        net_to_pins.setdefault(net_name, []).append((pin_ref, pin_number))
        comp_pins.setdefault(pin_ref, []).append((pin_number, net_name))

    comp_by_ref = {comp.ref: comp for comp in comps}

    def board_pad_point(ref: str, pin_number: str) -> tuple[float, float] | None:
        placement = placements.get(ref)
        comp = comp_by_ref.get(ref)
        if placement is None or comp is None:
            return None
        fp = footprints[ref]
        pad = next((item for item in fp.pads if item.number == pin_number), None)
        if pad is None:
            return None
        rx, ry = rotate_kicad_point(pad.x - fp.center_x, pad.y - fp.center_y, placement.rotation)
        if placement.side != "Top":
            rx = -rx
        return placement.x + rx, placement.y + ry

    def same_block_center(comp: GenComponent) -> GenComponent | None:
        """Return the already-placed multi-pin anchor in this block.

        MCU blocks use an explicit centre hint, but power blocks do not: the
        regulator itself is still the component its input/output capacitors
        must cluster around.
        """
        return next(
            (
                other
                for other in comps
                if other is not comp
                and other.block_id == getattr(comp, "block_id", "")
                and len(comp_pins.get(other.ref, [])) >= 3
                and other.ref in placements
            ),
            None,
        )

    def is_power_decoupler(comp: GenComponent) -> bool:
        pins = comp_pins.get(comp.ref, [])
        if len(pins) != 2:
            return False
        nets = {net for _pin, net in pins}
        return "GND" in nets and any(net in design.power_nets and net != "GND" for net in nets)

    def is_power_chain(comp: GenComponent) -> bool:
        pins = comp_pins.get(comp.ref, [])
        return len(pins) >= 3 and all(net in design.power_nets for _pin, net in pins)

    def anchor_target(comp: GenComponent) -> tuple[float, float] | None:
        weighted: list[tuple[float, float, float]] = []
        center = same_block_center(comp)
        pins = comp_pins.get(comp.ref, [])
        positive_power = {
            net
            for _pin, net in pins
            if net in design.power_nets and net != "GND"
        }
        # A two-pin power decoupler targets the powered pin(s) on its own
        # module. Its GND side is intentionally ignored because large ground
        # pads/thermal vias would pull the body back under the module.
        if center is not None and is_power_decoupler(comp) and positive_power:
            for (other_ref, other_pin), net_name in design.pin_net.items():
                if other_ref == center.ref and net_name in positive_power:
                    point = board_pad_point(other_ref, other_pin)
                    if point is not None:
                        weighted.append((point[0], point[1], 12.0))
        power_chain = is_power_chain(comp)
        seen_power_anchors: set[tuple[str, str]] = set()
        for _pin_number, net_name in pins:
            for other_ref, other_pin in net_to_pins.get(net_name, []):
                if other_ref == comp.ref or other_ref not in placements:
                    continue
                other = comp_by_ref.get(other_ref)
                if other is None:
                    continue
                same_block = other.block_id == comp.block_id
                if net_name in design.power_nets:
                    if center is not None and is_power_decoupler(comp):
                        continue
                    if not same_block and not power_chain:
                        continue
                    # Connectors often expose four parallel power pads. Count
                    # the connected part once so those duplicates do not pull
                    # a regulator harder than the single MCU power pin.
                    key = (other_ref, net_name)
                    if power_chain and key in seen_power_anchors:
                        continue
                    seen_power_anchors.add(key)
                    weight = 6.0 if other.placement == "center" else 3.0
                else:
                    weight = 5.0 if same_block else 3.0
                    if other.placement in {"center", "edge_left", "edge_right", "edge_bottom"}:
                        weight += 1.0
                point = board_pad_point(other_ref, other_pin)
                if point is not None:
                    weighted.append((point[0], point[1], weight))
        if not weighted and center is not None:
            center_placement = placements[center.ref]
            weighted.append((center_placement.x, center_placement.y, 4.0))
        if not weighted:
            return None
        total = sum(weight for _x, _y, weight in weighted)
        return (
            sum(x * weight for x, _y, weight in weighted) / total,
            sum(y * weight for _x, y, weight in weighted) / total,
        )

    # Scan-pack free and near-module parts. A 0.25 mm grid is fine enough for
    # tight decoupling pad spacing. The inflated boxes provide a
    # minimum courtyard/copper working gap; exact spacing remains DRC's job.
    scan_comps = [
        c
        for c in comps
        if c.placement not in {"corner", "edge_left", "edge_right", "edge_bottom", "center"} or c in deferred_bottom
    ]
    for comp in scan_comps:
        base_w, base_h = sizes[comp.ref]
        target = anchor_target(comp)
        scan_rotation = horizontal_rotation(base_w, base_h) if comp in deferred_bottom else 0.0
        w, h = axis_size(comp.ref, scan_rotation)
        scan_x0 = max(left_band + 0.2 + w / 2, margin + w / 2)
        scan_x1 = min(right_band - 0.2 - w / 2, width - margin - w / 2)
        scan_y0 = margin + 0.2 + h / 2
        scan_y1 = height - margin - 0.2 - h / 2
        scan_placement: Placement | None = None
        step = 0.25

        def aligned_start(start: float, target_coord: float | None, grid_step: float = step) -> float:
            if target_coord is None:
                return start
            count = math.ceil((start - target_coord) / grid_step - 1e-9)
            return target_coord + count * grid_step

        def scan_window(
            x0: float,
            x1: float,
            y0: float,
            y1: float,
            target: tuple[float, float] | None = target,
            w: float = w,
            h: float = h,
            step: float = step,
        ) -> tuple[tuple[float, float, float] | None, tuple[float, float] | None]:
            start_x = aligned_start(x0, target[0] if target is not None else None)
            start_y = aligned_start(y0, target[1] if target is not None else None)
            best_key: tuple[float, float, float] | None = None
            best_xy: tuple[float, float] | None = None
            y = start_y
            while y <= y1 + 1e-6:
                x = start_x
                while x <= x1 + 1e-6:
                    if target is None:
                        score = y * 100.0 + x
                    else:
                        # Prefer pad proximity, with a small deterministic grid
                        # tie-breaker so equal-distance positions are stable.
                        score = math.hypot(x - target[0], y - target[1]) * 100.0 + y + x / 100.0
                    key = (score, x, y)
                    if (best_key is None or key < best_key) and not collides(x, y, w + 0.05, h + 0.05):
                        best_key = key
                        best_xy = (x, y)
                    x += step
                y += step
            return best_key, best_xy

        if target is None:
            best_key, best_xy = scan_window(scan_x0, scan_x1, scan_y0, scan_y1)
        else:
            # Evaluate a small target-centred window first. The positional
            # tie-breaker means distance alone is not the score, so a windowed
            # winner is final only when every still-unscanned grid point has a
            # higher lower-bound score. Otherwise the window doubles until it
            # covers the board. This keeps the exact deterministic answer of a
            # full sorted scan without materialising/sorting every grid point.
            radius = 8.0
            while True:
                x0 = max(scan_x0, target[0] - radius)
                x1 = min(scan_x1, target[0] + radius)
                y0 = max(scan_y0, target[1] - radius)
                y1 = min(scan_y1, target[1] + radius)
                best_key, best_xy = scan_window(x0, x1, y0, y1)
                covers_all = (
                    x0 <= scan_x0 + 1e-9
                    and x1 >= scan_x1 - 1e-9
                    and y0 <= scan_y0 + 1e-9
                    and y1 >= scan_y1 - 1e-9
                )
                outside_lower_bound = radius * 100.0 + scan_y0 + scan_x0 / 100.0
                if covers_all or (best_key is not None and best_key[0] < outside_lower_bound - 1e-9):
                    break
                radius *= 2.0
        if best_xy is not None:
            x, y = best_xy
            chosen_rotation = scan_rotation
            positive_power = {
                net
                for _pin, net in comp_pins.get(comp.ref, [])
                if net in design.power_nets and net != "GND"
            }
            if target is not None and is_power_decoupler(comp) and positive_power:
                # A 0603 footprint's bbox is symmetric, but its electrical
                # terminals are not interchangeable in placement: the rail
                # terminal must be the one facing the module power pin.
                power_pad = next(
                    (pin for pin, net in comp_pins.get(comp.ref, []) if net in positive_power),
                    None,
                )
                fp = footprints[comp.ref]
                pad = next((item for item in fp.pads if item.number == power_pad), None)
                if pad is not None:
                    normal_rx, normal_ry = rotate_kicad_point(pad.x - fp.center_x, pad.y - fp.center_y, scan_rotation)
                    flipped = (scan_rotation + 180.0) % 360.0
                    flipped_rx, flipped_ry = rotate_kicad_point(pad.x - fp.center_x, pad.y - fp.center_y, flipped)
                    normal_distance = math.hypot(x + normal_rx - target[0], y + normal_ry - target[1])
                    flipped_distance = math.hypot(x + flipped_rx - target[0], y + flipped_ry - target[1])
                    if flipped_distance < normal_distance:
                        chosen_rotation = flipped
            scan_placement = Placement(comp.ref, round(x, 3), round(y, 3), chosen_rotation)
        if scan_placement is None:
            raise PlacementError(
                f"cannot place {comp.ref} ({comp.footprint}) on a {width:g} × {height:g} mm board "
                "without overlapping another footprint or keepout; increase board.size_mm"
            )
        placements[comp.ref] = scan_placement
        remember(comp.ref, scan_placement)

    for ref, placement in placements.items():
        for rect in placement_rects(ref, placement):
            if rect[0] < -1e-6 or rect[1] < -1e-6 or rect[2] > width + 1e-6 or rect[3] > height + 1e-6:
                raise PlacementError(
                    f"cannot place {ref} inside a {width:g} × {height:g} mm board outline; "
                    "increase board.size_mm or move the part to a different edge"
                )

    refs = sorted(placements)
    for index, left_ref in enumerate(refs):
        for right_ref in refs[index + 1:]:
            for left_rect in placement_rects(left_ref, placements[left_ref]):
                for right_rect in placement_rects(right_ref, placements[right_ref]):
                    if overlaps(left_rect, right_rect):
                        raise PlacementError(
                            f"cannot place components without overlapping another footprint or keepout: "
                            f"{left_ref} overlaps {right_ref} on a {width:g} × {height:g} mm board; "
                            "increase board.size_mm or remove blocks"
                        )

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



def gnd_stitching_positions(
    design: ExpandedDesign,
    placements: dict[str, Placement],
    width: float,
    height: float,
    spacing: float = 15.0,
) -> list[tuple[float, float]]:
    """Deterministic sparse GND stitching-via positions in free board area.

    A small staggered grid is enough for the simple two-layer boards PCBai
    generates. Candidates are rejected inside any footprint courtyard so they
    do not interfere with assembly or antenna keepouts. The vias are inserted
    after routing as plane copper; they are never autorouter endpoints.
    """
    if "GND" not in design.nets:
        return []
    edge = 7.5
    keepout_margin = 0.8
    comp_by_ref = {comp.ref: comp for comp in design.components}
    positions: list[tuple[float, float]] = []
    row = 0
    y = edge
    while y <= height - edge + 1e-9:
        x = edge + (spacing / 2 if row % 2 else 0.0)
        while x <= width - edge + 1e-9:
            clear = True
            for ref, placement in placements.items():
                comp = comp_by_ref.get(ref)
                if comp is None:
                    continue
                fp = load_footprint(comp.footprint.split(":")[-1])
                fw, fh = (fp.height_mm, fp.width_mm) if int(placement.rotation) % 180 else (fp.width_mm, fp.height_mm)
                if abs(x - placement.x) < fw / 2 + keepout_margin and abs(y - placement.y) < fh / 2 + keepout_margin:
                    clear = False
                    break
            if clear:
                positions.append((round(x, 4), round(y, 4)))
            x += spacing
        y += spacing
        row += 1
    return positions


def stitching_via_nodes(positions: list[tuple[float, float]]) -> list[Node]:
    """Create deterministic GND stitching via nodes for generated positions."""
    nodes: list[Node] = []
    for x, y in positions:
        nodes.append([
            "via",
            ["at", _mm(x), _mm(y)],
            ["size", "0.6"],
            ["drill", "0.3"],
            ["layers", Q("F.Cu"), Q("B.Cu")],
            ["net", Q("GND")],
            ["uuid", Q(_uuid())],
        ])
    return nodes


def _point_segment_distance(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx = bx - ax
    dy = by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def copper_clear_stitching_positions(pcb: list[Node], positions: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Keep only stitching positions clear of existing non-GND routed copper.

    Stitching vias are plane copper, not routing endpoints. They are inserted
    after routing so they do not distort the autoroute; this conservative
    geometry check rejects any grid point too close to a foreign track or via.
    """
    kept: list[tuple[float, float]] = []
    via_radius = 0.3
    clearance = 0.15
    for x, y in positions:
        clear = True
        for segment in children(pcb, "segment"):
            net_node = first_child(segment, "net")
            if net_node and len(net_node) > 1 and str(net_node[1]) == "GND":
                continue
            start = first_child(segment, "start")
            end = first_child(segment, "end")
            width_node = first_child(segment, "width")
            if not start or not end or len(start) < 3 or len(end) < 3:
                continue
            try:
                width = float(str(width_node[1])) if width_node and len(width_node) > 1 else 0.25
                distance = _point_segment_distance(
                    x,
                    y,
                    float(str(start[1])),
                    float(str(start[2])),
                    float(str(end[1])),
                    float(str(end[2])),
                )
            except (TypeError, ValueError):
                continue
            if distance < width / 2 + via_radius + clearance:
                clear = False
                break
        if not clear:
            continue
        for via in children(pcb, "via"):
            net_node = first_child(via, "net")
            if net_node and len(net_node) > 1 and str(net_node[1]) == "GND":
                continue
            at = first_child(via, "at")
            size_node = first_child(via, "size")
            if not at or len(at) < 3:
                continue
            try:
                size = float(str(size_node[1])) if size_node and len(size_node) > 1 else 0.6
                distance = math.hypot(x - float(str(at[1])), y - float(str(at[2])))
            except (TypeError, ValueError):
                continue
            if distance < size / 2 + via_radius + clearance:
                clear = False
                break
        if clear:
            kept.append((x, y))
    return kept


def add_stitching_vias(pcb: list[Node], positions: list[tuple[float, float]]) -> int:
    """Insert post-route GND stitching vias before the first copper zone."""
    kept = copper_clear_stitching_positions(pcb, positions)
    nodes = stitching_via_nodes(kept)
    insert_at = len(pcb)
    for index, node in enumerate(pcb):
        if isinstance(node, list) and node and node[0] == "zone":
            insert_at = index
            break
    pcb[insert_at:insert_at] = nodes
    return len(nodes)


def fit_auto_board_size(design: ExpandedDesign) -> tuple[float, float]:
    """Shrink the rough area estimate by test-placing progressively smaller boards.

    Edge connectors and mounting holes are dimension-dependent, so a simple
    content bounding box cannot prove that a smaller board is valid. Trial
    placement can: the candidate is accepted only when the same deterministic
    overlap-checked placer succeeds at that size.
    """
    initial_w, initial_h = auto_board_size(design)
    best = (initial_w, initial_h)
    for _grow_step in range(8):
        try:
            plan_placement(design, best[0], best[1])
            break
        except PlacementError:
            best = (min(100.0, best[0] + 5.0), min(100.0, best[1] + 5.0))
    else:
        raise PlacementError(
            f"cannot auto-size board up to {best[0]:g} × {best[1]:g} mm without overlapping footprints or keepouts"
        )
    for scale in (0.9, 0.8, 0.7, 0.6, 0.5):
        width = max(25.0, round(initial_w * scale * 2) / 2)
        height = max(20.0, round(initial_h * scale * 2) / 2)
        try:
            plan_placement(design, width, height)
        except PlacementError:
            break
        best = (width, height)
    return best

def generated_copper_layer_names(copper_layers: int) -> list[str]:
    if copper_layers not in {2, 4}:
        raise ValueError(f"generated boards support 2 or 4 copper layers, got {copper_layers!r}")
    names = ["F.Cu"]
    if copper_layers == 4:
        names.extend(["In1.Cu", "In2.Cu"])
    names.append("B.Cu")
    return names


def expand_copper_keepout_layers(footprint_node: list[Node], copper_layer_names: list[str]) -> bool:
    """Expand outer-layer copper-pour keepouts across generated inner copper."""
    changed = False
    for zone in children(footprint_node, "zone"):
        keepout = first_child(zone, "keepout")
        layers_node = first_child(zone, "layers")
        if not keepout or not layers_node or not copper_layer_names:
            continue
        copperpour_blocked = any(
            isinstance(item, list) and len(item) >= 2 and str(item[0]) == "copperpour" and str(item[1]) == "not_allowed"
            for item in keepout[1:]
        )
        existing_layers = [str(layer) for layer in layers_node[1:]]
        if not copperpour_blocked or not {"F.Cu", "B.Cu"} <= set(existing_layers):
            continue
        for layer in copper_layer_names:
            if layer not in existing_layers:
                layers_node.append(Q(layer))
                existing_layers.append(layer)
                changed = True
    return changed


def embed_footprint(
    comp_ref: str,
    value: str,
    footprint_name: str,
    placement: Placement,
    pad_nets: dict[str, str],
    sheet_path: str,
    sheetfile: str,
    fields: dict[str, str] | None = None,
    reference_label: ReferenceLabel | None = None,
    dnp: bool = False,
    footprint_info: FootprintInfo | None = None,
    copper_layer_names: list[str] | None = None,
    sheetname: str = "/",
) -> list[Node]:
    fp = footprint_info or load_footprint(footprint_name.split(":")[-1])
    node = deepcopy(fp.node)
    out: list[Node] = ["footprint", Q(footprint_name)]
    requested_side = placement.side
    if requested_side != "Top":
        # Build the equivalent top-side footprint, then apply the same
        # oracle-tested geometric flip as KiCad. The pre-flip centre is chosen
        # so the flipped footprint origin lands at the correct bottom-side
        # transform of the library bounding-box centre.
        bottom_rotation = placement.rotation
        top_rotation = (180.0 - bottom_rotation) % 360.0
        bottom_cx, bottom_cy = transform_footprint_local_point(fp.center_x, fp.center_y, bottom_rotation, "Bottom")
        origin_x_for_bottom = placement.x - bottom_cx
        origin_y_for_bottom = placement.y - bottom_cy
        top_cx, top_cy = rotate_kicad_point(fp.center_x, fp.center_y, top_rotation)
        placement = Placement(
            ref=placement.ref,
            x=origin_x_for_bottom + top_cx,
            y=origin_y_for_bottom + top_cy,
            rotation=top_rotation,
            side="Top",
        )

    expand_copper_keepout_layers(node, copper_layer_names or [])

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
                if reference_label is not None:
                    if reference_label.hidden:
                        if not any(isinstance(c, list) and node_name(c) == "hide" for c in child):
                            effects = first_child(child, "effects")
                            insert_at = child.index(effects) if effects is not None else len(child)
                            child.insert(insert_at, ["hide", B("yes")])
                    else:
                        at = first_child(child, "at")
                        if at is not None and len(at) >= 3:
                            world_dx = reference_label.x - origin_x
                            world_dy = reference_label.y - origin_y
                            if placement.side == "Top":
                                local_x, local_y = rotate_kicad_point(world_dx, world_dy, -placement.rotation)
                            else:
                                # Inverse of transform_footprint_local_point for
                                # bottom-side footprints: mirror-X after the
                                # 180-degree compensated rotation.
                                local_x, local_y = rotate_kicad_point(-world_dx, world_dy, -(180.0 - placement.rotation))
                            at[1] = _mm(local_x)
                            at[2] = _mm(local_y)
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
        if name == "attr":
            child[:] = [item for item in child if str(item) != "dnp"]
            if dnp:
                child.append(SAtom("dnp"))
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
    out.append(["sheetname", Q(sheetname)])
    out.append(["sheetfile", Q(sheetfile)])
    out.append(["embedded_fonts", B("no")])
    if requested_side != "Top":
        flip_footprint_node_in_place(out)
    return out


def build_pcb(
    design: ExpandedDesign,
    width: float,
    height: float,
    shape: str = "rect",
    project: str = "pcbai",
    sheetfile: str = "pcbai.kicad_sch",
    sheet_uuid: str = "",
    copper_layers: int = 2,
    sheet_instances: dict[str, tuple[str, str, str]] | None = None,
) -> tuple[list[Node], dict[str, Placement]]:
    placements = plan_placement(design, width, height)
    copper_layer_names = generated_copper_layer_names(copper_layers)

    copper_layer_nodes: list[Node] = [["0", Q("F.Cu"), B("signal")]]
    if copper_layers == 4:
        copper_layer_nodes.extend([
            ["4", Q("In1.Cu"), B("signal")],
            ["6", Q("In2.Cu"), B("signal")],
        ])
    copper_layer_nodes.append(["2", Q("B.Cu"), B("signal")])

    header: list[Node] = [
        ["version", "20260206"],
        ["generator", "pcbnew"],
        ["generator_version", Q("10.0")],
        ["general", ["thickness", "1.6"], ["legacy_teardrops", B("no")]],
        ["paper", Q("A4")],
        ["layers",
         *copper_layer_nodes,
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
    reference_labels = plan_reference_labels(design, placements, width, height)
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
        component_sheet_path, component_sheetfile, component_sheetname = (sheet_instances or {}).get(
            ref, (sheet_path, sheetfile, "/")
        )
        footprints.append(
            embed_footprint(
                ref,
                comp.value,
                f"pcbai:{fp.name}",
                placement,
                pad_nets,
                component_sheet_path,
                component_sheetfile,
                {**comp.fields, "PCBAI_BLOCK": comp.block_id},
                reference_labels[ref],
                dnp=comp.dnp,
                copper_layer_names=copper_layer_names,
                sheetname=component_sheetname,
            )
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

    # GND zones on every generated copper layer covering the whole outline.
    # Routing still uses the outer layers; inner copper is plane copper only.
    zones: list[Node] = []
    if "GND" in design.nets:
        for layer in copper_layer_names:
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

