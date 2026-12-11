"""Schematic-to-PCB synchronisation for existing KiCad projects.

This is intentionally file-based rather than a reimplementation of KiCad's
netlist importer: KiCad exports the authoritative schematic netlist, and this
module applies that connectivity to footprints already embedded in the board.
"""

from __future__ import annotations

import contextlib
import copy
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .diff import schematic_netlist_data, schematic_netlist_pinsets
from .gen.freerouting import find_freerouting, run_freerouting
from .gen.pcb import Placement, embed_footprint
from .gen.router_bridge import bridge_available
from .gen.symbols import (
    FootprintInfo,
    SymbolError,
    footprint_info_from_node,
    load_footprint,
    rotate_kicad_point,
)
from .graph.build import build_design_graph, pad_position, schematic_component_map
from .kicad.project import (
    footprint_name,
    footprint_path_for_symbol,
    footprint_reference,
    position,
    schematic_hierarchy_sheet_infos,
    symbol_instance_references,
    symbol_reference,
)
from .kicad.sexpr import (
    Node,
    SAtom,
    child_value,
    children,
    dumps,
    first_child,
    parse,
    parse_file,
    write_file,
)
from .models import DesignGraph, Project


class PcbSyncError(RuntimeError):
    pass


class PcbSyncExternalChangeError(PcbSyncError):
    """The board changed outside PCBai while a route was being computed."""


class PcbSyncRouteError(PcbSyncError):
    """Routing failed after synchronization was safely rolled back."""


@dataclass
class PcbSyncResult:
    inserted: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    updated_pads: int = 0
    updated_properties: int = 0
    updated_links: int = 0
    assigned_pads: int = 0
    renamed_nets: dict[str, str] = field(default_factory=dict)
    skipped_no_footprint: list[str] = field(default_factory=list)
    input_bytes: bytes = field(default_factory=bytes, repr=False)
    output_bytes: bytes = field(default_factory=bytes, repr=False)


def pin_net_assignments(schematic_nets: dict[str, set[tuple[str, str]]]) -> dict[tuple[str, str], str]:
    result: dict[tuple[str, str], str] = {}
    for raw_name, pins in schematic_nets.items():
        name = raw_name
        if name.startswith("unconnected-") or not pins:
            continue
        for pin in pins:
            result[pin] = name
    return result



def resolve_pcb_assignments(
    schematic_nets: dict[str, set[tuple[str, str]]],
    graph: DesignGraph,
    reference_renames: dict[str, str] | None = None,
) -> dict[tuple[str, str], str]:
    """Map schematic connectivity onto stable existing PCB net names.

    KiCad auto-names anonymous schematic nets as ``Net-(Ref-Pin)``. Generated
    and hand-edited boards often already carry a meaningful name for the same
    connectivity; blindly applying the exported spelling would rename copper
    without improving the netlist. Exact matches still win, and overlapping
    board nets are reused only once so a split net cannot be merged back
    together by name.
    """
    renames_for_pins = reference_renames or {}
    board_pinsets: dict[str, set[tuple[str, str]]] = {}
    for name, net in graph.nets.items():
        board_pinsets[name] = {(renames_for_pins.get(pin.component_ref, pin.component_ref), pin.number) for pin in net.pins}
    result: dict[tuple[str, str], str] = {}
    claimed: set[str] = set()
    unresolved: list[tuple[str, set[tuple[str, str]], str, int]] = []
    for raw_name, pins in schematic_nets.items():
        schematic_name = raw_name
        if schematic_name.startswith("unconnected-") or not pins:
            continue
        if schematic_name in board_pinsets:
            resolved = schematic_name
        else:
            # KiCad's anonymous Net-(Ref-Pin) spelling is unstable generated
            # metadata, so it may reuse a meaningful existing board name for
            # the same connectivity. An explicit schematic label is different:
            # it is a user-authored rename and must win over the old spelling.
            anonymous = schematic_name.startswith("Net-(")
            best_name = ""
            best_overlap = 0
            if anonymous:
                for board_name, board_pins in board_pinsets.items():
                    overlap = len(pins & board_pins)
                    if overlap > best_overlap:
                        best_name = board_name
                        best_overlap = overlap
            if not anonymous or not best_overlap:
                resolved = schematic_name
            else:
                unresolved.append((raw_name, pins, best_name, best_overlap))
                continue
        claimed.add(resolved)
        for pin in pins:
            result[pin] = resolved
    # Larger overlaps keep their established board name. Smaller fragments of
    # a split net fall back to the authoritative schematic name instead of
    # sharing a name with a now-distinct net.
    for raw_name, pins, best_name, _overlap in sorted(unresolved, key=lambda item: item[3], reverse=True):
        resolved = best_name if best_name not in claimed else raw_name
        claimed.add(resolved)
        for pin in pins:
            result[pin] = resolved
    return result


def _quoted(value: str) -> SAtom:
    return SAtom(value, quoted=True)


def _board_version(root_node: list[Node]) -> int:
    version = first_child(root_node, "version")
    try:
        return int(str(version[1])) if version is not None and len(version) > 1 else 0
    except ValueError:
        return 0


def _legacy_net_numbers(root_node: list[Node]) -> dict[str, int]:
    result: dict[str, int] = {}
    for node in root_node:
        if not isinstance(node, list) or len(node) < 3 or node[0] != "net":
            continue
        try:
            result[str(node[2])] = int(str(node[1]))
        except ValueError:
            continue
    return result


def _net_node_for(name: str, legacy: bool, numbers: dict[str, int]) -> list[Node]:
    if not legacy:
        return ["net", _quoted(name)]
    number = numbers.get(name)
    if number is None:
        number = max(numbers.values(), default=0) + 1
        numbers[name] = number
    return ["net", str(number), _quoted(name)]


def _set_pad_net(pad: list[Node], net: str | None, legacy: bool, numbers: dict[str, int]) -> bool:
    before = None
    existing = first_child(pad, "net")
    if existing is not None:
        if len(existing) >= 3:
            before = str(existing[2])
        elif len(existing) == 2:
            before = str(existing[1])
    pad[:] = [child for child in pad if not (isinstance(child, list) and child and child[0] == "net")]
    if net:
        pad.append(_net_node_for(net, legacy, numbers))
    return before != net



def _normalize_embedded_pad_nets(fp: list[Node], legacy: bool, numbers: dict[str, int]) -> None:
    for pad in children(fp, "pad"):
        net_node = first_child(pad, "net")
        if net_node is None or len(net_node) < 2:
            continue
        name = str(net_node[2]) if len(net_node) >= 3 else str(net_node[1])
        _set_pad_net(pad, name, legacy, numbers)

