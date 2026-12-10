"""Structural quality checks for generated schematics.

These checks are deliberately geometric and file-based: they inspect what was
actually written, not the generator's intentions. They are not a replacement
for ERC or human review, but they catch the regression classes PCBai cares
about: label-only wiring, overlapping symbols, and labels floating free of
wires.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from ..kicad.sexpr import Node, children, first_child, parse_file


@dataclass(frozen=True)
class BBox:
    min_x: float
    min_y: float
    max_x: float
    max_y: float

    def intersects(self, other: BBox, eps: float = 0.05) -> bool:
        return (
            min(self.max_x, other.max_x) - max(self.min_x, other.min_x) > eps
            and min(self.max_y, other.max_y) - max(self.min_y, other.min_y) > eps
        )

    def expanded(self, margin: float) -> BBox:
        return BBox(self.min_x - margin, self.min_y - margin, self.max_x + margin, self.max_y + margin)


@dataclass
class Instance:
    ref: str
    lib_id: str
    x: float
    y: float
    bbox: BBox
    block: str
    rotation: int
    props: dict[str, tuple[str, bool, float, float]]


@dataclass
class QualityReport:
    wires: int
    labels: int
    global_labels: int
    symbols: int
    block_wire_counts: dict[str, int]
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _f(value: object) -> float:
    return float(str(value))


def _sheet_transform(x: float, y: float, rotation: int) -> tuple[float, float]:
    r = rotation % 360
    if r == 0:
        return x, y
    if r == 90:
        return y, -x
    if r == 180:
        return -x, -y
    if r == 270:
        return -y, x
    return x, y


def _shape_points(node: list[Node]) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    name = str(node[0]) if node else ""
    try:
        if name == "rectangle":
            start = first_child(node, "start")
            end = first_child(node, "end")
            if start and end:
                x1, y1 = _f(start[1]), _f(start[2])
                x2, y2 = _f(end[1]), _f(end[2])
                points.extend([(x1, y1), (x2, y2)])
        elif name in {"polyline", "polygon"}:
            for pts in children(node, "pts"):
                for xy in children(pts, "xy"):
                    points.append((_f(xy[1]), _f(xy[2])))
        elif name == "circle":
            center = first_child(node, "center")
            end = first_child(node, "end")
            radius_node = first_child(node, "radius")
            if center and (end or radius_node):
                cx, cy = _f(center[1]), _f(center[2])
                if radius_node and len(radius_node) > 1:
                    radius = _f(radius_node[1])
                else:
                    radius = math.hypot(_f(end[1]) - cx, _f(end[2]) - cy)  # type: ignore[index]
                points.extend([(cx - radius, cy - radius), (cx + radius, cy + radius)])
        elif name in {"arc", "bezier"}:
            for key in ("start", "mid", "end"):
                pt = first_child(node, key)
                if pt:
                    points.append((_f(pt[1]), _f(pt[2])))
    except (IndexError, TypeError, ValueError):
        pass
    return points


def _library_bboxes(root: list[Node]) -> dict[str, BBox]:
    lib_symbols = first_child(root, "lib_symbols")
    out: dict[str, BBox] = {}
    if lib_symbols is None:
        return out
    for symbol in children(lib_symbols, "symbol"):
        if len(symbol) < 2:
            continue
        lib_id = str(symbol[1])
        points: list[tuple[float, float]] = []
        pin_points: list[tuple[float, float]] = []
        for unit in children(symbol, "symbol"):
            for shape in unit:
                if not isinstance(shape, list) or not shape:
                    continue
                if shape[0] == "pin":
                    at = first_child(shape, "at")
                    if at and len(at) >= 3:
                        pin_points.append((_f(at[1]), _f(at[2])))
                else:
                    points.extend(_shape_points(shape))
        # Overlap quality refers to visible symbol bodies/graphics. Pins are
        # connection geometry and are allowed to meet wires or power-symbol
        # pins; including them would make every normal power connection count
        # as an overlap. Pin extents remain the fallback for graphics-free
        # symbols.
        if not points:
            points = pin_points or [(-1.27, -1.27), (1.27, 1.27)]
        # Library Y is up; sheet Y is down.
        sheet = [(x, -y) for x, y in points]
        out[lib_id] = BBox(
            min(x for x, _ in sheet) - 0.4,
            min(y for _, y in sheet) - 0.4,
            max(x for x, _ in sheet) + 0.4,
            max(y for _, y in sheet) + 0.4,
        )
    return out


def _text_bbox(text: str, x: float, y: float, justify: str = "center", rotation: int = 0) -> BBox:
    width = max(1.2, len(text) * 0.82)
    height = 1.6
    if justify == "left":
        x1, x2 = x, x + width
    elif justify == "right":
        x1, x2 = x - width, x
    else:
        x1, x2 = x - width / 2, x + width / 2
    y1, y2 = y - height / 2, y + height / 2
    if rotation % 180:
        # Vertical text rotates its width into the sheet-Y dimension. The
        # generated vertical labels are short stubs, so a centered box is a
        # conservative approximation and avoids missing collisions because of
        # rotation-specific justification direction.
        return BBox(x - height / 2, y - width / 2, x + height / 2, y + width / 2)
    return BBox(x1, y1, x2, y2)


def _library_pins(root: list[Node]) -> dict[str, dict[str, tuple[float, float, str]]]:
    lib_symbols = first_child(root, "lib_symbols")
    out: dict[str, dict[str, tuple[float, float, str]]] = {}
    if lib_symbols is None:
        return out
    for symbol in children(lib_symbols, "symbol"):
        if len(symbol) < 2:
            continue
        pins: dict[str, tuple[float, float, str]] = {}
        for unit in children(symbol, "symbol"):
            for pin in children(unit, "pin"):
                at = first_child(pin, "at")
                number = first_child(pin, "number")
                if at is None or number is None or len(at) < 3 or len(number) < 2:
                    continue
                pins[str(number[1])] = (_f(at[1]), _f(at[2]), str(pin[1]) if len(pin) > 1 else "passive")
        out[str(symbol[1])] = pins
    return out


def _point_on_segment(x: float, y: float, seg: tuple[float, float, float, float], eps: float = 0.02) -> bool:
    x1, y1, x2, y2 = seg
    cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
    if abs(cross) > eps:
        return False
    return min(x1, x2) - eps <= x <= max(x1, x2) + eps and min(y1, y2) - eps <= y <= max(y1, y2) + eps


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        self.parent.setdefault(item, item)
        if self.parent[item] != item:
            self.parent[item] = self.find(self.parent[item])
        return self.parent[item]

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _connectivity_islands(
    wires: list[tuple[float, float, float, float]],
    pin_positions: dict[tuple[str, str], tuple[float, float]],
) -> tuple[_UnionFind, dict[tuple[str, str], str]]:
    uf = _UnionFind()
    wire_ids = [f"w{i}" for i in range(len(wires))]
    pin_ids = {key: f"p:{key[0]}:{key[1]}" for key in pin_positions}
    for wid in wire_ids:
        uf.find(wid)
    for pid in pin_ids.values():
        uf.find(pid)

    for i, a in enumerate(wires):
        for j in range(i + 1, len(wires)):
            b = wires[j]
            endpoints_a = [(a[0], a[1]), (a[2], a[3])]
            endpoints_b = [(b[0], b[1]), (b[2], b[3])]
            if any(_point_on_segment(x, y, b) for x, y in endpoints_a) or any(_point_on_segment(x, y, a) for x, y in endpoints_b):
                uf.union(wire_ids[i], wire_ids[j])

    by_point: dict[tuple[float, float], list[str]] = {}
    for key, (x, y) in pin_positions.items():
        pid = pin_ids[key]
        by_point.setdefault((round(x, 4), round(y, 4)), []).append(pid)
        for i, seg in enumerate(wires):
            if _point_on_segment(x, y, seg):
                uf.union(pid, wire_ids[i])
    for same_point in by_point.values():
        for other in same_point[1:]:
            uf.union(same_point[0], other)
    return uf, pin_ids


def analyze_schematic(path: str | Path) -> QualityReport:
    parsed = parse_file(path)
    if not parsed or not isinstance(parsed[0], list):
        raise ValueError(f"empty schematic: {path}")
    root = parsed[0]
    lib_boxes = _library_bboxes(root)
    lib_pins = _library_pins(root)
    wires: list[tuple[float, float, float, float]] = []
    for wire in children(root, "wire"):
        pts = first_child(wire, "pts")
        if pts is None:
            continue
        xys = children(pts, "xy")
        if len(xys) >= 2:
            wires.append((_f(xys[0][1]), _f(xys[0][2]), _f(xys[1][1]), _f(xys[1][2])))

    instances: list[Instance] = []
    global_labels = children(root, "global_label")
    labels = children(root, "label") + children(root, "hierarchical_label")
    for sym in children(root, "symbol"):
        lib_id_node = first_child(sym, "lib_id")
        at = first_child(sym, "at")
        if lib_id_node is None or at is None:
            continue
        props: dict[str, tuple[str, bool, float, float]] = {}
        for prop in children(sym, "property"):
            if len(prop) < 3:
                continue
            p_at = first_child(prop, "at")
            props[str(prop[1])] = (
                str(prop[2]),
                first_child(prop, "hide") is not None,
                _f(p_at[1]) if p_at and len(p_at) > 2 else 0.0,
                _f(p_at[2]) if p_at and len(p_at) > 2 else 0.0,
            )
        ref = props.get("Reference", ("", False, 0.0, 0.0))[0]
        lib_id = str(lib_id_node[1])
        rotation = int(float(str(at[3]))) if len(at) > 3 else 0
        base = lib_boxes.get(lib_id, BBox(-1.27, -1.27, 1.27, 1.27))
        corners = [
            _sheet_transform(base.min_x, base.min_y, rotation),
            _sheet_transform(base.max_x, base.min_y, rotation),
            _sheet_transform(base.min_x, base.max_y, rotation),
            _sheet_transform(base.max_x, base.max_y, rotation),
        ]
        x, y = _f(at[1]), _f(at[2])
        bbox = BBox(
            x + min(cx for cx, _ in corners),
            y + min(cy for _, cy in corners),
            x + max(cx for cx, _ in corners),
            y + max(cy for _, cy in corners),
        )
        instances.append(Instance(
            ref=ref,
            lib_id=lib_id,
            x=x,
            y=y,
            bbox=bbox,
            block=props.get("PCBAI_BLOCK", ("", False, 0, 0))[0],
            rotation=rotation,
            props=props,
        ))

    pin_positions: dict[tuple[str, str], tuple[float, float]] = {}
    pin_electrical: dict[tuple[str, str], str] = {}
    for inst in instances:
        for number, (px, py, electrical) in lib_pins.get(inst.lib_id, {}).items():
            rx, ry = _sheet_transform(px, -py, inst.rotation)
            pin_key = (inst.ref, number)
            pin_positions[pin_key] = (round(inst.x + rx, 4), round(inst.y + ry, 4))
            pin_electrical[pin_key] = electrical

    errors: list[str] = []
    if global_labels:
        errors.append(f"schematic uses {len(global_labels)} global labels")
    if not wires:
        errors.append("schematic contains no wires")

    # Symbol overlap: compare real instance geometry. Mounted power symbols are
    # allowed to touch at their electrical endpoint, but positive-area overlap
    # is not acceptable.
    for i, a in enumerate(instances):
        for b in instances[i + 1:]:
            if a.ref == b.ref:
                continue
            if a.bbox.intersects(b.bbox):
                errors.append(f"symbols overlap: {a.ref} and {b.ref}")

    # Labels must terminate a wire endpoint rather than sitting directly on a
    # component pin. Since every generated label is inter-block, a missing wire
    # means the readability contract has regressed to label-only wiring.
    endpoints = {(round(x1, 4), round(y1, 4)) for x1, y1, _x2, _y2 in wires}
    endpoints |= {(round(x2, 4), round(y2, 4)) for _x1, _y1, x2, y2 in wires}
    for label in labels:
        at = first_child(label, "at")
        if at is None or len(at) < 3:
            continue
        point = (round(_f(at[1]), 4), round(_f(at[2]), 4))
        if point not in endpoints:
            errors.append(f"label {label[1]} at {point} is not at a wire endpoint")
        if point in {(round(x, 4), round(y, 4)) for x, y in pin_positions.values()}:
            errors.append(f"label {label[1]} at {point} is directly on a symbol pin")
        if str(label[1]) in {"GND", "+3V3", "+5V"}:
            errors.append(f"power net {label[1]} uses a label instead of a power symbol")

    # Reference/value text must not overlap symbol bodies. Hidden properties
    # are ignored because they are not visible text.
    text_items: list[tuple[str, str, BBox]] = []
    for inst in instances:
        for key in ("Reference", "Value"):
            value, hidden, tx, ty = inst.props.get(key, ("", True, 0.0, 0.0))
            if value and not hidden:
                text_items.append((inst.ref, value, _text_bbox(value, tx, ty)))
    for label in labels:
        at = first_child(label, "at")
        if at is None or len(at) < 3:
            continue
        justify = "left"
        effects = first_child(label, "effects")
        if effects is not None:
            justify_node = first_child(effects, "justify")
            if justify_node is not None and len(justify_node) > 1:
                justify = str(justify_node[1])
        rotation = int(float(str(at[3]))) if len(at) > 3 else 0
        text_items.append((f"label {label[1]}", str(label[1]), _text_bbox(str(label[1]), _f(at[1]), _f(at[2]), justify, rotation)))

    for owner, text, tb in text_items:
        for inst in instances:
            if tb.intersects(inst.bbox):
                errors.append(f"text overlaps symbol: {owner} {text!r} with {inst.ref}")

    for i, (owner_a, text_a, box_a) in enumerate(text_items):
        for owner_b, text_b, box_b in text_items[i + 1:]:
            if owner_a == owner_b and text_a == text_b:
                continue
            if box_a.intersects(box_b):
                errors.append(f"text overlaps text: {owner_a} {text_a!r} with {owner_b} {text_b!r}")

    uf, pin_ids = _connectivity_islands(wires, pin_positions)
    power_instances = {
        inst.ref
        for inst in instances
        if inst.lib_id.startswith("pcbai:+") or inst.lib_id in {"pcbai:GND", "pcbai:PWR_FLAG"}
    }
    rail_instances = {
        inst.ref
        for inst in instances
        if inst.lib_id.startswith("pcbai:+") or inst.lib_id == "pcbai:GND"
    }
    for (ref, number), electrical in sorted(pin_electrical.items()):
        if ref.startswith("#") or electrical not in {"power_in", "power_out"}:
            continue
        island = uf.find(pin_ids[(ref, number)])
        connected_power = [pref for pref in power_instances if (pref, "1") in pin_ids and uf.find(pin_ids[(pref, "1")]) == island]
        connected_rails = [pref for pref in rail_instances if (pref, "1") in pin_ids and uf.find(pin_ids[(pref, "1")]) == island]
        if not connected_rails:
            detail = f" power symbols {connected_power}" if connected_power else ""
            errors.append(f"power pin {ref}.{number} is not on a power-symbol net{detail}")

    # Count wires incident to each block's local area. Blocks with no pins at
    # all (mounting holes) are exempt.
    counts: dict[str, int] = {}
    for inst in instances:
        block = inst.block
        if not block or inst.lib_id == "pcbai:MountingHole":
            continue
        bbox = inst.bbox.expanded(8.0)
        count = counts.get(block, 0)
        for x1, y1, x2, y2 in wires:
            if (bbox.min_x <= x1 <= bbox.max_x and bbox.min_y <= y1 <= bbox.max_y) or (
                bbox.min_x <= x2 <= bbox.max_x and bbox.min_y <= y2 <= bbox.max_y
            ):
                count += 1
        counts[block] = max(counts.get(block, 0), count)
    for block, count in sorted(counts.items()):
        if count == 0:
            errors.append(f"block {block} has no schematic wires")

    return QualityReport(
        wires=len(wires),
        labels=len(labels),
        global_labels=len(global_labels),
        symbols=len(instances),
        block_wire_counts=counts,
        errors=errors,
    )
