"""Deterministic schematic generation.

Layout uses net labels for signal connectivity and power symbols placed
directly on power-net pin endpoints. No wires are needed for electrical
correctness: a label anchored exactly at a pin endpoint is a connection in
KiCad. All coordinates stay on the 2.54mm grid so the result is editable.
"""

from __future__ import annotations

import uuid as uuidlib
from dataclasses import dataclass
from typing import cast

from ..kicad.sexpr import Node, SAtom
from .expand import ExpandedDesign
from .symbols import SymbolInfo, load_library, pin_endpoint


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


@dataclass
class PlacedSymbol:
    ref: str
    lib_id: str
    x: float
    y: float
    info: SymbolInfo
    value: str
    footprint: str
    fields: dict[str, str]
    power: bool = False


def layout_positions(design: ExpandedDesign) -> dict[str, tuple[float, float]]:
    """Assign schematic positions column-per-block, deterministic ordering."""
    positions: dict[str, tuple[float, float]] = {}
    block_order: list[str] = []
    for comp in design.components:
        if comp.block_id not in block_order:
            block_order.append(comp.block_id)
    col_x: dict[str, float] = {}
    x = 50.0
    for bid in block_order:
        col_x[bid] = snap(x)
        x += 45.0
    row_y: dict[str, float] = {bid: 40.0 for bid in block_order}
    for comp in design.components:
        cx = col_x[comp.block_id]
        cy = row_y[comp.block_id]
        positions[comp.ref] = (cx, snap(cy))
        spacing = 17.78 if comp.prefix in ("U", "J") and len(comp.footprint) else 12.7
        if "ESP32" in comp.lib_id:
            spacing = 55.0
        row_y[comp.block_id] = cy + spacing
    return positions