def _top_level_net_nodes(root_node: list[Node], numbers: dict[str, int]) -> None:
    existing = {str(node[2]) for node in root_node if isinstance(node, list) and len(node) >= 3 and node[0] == "net"}
    insert_at = 0
    for index, node in enumerate(root_node):
        if isinstance(node, list) and len(node) >= 3 and node[0] == "net":
            insert_at = index + 1
    additions: list[list[Node]] = [["net", str(number), _quoted(name)] for name, number in sorted(numbers.items(), key=lambda item: item[1]) if name not in existing]
    root_node[insert_at:insert_at] = additions



def compute_safe_net_renames(
    graph: DesignGraph,
    assignments: dict[tuple[str, str], str],
    reference_renames: dict[str, str] | None = None,
    *,
    board_net_names: set[str] | None = None,
) -> dict[str, str]:
    """Conservative old-board-net to authoritative-net rename map.

    A rename is applied to copper only when the whole existing board net moves
    to one new name. Split or merged nets are left for DRC/user review because
    rewriting their copper could silently short distinct connectivity.
    """
    pins_by_new: dict[str, set[tuple[str, str]]] = {}
    for pin, new_name in assignments.items():
        pins_by_new.setdefault(new_name, set()).add(pin)
    candidates: dict[str, str] = {}
    renames_for_pins = reference_renames or {}
    for old_name, net in graph.nets.items():
        old_pins = {(renames_for_pins.get(pin.component_ref, pin.component_ref), pin.number) for pin in net.pins}
        targets = {assignments.get(pin) for pin in old_pins}
        targets.discard(None)
        if len(targets) != 1:
            continue
        target_name = next(iter(targets))
        if target_name is None or target_name == old_name:
            continue
        if old_pins and old_pins <= pins_by_new.get(target_name, set()):
            candidates[old_name] = target_name
    target_counts: dict[str, int] = {}
    for target_name in candidates.values():
        target_counts[target_name] = target_counts.get(target_name, 0) + 1
    # Merging two existing copper nets needs a real net-table merge, not two
    # independent renames to the same name. Leave that case for DRC/user review.
    candidates = {old_name: target_name for old_name, target_name in candidates.items() if target_counts[target_name] == 1}
    existing_names = set(graph.nets) | (board_net_names or set())

    def reaches_safe_target(start: str) -> bool:
        seen = {start}
        current = start
        while True:
            target = candidates.get(current)
            if target is None:
                return False
            if target not in existing_names:
                return True
            if target in seen:
                return True
            seen.add(target)
            current = target

    return {old_name: target_name for old_name, target_name in candidates.items() if reaches_safe_target(old_name)}


def _rename_net_nodes(node: list[Node], renames: dict[str, str], numbers: dict[str, int] | None = None) -> int:
    changed = 0
    if len(node) >= 2 and node[0] == "net":
        if len(node) >= 3:
            old_name = str(node[2])
            if old_name in renames:
                node[2] = _quoted(renames[old_name])
                changed += 1
        else:
            value = str(node[1])
            if value.isdigit():
                # Numeric-only copper references keep the same number; the
                # top-level declaration carrying the name is what renames.
                pass
            elif value in renames:
                node[1] = _quoted(renames[value])
                changed += 1
    elif len(node) >= 2 and node[0] == "net_name" and str(node[1]) in renames:
        node[1] = _quoted(renames[str(node[1])])
        changed += 1
    for child in node:
        if isinstance(child, list):
            changed += _rename_net_nodes(child, renames, numbers)
    return changed


def _board_net_names(root_node: list[Node]) -> set[str]:
    names: set[str] = set()

    def collect(node: list[Node]) -> None:
        if len(node) >= 2 and node[0] == "net":
            if len(node) >= 3:
                names.add(str(node[2]))
            elif not str(node[1]).isdigit():
                names.add(str(node[1]))
        for child in node:
            if isinstance(child, list):
                collect(child)

    collect(root_node)
    return names


def _apply_net_number_renames(numbers: dict[str, int], renames: dict[str, str]) -> None:
    original = dict(numbers)
    for old_name in renames:
        numbers.pop(old_name, None)
    for old_name, new_name in renames.items():
        if old_name in original:
            numbers[new_name] = original[old_name]


def normalize_legacy_copper_net_nodes(root_node: list[Node], numbers: dict[str, int]) -> None:
    """Convert router-written string net nodes on legacy boards to numeric copper references."""
    for node in root_node:
        if not isinstance(node, list) or not node or node[0] not in {"segment", "via"}:
            continue
        net_node = first_child(node, "net")
        if net_node is None or len(net_node) < 2:
            continue
        if len(net_node) >= 3:
            name = str(net_node[2])
        else:
            name = str(net_node[1])
            if name.isdigit():
                continue
        number = numbers.get(name)
        if number is None:
            number = max(numbers.values(), default=0) + 1
            numbers[name] = number
        net_node[:] = ["net", str(number)]

def _expand_library_uri(project: Project, uri: str) -> Path:
    expanded = uri.replace("${KIPRJMOD}", str(project.path)).replace("${KICAD_USER_FOOTPRINTS}", str(Path.home() / ".local/share/kicad/footprints"))
    return Path(os.path.expandvars(expanded)).expanduser()


def _system_footprint_roots() -> list[Path]:
    roots: list[Path] = []
    for variable in ("KICAD10_FOOTPRINT_DIR", "KICAD9_FOOTPRINT_DIR", "KICAD8_FOOTPRINT_DIR"):
        configured = os.environ.get(variable)
        if configured:
            roots.append(Path(configured).expanduser())
    roots.extend([
        Path("/usr/share/kicad/footprints"),
        Path("/usr/local/share/kicad/footprints"),
        Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"),
    ])
    program_files = os.environ.get("PROGRAMFILES")
    if program_files:
        roots.extend(sorted(Path(program_files).glob("KiCad/*/share/kicad/footprints")))
    return roots


