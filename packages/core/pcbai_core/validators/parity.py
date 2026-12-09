"""Schematic/PCB parity checks derived from the DesignGraph.

These complement kicad-cli's own parity checker and are intentionally simple:
they compare what the schematic says should exist against what the PCB has.
"""

from __future__ import annotations

from ..models import DesignGraph, Finding, Severity


def check_parity(graph: DesignGraph) -> list[Finding]:
    findings: list[Finding] = []
    for ref, comp in sorted(graph.components.items()):
        in_sch = comp.sch_uuid is not None
        in_pcb = comp.pcb_uuid is not None or ref in graph.placements
        if in_sch and not in_pcb and comp.in_pos:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="parity_missing_footprint",
                    message=f"component {ref} is in the schematic but has no PCB footprint",
                    fix_hint="update PCB from schematic (F8) to place missing footprints",
                )
            )
        elif in_pcb and not in_sch:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="parity_extra_footprint",
                    message=f"footprint {ref} exists on the PCB but not in the schematic",
                    fix_hint="remove the footprint or re-sync the schematic",
                )
            )
        if in_sch and in_pcb and comp.footprint and comp.lib_id:
            pass  # nothing further deterministic to compare without libraries
    return findings
