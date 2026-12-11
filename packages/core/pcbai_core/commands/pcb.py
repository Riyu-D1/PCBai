"""PCB-level commands: placement, outline, zones, tracks, vias."""

from __future__ import annotations

import base64
import contextlib
import hashlib
from pathlib import Path
from typing import Any

from ..gen.symbols import rotate_kicad_point
from ..kicad.project import open_project, position
from ..kicad.sexpr import Node, children, dumps, first_child, parse_file, write_file
from .base import (
    BaseCommand,
    CommandError,
    b,
    deserialize_node,
    insert_at,
    net_atom,
    net_reference_for,
    new_uuid,
    num,
    q,
    remove_by_uuid,
    require_footprint,
    serialize_node,
)

EDGE_GRAPHIC_TYPES = {"gr_line", "gr_rect", "gr_poly", "gr_arc", "gr_circle", "gr_curve"}


def _load_pcb(root: Path) -> tuple[Any, Any, Any]:
    project = open_project(root)
    parsed = parse_file(project.pcb_path)
    root_node = parsed[0]
    assert isinstance(root_node, list)
    return project, parsed, root_node


def _set_at(fp: list[Node], x: float, y: float, rotation: float) -> float:
    """Set the footprint's at node. Returns the rotation delta applied."""
    _, _, old_rotation = position(fp)
    rotation_delta = rotation - old_rotation
    at = first_child(fp, "at")
    if at is None:
        fp.append([b("at"), num(x), num(y), num(rotation)])
    else:
        while len(at) < 3:
            at.append(num(0))
        at[1] = num(x)
        at[2] = num(y)
        if len(at) > 3:
            at[3] = num(rotation)
        else:
            at.append(num(rotation))
    return rotation_delta


def _inverse_rotate_kicad_point(x: float, y: float, rotation_deg: float) -> tuple[float, float]:
    import math

    rad = rotation_deg * math.pi / 180.0
    c, s = math.cos(rad), math.sin(rad)
    return (x * c - y * s, x * s + y * c)


def _zone_coordinate_nodes(zone: list[Node]) -> list[list[Node]]:
    """Return coordinate nodes in zone outlines and saved filled copper."""
    nodes: list[list[Node]] = []

    def walk(item: list[Node], inside_geometry: bool) -> None:
        for child in item:
            if not isinstance(child, list):
                continue
            name = str(child[0]) if child else ""
            if inside_geometry and name in {"xy", "start", "mid", "end"} and len(child) >= 3:
                nodes.append(child)
            walk(child, inside_geometry or name in {"polygon", "filled_polygon"})

    walk(zone, False)
    return nodes


def _embedded_zone_coordinate_nodes(fp: list[Node]) -> list[list[Node]]:
    nodes: list[list[Node]] = []
    for zone in children(fp, "zone"):
        nodes.extend(_zone_coordinate_nodes(zone))
    return nodes


def _transform_embedded_zones(
    fp: list[Node],
    old_x: float,
    old_y: float,
    old_rotation: float,
    new_x: float,
    new_y: float,
    new_rotation: float,
) -> None:
    # KiCad 10 legacy board files store footprint-embedded zone polygons in
    # absolute board coordinates. Moving the footprint therefore has to move
    # those polygons too; pads and graphics remain footprint-local.
    for xy in _embedded_zone_coordinate_nodes(fp):
        try:
            board_x = float(str(xy[1]))
            board_y = float(str(xy[2]))
        except (TypeError, ValueError):
            continue
        rel_x = board_x - old_x
        rel_y = board_y - old_y
        local_x, local_y = _inverse_rotate_kicad_point(rel_x, rel_y, old_rotation)
        new_rel_x, new_rel_y = rotate_kicad_point(local_x, local_y, new_rotation)
        xy[1] = num(new_x + new_rel_x)
        xy[2] = num(new_y + new_rel_y)


def _rotate_pads(fp: list[Node], rotation_delta: float) -> None:
    if not rotation_delta:
        return
    for pad in children(fp, "pad"):
        pad_at = first_child(pad, "at")
        if pad_at is None or len(pad_at) < 3:
            continue
        try:
            pad_rotation = float(str(pad_at[3])) if len(pad_at) > 3 else 0.0
        except (TypeError, ValueError):
            pad_rotation = 0.0
        adjusted = (pad_rotation + rotation_delta) % 360
        text = str(int(adjusted)) if adjusted.is_integer() else str(round(adjusted, 6)).rstrip("0").rstrip(".")
        if len(pad_at) > 3:
            pad_at[3] = text
        elif adjusted:
            pad_at.append(text)