def load_project_footprint(project: Project, footprint_name: str) -> FootprintInfo:
    """Resolve a schematic footprint through pcbai, project, or system libraries."""
    if not footprint_name:
        raise PcbSyncError("component has no footprint")
    library, _, footprint_file = footprint_name.partition(":")
    basename = footprint_file or library
    if Path(basename).name != basename or basename in {"", ".", ".."}:
        raise PcbSyncError(f"invalid footprint name: {footprint_name}")
    if not footprint_file or library == "pcbai":
        try:
            return load_footprint(basename)
        except SymbolError:
            pass
    library_dirs: list[Path] = []
    table = project.path / "fp-lib-table"
    if footprint_file and table.exists():
        try:
            parsed = parse_file(table)
        except Exception as exc:
            raise PcbSyncError(f"cannot parse fp-lib-table: {exc}") from exc
        if parsed and isinstance(parsed[0], list):
            for lib in children(parsed[0], "lib"):
                if child_value(lib, "name") != library or first_child(lib, "disabled") is not None:
                    continue
                uri = child_value(lib, "uri")
                if uri:
                    library_dirs.append(_expand_library_uri(project, uri))
    if footprint_file:
        for root in _system_footprint_roots():
            library_dirs.append(root / f"{library}.pretty")
    else:
        library_dirs.append(project.path / "pcbai.pretty")
    for directory in library_dirs:
        candidate = directory / f"{basename}.kicad_mod"
        if not candidate.exists():
            continue
        parsed = parse_file(candidate)
        if parsed and isinstance(parsed[0], list):
            return footprint_info_from_node(basename, parsed[0])
    raise PcbSyncError(f"footprint library part is not available locally: {footprint_name}")


def _outline_bbox(root_node: list[Node]) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []

    def collect(node: list[Node]) -> None:
        for child in node:
            if isinstance(child, list):
                if child and child[0] in {"start", "end", "xy", "center"} and len(child) >= 3:
                    try:
                        xs.append(float(str(child[1])))
                        ys.append(float(str(child[2])))
                    except (TypeError, ValueError):
                        pass
                collect(child)

    for node in root_node:
        if not isinstance(node, list) or not node or node[0] not in {"gr_line", "gr_rect", "gr_poly", "gr_arc", "gr_circle", "gr_curve"}:
            continue
        if child_value(node, "layer") == "Edge.Cuts":
            collect(node)
    if not xs or not ys:
        raise PcbSyncError("cannot place a new footprint because the board has no readable Edge.Cuts outline")
    return min(xs), min(ys), max(xs), max(ys)


def _rectangles_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _footprint_local_to_board(fp: list[Node], x: float, y: float) -> tuple[float, float]:
    fp_x, fp_y, fp_rot = position(fp)
    # Embedded bottom footprints already store mirrored child coordinates;
    # unlike library-local geometry they need only the root rotation here.
    dx, dy = rotate_kicad_point(x, y, fp_rot)
    return fp_x + dx, fp_y + dy


def _courtyard_local_points(shape: list[Node]) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []

    def walk(node: list[Node]) -> None:
        for child in node:
            if not isinstance(child, list):
                continue
            if child and child[0] in {"start", "end", "xy", "center"} and len(child) >= 3:
                with contextlib.suppress(TypeError, ValueError):
                    points.append((float(str(child[1])), float(str(child[2]))))
            walk(child)

    walk(shape)
    return points


def _occupied_pad_rectangles(root_node: list[Node], exclude_ref: str | None = None) -> list[tuple[float, float, float, float]]:
    """Conservative physical occupancy rectangles for existing footprints.

    Courtyard geometry is preferred where present; pads are always included so
    connectors/mounting holes without complete courtyard data still block
    placement. The result is intentionally a bounding rectangle, not a precise
    collision mesh: it may leave more whitespace, but it must not overlap.
    """
    rectangles: list[tuple[float, float, float, float]] = []
    for fp in pcb_footprints_from_root(root_node):
        ref = footprint_reference(fp)
        if exclude_ref and ref == exclude_ref:
            continue
        points: list[tuple[float, float]] = []
        for shape in children(fp, "fp_line") + children(fp, "fp_rect") + children(fp, "fp_circle") + children(fp, "fp_poly"):
            layer = first_child(shape, "layer")
            if layer is not None and len(layer) > 1 and "CrtYd" in str(layer[1]):
                points.extend(_footprint_local_to_board(fp, x, y) for x, y in _courtyard_local_points(shape))
        for pad in children(fp, "pad"):
            pos = pad_position(fp, pad)
            if pos is None:
                continue
            size = first_child(pad, "size")
            width = height = 1.0
            if size is not None and len(size) >= 3:
                with contextlib.suppress(TypeError, ValueError):
                    width = float(str(size[1]))
                    height = float(str(size[2]))
            half = max(width, height) / 2
            points.extend([(pos[0] - half, pos[1] - half), (pos[0] + half, pos[1] + half)])
        if not points:
            continue
        margin = 1.0
        rectangles.append((
            min(x for x, _ in points) - margin,
            min(y for _, y in points) - margin,
            max(x for x, _ in points) + margin,
            max(y for _, y in points) + margin,
        ))
    return rectangles


def _copper_obstacles(root_node: list[Node]) -> tuple[list[tuple[float, float, float, float, float]], list[tuple[float, float, float]]]:
    """Track capsules and via circles for copper retained during placement."""
    segments: list[tuple[float, float, float, float, float]] = []
    vias: list[tuple[float, float, float]] = []

    def point(node: list[Node] | None) -> tuple[float, float] | None:
        if node is None or len(node) < 3:
            return None
        with contextlib.suppress(TypeError, ValueError):
            return float(str(node[1])), float(str(node[2]))
        return None

    for node in root_node:
        if not isinstance(node, list) or not node:
            continue
        if node[0] == "segment":
            start = point(first_child(node, "start"))
            end = point(first_child(node, "end"))
            width_node = first_child(node, "width")
            width = 0.25
            if width_node is not None and len(width_node) > 1:
                with contextlib.suppress(TypeError, ValueError):
                    width = float(str(width_node[1]))
            if start and end:
                segments.append((start[0], start[1], end[0], end[1], width / 2 + 0.2))
        elif node[0] == "via":
            at = point(first_child(node, "at"))
            size_node = first_child(node, "size")
            size = 0.6
            if size_node is not None and len(size_node) > 1:
                with contextlib.suppress(TypeError, ValueError):
                    size = float(str(size_node[1]))
            if at:
                vias.append((at[0], at[1], size / 2 + 0.2))
    return segments, vias


def _point_segment_distance(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    import math

    dx = bx - ax
    dy = by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    closest_x = ax + t * dx
    closest_y = ay + t * dy
    return math.hypot(px - closest_x, py - closest_y)


def _orientation(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> bool:
    eps = 1e-9
    return min(ax, bx) - eps <= px <= max(ax, bx) + eps and min(ay, by) - eps <= py <= max(ay, by) + eps


def _segments_intersect(ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float) -> bool:
    eps = 1e-9
    o1 = _orientation(ax, ay, bx, by, cx, cy)
    o2 = _orientation(ax, ay, bx, by, dx, dy)
    o3 = _orientation(cx, cy, dx, dy, ax, ay)
    o4 = _orientation(cx, cy, dx, dy, bx, by)
    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)):
        return True
    if abs(o1) <= eps and _on_segment(cx, cy, ax, ay, bx, by):
        return True
    if abs(o2) <= eps and _on_segment(dx, dy, ax, ay, bx, by):
        return True
    if abs(o3) <= eps and _on_segment(ax, ay, cx, cy, dx, dy):
        return True
    return abs(o4) <= eps and _on_segment(bx, by, cx, cy, dx, dy)


