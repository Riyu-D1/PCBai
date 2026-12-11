"""Access to the vendored pcbai symbol library and footprint geometry.

The vendored library (``data/pcbai.kicad_sym``) is extracted from the KiCad 10
standard libraries plus a small number of pcbai-authored symbols, so generated
projects do not depend on whatever libraries happen to be installed locally.
"""

from __future__ import annotations

import contextlib
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..kicad.sexpr import Node, children, first_child, parse_file

DATA_DIR = Path(__file__).parent / "data"
SYMBOL_LIB = DATA_DIR / "pcbai.kicad_sym"
FOOTPRINT_DIR = DATA_DIR / "footprints"


class SymbolError(RuntimeError):
    pass


@dataclass(frozen=True)
class PinInfo:
    number: str
    name: str
    x: float
    y: float
    rotation: float
    electrical: str
    length: float


@dataclass(frozen=True)
class SymbolInfo:
    lib_id: str
    pins: tuple[PinInfo, ...]
    power: bool


def _pin_endpoints(node: list[Node]) -> list[PinInfo]:
    pins: list[PinInfo] = []
    for sub in children(node, "symbol"):
        for pin in children(sub, "pin"):
            at = first_child(pin, "at")
            if at is None or len(at) < 3:
                continue
            number_node = first_child(pin, "number")
            name_node = first_child(pin, "name")
            length_node = first_child(pin, "length")
            pins.append(
                PinInfo(
                    number=str(number_node[1]) if number_node and len(number_node) > 1 else "",
                    name=str(name_node[1]) if name_node and len(name_node) > 1 else "",
                    x=float(str(at[1])),
                    y=float(str(at[2])),
                    rotation=float(str(at[3])) if len(at) > 3 else 0.0,
                    electrical=str(pin[1]) if len(pin) > 1 else "passive",
                    length=float(str(length_node[1])) if length_node and len(length_node) > 1 else 2.54,
                )
            )
    return pins


@lru_cache(maxsize=1)
def load_library(path: str | None = None) -> dict[str, SymbolInfo]:
    root = parse_file(path or SYMBOL_LIB)[0]
    if not isinstance(root, list):
        raise SymbolError("symbol library is empty")
    lib: dict[str, SymbolInfo] = {}
    for sym in children(root, "symbol"):
        lib_id = str(sym[1])
        if lib_id.count("_") >= 2 and lib_id.rsplit("_", 2)[-2:] in (["0", "1"], ["1", "1"]):
            continue  # nested unit symbols are not placeable
        pins = _pin_endpoints(sym)
        power = first_child(sym, "power") is not None
        lib[lib_id] = SymbolInfo(lib_id=lib_id, pins=tuple(pins), power=power)
    return lib


def pin_endpoint(info: SymbolInfo, number: str) -> tuple[float, float]:
    """Library-relative endpoint (connection point) of a pin."""
    for pin in info.pins:
        if pin.number == number:
            # In KiCad the pin `at` position is the connection point; the pin
            # line extends from there in the rotation direction into the body.
            return (pin.x, pin.y)
    raise SymbolError(f"pin {number} not found on {info.lib_id}")


def pin_numbers(info: SymbolInfo) -> list[str]:
    return [p.number for p in info.pins]


def library_symbol_nodes() -> list[Node]:
    """Raw symbol definitions for embedding into a schematic's lib_symbols."""
    root = parse_file(SYMBOL_LIB)[0]
    if not isinstance(root, list):
        return []
    return list(children(root, "symbol"))


def rotate_kicad_point(x: float, y: float, rotation_deg: float) -> tuple[float, float]:
    """Rotate a footprint-local point using KiCad's positive-angle convention.

    KiCad PCB coordinates have y positive downward, but positive footprint
    rotation moves local +X toward -Y for +90 degrees (verified with pcbnew).
    """
    import math

    rad = rotation_deg * math.pi / 180.0
    c, s = math.cos(rad), math.sin(rad)
    return (x * c + y * s, -x * s + y * c)


def transform_footprint_local_point(x: float, y: float, rotation_deg: float, side: str) -> tuple[float, float]:
    """Transform library-local footprint geometry into board coordinates.

    KiCad's flip operation mirrors board X. For a footprint whose stored
    bottom-side rotation is ``rotation_deg``, the equivalent transform from
    original library coordinates is mirror-X after rotating by
    ``180 - rotation_deg``; this matches direct KiCad 10.0.8 observations of
    the ESP32-S3 footprint at 90 and 180 degrees.
    """
    if side == "Top":
        return rotate_kicad_point(x, y, rotation_deg)
    rx, ry = rotate_kicad_point(x, y, 180.0 - rotation_deg)
    return (-rx, ry)


@dataclass(frozen=True)
class PadInfo:
    number: str
    x: float
    y: float
    width: float
    height: float
    shape: str
    pad_type: str
    rotation: float
    layers: tuple[str, ...]
    drill: float | None


@dataclass(frozen=True)
class KeepoutInfo:
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    layers: tuple[str, ...]


@dataclass(frozen=True)
class FootprintInfo:
    name: str
    node: list[Node]
    pads: tuple[PadInfo, ...]
    keepouts: tuple[KeepoutInfo, ...]
    width_mm: float
    height_mm: float
    # Centre of the pad/courtyard bounding box in footprint-local coordinates.
    # Many KiCad footprints (notably pin headers) use pin 1 rather than the
    # geometric centre as their origin.
    center_x: float
    center_y: float


