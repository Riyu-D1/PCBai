"""Deterministic readable schematic generation.

The generator draws each block as a compact cluster, uses real wires for
intra-block connectivity, power symbols for rails, and sheet labels only where
a net leaves the block. Coordinates are deterministic; symbol origins are
snapped to the 2.54 mm grid while pin endpoints retain the library's native
half-grid geometry where necessary.
"""

from __future__ import annotations

import uuid as uuidlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import cast

from ..kicad.sexpr import Node, SAtom
from .blocks import GenComponent
from .expand import ExpandedDesign
from .symbols import SymbolInfo, load_library


def Q(v: str) -> SAtom:
    """Force-quoted string atom: KiCad expects strings, not bare tokens, in value positions."""
    return SAtom(v, quoted=True)


def B(v: str) -> SAtom:
    """Force-bare atom for keyword positions (justify values, yes/no, layer types)."""
    return SAtom(v, quoted=False)


GRID = 2.54


def _uuid() -> str:
    return str(uuidlib.uuid4())


def snap(v: float) -> float:
    return round(round(v / GRID) * GRID, 4)


def fmt(v: float) -> str:
    return str(round(v, 4)).rstrip("0").rstrip(".") if not float(v).is_integer() else str(int(v))


def _sheet_transform(x: float, y: float, rotation: int) -> tuple[float, float]:
    """Transform a rotation-zero sheet-relative vector for a symbol rotation."""
    r = rotation % 360
    if r == 0:
        return x, y
    if r == 90:
        return y, -x
    if r == 180:
        return -x, -y
    if r == 270:
        return -y, x
    raise ValueError(f"unsupported schematic symbol rotation {rotation}")


def pin_sheet_endpoint(info: SymbolInfo, number: str, x: float, y: float, rotation: int = 0) -> tuple[float, float]:
    """Absolute sheet coordinate of a symbol pin connection point."""
    for pin in info.pins:
        if pin.number == number:
            rx, ry = _sheet_transform(pin.x, -pin.y, rotation)
            return round(x + rx, 4), round(y + ry, 4)
    raise ValueError(f"pin {number} not found on {info.lib_id}")


def pin_outward_direction(info: SymbolInfo, number: str, rotation: int = 0) -> tuple[int, int]:
    """Unit direction in which a wire should leave a pin."""
    for pin in info.pins:
        if pin.number == number:
            base = {
                0: (-1, 0),
                180: (1, 0),
                90: (0, 1),
                270: (0, -1),
            }.get(int(pin.rotation) % 360, (0, 0))
            dx, dy = _sheet_transform(float(base[0]), float(base[1]), rotation)
            return int(round(dx)), int(round(dy))
    raise ValueError(f"pin {number} not found on {info.lib_id}")


@dataclass
class PlacedSymbol:
    ref: str
    comp: GenComponent
    info: SymbolInfo
    x: float
    y: float
    rotation: int


@dataclass(frozen=True)
class PinPoint:
    ref: str
    pin: str
    block: str
    x: float
    y: float
    dx: int
    dy: int

    @property
    def xy(self) -> tuple[float, float]:
        return self.x, self.y


class WireBuilder:
    def __init__(self) -> None:
        self.segments: set[tuple[float, float, float, float]] = set()

    @staticmethod
    def _key(p: tuple[float, float]) -> tuple[float, float]:
        return round(p[0], 4), round(p[1], 4)

    def add_segment(self, a: tuple[float, float], b: tuple[float, float]) -> None:
        a2, b2 = self._key(a), self._key(b)
        if a2 == b2:
            return
        if (a2, b2) > (b2, a2):
            a2, b2 = b2, a2
        self.segments.add((a2[0], a2[1], b2[0], b2[1]))

    def add_path(self, points: list[tuple[float, float]]) -> None:
        clean: list[tuple[float, float]] = []
        for point in points:
            p = self._key(point)
            if not clean or clean[-1] != p:
                clean.append(p)
        changed = True
        while changed:
            changed = False
            out: list[tuple[float, float]] = []
            for i, p in enumerate(clean):
                if 0 < i < len(clean) - 1:
                    a, b = clean[i - 1], clean[i + 1]
                    cross = (p[0] - a[0]) * (b[1] - a[1]) - (p[1] - a[1]) * (b[0] - a[0])
                    if abs(cross) < 0.001:
                        changed = True
                        continue
                out.append(p)
            clean = out
        for a, b in zip(clean, clean[1:], strict=False):
            self.add_segment(a, b)

    def nodes(self) -> list[Node]:
        return [
            [
                "wire",
                ["pts", ["xy", fmt(x1), fmt(y1)], ["xy", fmt(x2), fmt(y2)]],
                ["stroke", ["width", "0"], ["type", B("default")]],
                ["uuid", Q(_uuid())],
            ]
            for x1, y1, x2, y2 in sorted(self.segments)
        ]


def _component_rotation(comp: GenComponent) -> int:
    if comp.lib_id in {"pcbai:R", "pcbai:C"}:
        return 90
    if comp.lib_id == "pcbai:LED":
        return 180
    return 0