def _segment_segment_distance(ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float) -> float:
    if _segments_intersect(ax, ay, bx, by, cx, cy, dx, dy):
        return 0.0
    return min(
        _point_segment_distance(ax, ay, cx, cy, dx, dy),
        _point_segment_distance(bx, by, cx, cy, dx, dy),
        _point_segment_distance(cx, cy, ax, ay, bx, by),
        _point_segment_distance(dx, dy, ax, ay, bx, by),
    )


def _point_in_rectangle(x: float, y: float, rect: tuple[float, float, float, float]) -> bool:
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


def _point_rectangle_distance(x: float, y: float, rect: tuple[float, float, float, float]) -> float:
    import math

    dx = max(rect[0] - x, 0.0, x - rect[2])
    dy = max(rect[1] - y, 0.0, y - rect[3])
    return math.hypot(dx, dy)


def _segment_rectangle_distance(ax: float, ay: float, bx: float, by: float, rect: tuple[float, float, float, float]) -> float:
    if _point_in_rectangle(ax, ay, rect) or _point_in_rectangle(bx, by, rect):
        return 0.0
    x0, y0, x1, y1 = rect
    edges = (
        (x0, y0, x1, y0),
        (x1, y0, x1, y1),
        (x1, y1, x0, y1),
        (x0, y1, x0, y0),
    )
    return min(_segment_segment_distance(ax, ay, bx, by, ex0, ey0, ex1, ey1) for ex0, ey0, ex1, ey1 in edges)


def _copper_collision(
    rect: tuple[float, float, float, float],
    segments: list[tuple[float, float, float, float, float]],
    vias: list[tuple[float, float, float]],
) -> bool:
    eps = 1e-9
    for ax, ay, bx, by, radius in segments:
        if _segment_rectangle_distance(ax, ay, bx, by, rect) <= radius + eps:
            return True
    return any(_point_rectangle_distance(cx, cy, rect) <= radius + eps for cx, cy, radius in vias)


def pcb_footprints_from_root(root_node: list[Node]) -> list[list[Node]]:
    return [node for node in children(root_node, "footprint")]


def choose_free_placement(root_node: list[Node], info: FootprintInfo, allow_copper_overlap: bool = False) -> Placement:
    """Choose a deterministic non-overlapping bounding-box placement.

    Footprints are always hard obstacles. Existing track/via copper is avoided
    when it will be retained; a routed sync may fall back to copper-overlapping
    space only because a successful route discards that copper.
    """
    x0, y0, x1, y1 = _outline_bbox(root_node)
    margin = 1.0
    width = max(info.width_mm, 1.0) + margin * 2
    height = max(info.height_mm, 1.0) + margin * 2
    if width >= x1 - x0 or height >= y1 - y0:
        raise PcbSyncError(f"footprint {info.name} is too large for the board outline")
    occupied = _occupied_pad_rectangles(root_node)
    copper_segments, copper_vias = _copper_obstacles(root_node)
    step = 1.27

    def scan(avoid_copper: bool) -> Placement | None:
        # Scan from the lower-left upward so additions naturally collect in empty
        # edge space without depending on component ordering. Clamp the final row
        # and column inside the outline instead of stepping beyond it.
        row_count = max(1, int((y1 - y0 - height) / step) + 1)
        col_count = max(1, int((x1 - x0 - width) / step) + 1)
        for row in range(row_count):
            cy = max(y0 + height / 2, y1 - height / 2 - row * step)
            for col in range(col_count):
                cx = min(x1 - width / 2, x0 + width / 2 + col * step)
                candidate = (cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)
                if any(_rectangles_overlap(candidate, existing) for existing in occupied):
                    continue
                if avoid_copper and _copper_collision(candidate, copper_segments, copper_vias):
                    continue
                return Placement(ref="", x=round(cx, 4), y=round(cy, 4), rotation=0.0, side="Top")
        return None

    placement = scan(True)
    if placement is None and allow_copper_overlap:
        placement = scan(False)
    if placement is None:
        raise PcbSyncError(f"no collision-free placement remains on the board for {info.name}")
    return placement




def _existing_footprint_center(fp: list[Node]) -> tuple[float, float, float, str]:
    """Estimate the embedded footprint's physical center from its actual board geometry."""
    x, y, rotation = position(fp)
    layer = child_value(fp, "layer", "F.Cu") or "F.Cu"
    side = "Bottom" if layer.startswith("B.") else "Top"
    courtyard_points: list[tuple[float, float]] = []
    for shape in children(fp, "fp_line") + children(fp, "fp_rect") + children(fp, "fp_circle") + children(fp, "fp_poly"):
        shape_layer = first_child(shape, "layer")
        if shape_layer is not None and len(shape_layer) > 1 and "CrtYd" in str(shape_layer[1]):
            courtyard_points.extend(_footprint_local_to_board(fp, lx, ly) for lx, ly in _courtyard_local_points(shape))
    pad_points: list[tuple[float, float]] = []
    for pad in children(fp, "pad"):
        pos = pad_position(fp, pad)
        if pos is None:
            continue
        size = first_child(pad, "size")
        width = height = 1.0
        if size is not None and len(size) >= 3:
            with contextlib.suppress(TypeError, ValueError):
                width = float(str(size[1]))
                height = float(str(size[2]))
        half = max(width, height) / 2
        pad_points.extend([(pos[0] - half, pos[1] - half), (pos[0] + half, pos[1] + half)])
    points = courtyard_points or pad_points
    if not points:
        return x, y, rotation, side
    return (
        (min(px for px, _ in points) + max(px for px, _ in points)) / 2,
        (min(py for _, py in points) + max(py for _, py in points)) / 2,
        rotation,
        side,
    )


def _set_footprint_property(fp: list[Node], key: str, value: str) -> bool:
    for prop in children(fp, "property"):
        if len(prop) >= 3 and str(prop[1]) == key:
            if str(prop[2]) == value:
                return False
            prop[2] = _quoted(value)
            return True
    insert_at = len(fp)
    geometry_types = {"fp_line", "fp_rect", "fp_circle", "fp_poly", "fp_arc", "fp_curve", "fp_text", "pad", "zone", "model"}
    for index, child in enumerate(fp):
        if isinstance(child, list) and child and child[0] in geometry_types:
            insert_at = index
            break
    fp.insert(insert_at, ["property", _quoted(key), _quoted(value), ["at", "0", "0", "0"], ["hide", "yes"], ["layer", _quoted("F.Fab")]])
    return True



