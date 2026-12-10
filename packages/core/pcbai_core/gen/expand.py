"""Spec expansion: blocks -> components + nets with deterministic naming."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .blocks import BlockExpansion, GenComponent, expand_block
from .spec import ValidatedSpec


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[tuple[str, str], tuple[str, str]] = {}

    def find(self, x: tuple[str, str]) -> tuple[str, str]:
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: tuple[str, str], b: tuple[str, str]) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def sanitize_net_name(name: str) -> str:
    out = re.sub(r"[^A-Za-z0-9_+\-.]", "_", name)
    return out or "NET"


@dataclass
class ExpandedDesign:
    components: list[GenComponent]
    # net name -> list of (ref, pin)
    nets: dict[str, list[tuple[str, str]]]
    # ref,pin -> net name
    pin_net: dict[tuple[str, str], str]
    power_nets: set[str]
    warnings: list[str] = field(default_factory=list)


def expand_spec(spec: ValidatedSpec, search_paths: list[str | Path] | None = None) -> ExpandedDesign:
    expansions: list[BlockExpansion] = []
    components: list[GenComponent] = []
    counters: dict[str, int] = {}
    warnings: list[str] = []

    uf = UnionFind()
    # endpoint identity keys:
    #   power net:      ("__power__", netname)
    #   port:           ("__port__", "<bid>.<port>")
    #   internal net:   ("__net__", "<bid>.<net>")
    pin_endpoint_keys: dict[tuple[str, str], list[tuple[str, str]]] = {}

    for block in spec.blocks:
        bid = str(block["id"])
        btype = str(block["type"])
        params = block.get("params") or {}
        exp = expand_block(btype, bid, params, search_paths=search_paths)
        expansions.append(exp)
        warnings.extend(exp.warnings)

        # assign reference designators per prefix in block order
        comp_refs: list[str] = []
        for comp in exp.components:
            counters[comp.prefix] = counters.get(comp.prefix, 0) + 1
            comp.ref = f"{comp.prefix}{counters[comp.prefix]}"
            comp_refs.append(comp.ref)
            components.append(comp)

        def pinkey(ci: int, pin: str, refs: list[str] = comp_refs) -> tuple[str, str]:
            return (refs[ci], pin)

        for conn in exp.conns:
            kind, name = conn.endpoint
            pk = pinkey(conn.component, conn.pin)
            if kind == "power":
                ek = ("__power__", name)
            elif kind == "port":
                ek = ("__port__", f"{bid}.{name}")
            else:
                ek = ("__net__", f"{bid}.{name}")
            pin_endpoint_keys.setdefault(pk, []).append(ek)
            uf.union(pk, ek)

        # ports themselves are connectivity groups across the pins they list
        for port, pins in exp.ports.items():
            ek = ("__port__", f"{bid}.{port}")
            for ci, pin in pins:
                pk = pinkey(ci, pin)
                uf.union(pk, ek)

    # spec-level connections merge ports
    for connection in spec.connections:
        a = ("__port__", connection["from"])
        b = ("__port__", connection["to"])
        uf.union(a, b)

    # resolve group names: prefer power net names, then port names, then internal
    class Group:
        def __init__(self) -> None:
            self.power: set[str] = set()
            self.ports: set[str] = set()
            self.nets: set[str] = set()
            self.pins: set[tuple[str, str]] = set()

    groups: dict[tuple[str, str], Group] = {}

    all_keys = set(uf.parent.keys())
    for key in sorted(all_keys):
        root = uf.find(key)
        grp = groups.setdefault(root, Group())
        kkey, kname = key
        if kkey == "__power__":
            grp.power.add(kname)
        elif kkey == "__port__":
            grp.ports.add(kname)
        elif kkey == "__net__":
            grp.nets.add(kname)
        else:
            grp.pins.add((kkey, kname))

    nets: dict[str, list[tuple[str, str]]] = {}
    pin_net: dict[tuple[str, str], str] = {}
    power_nets: set[str] = set()
    used_names: set[str] = set()

    def pick_name(grp: Group) -> str:
        power = sorted(grp.power)
        ports = sorted(grp.ports)
        locals_ = sorted(grp.nets)
        if power:
            return power[0]
        if ports:
            return sanitize_net_name(ports[0].replace(".", "_"))
        if locals_:
            return sanitize_net_name(locals_[0].replace(".", "_"))
        return "NET"

    for _root, grp in sorted(groups.items(), key=lambda kv: str(kv[0])):
        grp_pins = sorted(grp.pins)
        if not grp_pins:
            continue
        base = pick_name(grp)
        net_name = base
        n = 2
        while net_name in used_names:
            net_name = f"{base}_{n}"
            n += 1
        used_names.add(net_name)
        if grp.power:
            power_nets.add(net_name)
            if len(grp.power) > 1:
                warnings.append(
                    f"net {net_name} merges multiple power nets: {sorted(grp.power)} — check the spec connections"
                )
        nets[net_name] = [(ref, pin) for ref, pin in grp_pins]
        for ref, pin in grp_pins:
            pin_net[(ref, pin)] = net_name

    return ExpandedDesign(
        components=components,
        nets=nets,
        pin_net=pin_net,
        power_nets=power_nets,
        warnings=warnings,
    )
