"""Deterministic design-review heuristics over the DesignGraph.

These are simple, explainable rules — not an AI review. Each finding names the
rule that fired so results are stable across runs for the same input.
"""

from __future__ import annotations

import math

from ..models import DesignGraph, Finding, Location, Severity


def _is_power_net(name: str) -> bool:
    upper = name.upper()
    return upper in {"GND", "VSS", "AGND", "DGND"} or upper.startswith(("+", "VCC", "VDD", "3V", "5V", "1V"))


def check_review(graph: DesignGraph) -> list[Finding]:
    findings: list[Finding] = []

    # 1. Fitted, in-BOM components without an LCSC part number.
    for ref, comp in sorted(graph.components.items()):
        if comp.dnp or not comp.in_bom:
            continue
        if not comp.lcsc and comp.footprint:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="review_missing_lcsc",
                    message=f"{ref} ({comp.value or comp.footprint}) has no LCSC part number",
                    location=Location(ref=ref),
                    fix_hint="assign an LCSC part number or mark the part as hand-placed",
                )
            )

    # 2. ICs (U-prefixed) with no nearby decoupling capacitor on their power nets.
    ics = {ref: comp for ref, comp in graph.components.items() if ref.upper().startswith("U")}
    caps = {ref: comp for ref, comp in graph.components.items() if ref.upper().startswith("C")}
    for ref, _comp in sorted(ics.items()):
        power_nets = {
            net_name
            for net_name, net in graph.nets.items()
            if _is_power_net(net_name) and any(p.component_ref == ref for p in net.pins)
        }
        decoupled = False
        for net_name in power_nets:
            net = graph.nets[net_name]
            cap_refs = {p.component_ref for p in net.pins if p.component_ref in caps}
            if cap_refs:
                decoupled = True
                break
        if power_nets and not decoupled:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="review_missing_decoupling",
                    message=(
                        f"{ref} power nets ({', '.join(sorted(power_nets))}) have no capacitor connected; "
                        "ICs typically need local decoupling"
                    ),
                    location=Location(ref=ref),
                    fix_hint="place a 100nF capacitor close to each power pin",
                )
            )

    # 3. Placements overlapping: footprint centroids within a very small distance.
    placed = sorted(graph.placements.values(), key=lambda p: p.ref)
    for i, a in enumerate(placed):
        for b in placed[i + 1 :]:
            dist = math.hypot(a.x_mm - b.x_mm, a.y_mm - b.y_mm)
            if dist < 0.5:
                findings.append(
                    Finding(
                        severity=Severity.error,
                        rule="review_overlapping_placements",
                        message=f"{a.ref} and {b.ref} centroids are only {dist:.2f}mm apart",
                        location=Location(ref=a.ref, x=a.x_mm, y=a.y_mm),
                        fix_hint="separate overlapping footprints",
                    )
                )

    # 4. Single-pin nets (almost always a wiring mistake).
    for net_name, net in sorted(graph.nets.items()):
        refs = {p.component_ref for p in net.pins}
        if len(net.pins) == 1 and net_name and net_name not in {"GND"}:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="review_single_pin_net",
                    message=f"net {net_name!r} connects only one pin ({net.pins[0].component_ref}.{net.pins[0].number})",
                    location=Location(ref=net.pins[0].component_ref, net=net_name),
                )
            )
        elif len(refs) == 1 and len(net.pins) > 1 and net_name and not _is_power_net(net_name):
            findings.append(
                Finding(
                    severity=Severity.info,
                    rule="review_net_within_one_component",
                    message=f"net {net_name!r} only connects pins of {sorted(refs)[0]}",
                    location=Location(net=net_name),
                )
            )

    # 5. Components missing placement entirely.
    for ref, comp in sorted(graph.components.items()):
        if comp.pcb_uuid and ref not in graph.placements:
            findings.append(
                Finding(
                    severity=Severity.info,
                    rule="review_no_placement_data",
                    message=f"{ref} has a footprint but no placement data was extracted",
                    location=Location(ref=ref),
                )
            )
    return findings