def _set_footprint_dnp(fp: list[Node], dnp: bool) -> bool:
    attr = first_child(fp, "attr")
    values = {str(item) for item in attr[1:]} if attr is not None else set()
    if dnp and "dnp" in values:
        return False
    if not dnp and "dnp" not in values:
        return False
    if attr is None:
        if dnp:
            fp.insert(2, ["attr", SAtom("dnp", quoted=False)])
            return True
        return False
    if dnp:
        attr.append(SAtom("dnp", quoted=False))
    else:
        attr[:] = [item for item in attr if str(item) != "dnp"]
        if len(attr) == 1:
            fp.remove(attr)
    return True

def _schematic_reference_sheet_links(project: Project) -> dict[str, tuple[str, str, str]]:
    """Map active schematic references to board link metadata."""
    reference_links: dict[str, tuple[str, str, str]] = {}
    for path, instance_path, sheetname_path in schematic_hierarchy_sheet_infos(project.sch_path):
        try:
            parsed = parse_file(path)
        except Exception:
            continue
        if not parsed or not isinstance(parsed[0], list):
            continue
        for symbol in children(parsed[0], "symbol"):
            uuid_node = first_child(symbol, "uuid")
            if uuid_node is None or len(uuid_node) < 2:
                continue
            symbol_uuid = str(uuid_node[1])
            refs = symbol_instance_references(symbol, project.name, {instance_path})
            if not refs and first_child(symbol, "instances") is None:
                ref = symbol_reference(symbol)
                refs = {ref} if ref else set()
            link = (footprint_path_for_symbol(instance_path, symbol_uuid), path.name, sheetname_path)
            for ref in refs:
                reference_links.setdefault(ref, link)
    return reference_links


def _set_quoted_child_value(node: list[Node], name: str, value: str) -> bool:
    child = first_child(node, name)
    if child is None:
        node.append([name, SAtom(value, quoted=True)])
        return True
    if len(child) > 1 and str(child[1]) == value:
        return False
    if len(child) > 1:
        child[1] = SAtom(value, quoted=True)
    else:
        child.append(SAtom(value, quoted=True))
    return True

def _exact_reference_link_for_footprint(
    fp: list[Node],
    reference_links: dict[str, tuple[str, str, str]],
) -> tuple[str, tuple[str, str, str]] | None:
    existing_path = child_value(fp, "path")
    for ref, link in reference_links.items():
        if link[0] == existing_path:
            return ref, link
    return None


def _sheet_link_for_footprint(
    fp: list[Node],
    reference_links: dict[str, tuple[str, str, str]],
) -> tuple[str, str, str] | None:
    exact = _exact_reference_link_for_footprint(fp, reference_links)
    if exact is not None:
        return exact[1]
    return reference_links.get(footprint_reference(fp))


def _reference_renames_for_footprints(
    footprints: list[list[Node]],
    reference_links: dict[str, tuple[str, str, str]],
) -> dict[str, str]:
    renames: dict[str, str] = {}
    for fp in footprints:
        exact = _exact_reference_link_for_footprint(fp, reference_links)
        board_ref = footprint_reference(fp)
        if exact is not None and board_ref and exact[0] != board_ref:
            renames[board_ref] = exact[0]
    return renames


def _update_existing_footprint_links(
    footprints: list[list[Node]],
    reference_links: dict[str, tuple[str, str, str]],
    result: PcbSyncResult,
) -> set[int]:
    claimed_refs = set()
    for fp in footprints:
        exact = _exact_reference_link_for_footprint(fp, reference_links)
        if exact is not None:
            claimed_refs.add(exact[0])

    stale_footprints: set[int] = set()
    for fp in footprints:
        exact = _exact_reference_link_for_footprint(fp, reference_links)
        sheet_link: tuple[str, str, str] | None
        if exact is not None:
            schematic_ref, sheet_link = exact
            if schematic_ref != footprint_reference(fp) and _set_footprint_property(fp, "Reference", schematic_ref):
                result.updated_properties += 1
        else:
            board_ref = footprint_reference(fp)
            sheet_link = reference_links.get(board_ref) if board_ref not in claimed_refs else None
            if sheet_link is None:
                existing_path = child_value(fp, "path")
                if existing_path and existing_path != "/":
                    stale_footprints.add(id(fp))
        if sheet_link is None:
            continue
        changed_link = False
        for node_name, value in (("path", sheet_link[0]), ("sheetfile", sheet_link[1]), ("sheetname", sheet_link[2])):
            changed_link = _set_quoted_child_value(fp, node_name, value) or changed_link
        if changed_link:
            result.updated_links += 1
    return stale_footprints


def _find_existing_footprint(
    footprints: list[list[Node]],
    ref: str,
    reference_links: dict[str, tuple[str, str, str]],
    stale_footprints: set[int],
) -> list[Node] | None:
    link = reference_links.get(ref)
    if link is not None:
        for fp in footprints:
            if id(fp) not in stale_footprints and child_value(fp, "path") == link[0]:
                return fp
    for fp in footprints:
        if id(fp) not in stale_footprints and footprint_reference(fp) == ref:
            return fp
    return None