def _pcb_semantic_sha256(path: Path) -> str:
    try:
        parsed = parse_file(path)
    except Exception as exc:
        raise CommandError(f"cannot parse PCB before zone refill undo: {exc}") from exc
    return hashlib.sha256(dumps(parsed).encode("utf-8")).hexdigest()


class RefillZonesCommand(BaseCommand):
    """Refill copper zones in the PCB with byte-exact undo of the pre-refill board."""

    type = "refill_zones"

    def __init__(self, target_path: str | None = None) -> None:
        super().__init__()
        self.target_path = target_path

    def params(self) -> dict[str, Any]:
        return {"target_path": self.target_path} if self.target_path else {}

    def _zone_state(self, root_node: list[Node]) -> list[dict[str, Any]]:
        return [
            {"index": index, "node": serialize_node(node)}
            for index, node in enumerate(root_node)
            if isinstance(node, list) and node and node[0] == "zone"
        ]

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project, _parsed, root_node = _load_pcb(root)
        return {
            "pcb_bytes_b64": base64.b64encode(project.pcb_path.read_bytes()).decode("ascii"),
            "zones": self._zone_state(root_node),
        }

    def apply(self, root: Path) -> None:
        from ..gen.pipeline import refill_zones

        project, _parsed, _root_node = _load_pcb(root)
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        filled, message = refill_zones(project.pcb_path)
        if not filled:
            raise CommandError(message)
        self.inverse["post_pcb_semantic_sha256"] = _pcb_semantic_sha256(project.pcb_path)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        project, parsed, root_node = _load_pcb(root)
        encoded = self.inverse.get("pcb_bytes_b64")
        if isinstance(encoded, str):
            post_hash = self.inverse.get("post_pcb_semantic_sha256")
            legacy_post_hash = self.inverse.get("post_pcb_sha256")
            if isinstance(post_hash, str):
                changed = _pcb_semantic_sha256(project.pcb_path) != post_hash
            elif isinstance(legacy_post_hash, str):
                changed = hashlib.sha256(project.pcb_path.read_bytes()).hexdigest() != legacy_post_hash
            else:
                raise CommandError("refill inverse cannot verify the post-refill PCB state; refusing undo")
            if changed:
                raise CommandError(
                    "PCB changed since refill; refusing undo because byte-exact restoration would discard later unjournaled edits"
                )
            project.pcb_path.write_bytes(base64.b64decode(encoded))
            return
        # Legacy journals recorded only zone nodes. They still restore zone
        # geometry, though not unrelated KiCad formatting side effects.
        for node in list(root_node):
            if isinstance(node, list) and node and node[0] == "zone":
                root_node.remove(node)
        for state in sorted(self.inverse.get("zones", []), key=lambda item: int(item["index"])):
            index = min(int(state["index"]), len(root_node))
            insert_at(root_node, index, deserialize_node(str(state["node"])))
        write_file(project.pcb_path, parsed)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> RefillZonesCommand:
        cmd = cls(target_path=params.get("target_path"))
        cmd.inverse = inverse
        return cmd