def load_footprint(name: str) -> FootprintInfo:
    path = FOOTPRINT_DIR / f"{name}.kicad_mod"
    if not path.exists():
        raise SymbolError(f"vendored footprint not found: {name}")
    root = parse_file(path)[0]
    if not isinstance(root, list):
        raise SymbolError(f"footprint {name} is empty")
    return footprint_info_from_node(name, root)


def footprint_info_from_node(name: str, root: list[Node]) -> FootprintInfo:
    pads: list[PadInfo] = []
    minx = miny = 1e9
    maxx = maxy = -1e9
    for pad in children(root, "pad"):
        at = first_child(pad, "at")
        size = first_child(pad, "size")
        layers_node = first_child(pad, "layers")
        drill_node = first_child(pad, "drill")
        x = float(str(at[1])) if at and len(at) > 2 else 0.0
        y = float(str(at[2])) if at and len(at) > 2 else 0.0
        rotation = float(str(at[3])) if at and len(at) > 3 else 0.0
        w = float(str(size[1])) if size and len(size) > 2 else 1.0
        h = float(str(size[2])) if size and len(size) > 2 else 1.0
        drill = None
        if drill_node and len(drill_node) > 1:
            try:
                drill = float(str(drill_node[1]))
            except (TypeError, ValueError):
                drill = None
        layers = tuple(str(x2) for x2 in layers_node[1:]) if layers_node else ("F.Cu",)
        pads.append(
            PadInfo(
                number=str(pad[1]),
                x=x,
                y=y,
                width=w,
                height=h,
                shape=str(pad[3]) if len(pad) > 3 else "rect",
                pad_type=str(pad[2]) if len(pad) > 2 else "smd",
                rotation=rotation,
                layers=layers,
                drill=drill,
            )
        )
        bbox_w, bbox_h = (h, w) if int(rotation) % 180 else (w, h)
        minx = min(minx, x - bbox_w / 2)
        maxx = max(maxx, x + bbox_w / 2)
        miny = min(miny, y - bbox_h / 2)
        maxy = max(maxy, y + bbox_h / 2)
    # include courtyard geometry for size if present. KiCad footprints use
    # fp_line rectangles as often as fp_rect, and fp_poly stores xy points one
    # level below `pts`; missing either shape under-sizes connectors and the
    # ESP32 module badly.
    def courtyard_points(node: list[Node]) -> list[tuple[float, float]]:
        points: list[tuple[float, float]] = []
        for child in node:
            if not isinstance(child, list) or not child:
                continue
            if child[0] in {"start", "end", "xy"} and len(child) >= 3:
                with contextlib.suppress(TypeError, ValueError):
                    points.append((float(str(child[1])), float(str(child[2]))))
            elif child[0] == "pts":
                points.extend(courtyard_points(child))
        return points

    for shape in children(root, "fp_line") + children(root, "fp_rect") + children(root, "fp_circle") + children(root, "fp_poly"):
        layer = first_child(shape, "layer")
        if not (layer and len(layer) > 1 and "CrtYd" in str(layer[1])):
            continue
        points = courtyard_points(shape)
        if shape[0] == "fp_circle":
            center = first_child(shape, "center")
            end = first_child(shape, "end")
            if center and end and len(center) >= 3 and len(end) >= 3:
                with contextlib.suppress(TypeError, ValueError):
                    cx, cy = float(str(center[1])), float(str(center[2]))
                    ex, ey = float(str(end[1])), float(str(end[2]))
                    radius = math.hypot(ex - cx, ey - cy)
                    points.extend([
                        (cx - radius, cy - radius),
                        (cx + radius, cy + radius),
                    ])
        for px, py in points:
            minx = min(minx, px)
            maxx = max(maxx, px)
            miny = min(miny, py)
            maxy = max(maxy, py)
    if not pads:
        minx = miny = -2.0
        maxx = maxy = 2.0
    keepouts: list[KeepoutInfo] = []
    for zone in children(root, "zone"):
        keepout = first_child(zone, "keepout")
        tracks = first_child(keepout, "tracks") if keepout else None
        vias = first_child(keepout, "vias") if keepout else None
        disallowed = {str(x[1]) for x in (tracks, vias) if isinstance(x, list) and len(x) > 1}
        if "not_allowed" not in disallowed:
            continue
        zone_points: list[tuple[float, float]] = []
        for polygon in children(zone, "polygon"):
            for pts in children(polygon, "pts"):
                for xy in children(pts, "xy"):
                    if len(xy) >= 3:
                        with contextlib.suppress(TypeError, ValueError):
                            zone_points.append((float(str(xy[1])), float(str(xy[2]))))
        if not zone_points:
            continue
        layers_node = first_child(zone, "layers")
        keepouts.append(KeepoutInfo(
            min_x=min(x for x, _ in zone_points),
            min_y=min(y for _, y in zone_points),
            max_x=max(x for x, _ in zone_points),
            max_y=max(y for _, y in zone_points),
            layers=tuple(str(x) for x in layers_node[1:]) if layers_node else (),
        ))
    return FootprintInfo(
        name=name,
        node=root,
        pads=tuple(pads),
        keepouts=tuple(keepouts),
        width_mm=maxx - minx,
        height_mm=maxy - miny,
        center_x=(minx + maxx) / 2,
        center_y=(miny + maxy) / 2,
    )
