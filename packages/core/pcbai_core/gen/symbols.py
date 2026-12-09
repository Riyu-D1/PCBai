"""Access to the vendored pcbai symbol library and footprint geometry.

The vendored library (``data/pcbai.kicad_sym``) is extracted from the KiCad 10
standard libraries plus a small number of pcbai-authored symbols, so generated
projects do not depend on whatever libraries happen to be installed locally.
"""

from __future__ import annotations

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


@dataclass(frozen=True)
class PadInfo:
    number: str
    x: float
    y: float
    width: float
    height: float
    shape: str
    pad_type: str
    layers: tuple[str, ...]
    drill: float | None


@dataclass(frozen=True)
class FootprintInfo:
    name: str
    node: list[Node]
    pads: tuple[PadInfo, ...]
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
                layers=layers,
                drill=drill,
            )
        )
        minx = min(minx, x - w / 2)
        maxx = max(maxx, x + w / 2)
        miny = min(miny, y - h / 2)
        maxy = max(maxy, y + h / 2)
    # include courtyard for size if present
    for rect in children(root, "fp_rect") + children(root, "fp_poly"):
        layer = first_child(rect, "layer")
        if layer and len(layer) > 1 and "CrtYd" in str(layer[1]):
            for pt in children(rect, "start") + children(rect, "end") + children(rect, "xy"):
                try:
                    px, py = float(str(pt[1])), float(str(pt[2]))
                    minx = min(minx, px)
                    maxx = max(maxx, px)
                    miny = min(miny, py)
                    maxy = max(maxy, py)
                except (TypeError, ValueError, IndexError):
                    pass
    if not pads:
        minx = miny = -2.0
        maxx = maxy = 2.0
    return FootprintInfo(
        name=name,
        node=root,
        pads=tuple(pads),
        width_mm=maxx - minx,
        height_mm=maxy - miny,
        center_x=(minx + maxx) / 2,
        center_y=(miny + maxy) / 2,
    )