class RouteNetCommand(BaseCommand):
    """Autoroute a generated board, with the previous PCB stored as inverse."""

    type = "route_net"

    def __init__(self, router: str = "auto", target_path: str | None = None) -> None:
        super().__init__()
        self.router = router
        self.target_path = target_path
        self.result: dict[str, Any] | None = None

    def params(self) -> dict[str, Any]:
        params: dict[str, Any] = {"router": self.router}
        if self.target_path:
            params["target_path"] = self.target_path
        return params

    def _target(self, root: Path) -> Path:
        if not self.target_path:
            return root
        target = Path(self.target_path)
        base = root.parent if root.suffix in {".kicad_sch", ".kicad_pcb", ".kicad_pro"} else root
        candidate = target if target.is_absolute() else base / target
        resolved = candidate.resolve()
        if not resolved.is_relative_to(base.resolve()):
            raise CommandError("route target must stay inside the project directory")
        return resolved

    def _project(self, root: Path) -> Any:
        return open_project(self._target(root))

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = self._project(root)
        rules_path = project.path / f"{project.pcb_path.stem}.kicad_dru"
        inverse = {
            "pcb_bytes_b64": base64.b64encode(project.pcb_path.read_bytes()).decode("ascii"),
            "dru_existed": rules_path.exists(),
        }
        if rules_path.exists():
            inverse["dru_bytes_b64"] = base64.b64encode(rules_path.read_bytes()).decode("ascii")
        return inverse

    def _restore_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("route command has no recorded inverse")
        project = self._project(root)
        rules_path = project.path / f"{project.pcb_path.stem}.kicad_dru"
        if self.inverse.get("dru_existed") is True and isinstance(self.inverse.get("dru_bytes_b64"), str):
            rules_path.write_bytes(base64.b64decode(str(self.inverse["dru_bytes_b64"])))
        elif self.inverse.get("dru_existed") is False:
            rules_path.unlink(missing_ok=True)
        encoded = self.inverse.get("pcb_bytes_b64")
        if isinstance(encoded, str):
            project.pcb_path.write_bytes(base64.b64decode(encoded))
            return
        # Journals written before byte-exact route inverses only have text.
        # They still restore design content, though not CRLF byte endings.
        if "pcb_text" in self.inverse:
            project.pcb_path.write_text(str(self.inverse["pcb_text"]), encoding="utf-8")
            return
        raise CommandError("route command has no recorded PCB inverse")

    def apply(self, root: Path) -> None:
        if self.router not in {"auto", "tscircuit", "freerouting"}:
            raise CommandError("router must be auto, tscircuit, or freerouting")
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        from ..gen.pipeline import route_project

        try:
            self.result = route_project(self._target(root), router=self.router)
        except BaseException:
            # Routing strips existing copper before invoking an external solver.
            # Cancellation or a solver crash is not a completed route command,
            # so the pre-route PCB must be restored immediately; an error
            # journal entry is not undoable and must not be the only recovery
            # mechanism.
            self._restore_inverse(root)
            raise

    def apply_inverse(self, root: Path) -> None:
        self._restore_inverse(root)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> RouteNetCommand:
        cmd = cls(router=str(params.get("router", "auto")), target_path=params.get("target_path"))
        cmd.inverse = inverse
        return cmd