def build_schematic(design: ExpandedDesign, paper: str = "A3", project: str = "pcbai") -> list[Node]:
    lib = load_library()
    positions = layout_positions(design)

    # embed every vendored symbol definition (simpler and harmless: unused
    # lib_symbols entries are accepted by KiCad)
    from .symbols import library_symbol_nodes

    lib_symbols = ["lib_symbols", *library_symbol_nodes()]

    items: list[Node] = []
    power_counter = 0
    root_uuid = _uuid()

    for comp in design.components:
        info = lib.get(comp.lib_id)
        if info is None:
            raise ValueError(f"component {comp.ref}: unknown lib symbol {comp.lib_id}")
        x, y = positions[comp.ref]
        props: list[Node] = []

        def prop(name: str, value: str, py: float, hide: bool = False, x: float = x, y: float = y) -> Node:
            node: list[Node] = [
                "property",
                Q(name),
                Q(value),
                ["at", str(round(x, 4)), str(round(y + py, 4)), "0"],
                ["effects", ["font", ["size", "1.27", "1.27"]]],
            ]
            if hide:
                node.insert(3, ["hide", "yes"])
            return node

        props.append(prop("Reference", comp.ref, -2.54))
        props.append(prop("Value", comp.value, 2.54))
        footprint_ref = comp.footprint if ":" in comp.footprint else f"pcbai:{comp.footprint}"
        props.append(prop("Footprint", footprint_ref, 5.08, hide=True))
        for fname, fval in sorted(comp.fields.items()):
            props.append(prop(fname, fval, 7.62, hide=True))

        pin_nodes: list[Node] = []
        for p in info.pins:
            pin_nodes.append(["pin", Q(p.number), ["uuid", Q(_uuid())]])

        sym: list[Node] = [
            "symbol",
            ["lib_id", Q(comp.lib_id)],
            ["at", str(round(x, 4)), str(round(y, 4)), "0"],
            ["unit", "1"],
            ["body_style", "1"],
            ["exclude_from_sim", "no"],
            ["in_bom", "no" if comp.prefix == "H" else "yes"],
            ["on_board", "yes"],
            ["in_pos_files", "no" if comp.prefix == "H" else "yes"],
            ["dnp", "no"],
            ["uuid", Q(_uuid())],
            *props,
            *pin_nodes,
            ["instances", ["project", Q(project),
                ["path", Q("/" + root_uuid), ["reference", Q(comp.ref)], ["unit", "1"]]]],
        ]
        items.append(sym)

        # connectivity decoration per pin
        for p in info.pins:
            net = design.pin_net.get((comp.ref, p.number))
            ex_rel, ey_rel = pin_endpoint(info, p.number)
            ex = round(x + ex_rel, 4)
            # KiCad symbol library coordinates are y-up; the sheet is y-down,
            # so relative pin offsets subtract on the sheet.
            ey = round(y - ey_rel, 4)
            if net is None:
                items.append(["no_connect", ["at", str(ex), str(ey)], ["uuid", Q(_uuid())]])
            elif net in design.power_nets:
                power_counter += 1
                plib = {"GND": "pcbai:GND", "+5V": "pcbai:+5V", "+3V3": "pcbai:+3V3"}.get(net)
                if plib is None:
                    items.append(["label", net, ["at", str(ex), str(ey), "0"],
                                  ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", B("left")]]])
                    continue
                pinfo = lib[plib]
                # power symbol pins are at their own endpoint; place so that
                # its pin lands exactly on the component pin endpoint.
                # power pin rel endpoint is (0,0) for GND-type symbols.
                items.append([
                    "symbol",
                    ["lib_id", Q(plib)],
                    ["at", str(ex), str(ey), "0"],
                    ["unit", "1"],
                    ["body_style", "1"],
                    ["exclude_from_sim", "no"],
                    ["in_bom", "no"],
                    ["on_board", "no"],
                    ["in_pos_files", "yes"],
                    ["dnp", "no"],
                    ["uuid", Q(_uuid())],
                    ["property", Q("Reference"), Q(f"#PWR{power_counter:04d}"),
                     ["at", str(ex), str(round(ey - 6.35, 4)), "0"],
                     ["hide", "yes"],
                     ["effects", ["font", ["size", "1.27", "1.27"]]]],
                    ["property", Q("Value"), Q(net),
                     ["at", str(ex), str(round(ey + 3.81, 4)), "0"],
                     ["effects", ["font", ["size", "1.27", "1.27"]]]],
                    ["property", Q("Footprint"), Q(""),
                     ["at", str(ex), str(ey), "0"],
                     ["hide", "yes"],
                     ["effects", ["font", ["size", "1.27", "1.27"]]]],
                    ["property", Q("Datasheet"), Q(""),
                     ["at", str(ex), str(ey), "0"],
                     ["hide", "yes"],
                     ["effects", ["font", ["size", "1.27", "1.27"]]]],
                    *cast(list[Node], [["pin", Q(pp.number), ["uuid", Q(_uuid())]] for pp in pinfo.pins]),
                    ["instances", ["project", Q(project),
                        ["path", Q("/" + root_uuid), ["reference", Q(f"#PWR{power_counter:04d}")], ["unit", "1"]]]],
                ])
            else:
                items.append([
                    "global_label",
                    Q(net),
                    ["at", str(ex), str(ey), "0"],
                    ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", B("left")]],
                    ["uuid", Q(_uuid())],
                ])

    # one PWR_FLAG per power net that has no power_out driver, so ERC sees
    # the net as driven. Nets already driven (e.g. +3V3 by the LDO's VOUT
    # power_out pin) must not get a flag: two power outputs on one net is an
    # ERC pin_to_pin error.
    driven: set[str] = set()
    for comp in design.components:
        cinfo = lib.get(comp.lib_id)
        if cinfo is None:
            continue
        types = {p.number: p.electrical for p in cinfo.pins}
        for (ref, pin), net in design.pin_net.items():
            if ref == comp.ref and net in design.power_nets and types.get(pin) == "power_out":
                driven.add(net)
    flag_x, flag_y = 20.32, 20.32
    for net in sorted(n for n in design.power_nets if n not in driven):
        flag_info = lib.get("pcbai:PWR_FLAG")
        if flag_info is None:
            break
        power_counter += 1
        ref = f"#FLG{power_counter:04d}"
        items.append([
            "symbol",
            ["lib_id", Q("pcbai:PWR_FLAG")],
            ["at", str(flag_x), str(flag_y), "0"],
            ["unit", "1"],
            ["body_style", "1"],
            ["exclude_from_sim", "no"],
            ["in_bom", "no"],
            ["on_board", "no"],
            ["in_pos_files", "yes"],
            ["dnp", "no"],
            ["uuid", Q(_uuid())],
            ["property", Q("Reference"), Q(ref),
             ["at", str(flag_x), str(round(flag_y - 6.35, 4)), "0"],
             ["hide", "yes"],
             ["effects", ["font", ["size", "1.27", "1.27"]]]],
            ["property", Q("Value"), Q("PWR_FLAG"),
             ["at", str(flag_x), str(round(flag_y + 3.81, 4)), "0"],
             ["effects", ["font", ["size", "1.27", "1.27"]]]],
            ["property", Q("Footprint"), Q(""),
             ["at", str(flag_x), str(flag_y), "0"],
             ["hide", "yes"],
             ["effects", ["font", ["size", "1.27", "1.27"]]]],
            ["property", Q("Datasheet"), Q(""),
             ["at", str(flag_x), str(flag_y), "0"],
             ["hide", "yes"],
             ["effects", ["font", ["size", "1.27", "1.27"]]]],
            *cast(list[Node], [["pin", Q(pp.number), ["uuid", Q(_uuid())]] for pp in flag_info.pins]),
            ["instances", ["project", Q(project),
                ["path", Q("/" + root_uuid), ["reference", Q(ref)], ["unit", "1"]]]],
        ])
        items.append([
            "global_label",
            Q(net),
            ["at", str(flag_x), str(flag_y), "0"],
            ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", B("left")]],
            ["uuid", Q(_uuid())],
        ])
        flag_y += 10.16

    root: list[Node] = [
        "kicad_sch",
        ["version", "20250114"],
        ["generator", "eeschema"],
        ["generator_version", Q("10.0")],
        ["uuid", Q(root_uuid)],
        ["paper", Q(paper)],
        lib_symbols,
        *items,
        ["sheet_instances", ["path", Q("/"), ["page", Q("1")]]],
    ]
    return root