def _local_layout(comps: list[GenComponent]) -> dict[str, tuple[float, float, int]]:
    """Compact hand-conventional cluster layouts for the built-in blocks."""
    libs = {c.lib_id for c in comps}
    out: dict[str, tuple[float, float, int]] = {}

    def put(comp: GenComponent, x: float, y: float, rotation: int | None = None) -> None:
        out[comp.ref] = (x, y, _component_rotation(comp) if rotation is None else rotation)

    if "pcbai:USB_C_Receptacle_USB2.0_16P" in libs and len(comps) >= 4:
        put(comps[0], 0, 0, 0)
        put(comps[1], 30.48, -12.7, 90)
        put(comps[2], 30.48, -5.08, 90)
        put(comps[3], 50.8, 0, 0)
    elif "pcbai:LDO_3pin" in libs and len(comps) >= 3:
        put(comps[0], 0, 0, 0)
        put(comps[1], -33.02, -2.54, 270)
        put(comps[2], 25.4, 2.54, 90)
    elif "pcbai:ESP32-S3-WROOM-1" in libs and len(comps) >= 5:
        put(comps[0], 0, 0, 0)
        put(comps[1], -12.7, -40.64, 270)
        put(comps[2], 12.7, -33.02, 270)
        put(comps[3], -30.48, -38.1, 270)
        put(comps[4], -30.48, -25.4, 270)
    elif "pcbai:LED" in libs and len(comps) >= 2:
        put(comps[0], 0, 0, 90)
        put(comps[1], 15.24, 0, 180)
    elif libs == {"pcbai:R"} and len(comps) == 2:
        put(comps[0], 0, 0, 90)
        put(comps[1], 0, 12.7, 90)
    elif "pcbai:SY8088" in libs:
        # Keep the input cap clear of the IN/EN wiring, put the inductor pin 1
        # exactly on LX's horizontal lane, and align the feedback-divider tap on
        # the right-hand ends of the resistors so it cannot cross the power
        # stubs on their left-hand ends.
        coords = [(0, 0), (33.02, 1.27), (-30.48, 22.86), (55.88, 5.08), (25.4, 17.78), (25.4, 27.94)]
        rotations = [None, None, None, None, 90, 270]
        for comp, (x, y), rotation in zip(comps, coords, rotations, strict=False):
            put(comp, x, y, rotation)
    elif "pcbai:TP4056-42-ESOP8" in libs:
        coords = [(0, 0), (45.72, -12.7), (96.52, -12.7), (-25.4, 20.32), (55.88, 12.7), (20.32, -30.48), (-38.1, -10.16), (35.56, -30.48)]
        for comp, (x, y) in zip(comps, coords, strict=False):
            put(comp, x, y)
    elif "pcbai:RP2040" in libs:
        coords = [(0, 0), (58.42, -5.08), (-48.26, -30.48), (-38.1, 27.94), (-55.88, -45.72), (-38.1, -45.72), (-33.02, -50.8), (33.02, -50.8), (-33.02, 50.8), (33.02, 50.8), (0, 55.88)]
        for comp, (x, y) in zip(comps, coords, strict=False):
            put(comp, x, y)
    elif "pcbai:STM32G070CBTx" in libs:
        coords = [(0, 0), (-35.56, 25.4), (-30.48, -30.48), (30.48, -30.48), (0, 53.34), (-30.48, 30.48), (30.48, 30.48)]
        for comp, (x, y) in zip(comps, coords, strict=False):
            put(comp, x, y)
    elif "pcbai:THVD1451D" in libs or "pcbai:SN65HVD230" in libs:
        coords = [(0, 0), (0, -25.4), (30.48, 15.24), (30.48, 27.94)]
        for comp, (x, y) in zip(comps, coords, strict=False):
            put(comp, x, y)
    elif "pcbai:Dual_OpAmp_8" in libs:
        coords = [(0, 0), (-48.26, -5.08), (-40.64, -25.4), (-10.16, -40.64), (20.32, -25.4), (-55.88, 12.7), (15.24, 25.4), (15.24, 38.1), (43.18, 0), (5.08, -38.1), (55.88, 12.7)]
        for comp, (x, y) in zip(comps, coords, strict=False):
            put(comp, x, y)
    elif "pcbai:DRV8871DDA" in libs:
        coords = [(0, 0), (25.4, 20.32), (-20.32, -22.86), (20.32, -22.86)]
        for comp, (x, y) in zip(comps, coords, strict=False):
            put(comp, x, y)
    elif "pcbai:G5V-1" in libs:
        coords = [(0, 0), (-33.02, -20.32), (-15.24, -20.32), (-45.72, 10.16), (-45.72, 22.86)]
        for comp, (x, y) in zip(comps, coords, strict=False):
            put(comp, x, y)
    elif libs == {"pcbai:MountingHole"}:
        for i, comp in enumerate(comps):
            put(comp, (i % 2) * 17.78, (i // 2) * 15.24, 0)
    else:
        put(comps[0], 0, 0, _component_rotation(comps[0]))
        for i, comp in enumerate(comps[1:], 1):
            put(comp, (i % 2) * 20.32, (i // 2) * 15.24, _component_rotation(comp))
    return out



def _graphics_points(shape: list[Node]) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    name = str(shape[0]) if shape else ""
    try:
        if name == "rectangle":
            start = next((c for c in shape if isinstance(c, list) and c and c[0] == "start"), None)
            end = next((c for c in shape if isinstance(c, list) and c and c[0] == "end"), None)
            if start and end:
                points.extend([(float(str(start[1])), float(str(start[2]))), (float(str(end[1])), float(str(end[2])))])
        elif name in {"polyline", "polygon"}:
            for pts in [c for c in shape if isinstance(c, list) and c and c[0] == "pts"]:
                for xy in [c for c in pts if isinstance(c, list) and c and c[0] == "xy"]:
                    points.append((float(str(xy[1])), float(str(xy[2]))))
        elif name == "circle":
            center = next((c for c in shape if isinstance(c, list) and c and c[0] == "center"), None)
            radius_node = next((c for c in shape if isinstance(c, list) and c and c[0] == "radius"), None)
            if center and radius_node:
                cx, cy = float(str(center[1])), float(str(center[2]))
                radius = float(str(radius_node[1]))
                points.extend([(cx - radius, cy - radius), (cx + radius, cy + radius)])
    except (IndexError, TypeError, ValueError):
        pass
    return points


_GRAPHICS_EXTENTS: dict[str, tuple[float, float, float, float]] | None = None


def _graphics_extents(lib_id: str) -> tuple[float, float, float, float]:
    """Rotation-zero sheet-relative visible graphics extents for a library symbol."""
    global _GRAPHICS_EXTENTS
    if _GRAPHICS_EXTENTS is None:
        from .symbols import library_symbol_nodes

        extents: dict[str, tuple[float, float, float, float]] = {}
        for symbol in library_symbol_nodes():
            if len(symbol) < 2:
                continue
            points: list[tuple[float, float]] = []
            for unit in [c for c in symbol if isinstance(c, list) and c and c[0] == "symbol"]:
                for shape in unit:
                    if isinstance(shape, list) and shape and shape[0] != "pin":
                        points.extend(_graphics_points(shape))
            if points:
                sheet = [(x, -y) for x, y in points]
                extents[str(symbol[1])] = (
                    min(x for x, _ in sheet) - 0.4,
                    min(y for _, y in sheet) - 0.4,
                    max(x for x, _ in sheet) + 0.4,
                    max(y for _, y in sheet) + 0.4,
                )
        _GRAPHICS_EXTENTS = extents
    return (_GRAPHICS_EXTENTS or {}).get(lib_id, (-1.27, -1.27, 1.27, 1.27))


def _visible_extents(info: SymbolInfo, rotation: int) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = _graphics_extents(info.lib_id)
    corners = [
        _sheet_transform(x1, y1, rotation),
        _sheet_transform(x2, y1, rotation),
        _sheet_transform(x1, y2, rotation),
        _sheet_transform(x2, y2, rotation),
    ]
    return (
        min(x for x, _ in corners),
        min(y for _, y in corners),
        max(x for x, _ in corners),
        max(y for _, y in corners),
    )

def _pin_extents(info: SymbolInfo, rotation: int) -> tuple[float, float, float, float]:
    if not info.pins:
        return -2.54, -2.54, 2.54, 2.54
    points = [_sheet_transform(p.x, -p.y, rotation) for p in info.pins]
    return (
        min(x for x, _ in points) - 2.54,
        min(y for _, y in points) - 2.54,
        max(x for x, _ in points) + 2.54,
        max(y for _, y in points) + 2.54,
    )


def _block_rank(comps: list[GenComponent]) -> int:
    libs = {c.lib_id for c in comps}
    if "pcbai:USB_C_Receptacle_USB2.0_16P" in libs:
        return 0
    if "pcbai:LDO_3pin" in libs:
        return 1
    if "pcbai:ESP32-S3-WROOM-1" in libs:
        return 2
    if libs == {"pcbai:MountingHole"}:
        return 8
    if any(lib.startswith("pcbai:Conn_") for lib in libs):
        return 6
    return 4


def layout_positions(design: ExpandedDesign) -> dict[str, tuple[float, float]]:
    """Assign deterministic schematic positions, blocks ordered by signal flow."""
    return {ref: (x, y) for ref, (x, y, _rot) in layout_positions_rotated(design).items()}


def _layout_ordered_block_groups(by_block: dict[str, list[GenComponent]], order: list[str]) -> dict[str, tuple[float, float, int]]:
    lib = load_library()
    positions: dict[str, tuple[float, float, int]] = {}
    cursor_x = 25.0
    cursor_y = 35.0
    row_height = 0.0
    max_x = 385.0
    for bid in order:
        comps = by_block[bid]
        local = _local_layout(comps)
        minx = miny = 1e9
        maxx = maxy = -1e9
        for comp in comps:
            x, y, rot = local[comp.ref]
            info = lib[comp.lib_id]
            x1, y1, x2, y2 = _pin_extents(info, rot)
            minx = min(minx, x + x1 - 7.62)
            maxx = max(maxx, x + x2 + 7.62)
            miny = min(miny, y + y1 - 7.62)
            maxy = max(maxy, y + y2 + 7.62)
        width = maxx - minx
        height = maxy - miny
        if cursor_x + width > max_x and cursor_x > 25.0:
            cursor_x = 25.0
            cursor_y += row_height + 20.0
            row_height = 0.0
        ox = cursor_x - minx
        oy = cursor_y - miny
        for comp in comps:
            x, y, rot = local[comp.ref]
            positions[comp.ref] = (snap(x + ox), snap(y + oy), rot)
        cursor_x += width + 15.0
        row_height = max(row_height, height)
    return positions


def ordered_block_groups(design: ExpandedDesign) -> tuple[dict[str, list[GenComponent]], list[str]]:
    by_block: dict[str, list[GenComponent]] = {}
    order: list[str] = []
    for comp in design.components:
        if comp.block_id not in by_block:
            order.append(comp.block_id)
            by_block[comp.block_id] = []
        by_block[comp.block_id].append(comp)
    original_order = {bid: i for i, bid in enumerate(order)}
    order.sort(key=lambda bid: (_block_rank(by_block[bid]), original_order[bid]))
    return by_block, order


def layout_positions_rotated(design: ExpandedDesign) -> dict[str, tuple[float, float, int]]:
    by_block, order = ordered_block_groups(design)
    return _layout_ordered_block_groups(by_block, order)


def _property(name: str, value: str, x: float, y: float, hide: bool = False) -> Node:
    node: list[Node] = [
        "property",
        Q(name),
        Q(value),
        ["at", fmt(x), fmt(y), "0"],
        ["effects", ["font", ["size", "1.27", "1.27"]]],
    ]
    if hide:
        node.insert(3, ["hide", "yes"])
    return node


def _component_symbol(ps: PlacedSymbol, project: str, instance_path: str) -> Node:
    comp = ps.comp
    x1, y1, x2, y2 = _visible_extents(ps.info, ps.rotation)
    ref_y = ps.y + y1 - 1.27
    val_y = ps.y + y2 + 1.27
    props = [
        _property("Reference", comp.ref, ps.x, ref_y),
        _property("Value", comp.value, ps.x, val_y),
        _property("Footprint", comp.footprint if ":" in comp.footprint else f"pcbai:{comp.footprint}", ps.x, val_y + 2.54, hide=True),
        _property("PCBAI_BLOCK", comp.block_id, ps.x, val_y + 5.08, hide=True),
    ]
    for fname, fval in sorted(comp.fields.items()):
        props.append(_property(fname, fval, ps.x, val_y + 7.62, hide=True))
    pin_nodes: list[Node] = [["pin", Q(p.number), ["uuid", Q(_uuid())]] for p in ps.info.pins]
    return [
        "symbol",
        ["lib_id", Q(comp.lib_id)],
        ["at", fmt(ps.x), fmt(ps.y), str(ps.rotation)],
        ["unit", "1"],
        ["body_style", "1"],
        ["exclude_from_sim", "no"],
        ["in_bom", "no" if comp.prefix == "H" else "yes"],
        ["on_board", "yes"],
        ["in_pos_files", "no" if comp.prefix == "H" else "yes"],
        ["dnp", "yes" if comp.dnp else "no"],
        ["uuid", Q(_uuid())],
        *props,
        *pin_nodes,
        ["instances", ["project", Q(project), ["path", Q(instance_path), ["reference", Q(comp.ref)], ["unit", "1"]]]],
    ]


def _power_symbol(
    lib_id: str,
    net: str,
    ref: str,
    x: float,
    y: float,
    project: str,
    instance_path: str,
    pinfo: SymbolInfo,
) -> Node:
    return [
        "symbol",
        ["lib_id", Q(lib_id)],
        ["at", fmt(x), fmt(y), "0"],
        ["unit", "1"],
        ["body_style", "1"],
        ["exclude_from_sim", "no"],
        ["in_bom", "no"],
        ["on_board", "no"],
        ["in_pos_files", "yes"],
        ["dnp", "no"],
        ["uuid", Q(_uuid())],
        ["property", Q("Reference"), Q(ref), ["at", fmt(x), fmt(y - 6.35), "0"], ["hide", "yes"], ["effects", ["font", ["size", "1.27", "1.27"]]]],
        ["property", Q("Value"), Q(net), ["at", fmt(x), fmt(y + (3.81 if net == "GND" else -3.81)), "0"], *cast(list[Node], [["hide", "yes"]] if lib_id == "pcbai:PWR_FLAG" else []), ["effects", ["font", ["size", "1.27", "1.27"]]]],
        ["property", Q("Footprint"), Q(""), ["at", fmt(x), fmt(y), "0"], ["hide", "yes"], ["effects", ["font", ["size", "1.27", "1.27"]]]],
        ["property", Q("Datasheet"), Q(""), ["at", fmt(x), fmt(y), "0"], ["hide", "yes"], ["effects", ["font", ["size", "1.27", "1.27"]]]],
        *cast(list[Node], [["pin", Q(pp.number), ["uuid", Q(_uuid())]] for pp in pinfo.pins]),
        ["instances", ["project", Q(project), ["path", Q(instance_path), ["reference", Q(ref)], ["unit", "1"]]]],
    ]



def _boxes_intersect(a: tuple[float, float, float, float], b: tuple[float, float, float, float], eps: float = 0.05) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > eps and min(a[3], b[3]) - max(a[1], b[1]) > eps


def _text_collision_box(text: str, x: float, y: float, direction: tuple[int, int]) -> tuple[float, float, float, float]:
    width = max(1.2, len(text) * 0.82)
    height = 1.6
    dx, dy = direction
    if dy != 0:
        return x - height / 2, y - width / 2, x + height / 2, y + width / 2
    if dx < 0:
        return x - width, y - height / 2, x, y + height / 2
    return x, y - height / 2, x + width, y + height / 2

def _point_on_segment(point: tuple[float, float], a: tuple[float, float], b: tuple[float, float], eps: float = 0.02) -> bool:
    x, y = point
    x1, y1 = a
    x2, y2 = b
    cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
    if abs(cross) > eps:
        return False
    return min(x1, x2) - eps <= x <= max(x1, x2) + eps and min(y1, y2) - eps <= y <= max(y1, y2) + eps


def _path_pin_collisions(path: list[tuple[float, float]], obstacles: set[tuple[float, float]]) -> int:
    count = 0
    for a, b in zip(path, path[1:], strict=False):
        for point in obstacles:
            if _point_on_segment(point, a, b):
                count += 1
    return count


def _candidate_pin_paths(a: PinPoint, b: PinPoint) -> list[list[tuple[float, float]]]:
    sa = (a.x + a.dx * GRID, a.y + a.dy * GRID)
    sb = (b.x + b.dx * GRID, b.y + b.dy * GRID)
    starts = [a.xy, sa]
    if sa == sb:
        return [[a.xy, sa, b.xy]]
    if sa[0] == sb[0] or sa[1] == sb[1]:
        return [starts + [sb, b.xy]]
    bend1 = (sb[0], sa[1])
    bend2 = (sa[0], sb[1])
    paths = [starts + [bend1, sb, b.xy], starts + [bend2, sb, b.xy]]
    # Dogleg lanes give dense multi-pin symbols a way around unrelated pins on
    # the direct horizontal/vertical rows. Keep the first/last outward stubs so
    # wires still leave pins in the conventional direction.
    for lane in (-3 * GRID, 3 * GRID, -5 * GRID, 5 * GRID):
        if a.dx != 0:
            mid_y = snap((sa[1] + sb[1]) / 2 + lane)
            paths.append(starts + [(sa[0], mid_y), (sb[0], mid_y), sb, b.xy])
        else:
            mid_x = snap((sa[0] + sb[0]) / 2 + lane)
            paths.append(starts + [(mid_x, sa[1]), (mid_x, sb[1]), sb, b.xy])
    return paths


def _best_path(paths: list[list[tuple[float, float]]], obstacles: set[tuple[float, float]]) -> list[tuple[float, float]]:
    def key(path: list[tuple[float, float]]) -> tuple[int, int, float]:
        collisions = _path_pin_collisions(path, obstacles)
        bends = max(0, len(path) - 2)
        length = sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(path, path[1:], strict=False))
        return collisions, bends, length

    return min(paths, key=key)


def _route_between_pins(wires: WireBuilder, a: PinPoint, b: PinPoint, obstacles: set[tuple[float, float]] | None = None) -> None:
    forbidden = set(obstacles or set()) - {a.xy, b.xy}
    wires.add_path(_best_path(_candidate_pin_paths(a, b), forbidden))


def _route_pin_to_point(wires: WireBuilder, a: PinPoint, target: tuple[float, float]) -> None:
    sa = (a.x + a.dx * GRID, a.y + a.dy * GRID)
    path: list[tuple[float, float]] = [a.xy, sa]
    tx, ty = target
    if sa[0] == tx or sa[1] == ty:
        path.append(target)
    elif a.dx != 0:
        path.extend([(tx, sa[1]), target])
    else:
        path.extend([(sa[0], ty), target])
    wires.add_path(path)


def _connect_pin_group(wires: WireBuilder, pins: list[PinPoint], obstacles: set[tuple[float, float]] | None = None) -> None:
    unique: dict[tuple[float, float], PinPoint] = {}
    for pin in sorted(pins, key=lambda p: (p.ref, p.pin)):
        unique.setdefault(pin.xy, pin)
    remaining = list(unique.values())
    if len(remaining) < 2:
        return
    connected = [remaining.pop(0)]
    while remaining:
        best: tuple[float, PinPoint, PinPoint] | None = None
        for have in connected:
            for cand in remaining:
                dist = abs(have.x - cand.x) + abs(have.y - cand.y)
                if best is None or dist < best[0]:
                    best = (dist, have, cand)
        assert best is not None
        _dist, have, cand = best
        _route_between_pins(wires, have, cand, obstacles)
        connected.append(cand)
        remaining.remove(cand)


def _label_node(net: str, x: float, y: float, direction: tuple[int, int]) -> Node:
    dx, dy = direction
    angle = "0" if dy == 0 else "90"
    justify = "right" if dx < 0 else "left"
    return [
        "label",
        Q(net),
        ["at", fmt(x), fmt(y), angle],
        ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", B(justify)]],
        ["uuid", Q(_uuid())],
    ]


def _hierarchical_label_node(net: str, x: float, y: float, direction: tuple[int, int]) -> Node:
    dx, dy = direction
    angle = "0" if dy == 0 else "90"
    justify = "right" if dx < 0 else "left"
    return [
        "hierarchical_label",
        Q(net),
        ["shape", B("bidirectional")],
        ["at", fmt(x), fmt(y), angle],
        ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", B(justify)]],
        ["uuid", Q(_uuid())],
    ]


def _driven_power_nets(design: ExpandedDesign, lib: dict[str, SymbolInfo]) -> set[str]:
    driven: set[str] = set()
    pin_owner = {comp.ref: comp for comp in design.components}
    for (ref, pin), driven_net in design.pin_net.items():
        comp = pin_owner.get(ref)
        if comp is None or driven_net not in design.power_nets:
            continue
        cinfo = lib.get(comp.lib_id)
        if cinfo is None:
            continue
        types = {p.number: p.electrical for p in cinfo.pins}
        if types.get(pin) == "power_out":
            driven.add(driven_net)
    return driven


def _power_flag_owners(design: ExpandedDesign, order: list[str]) -> dict[str, str]:
    ref_block = {comp.ref: comp.block_id for comp in design.components}
    owners: dict[str, str] = {}
    for net in sorted(design.power_nets):
        blocks = {ref_block.get(ref, "") for ref, _pin in design.nets.get(net, [])}
        for bid in order:
            if bid in blocks:
                owners[net] = bid
                break
    return owners


def _emit_sheet(
    design: ExpandedDesign,
    components: list[GenComponent],
    project: str,
    instance_path: str,
    lib: dict[str, SymbolInfo],
    positions: dict[str, tuple[float, float, int]],
    interface_nets: set[str],
    hierarchical: bool,
    driven: set[str],
    flag_owners: dict[str, str],
    power_counter: list[int],
) -> tuple[list[Node], list[Node]]:
    """Populate one flat or hierarchical child sheet with symbols and wires."""
    items: list[Node] = []
    wires = WireBuilder()
    placed: dict[str, PlacedSymbol] = {}

    for comp in components:
        info = lib.get(comp.lib_id)
        if info is None:
            raise ValueError(f"component {comp.ref}: unknown lib symbol {comp.lib_id}")
        x, y, rotation = positions[comp.ref]
        ps = PlacedSymbol(comp.ref, comp, info, x, y, rotation)
        placed[comp.ref] = ps
        items.append(_component_symbol(ps, project, instance_path))

    def pin_point(ref: str, pin: str) -> PinPoint:
        ps = placed[ref]
        x, y = pin_sheet_endpoint(ps.info, pin, ps.x, ps.y, ps.rotation)
        dx, dy = pin_outward_direction(ps.info, pin, ps.rotation)
        return PinPoint(ref, pin, ps.comp.block_id, x, y, dx, dy)

    pin_points: dict[tuple[str, str], PinPoint] = {}
    for ref, ps in placed.items():
        for pin_info in ps.info.pins:
            pin_points[(ref, pin_info.number)] = pin_point(ref, pin_info.number)

    # Reserve power-symbol targets before placing net labels. Labels and power
    # symbols are both electrical connection points; letting one land on the
    # other silently merges two nets in KiCad even when the expanded design is
    # correct.
    dense_blocks = {
        comp.block_id
        for comp in components
        if comp.prefix == "U" and comp.lib_id != "pcbai:ESP32-S3-WROOM-1" and len(lib[comp.lib_id].pins) >= 8
    }

    used_power_targets: dict[tuple[float, float], str] = {}
    power_targets: dict[tuple[str, str, str], tuple[float, float]] = {}

    def power_target(pp: PinPoint, net: str) -> tuple[float, float]:
        # Keep power stubs short, straight, and outside the pin. L-shaped power
        # runs across dense IC pins can merge otherwise-correct nets.
        length = 0 if pp.block in dense_blocks else 2
        x = pp.x + pp.dx * length * GRID
        y = pp.y + pp.dy * length * GRID
        salt = 0
        while True:
            offset = salt * GRID
            candidate = (round(x + (pp.dy * offset if pp.dx else 0), 4), round(y + (pp.dx * offset if pp.dy else 0), 4))
            owner = used_power_targets.get(candidate)
            if owner is None or owner == net:
                return candidate
            salt += 1

    for power_net in sorted(design.power_nets):
        for ref, pin in sorted(design.nets.get(power_net, [])):
            pp = pin_points.get((ref, pin))
            if pp is None:
                continue
            target = power_target(pp, power_net)
            power_targets[(ref, pin, power_net)] = target
            used_power_targets.setdefault(target, power_net)

    used_label_endpoints: dict[tuple[float, float], str] = {}
    label_stub_info: dict[str, tuple[tuple[float, float], tuple[int, int]]] = {}

    symbol_boxes: list[tuple[float, float, float, float]] = []
    text_boxes: list[tuple[float, float, float, float]] = []
    for ps in placed.values():
        x1, y1, x2, y2 = _visible_extents(ps.info, ps.rotation)
        symbol_boxes.append((ps.x + x1, ps.y + y1, ps.x + x2, ps.y + y2))
        ref_y = ps.y + y1 - 1.27
        val_y = ps.y + y2 + 1.27
        for text, ty in ((ps.comp.ref, ref_y), (ps.comp.value, val_y)):
            if text:
                width = max(1.2, len(text) * 0.82)
                text_boxes.append((ps.x - width / 2, ty - 0.8, ps.x + width / 2, ty + 0.8))
    label_boxes: list[tuple[float, float, float, float]] = []

    # Wire intra-block portions of every non-power net. Interface nets get one
    # short labelled stub per block; labels are never the connection at the
    # component pin itself. In a child sheet those labels are hierarchical.
    for net, net_pins in sorted(design.nets.items()):
        if net in design.power_nets:
            continue
        by_block: dict[str, list[PinPoint]] = {}
        for ref, pin in sorted(net_pins):
            pp = pin_points.get((ref, pin))
            if pp is None:
                continue
            by_block.setdefault(pp.block, []).append(pp)
        if not by_block:
            continue
        interblock = len(by_block) > 1 or net in interface_nets
        net_pin_points = {(round(pp.x, 4), round(pp.y, 4)) for pp in pin_points.values()}
        same_net_points = {
            (round(pin_points[(ref, pin)].x, 4), round(pin_points[(ref, pin)].y, 4))
            for ref, pin in net_pins
            if (ref, pin) in pin_points
        }
        obstacles = net_pin_points - same_net_points
        for block_pins in by_block.values():
            first_pin = block_pins[0] if block_pins else None
            dense_only = first_pin is not None and first_pin.block in dense_blocks
            if dense_only:
                interblock = True
            else:
                _connect_pin_group(wires, block_pins, obstacles)
            if interblock:
                net_obstacles = obstacles
                candidates = sorted(block_pins, key=lambda p: (p.ref, p.pin))
                label_pins = candidates if candidates[0].block in dense_blocks else [min(candidates, key=lambda p: (p.ref, p.pin))]

                def label_key(item: tuple[int, PinPoint, int], net_name: str = net, pin_obstacles: set[tuple[float, float]] | None = None, bound_obstacles: set[tuple[float, float]] = net_obstacles, all_pin_points: set[tuple[float, float]] = net_pin_points) -> tuple[int, int, int, int]:
                    index, candidate, length_grids = item
                    end = (round(candidate.x + candidate.dx * length_grids * GRID, 4), round(candidate.y + candidate.dy * length_grids * GRID, 4))
                    box = _text_collision_box(net_name, end[0], end[1], (candidate.dx, candidate.dy))
                    collisions = sum(_boxes_intersect(box, other) for other in symbol_boxes)
                    collisions += sum(_boxes_intersect(box, other) for other in text_boxes)
                    collisions += sum(_boxes_intersect(box, other) for other in label_boxes)
                    exact = int(
                        end in used_power_targets
                        or (end in used_label_endpoints and used_label_endpoints[end] != net_name)
                        or (end in (pin_obstacles or bound_obstacles))
                        or (end in all_pin_points and end != (round(candidate.x, 4), round(candidate.y, 4)))
                    )
                    return exact, collisions, index, length_grids

                for candidate in label_pins:
                    lengths = (1, 2, 3, 4, 5, 6) if candidate.block in dense_blocks else (3, 4, 5, 2, 6)
                    choices = [(index, candidate, length) for index, length in enumerate(lengths)]
                    _index, _candidate, length = min(choices, key=label_key)
                    end = (round(candidate.x + candidate.dx * length * GRID, 4), round(candidate.y + candidate.dy * length * GRID, 4))
                    wires.add_path([candidate.xy, end])
                    label = _hierarchical_label_node if hierarchical else _label_node
                    items.append(label(net, end[0], end[1], (candidate.dx, candidate.dy)))
                    used_label_endpoints[end] = net
                    label_stub_info.setdefault(net, (end, (candidate.dx, candidate.dy)))
                    label_boxes.append(_text_collision_box(net, end[0], end[1], (candidate.dx, candidate.dy)))

    # Pins which are genuinely unconnected get explicit no-connect markers.
    connected_nonpower = {pin for net, pins in design.nets.items() if net not in design.power_nets and len(pins) > 1 for pin in pins}
    for ps in placed.values():
        for pin_info in ps.info.pins:
            key = (ps.ref, pin_info.number)
            if key not in design.pin_net or (key not in connected_nonpower and design.pin_net.get(key) not in design.power_nets):
                pp = pin_points[key]
                items.append(["no_connect", ["at", fmt(pp.x), fmt(pp.y)], ["uuid", Q(_uuid())]])

    # Power rails use power symbols on short stubs. Power symbols are global
    # across a KiCad hierarchy, so they do not become sheet pins.
    power_items: list[Node] = []
    power_seen: set[tuple[str, float, float]] = set()
    power_lib = {"GND": "pcbai:GND", "+5V": "pcbai:+5V", "+3V3": "pcbai:+3V3"}
    flag_info = lib.get("pcbai:PWR_FLAG")
    sheet_blocks = {comp.block_id for comp in components}

    def next_power_ref(prefix: str) -> str:
        power_counter[0] += 1
        return f"#{prefix}{power_counter[0]:04d}"

    # External supply nets are often ordinary signal-named nets (for example a
    # motor VM net from a screw terminal), not one of the global rail symbols.
    # Mark those nets driven where they feed a power_in pin; otherwise KiCad
    # correctly reports the IC supply pin as undriven.
    flagged_external_nets: set[str] = set()
    if flag_info is not None:
        for net, net_pins in sorted(design.nets.items()):
            if net in design.power_nets or net in flagged_external_nets or net not in label_stub_info:
                continue
            pin_types: list[str] = []
            for ref, pin in net_pins:
                placed_symbol = placed.get(ref)
                if placed_symbol is None:
                    continue
                pin_types.extend(p.electrical for p in placed_symbol.info.pins if p.number == pin)
            if "power_in" not in pin_types or "power_out" in pin_types:
                continue
            end, direction = label_stub_info[net]
            flag_x = end[0] + direction[0] * 3 * GRID
            flag_y = end[1] + direction[1] * 3 * GRID
            wires.add_path([end, (flag_x, flag_y)])
            power_items.append(_power_symbol("pcbai:PWR_FLAG", "PWR_FLAG", next_power_ref("FLG"), flag_x, flag_y, project, instance_path, flag_info))
            flagged_external_nets.add(net)

    for net in sorted(design.power_nets):
        plib = power_lib.get(net)
        if plib is None:
            continue
        pinfo = lib[plib]
        present_net_pins = [(ref, pin) for ref, pin in sorted(design.nets.get(net, [])) if (ref, pin) in pin_points]
        if not present_net_pins:
            continue
        ref_block = {comp.ref: comp.block_id for comp in components}
        owner_block = flag_owners.get(net)
        owner_pins = [pin for pin in present_net_pins if ref_block.get(pin[0]) == owner_block]
        flag_pin = (owner_pins or present_net_pins)[0] if net not in driven and owner_block in sheet_blocks else None
        for ref, pin in present_net_pins:
            pp = pin_points.get((ref, pin))
            if pp is None:
                continue
            target = power_targets[(ref, pin, net)]
            if target != pp.xy:
                _route_pin_to_point(wires, pp, target)
            power_key = (net, target[0], target[1])
            if power_key in power_seen:
                continue
            power_seen.add(power_key)
            power_items.append(_power_symbol(plib, net, next_power_ref("PWR"), target[0], target[1], project, instance_path, pinfo))
        if flag_pin is not None and flag_info is not None:
            pp = pin_points.get(flag_pin)
            if pp is not None:
                # PWR_FLAG is not itself a rail symbol; connect it explicitly
                # to the rail with a short continuation of the pin stub.
                target = power_targets[(flag_pin[0], flag_pin[1], net)]
                flag_x = target[0] + pp.dx * 3 * GRID
                flag_y = target[1] + pp.dy * 3 * GRID
                wires.add_path([target, (flag_x, flag_y)])
                power_items.append(_power_symbol("pcbai:PWR_FLAG", "PWR_FLAG", next_power_ref("FLG"), flag_x, flag_y, project, instance_path, flag_info))

    items.extend(power_items)
    return items, wires.nodes()


def _schematic_document(
    root_uuid: str,
    paper: str,
    project: str,
    lib_symbols: Node,
    items: list[Node],
    wire_nodes: list[Node],
    include_sheet_instances: bool,
) -> list[Node]:
    date = datetime.now(timezone.utc).date().isoformat()
    tail: list[Node] = []
    if include_sheet_instances:
        tail.append(["sheet_instances", ["path", Q("/"), ["page", Q("1")]]])
    return [
        "kicad_sch",
        ["version", "20250114"],
        ["generator", "eeschema"],
        ["generator_version", Q("10.0")],
        ["uuid", Q(root_uuid)],
        ["paper", Q(paper)],
        ["title_block",
         ["title", Q(project)],
         ["date", Q(date)],
         ["rev", Q("A")],
         ["comment", "1", Q("Generated by PCBai; human review required before ordering")]],
        lib_symbols,
        *items,
        *wire_nodes,
        *tail,
    ]


def build_schematic(design: ExpandedDesign, paper: str = "A3", project: str = "pcbai") -> list[Node]:
    """Build the traditional flat schematic used below the hierarchy threshold."""
    lib = load_library()
    positions = layout_positions_rotated(design)

    from .symbols import library_symbol_nodes

    root_uuid = _uuid()
    by_block, order = ordered_block_groups(design)
    driven = _driven_power_nets(design, lib)
    flag_owners = _power_flag_owners(design, order)
    components = [comp for bid in order for comp in by_block[bid]]
    items, wire_nodes = _emit_sheet(
        design,
        components,
        project,
        "/" + root_uuid,
        lib,
        positions,
        set(),
        False,
        driven,
        flag_owners,
        [0],
    )
    return _schematic_document(
        root_uuid,
        paper,
        project,
        ["lib_symbols", *library_symbol_nodes()],
        items,
        wire_nodes,
        True,
    )


def hierarchy_required(design: ExpandedDesign) -> bool:
    """Run-2 threshold: one sheet up to about 40 physical BOM components."""
    return sum(1 for comp in design.components if comp.prefix != "H") > 40


def _sheet_file_name(project: str, block_id: str) -> str:
    stem = "".join(ch.lower() if ch.isalnum() else "-" for ch in block_id).strip("-")
    stem = "-".join(part for part in stem.split("-") if part)
    return f"{project}-{stem or 'block'}.kicad_sch"


def _sheet_property(name: str, value: str, x: float, y: float, italic: bool = False, justify: str = "left") -> Node:
    font: list[Node] = ["font", ["size", "1.27", "1.27"]]
    if italic:
        font.append(["italic", B("yes")])
    justify_node: list[Node] = ["justify", *[B(part) for part in justify.split()]]
    return [
        "property",
        Q(name),
        Q(value),
        ["at", fmt(x), fmt(y), "0"],
        ["show_name", B("no")],
        ["do_not_autoplace", B("no")],
        ["effects", font, justify_node],
    ]


def _sheet_pin_node(net: str, x: float, y: float, rotation: int) -> Node:
    justify = "right" if rotation == 0 else "left"
    return [
        "pin",
        Q(net),
        B("bidirectional"),
        ["at", fmt(x), fmt(y), str(rotation)],
        ["uuid", Q(_uuid())],
        ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", B(justify)]],
    ]


def _sheet_node(
    name: str,
    filename: str,
    sheet_uuid: str,
    x: float,
    y: float,
    width: float,
    height: float,
    pins: list[tuple[str, float, float, int]],
    project: str,
    root_uuid: str,
    page: int,
) -> Node:
    return [
        "sheet",
        ["at", fmt(x), fmt(y)],
        ["size", fmt(width), fmt(height)],
        ["exclude_from_sim", B("no")],
        ["in_bom", B("yes")],
        ["on_board", B("yes")],
        ["dnp", B("no")],
        ["stroke", ["width", "0.001"], ["type", B("solid")]],
        ["fill", ["color", "0", "0", "0", "0"]],
        ["uuid", Q(sheet_uuid)],
        _sheet_property("Sheetname", name, x, y - 0.64, justify="left bottom"),
        _sheet_property("Sheetfile", filename, x, y + height + 0.64, italic=True, justify="left top"),
        *[_sheet_pin_node(net, px, py, rot) for net, px, py, rot in pins],
        ["instances", ["project", Q(project), ["path", Q("/" + root_uuid + "/" + sheet_uuid), ["page", Q(str(page))]]]],
    ]


def build_schematic_files(design: ExpandedDesign, paper: str = "A3", project: str = "pcbai") -> dict[str, list[Node]]:
    """Build a flat schematic or a per-block hierarchy above the size threshold.

    Keys are project-relative file names. The root file is always
    ``<project>.kicad_sch``; child sheets are deterministic per-block files.
    """
    root_name = f"{project}.kicad_sch"
    if not hierarchy_required(design):
        return {root_name: build_schematic(design, paper=paper, project=project)}

    lib = load_library()
    by_block, order = ordered_block_groups(design)
    ref_block = {comp.ref: comp.block_id for comp in design.components}
    net_blocks: dict[str, set[str]] = {}
    block_interfaces: dict[str, set[str]] = {bid: set() for bid in order}
    for net, pins in design.nets.items():
        if net in design.power_nets:
            continue
        blocks = {ref_block.get(ref, "") for ref, _pin in pins} - {""}
        net_blocks[net] = blocks
        if len(blocks) > 1:
            for bid in blocks:
                block_interfaces.setdefault(bid, set()).add(net)

    driven = _driven_power_nets(design, lib)
    flag_owners = _power_flag_owners(design, order)
    power_counter = [0]
    root_uuid = _uuid()

    from .symbols import library_symbol_nodes

    files: dict[str, list[Node]] = {}
    sheet_data: list[dict[str, object]] = []
    used_files = {root_name}
    block_rank = {bid: _block_rank(by_block[bid]) for bid in order}
    for page, bid in enumerate(order, 2):
        filename = _sheet_file_name(project, bid)
        if filename in used_files:
            raise ValueError(f"hierarchical sheet filename collision for block {bid}")
        used_files.add(filename)
        sheet_uuid = _uuid()
        components = by_block[bid]
        positions = _layout_ordered_block_groups({bid: components}, [bid])
        instance_path = f"/{root_uuid}/{sheet_uuid}"
        items, wire_nodes = _emit_sheet(
            design,
            components,
            project,
            instance_path,
            lib,
            positions,
            block_interfaces.get(bid, set()),
            True,
            driven,
            flag_owners,
            power_counter,
        )
        child_uuid = _uuid()
        files[filename] = _schematic_document(
            child_uuid,
            paper,
            project,
            ["lib_symbols", *library_symbol_nodes()],
            items,
            wire_nodes,
            False,
        )
        sheet_data.append({
            "bid": bid,
            "filename": filename,
            "sheet_uuid": sheet_uuid,
            "page": page,
            "nets": sorted(block_interfaces.get(bid, set())),
        })

    # Lay out root sheet symbols left-to-right in signal-flow order, wrapping
    # deterministically on the A3 sheet. Interface direction is approximate:
    # nets from earlier blocks enter on the left; everything else leaves right.
    root_items: list[Node] = []
    root_wires = WireBuilder()
    cursor_x = 30.0
    cursor_y = 35.0
    row_height = 0.0
    max_x = 370.0
    for data in sheet_data:
        bid = str(data["bid"])
        nets = cast(list[str], data["nets"])
        own_rank = block_rank[bid]
        left_nets: list[str] = []
        right_nets: list[str] = []
        for net in nets:
            other_ranks = [block_rank[other] for other in net_blocks.get(net, set()) if other != bid]
            if other_ranks and max(other_ranks) < own_rank:
                left_nets.append(net)
            else:
                right_nets.append(net)
        longest = max([len(net) for net in nets] + [len(bid) + 4])
        width = snap(max(38.0, longest * 0.82 + 17.0))
        height = snap(max(20.32, (max(len(left_nets), len(right_nets)) + 2) * 5.08))
        if cursor_x + width > max_x and cursor_x > 30.0:
            cursor_x = 30.0
            cursor_y += row_height + 7.62
            row_height = 0.0
        x = snap(cursor_x)
        y = snap(cursor_y)
        sheet_pins: list[tuple[str, float, float, int]] = []
        for i, net in enumerate(left_nets):
            py = snap(y + 5.08 * (i + 1))
            sheet_pins.append((net, x, py, 180))
        for i, net in enumerate(right_nets):
            py = snap(y + 5.08 * (i + 1))
            sheet_pins.append((net, snap(x + width), py, 0))
        root_items.append(_sheet_node(
            bid,
            str(data["filename"]),
            str(data["sheet_uuid"]),
            x,
            y,
            width,
            height,
            sheet_pins,
            project,
            root_uuid,
            cast(int, data["page"]),
        ))
        for net, px, py, rot in sheet_pins:
            direction = (-1 if rot == 180 else 1, 0)
            end = (snap(px + direction[0] * 2 * GRID), py)
            root_wires.add_path([(px, py), end])
            root_items.append(_label_node(net, end[0], end[1], direction))
        cursor_x += width + 20.32
        row_height = max(row_height, height)

    files[root_name] = _schematic_document(
        root_uuid,
        paper,
        project,
        ["lib_symbols"],
        root_items,
        root_wires.nodes(),
        True,
    )
    return files