def sync_project_pcb(
    project: Project,
    schematic_nets: dict[str, set[tuple[str, str]]] | None = None,
    resolved_assignments: dict[tuple[str, str], str] | None = None,
    allow_copper_overlap: bool = False,
) -> PcbSyncResult:
    """Apply schematic connectivity and add missing footprints to the PCB."""
    netlist_data = None
    if schematic_nets is None:
        netlist_data = schematic_netlist_data(project.sch_path)
        schematic_nets = netlist_data.pinsets
    if netlist_data is None:
        try:
            netlist_data = schematic_netlist_data(project.sch_path)
        except Exception:
            netlist_data = None
    if netlist_data is not None and netlist_data.reference_links:
        reference_links = netlist_data.reference_links
    else:
        reference_links = _schematic_reference_sheet_links(project)
    graph = build_design_graph(project)
    schematic_components = schematic_component_map(project)
    source_bytes = project.pcb_path.read_bytes()
    parsed = parse(source_bytes.decode("utf-8"))
    if not parsed or not isinstance(parsed[0], list):
        raise PcbSyncError(f"cannot parse PCB: {project.pcb_path}")
    root_node = parsed[0]
    existing_nodes = pcb_footprints_from_root(root_node)
    reference_renames = _reference_renames_for_footprints(existing_nodes, reference_links)
    assignments = resolved_assignments or resolve_pcb_assignments(schematic_nets, graph, reference_renames)
    default_sheet_link = ("/", project.sch_path.name, "/")
    renames = compute_safe_net_renames(graph, assignments, reference_renames, board_net_names=_board_net_names(root_node))
    legacy = _board_version(root_node) < 20260206
    net_numbers = _legacy_net_numbers(root_node) if legacy else {}
    if renames:
        _rename_net_nodes(root_node, renames, net_numbers)
        _apply_net_number_renames(net_numbers, renames)
    result = PcbSyncResult(renamed_nets=dict(renames), input_bytes=source_bytes)

    # Validate insertions before mutating the file so an unsupported library
    # cannot leave a partially synchronized board behind.
    stale_footprints = _update_existing_footprint_links(existing_nodes, reference_links, result)
    existing_refs = {footprint_reference(fp) for fp in existing_nodes if id(fp) not in stale_footprints}
    missing: list[tuple[str, str, str, dict[str, str], bool, FootprintInfo]] = []
    replacements: list[tuple[list[Node], str, str, str, dict[str, str], bool, FootprintInfo, float, float, float, str]] = []
    for ref, comp in sorted(schematic_components.items()):
        if ref.startswith("#") or not comp.in_pos:
            continue
        footprint_name_value = comp.schematic_footprint or comp.footprint
        existing_fp = _find_existing_footprint(existing_nodes, ref, reference_links, stale_footprints)
        if existing_fp is not None and footprint_name_value and footprint_name(existing_fp) != footprint_name_value:
            info = load_project_footprint(project, footprint_name_value)
            center_x, center_y, rotation, side = _existing_footprint_center(existing_fp)
            replacements.append((existing_fp, ref, comp.value, footprint_name_value, comp.fields, comp.dnp, info, center_x, center_y, rotation, side))
            continue
        if ref in existing_refs:
            continue
        if not footprint_name_value:
            result.skipped_no_footprint.append(ref)
            continue
        info = load_project_footprint(project, footprint_name_value)
        missing.append((ref, comp.value, footprint_name_value, comp.fields, comp.dnp, info))
    if missing:
        # Placement is checked before mutation too; this keeps failures atomic.
        trial_infos = [item[-1] for item in missing]
        if any(info.width_mm <= 0 or info.height_mm <= 0 for info in trial_infos):
            raise PcbSyncError("cannot place a footprint with no physical geometry")

    replacement_refs = {item[1] for item in replacements}
    for fp in pcb_footprints_from_root(root_node):
        ref = footprint_reference(fp)
        if not ref or ref in replacement_refs or id(fp) in stale_footprints:
            continue
        existing_comp = schematic_components.get(ref)
        if existing_comp is None:
            # PCB-only footprints are often mechanical parts. They have no
            # authoritative schematic pins, so their existing net membership
            # must be preserved rather than disconnected as a side effect.
            continue
        if existing_comp.value and _set_footprint_property(fp, "Value", existing_comp.value):
            result.updated_properties += 1
        desired_fields = existing_comp.fields
        for key, value in sorted(desired_fields.items()):
            if key not in {"Reference", "Footprint"} and _set_footprint_property(fp, key, value):
                result.updated_properties += 1
        if _set_footprint_dnp(fp, existing_comp.dnp):
            result.updated_properties += 1
        for pad in children(fp, "pad"):
            pad_number = str(pad[1]) if len(pad) > 1 else ""
            assigned = assignments.get((ref, pad_number))
            if _set_pad_net(pad, assigned, legacy, net_numbers):
                result.updated_pads += 1
            if assigned:
                result.assigned_pads += 1

    for old_fp, ref, value, footprint_name_value, fields, dnp, info, center_x, center_y, rotation, side in replacements:
        pad_nets = {str(pad.number): assignments[(ref, str(pad.number))] for pad in info.pads if (ref, str(pad.number)) in assignments}
        embedded = embed_footprint(
            ref,
            value,
            footprint_name_value,
            Placement(ref=ref, x=center_x, y=center_y, rotation=rotation, side=side),
            pad_nets,
            sheet_path=reference_links.get(ref, default_sheet_link)[0],
            sheetfile=reference_links.get(ref, default_sheet_link)[1],
            sheetname=reference_links.get(ref, default_sheet_link)[2],
            fields=fields,
            dnp=dnp,
            footprint_info=info,
        )
        _normalize_embedded_pad_nets(embedded, legacy, net_numbers)
        index = next(i for i, node in enumerate(root_node) if node is old_fp)
        root_node[index:index + 1] = [embedded]
        result.replaced.append(ref)

    if missing:
        insert_at = len(root_node)
        for index, node in enumerate(root_node):
            if isinstance(node, list) and node and node[0] in {"segment", "via", "zone"}:
                insert_at = index
                break
        for ref, value, footprint_name_value, fields, dnp, info in missing:
            placement = choose_free_placement(root_node, info, allow_copper_overlap=allow_copper_overlap)
            placement.ref = ref
            pad_nets = {str(pad.number): assignments[(ref, str(pad.number))] for pad in info.pads if (ref, str(pad.number)) in assignments}
            embedded = embed_footprint(
                ref,
                value,
                footprint_name_value,
                placement,
                pad_nets,
                sheet_path=reference_links.get(ref, default_sheet_link)[0],
                sheetfile=reference_links.get(ref, default_sheet_link)[1],
                sheetname=reference_links.get(ref, default_sheet_link)[2],
                fields=fields,
                dnp=dnp,
                footprint_info=info,
            )
            _normalize_embedded_pad_nets(embedded, legacy, net_numbers)
            root_node.insert(insert_at, embedded)
            insert_at += 1
            result.inserted.append(ref)
    if legacy:
        _top_level_net_nodes(root_node, net_numbers)
    if project.pcb_path.read_bytes() != source_bytes:
        raise PcbSyncExternalChangeError("PCB changed outside PCBai while synchronization was being prepared; board was not changed")
    output_text = dumps(parsed)
    output_bytes = output_text.encode("utf-8")
    project.pcb_path.write_bytes(output_bytes)
    result.output_bytes = output_bytes
    return result