class MoveFootprintCommand(BaseCommand):
    """Move a PCB footprint to a new absolute position/rotation."""

    type = "move_footprint"

    def __init__(self, ref: str, x: float, y: float, rotation: float | None = None) -> None:
        super().__init__()
        self.ref = ref
        self.x = x
        self.y = y
        self.rotation = rotation

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "x": self.x, "y": self.y, "rotation": self.rotation}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        _, _, root_node = _load_pcb(root)
        fp = require_footprint(root_node, self.ref)
        x, y, rot = position(fp)
        return {
            "ref": self.ref,
            "x": x,
            "y": y,
            "rotation": rot,
            "zones": [serialize_node(zone) for zone in children(fp, "zone")],
        }

    def _move(self, root: Path, x: float, y: float, rotation: float, transform_zones: bool = True) -> None:
        project, parsed, root_node = _load_pcb(root)
        fp = require_footprint(root_node, self.ref)
        old_x, old_y, old_rotation = position(fp)
        delta = _set_at(fp, x, y, rotation)
        _rotate_pads(fp, delta)
        if transform_zones:
            _transform_embedded_zones(fp, old_x, old_y, old_rotation, x, y, rotation)
        write_file(project.pcb_path, parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        rot = self.rotation if self.rotation is not None else float(self.inverse["rotation"])
        self._move(root, self.x, self.y, rot)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        # Inverses recorded before embedded zones moved with footprints do
        # not contain zone snapshots. Their original forward edit left zones
        # untouched, so undo must leave them untouched too. Snapshot-bearing
        # inverses restore exact zone nodes below and therefore do not need a
        # geometric transform first.
        self._move(root, float(self.inverse["x"]), float(self.inverse["y"]), float(self.inverse["rotation"]), transform_zones=False)
        serialized_zones = self.inverse.get("zones")
        if isinstance(serialized_zones, list):
            project, parsed, root_node = _load_pcb(root)
            fp = require_footprint(root_node, self.ref)
            fp[:] = [child for child in fp if not (isinstance(child, list) and child and child[0] == "zone")]
            insert_at = len(fp)
            model = first_child(fp, "model")
            if model is not None:
                insert_at = fp.index(model)
            for zone_text in reversed(serialized_zones):
                fp.insert(insert_at, deserialize_node(str(zone_text)))
            write_file(project.pcb_path, parsed)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> MoveFootprintCommand:
        cmd = cls(ref=params["ref"], x=float(params["x"]), y=float(params["y"]), rotation=params.get("rotation"))
        cmd.inverse = inverse
        return cmd


class RotateFootprintCommand(BaseCommand):
    """Rotate a footprint in place by a relative angle in degrees."""

    type = "rotate_footprint"

    def __init__(self, ref: str, delta: float) -> None:
        super().__init__()
        self.ref = ref
        self.delta = float(delta)

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "delta": self.delta}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        _, _, root_node = _load_pcb(root)
        fp = require_footprint(root_node, self.ref)
        x, y, rot = position(fp)
        return {
            "ref": self.ref,
            "x": x,
            "y": y,
            "rotation": rot,
            "zones": [serialize_node(zone) for zone in children(fp, "zone")],
        }

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        _, _, root_node = _load_pcb(root)
        fp = require_footprint(root_node, self.ref)
        x, y, rot = position(fp)
        mover = MoveFootprintCommand(self.ref, x, y, rotation=(rot + self.delta) % 360)
        mover.apply(root)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        mover = MoveFootprintCommand(
            self.ref,
            float(self.inverse["x"]),
            float(self.inverse["y"]),
            rotation=float(self.inverse["rotation"]),
        )
        mover.apply(root)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> RotateFootprintCommand:
        cmd = cls(ref=params["ref"], delta=float(params["delta"]))
        cmd.inverse = inverse
        return cmd


def _swap_layer_token(token: str) -> str:
    if token.startswith("F."):
        return "B." + token[2:]
    if token.startswith("B."):
        return "F." + token[2:]
    return token


def _flip_node_in_place(fp: list[Node]) -> None:
    """Flip a footprint using KiCad's left/right board-axis semantics.

    KiCad 10.0.8 was used as the oracle on the ESP32-S3 footprint: the
    footprint origin stays fixed, root rotation becomes ``180 - rotation``,
    footprint-local x/y positions keep x and negate y, pad angles become
    ``180 - angle``, text/property angles are negated, and absolute footprint
    zone points mirror in board X around the footprint origin.
    """

    root_at = first_child(fp, "at")
    origin_x = 0.0
    old_rotation = 0.0
    if root_at is not None:
        with contextlib.suppress(TypeError, ValueError):
            origin_x = float(str(root_at[1]))
        if len(root_at) > 3:
            with contextlib.suppress(TypeError, ValueError):
                old_rotation = float(str(root_at[3]))
    if root_at is not None:
        new_rotation = (180.0 - old_rotation) % 360.0
        while len(root_at) > 3:
            root_at.pop()
        if new_rotation:
            root_at.append(num(new_rotation))

    def mirror_zone_xy(zone: list[Node]) -> None:
        for item in _zone_coordinate_nodes(zone):
            with contextlib.suppress(TypeError, ValueError):
                item[1] = num(2 * origin_x - float(str(item[1])))

    def walk(node: list[Node], is_root: bool, parent_head: str) -> None:
        for item in node:
            if not isinstance(item, list):
                continue
            head = str(item[0]) if item and isinstance(item[0], str) else ""
            if head == "zone":
                mirror_zone_xy(item)
            if head == "layer" and len(item) >= 2 and isinstance(item[1], str):
                item[1] = q(_swap_layer_token(str(item[1])))
            elif head == "layers":
                for i in range(1, len(item)):
                    if isinstance(item[i], str):
                        item[i] = q(_swap_layer_token(str(item[i])))
            elif head == "at" and not is_root and len(item) >= 3:
                with contextlib.suppress(TypeError, ValueError):
                    item[2] = num(-float(str(item[2])))
                if parent_head == "pad":
                    angle = 0.0
                    if len(item) > 3:
                        with contextlib.suppress(TypeError, ValueError):
                            angle = float(str(item[3]))
                        while len(item) > 3:
                            item.pop()
                    flipped_angle = (180.0 - angle) % 360.0
                    if flipped_angle:
                        item.append(num(flipped_angle))
                elif len(item) > 3:
                    with contextlib.suppress(TypeError, ValueError):
                        angle = float(str(item[3]))
                        item[3] = num((360.0 - angle) % 360.0)
            elif head in {"xy", "start", "end", "center", "mid"} and head != "zone" and len(item) >= 3:
                # Footprint-local graphic coordinates mirror in local Y. Zone
                # xy nodes are excluded because they are absolute board points.
                zone_ancestor = parent_head == "zone"
                if not zone_ancestor:
                    with contextlib.suppress(TypeError, ValueError):
                        item[2] = num(-float(str(item[2])))
            if head != "zone":
                walk(item, False, head)
            else:
                # Layers inside the zone still swap F/B even though geometric
                # xy coordinates use the absolute-board mirror above.
                for sub in item:
                    if isinstance(sub, list) and str(sub[0]) == "layers":
                        for i in range(1, len(sub)):
                            if isinstance(sub[i], str):
                                sub[i] = q(_swap_layer_token(str(sub[i])))

    walk(fp, True, "")


