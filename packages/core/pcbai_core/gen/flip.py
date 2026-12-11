"""KiCad footprint flip geometry shared by generation and edit commands."""

from __future__ import annotations

import contextlib

from ..kicad.sexpr import Node, SAtom, first_child


def _q(value: str) -> SAtom:
    return SAtom(value, quoted=True)


def _fmt(number: float) -> str:
    if float(number).is_integer():
        return str(int(number))
    return str(round(float(number), 6)).rstrip("0").rstrip(".")


def _num(number: float) -> SAtom:
    return SAtom(_fmt(number), quoted=False)


def zone_coordinate_nodes(zone: list[Node]) -> list[list[Node]]:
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


def swap_layer_token(token: str) -> str:
    if token.startswith("F."):
        return "B." + token[2:]
    if token.startswith("B."):
        return "F." + token[2:]
    return token


def flip_footprint_node_in_place(fp: list[Node]) -> None:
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
            root_at.append(_num(new_rotation))

    def mirror_zone_xy(zone: list[Node]) -> None:
        for item in zone_coordinate_nodes(zone):
            with contextlib.suppress(TypeError, ValueError):
                item[1] = _num(2 * origin_x - float(str(item[1])))

    def walk(node: list[Node], is_root: bool, parent_head: str) -> None:
        for item in node:
            if not isinstance(item, list):
                continue
            head = str(item[0]) if item and isinstance(item[0], str) else ""
            if head == "zone":
                mirror_zone_xy(item)
            if head == "layer" and len(item) >= 2 and isinstance(item[1], str):
                item[1] = _q(swap_layer_token(str(item[1])))
            elif head == "layers":
                for i in range(1, len(item)):
                    if isinstance(item[i], str):
                        item[i] = _q(swap_layer_token(str(item[i])))
            elif head == "at" and not is_root and len(item) >= 3:
                with contextlib.suppress(TypeError, ValueError):
                    item[2] = _num(-float(str(item[2])))
                if parent_head == "pad":
                    angle = 0.0
                    if len(item) > 3:
                        with contextlib.suppress(TypeError, ValueError):
                            angle = float(str(item[3]))
                        while len(item) > 3:
                            item.pop()
                    flipped_angle = (180.0 - angle) % 360.0
                    if flipped_angle:
                        item.append(_num(flipped_angle))
                elif len(item) > 3:
                    with contextlib.suppress(TypeError, ValueError):
                        angle = float(str(item[3]))
                        item[3] = _num((360.0 - angle) % 360.0)
            elif head in {"xy", "start", "end", "center", "mid"} and head != "zone" and len(item) >= 3:
                # Footprint-local graphic coordinates mirror in local Y. Zone
                # xy nodes are excluded because they are absolute board points.
                zone_ancestor = parent_head == "zone"
                if not zone_ancestor:
                    with contextlib.suppress(TypeError, ValueError):
                        item[2] = _num(-float(str(item[2])))
            if head != "zone":
                walk(item, False, head)
            else:
                # Layers inside the zone still swap F/B even though geometric
                # xy coordinates use the absolute-board mirror above.
                for sub in item:
                    if isinstance(sub, list) and str(sub[0]) == "layers":
                        for i in range(1, len(sub)):
                            if isinstance(sub[i], str):
                                sub[i] = _q(swap_layer_token(str(sub[i])))

    walk(fp, True, "")