def _zone_keepouts(root_node: list[Node], x0: float, y0: float) -> list[dict[str, object]]:
    keepouts: list[dict[str, object]] = []

    def zone_points(zone: list[Node]) -> list[tuple[float, float]]:
        points: list[tuple[float, float]] = []

        def walk(node: list[Node]) -> None:
            for child in node:
                if not isinstance(child, list):
                    continue
                if child and child[0] == "xy" and len(child) >= 3:
                    with contextlib.suppress(TypeError, ValueError):
                        points.append((float(str(child[1])), float(str(child[2]))))
                walk(child)

        walk(zone)
        return points

    zones: list[list[Node]] = []
    for node in root_node:
        if isinstance(node, list) and node:
            if node[0] == "zone":
                zones.append(node)
            elif node[0] == "footprint":
                zones.extend(children(node, "zone"))
    for index, zone in enumerate(zones):
        keepout = first_child(zone, "keepout")
        tracks = first_child(keepout, "tracks") if keepout else None
        vias = first_child(keepout, "vias") if keepout else None
        disallowed = {str(item[1]) for item in (tracks, vias) if isinstance(item, list) and len(item) > 1}
        if "not_allowed" not in disallowed:
            continue
        points = zone_points(zone)
        if not points:
            continue
        min_x = min(x for x, _ in points)
        max_x = max(x for x, _ in points)
        min_y = min(y for _, y in points)
        max_y = max(y for _, y in points)
        layers_node = first_child(zone, "layers")
        keepouts.append({
            "id": f"board.keepout{index}",
            "x": round((min_x + max_x) / 2 - x0, 4),
            "y": round((min_y + max_y) / 2 - y0, 4),
            "width": round(max_x - min_x, 4),
            "height": round(max_y - min_y, 4),
            "rotation": 0,
            "layers": tuple(str(item) for item in layers_node[1:]) if layers_node else (),
        })
    return keepouts


def build_board_route_input(root_node: list[Node], assignments: dict[tuple[str, str], str]) -> tuple[dict[str, object], list[str], float, float]:
    """Serialize actual embedded PCB geometry for the autorouter."""
    x0, y0, x1, y1 = _outline_bbox(root_node)
    width = x1 - x0
    height = y1 - y0
    pads: list[dict[str, object]] = []
    connected_nets: set[str] = set()
    pin_counts: dict[str, int] = {}
    for net in assignments.values():
        pin_counts[net] = pin_counts.get(net, 0) + 1
    connected_nets = {net for net, count in pin_counts.items() if count >= 2}
    for fp in pcb_footprints_from_root(root_node):
        ref = footprint_reference(fp)
        fp_layer = child_value(fp, "layer", "F.Cu") or "F.Cu"
        side = "bottom" if fp_layer.startswith("B.") else "top"
        for pad_index, pad in enumerate(children(fp, "pad")):
            number = str(pad[1]) if len(pad) > 1 else ""
            pos = pad_position(fp, pad)
            if pos is None:
                continue
            size = first_child(pad, "size")
            width_mm = height_mm = 1.0
            if size is not None and len(size) >= 3:
                try:
                    width_mm = float(str(size[1]))
                    height_mm = float(str(size[2]))
                except (TypeError, ValueError):
                    pass
            at = first_child(pad, "at")
            pad_rotation = 0.0
            if at is not None and len(at) > 3:
                try:
                    pad_rotation = float(str(at[3]))
                except (TypeError, ValueError):
                    pad_rotation = 0.0
            rotation = pad_rotation
            obstacle_w = height_mm if int(round(rotation)) % 180 else width_mm
            obstacle_h = width_mm if int(round(rotation)) % 180 else height_mm
            pad_type = str(pad[2]) if len(pad) > 2 else "smd"
            if pad_type == "np_thru_hole":
                # Rectangular router obstacles approximate round drills. The
                # extra margin covers that approximation plus KiCad's stricter
                # drilled-hole-to-copper rule.
                obstacle_w += 0.6
                obstacle_h += 0.6
            elif pad_type == "thru_hole":
                obstacle_w += 0.3
                obstacle_h += 0.3
            net = assignments.get((ref, number)) or f"__unconnected_{ref}_{pad_index}"
            pads.append({
                "id": f"{ref}.{number or 'mechanical' + str(pad_index)}",
                "net": net,
                "x": round(pos[0] - x0, 4),
                "y": round(pos[1] - y0, 4),
                "width": obstacle_w,
                "height": obstacle_h,
                "type": "smd" if pad_type == "smd" else "th",
                "layer": side,
            })
    payload: dict[str, object] = {
        "board": {"width": width, "height": height},
        "pads": pads,
        "keepouts": _zone_keepouts(root_node, x0, y0),
        "nets": sorted(connected_nets),
        "clearance_mm": 0.2,
        "track_width_mm": 0.25,
        "hole_clearance_mm": 0.2,
        "via_hole_diameter": 0.3,
        "via_pad_diameter": 0.6,
        "max_steps": 1000000,
    }
    return payload, sorted(connected_nets), x0, y0


def _offset_route_geometry(traces: list[dict[str, object]], vias: list[dict[str, object]], x0: float, y0: float) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    shifted_traces: list[dict[str, object]] = []
    for trace in traces:
        copied = dict(trace)
        points = copied.get("points")
        if isinstance(points, list):
            copied["points"] = [[float(point[0]) + x0, float(point[1]) + y0] for point in points if isinstance(point, list | tuple) and len(point) >= 2]
        shifted_traces.append(copied)
    shifted_vias: list[dict[str, object]] = []
    for via in vias:
        copied = dict(via)
        try:
            copied["x"] = float(str(copied.get("x", 0))) + x0
            copied["y"] = float(str(copied.get("y", 0))) + y0
        except (TypeError, ValueError):
            continue
        # Router grids can emit redundant same-net vias a fraction of a mil
        # apart. KiCad correctly reports those as co-located drilled holes,
        # while one via is electrically sufficient.
        duplicate = False
        for existing in shifted_vias:
            if str(existing.get("net", "")) != str(copied.get("net", "")):
                continue
            if abs(float(str(existing.get("x", 0))) - float(str(copied["x"]))) < 0.01 and abs(float(str(existing.get("y", 0))) - float(str(copied["y"]))) < 0.01:
                duplicate = True
                break
        if not duplicate:
            shifted_vias.append(copied)
    return shifted_traces, shifted_vias


def validate_router_available(router: str) -> None:
    """Fail before mutation when the requested whole-board router cannot run."""
    if router not in {"auto", "tscircuit", "freerouting"}:
        raise PcbSyncError("router must be auto, tscircuit, or freerouting")
    bridge_ok, bridge_reason = bridge_available()
    freerouting_exe, freerouting_reason = find_freerouting()
    if router == "tscircuit" and not bridge_ok:
        raise PcbSyncError(f"tscircuit router unavailable: {bridge_reason}; board was not changed")
    if router == "freerouting" and freerouting_exe is None:
        raise PcbSyncError(f"freerouting unavailable: {freerouting_reason}; board was not changed")
    if router == "auto" and not bridge_ok and freerouting_exe is None:
        raise PcbSyncError(f"no autorouter is available (tscircuit: {bridge_reason}; freerouting: {freerouting_reason}); board was not changed")