class FlipFootprintCommand(BaseCommand):
    """Flip a footprint to the opposite board side."""

    type = "flip_footprint"

    def __init__(self, ref: str) -> None:
        super().__init__()
        self.ref = ref

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        _, _, root_node = _load_pcb(root)
        fp = require_footprint(root_node, self.ref)
        layer_node = first_child(fp, "layer")
        layer = str(layer_node[1]) if layer_node is not None and len(layer_node) > 1 else ""
        if layer not in {"F.Cu", "B.Cu"}:
            raise CommandError(
                f"flip_footprint only supports footprints on F.Cu/B.Cu; {self.ref} is on {layer!r}"
            )
        return {"ref": self.ref, "node": serialize_node(fp), "index": root_node.index(fp)}

    def _replace(self, root: Path, serialized: str, index: int) -> None:
        project, parsed, root_node = _load_pcb(root)
        fp = require_footprint(root_node, self.ref)
        root_node.remove(fp)
        insert_at(root_node, index, deserialize_node(serialized))
        write_file(project.pcb_path, parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project, parsed, root_node = _load_pcb(root)
        fp = require_footprint(root_node, self.ref)
        _flip_node_in_place(fp)
        write_file(project.pcb_path, parsed)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        self._replace(root, self.inverse["node"], int(self.inverse["index"]))

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> FlipFootprintCommand:
        cmd = cls(ref=params["ref"])
        cmd.inverse = inverse
        return cmd


def _edge_cut_graphics(root_node: list[Node]) -> list[list[Node]]:
    out = []
    for node in root_node:
        if not isinstance(node, list) or not node or not isinstance(node[0], str):
            continue
        if str(node[0]) not in EDGE_GRAPHIC_TYPES:
            continue
        layer = first_child(node, "layer")
        if layer is not None and len(layer) > 1 and str(layer[1]) == "Edge.Cuts":
            out.append(node)
    return out


class SetOutlineCommand(BaseCommand):
    """Replace the board outline on Edge.Cuts with a rect or polygon.

    Apply removes every existing Edge.Cuts graphic before inserting the new
    shape, so the inverse does the same in reverse: wipe Edge.Cuts graphics and
    re-insert the serialized originals at their previous position.
    """

    type = "set_outline"

    def __init__(
        self,
        shape: str,
        x: float = 0.0,
        y: float = 0.0,
        width: float = 0.0,
        height: float = 0.0,
        points: list[list[float]] | None = None,
    ) -> None:
        super().__init__()
        if shape not in {"rect", "polygon"}:
            raise CommandError(f"unsupported outline shape {shape!r} (supported: rect, polygon)")
        if shape == "rect" and (width <= 0 or height <= 0):
            raise CommandError("rect outline needs positive width and height")
        if shape == "polygon" and (not points or len(points) < 3):
            raise CommandError("polygon outline needs at least three points")
        self.shape = shape
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.points = [[float(a), float(bb)] for a, bb in (points or [])]

    def params(self) -> dict[str, Any]:
        out: dict[str, Any] = {"shape": self.shape}
        if self.shape == "rect":
            out.update({"x": self.x, "y": self.y, "width": self.width, "height": self.height})
        else:
            out["points"] = [list(p) for p in self.points]
        return out

    def _stroke(self) -> list[Node]:
        return [b("stroke"), [b("width"), num(0.05)], [b("type"), b("solid")]]

    def _shape_nodes(self, uuids: list[str]) -> list[list[Node]]:
        if self.shape == "rect":
            return [
                [
                    b("gr_rect"),
                    [b("start"), num(self.x), num(self.y)],
                    [b("end"), num(self.x + self.width), num(self.y + self.height)],
                    self._stroke(),
                    [b("fill"), b("no")],
                    [b("layer"), q("Edge.Cuts")],
                    [b("uuid"), q(uuids[0])],
                ]
            ]
        pts: list[Node] = [b("pts")]
        for px, py in self.points:
            pts.append([b("xy"), num(px), num(py)])
        return [
            [
                b("gr_poly"),
                pts,
                self._stroke(),
                [b("fill"), b("no")],
                [b("layer"), q("Edge.Cuts")],
                [b("uuid"), q(uuids[0])],
            ]
        ]

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        _, _, root_node = _load_pcb(root)
        existing = _edge_cut_graphics(root_node)
        index = root_node.index(existing[0]) if existing else len(root_node)
        return {
            "nodes": [serialize_node(node) for node in existing],
            "index": index,
            "uuids": [],
        }

    def _wipe_and_insert(self, root: Path, nodes: list[list[Node]], index: int) -> None:
        project, parsed, root_node = _load_pcb(root)
        for node in _edge_cut_graphics(root_node):
            root_node.remove(node)
        for offset, node in enumerate(nodes):
            insert_at(root_node, index + offset, node)
        write_file(project.pcb_path, parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        if not self.inverse.get("uuids"):
            self.inverse["uuids"] = [new_uuid()]
        _, _, root_node = _load_pcb(root)
        existing = _edge_cut_graphics(root_node)
        index = root_node.index(existing[0]) if existing else len(root_node)
        self._wipe_and_insert(root, self._shape_nodes(self.inverse["uuids"]), index)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        nodes = [deserialize_node(text) for text in self.inverse["nodes"]]
        self._wipe_and_insert(root, nodes, int(self.inverse["index"]))

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SetOutlineCommand:
        cmd = cls(
            shape=params["shape"],
            x=float(params.get("x", 0.0)),
            y=float(params.get("y", 0.0)),
            width=float(params.get("width", 0.0)),
            height=float(params.get("height", 0.0)),
            points=params.get("points"),
        )
        cmd.inverse = inverse
        return cmd


class AddZoneCommand(BaseCommand):
    """Add a copper pour zone (polygon outline) on one layer."""

    type = "add_zone"

    def __init__(
        self,
        net: str,
        points: list[list[float]],
        layer: str = "F.Cu",
        priority: int = 0,
    ) -> None:
        super().__init__()
        if len(points) < 3:
            raise CommandError("zone polygon needs at least three points")
        self.net = net
        self.points = [[float(a), float(bb)] for a, bb in points]
        self.layer = layer
        self.priority = int(priority)

    def params(self) -> dict[str, Any]:
        return {
            "net": self.net,
            "points": [list(p) for p in self.points],
            "layer": self.layer,
            "priority": self.priority,
        }

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        _, _, root_node = _load_pcb(root)
        # Validate early so a bad net fails before any mutation.
        net_reference_for(root_node, self.net)
        return {"uuid": None}

    def _zone_node(self, uuid: str, net_reference: int | str) -> list[Node]:
        pts: list[Node] = [b("pts")]
        for px, py in self.points:
            pts.append([b("xy"), num(px), num(py)])
        return [
            b("zone"),
            [b("net"), net_atom(net_reference)],
            [b("net_name"), q(self.net)],
            [b("layer"), q(self.layer)],
            [b("uuid"), q(uuid)],
            [b("hatch"), b("edge"), num(0.5)],
            [b("priority"), num(self.priority)],
            [b("connect_pads"), [b("clearance"), num(0.5)]],
            [b("min_thickness"), num(0.25)],
            [b("fill"), b("yes"), [b("thermal_gap"), num(0.5)], [b("thermal_bridge_width"), num(0.5)]],
            [b("polygon"), pts],
        ]

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project, parsed, root_node = _load_pcb(root)
        net_reference = net_reference_for(root_node, self.net)
        uuid = self.inverse.get("uuid") or new_uuid()
        self.inverse["uuid"] = uuid
        root_node.append(self._zone_node(uuid, net_reference))
        write_file(project.pcb_path, parsed)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None or not self.inverse.get("uuid"):
            raise CommandError("command has no recorded inverse")
        project, parsed, root_node = _load_pcb(root)
        if not remove_by_uuid(root_node, "zone", self.inverse["uuid"]):
            raise CommandError(f"cannot undo add_zone: zone uuid {self.inverse['uuid']} not found")
        write_file(project.pcb_path, parsed)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> AddZoneCommand:
        cmd = cls(
            net=params["net"],
            points=params["points"],
            layer=params.get("layer", "F.Cu"),
            priority=int(params.get("priority", 0)),
        )
        cmd.inverse = inverse
        return cmd


class AddTrackCommand(BaseCommand):
    """Add a single copper track segment."""

    type = "add_track"

    def __init__(
        self,
        net: str,
        start: list[float],
        end: list[float],
        width: float,
        layer: str = "F.Cu",
    ) -> None:
        super().__init__()
        if width <= 0:
            raise CommandError("track width must be positive")
        self.net = net
        self.start = [float(start[0]), float(start[1])]
        self.end = [float(end[0]), float(end[1])]
        self.width = float(width)
        self.layer = layer

    def params(self) -> dict[str, Any]:
        return {
            "net": self.net,
            "start": list(self.start),
            "end": list(self.end),
            "width": self.width,
            "layer": self.layer,
        }

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        _, _, root_node = _load_pcb(root)
        net_reference_for(root_node, self.net)
        return {"uuid": None}

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project, parsed, root_node = _load_pcb(root)
        net_reference = net_reference_for(root_node, self.net)
        uuid = self.inverse.get("uuid") or new_uuid()
        self.inverse["uuid"] = uuid
        segment: list[Node] = [
            b("segment"),
            [b("start"), num(self.start[0]), num(self.start[1])],
            [b("end"), num(self.end[0]), num(self.end[1])],
            [b("width"), num(self.width)],
            [b("layer"), q(self.layer)],
            [b("net"), net_atom(net_reference)],
            [b("uuid"), q(uuid)],
        ]
        root_node.append(segment)
        write_file(project.pcb_path, parsed)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None or not self.inverse.get("uuid"):
            raise CommandError("command has no recorded inverse")
        project, parsed, root_node = _load_pcb(root)
        if not remove_by_uuid(root_node, "segment", self.inverse["uuid"]):
            raise CommandError(f"cannot undo add_track: segment uuid {self.inverse['uuid']} not found")
        write_file(project.pcb_path, parsed)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> AddTrackCommand:
        cmd = cls(
            net=params["net"],
            start=params["start"],
            end=params["end"],
            width=float(params["width"]),
            layer=params.get("layer", "F.Cu"),
        )
        cmd.inverse = inverse
        return cmd


class AddViaCommand(BaseCommand):
    """Add a through via."""

    type = "add_via"

    def __init__(
        self,
        net: str,
        x: float,
        y: float,
        size: float = 0.8,
        drill: float = 0.4,
        layers: list[str] | None = None,
    ) -> None:
        super().__init__()
        if size <= 0 or drill <= 0:
            raise CommandError("via size and drill must be positive")
        self.net = net
        self.x = float(x)
        self.y = float(y)
        self.size = float(size)
        self.drill = float(drill)
        self.layers = list(layers) if layers else ["F.Cu", "B.Cu"]

    def params(self) -> dict[str, Any]:
        return {
            "net": self.net,
            "x": self.x,
            "y": self.y,
            "size": self.size,
            "drill": self.drill,
            "layers": list(self.layers),
        }

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        _, _, root_node = _load_pcb(root)
        net_reference_for(root_node, self.net)
        return {"uuid": None}

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project, parsed, root_node = _load_pcb(root)
        net_reference = net_reference_for(root_node, self.net)
        uuid = self.inverse.get("uuid") or new_uuid()
        self.inverse["uuid"] = uuid
        layer_list: list[Node] = [b("layers"), *[q(layer) for layer in self.layers]]
        via: list[Node] = [
            b("via"),
            [b("at"), num(self.x), num(self.y)],
            [b("size"), num(self.size)],
            [b("drill"), num(self.drill)],
            layer_list,
            [b("net"), net_atom(net_reference)],
            [b("uuid"), q(uuid)],
        ]
        root_node.append(via)
        write_file(project.pcb_path, parsed)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None or not self.inverse.get("uuid"):
            raise CommandError("command has no recorded inverse")
        project, parsed, root_node = _load_pcb(root)
        if not remove_by_uuid(root_node, "via", self.inverse["uuid"]):
            raise CommandError(f"cannot undo add_via: via uuid {self.inverse['uuid']} not found")
        write_file(project.pcb_path, parsed)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> AddViaCommand:
        cmd = cls(
            net=params["net"],
            x=float(params["x"]),
            y=float(params["y"]),
            size=float(params.get("size", 0.8)),
            drill=float(params.get("drill", 0.4)),
            layers=params.get("layers"),
        )
        cmd.inverse = inverse
        return cmd


class SyncPcbCommand(BaseCommand):
    """Synchronize schematic connectivity into the PCB, optionally rerouting it.

    The full pre-sync PCB is stored because this command can insert footprints,
    rewrite pad nets, replace copper, and refill zones in one operation.
    """

    type = "sync_pcb"

    def __init__(self, route: bool = True, router: str = "auto") -> None:
        super().__init__()
        self.route = route
        self.router = router
        self.result: dict[str, Any] | None = None

    def params(self) -> dict[str, Any]:
        return {"route": self.route, "router": self.router}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project, _parsed, _root_node = _load_pcb(root)
        return {"pcb_bytes_b64": base64.b64encode(project.pcb_path.read_bytes()).decode("ascii")}

    def _restore_inverse(self, root: Path, require_unchanged: bool = False) -> None:
        if self.inverse is None or not isinstance(self.inverse.get("pcb_bytes_b64"), str):
            raise CommandError("sync command has no recorded PCB inverse")
        project, _parsed, _root_node = _load_pcb(root)
        if require_unchanged:
            post_hash = self.inverse.get("post_pcb_semantic_sha256")
            if not isinstance(post_hash, str):
                raise CommandError("sync inverse cannot verify the post-sync PCB state; refusing undo")
            if _pcb_semantic_sha256(project.pcb_path) != post_hash:
                raise CommandError("PCB changed since sync; refusing undo because byte-exact restoration would discard later unjournaled edits")
        project.pcb_path.write_bytes(base64.b64decode(str(self.inverse["pcb_bytes_b64"])))

    def apply(self, root: Path) -> None:
        if self.router not in {"auto", "tscircuit", "freerouting"}:
            raise CommandError("router must be auto, tscircuit, or freerouting")
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project, _parsed, _root_node = _load_pcb(root)
        try:
            if self.route:
                from ..pcb_sync import route_synchronized_project

                self.result = route_synchronized_project(project, router=self.router)
            else:
                from ..pcb_sync import sync_project_pcb

                result = sync_project_pcb(project)
                self.result = {
                    "ok": True,
                    "sync": {
                        "inserted": result.inserted,
                        "replaced": result.replaced,
                        "updated_pads": result.updated_pads,
                        "updated_properties": result.updated_properties,
                        "assigned_pads": result.assigned_pads,
                        "renamed_nets": result.renamed_nets,
                        "skipped_no_footprint": result.skipped_no_footprint,
                    },
                }
            if self.inverse is not None and not (self.result or {}).get("external_change"):
                self.inverse["post_pcb_semantic_sha256"] = _pcb_semantic_sha256(project.pcb_path)
        except BaseException:
            self._restore_inverse(root)
            raise

    def apply_inverse(self, root: Path) -> None:
        self._restore_inverse(root, require_unchanged=True)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SyncPcbCommand:
        cmd = cls(route=bool(params.get("route", True)), router=str(params.get("router", "auto")))
        cmd.inverse = inverse
        return cmd