def _sync_result_payload(sync_result: PcbSyncResult) -> dict[str, object]:
    return {
        "inserted": sync_result.inserted,
        "replaced": sync_result.replaced,
        "updated_pads": sync_result.updated_pads,
        "updated_properties": sync_result.updated_properties,
        "assigned_pads": sync_result.assigned_pads,
        "renamed_nets": sync_result.renamed_nets,
        "skipped_no_footprint": sync_result.skipped_no_footprint,
    }


def _route_synchronized_project(project: Project, timeout_s: int = 300, router: str = "auto") -> tuple[dict[str, object], PcbSyncResult]:
    """Synchronize the PCB, then route its authoritative schematic connectivity.

    Existing copper is replaced only after a router produces a successful
    result; a failed solver leaves the synchronized board as ratsnest plus its
    prior copper rather than silently deleting hand routing.
    """
    from .gen.pcb import apply_traces
    from .gen.pipeline import refill_zones
    from .gen.router_bridge import invoke_router

    validate_router_available(router)
    bridge_ok, _bridge_reason = bridge_available()

    schematic_nets = schematic_netlist_pinsets(project.sch_path)
    sync_result = sync_project_pcb(project, schematic_nets, allow_copper_overlap=True)
    assignments = resolve_pcb_assignments(schematic_nets, build_design_graph(project))
    last_good_bytes = sync_result.output_bytes
    try:
        parsed = parse_file(project.pcb_path)
        if not parsed or not isinstance(parsed[0], list):
            raise PcbSyncError(f"cannot parse PCB: {project.pcb_path}")
        root_node = parsed[0]
        legacy = _board_version(root_node) < 20260206
        net_numbers = _legacy_net_numbers(root_node) if legacy else {}
        payload, net_names, x0, y0 = build_board_route_input(root_node, assignments)

        def concurrent_error(router_name: str) -> PcbSyncExternalChangeError:
            return PcbSyncExternalChangeError(
                f"PCB changed outside PCBai while {router_name} autorouting; routed copper and zone refills were not written, "
                "and the externally changed board was preserved"
            )


        result = None
        added = 0
        if router in {"auto", "tscircuit"} and bridge_ok:
            outcome = invoke_router(payload, net_names, timeout_s=timeout_s)
            result = outcome.result
            if outcome.result.ok and outcome.traces:
                if project.pcb_path.read_bytes() != last_good_bytes:
                    raise concurrent_error("tscircuit")
                root_node[:] = [node for node in root_node if not (isinstance(node, list) and node and node[0] in {"segment", "via"})]
                traces, vias = _offset_route_geometry(outcome.traces, outcome.vias, x0, y0)
                added = apply_traces(root_node, traces, vias)
                if legacy:
                    normalize_legacy_copper_net_nodes(root_node, net_numbers)
                    _top_level_net_nodes(root_node, net_numbers)
                write_file(project.pcb_path, parsed)
                last_good_bytes = project.pcb_path.read_bytes()
        if router == "freerouting" or (router == "auto" and (result is None or not result.ok)):
            with tempfile.TemporaryDirectory(prefix="pcbai-sync-route-") as temp_dir:
                temp = Path(temp_dir)
                stripped = copy.deepcopy(parsed)
                if isinstance(stripped[0], list):
                    stripped[0][:] = [node for node in stripped[0] if not (isinstance(node, list) and node and node[0] in {"segment", "via"})]
                temp_pcb = temp / project.pcb_path.name
                write_file(temp_pcb, stripped)
                pro_source = project.pcb_path.with_suffix(".kicad_pro")
                if pro_source.exists():
                    shutil.copyfile(pro_source, temp / pro_source.name)
                freerouting_result = run_freerouting(temp_pcb, net_names, timeout_s=timeout_s)
                routed_bytes = temp_pcb.read_bytes() if freerouting_result.ok else None
            if freerouting_result.ok or router == "freerouting" or result is None:
                result = freerouting_result
                if freerouting_result.ok and routed_bytes is not None:
                    if project.pcb_path.read_bytes() != last_good_bytes:
                        raise concurrent_error("freerouting")
                    project.pcb_path.write_bytes(routed_bytes)
                    last_good_bytes = project.pcb_path.read_bytes()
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
            raise PcbSyncError("no router result produced")
        if not result.ok:
            if project.pcb_path.read_bytes() != last_good_bytes:
                raise concurrent_error(result.router)
            # A placement made over copper is only safe when the successful router
            # actually discards that copper. Roll the whole sync back on failure so
            # retained tracks/vias cannot short against newly inserted pads.
            project.pcb_path.write_bytes(sync_result.input_bytes)
            detail_parts = [result.message] if result.message else []
            if result.unrouted_nets:
                detail_parts.append("unrouted nets: " + ", ".join(result.unrouted_nets))
            detail = "; ".join(detail_parts) if detail_parts else "router failure"
            raise PcbSyncRouteError(
                f"autorouting failed or is incomplete ({detail}); schematic-to-PCB synchronization was rolled back and existing copper remains unchanged"
            )
        filled, fill_message = refill_zones(project.pcb_path)
        last_good_bytes = project.pcb_path.read_bytes()
        messages = [result.message] if result.message else []
        messages.append(fill_message)
        if result.ok and added:
            messages.append(f"router wrote {added} trace segments/vias")
        return (
            {
                "ok": result.ok,
                "router": result.router,
                "routed_nets": result.routed_nets,
                "unrouted_nets": result.unrouted_nets,
                "segments_and_vias": added,
                "zones_refilled": filled,
                "messages": messages,
                "sync": _sync_result_payload(sync_result),
            },
            sync_result,
        )
    except BaseException:
        # Routing may have been interrupted after the synchronized board was
        # written. If the file still matches PCBai's last complete write, roll
        # back to the exact input sync parsed; if it differs, another writer
        # may own those bytes and they must be preserved.
        with contextlib.suppress(OSError):
            if project.pcb_path.read_bytes() == last_good_bytes:
                project.pcb_path.write_bytes(sync_result.input_bytes)
        raise

def route_synchronized_project(project: Project, timeout_s: int = 300, router: str = "auto") -> dict[str, object]:
    """Synchronize the PCB, then route its authoritative schematic connectivity."""
    result, _sync_result = _route_synchronized_project(project, timeout_s=timeout_s, router=router)
    return result
