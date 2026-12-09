"""Initial deterministic JLCPCB-oriented DFM heuristics.

These checks are intentionally conservative and based on JLCPCB's publicly
documented capabilities for standard 2-layer boards. They are heuristics, not
a substitute for the fab's own DFM review; every finding says so.
"""

from __future__ import annotations

from pathlib import Path

from ..kicad.project import pcb_footprints, root_node
from ..kicad.sexpr import child_value, children, first_child
from ..models import DesignGraph, Finding, Location, Severity

# JLCPCB documented minimums for standard 2-layer service (conservative rounded values).
MIN_TRACK_WIDTH_MM = 0.09
MIN_CLEARANCE_MM = 0.09
MIN_DRILL_MM = 0.2
MIN_ANNULAR_RING_MM = 0.05
MIN_SILKSCREEN_WIDTH_MM = 0.15


def _float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def check_dfm(pcb_path: Path, graph: DesignGraph | None = None) -> list[Finding]:
    findings: list[Finding] = []
    root = root_node(pcb_path)

    setup = first_child(root, "setup")
    if setup is not None:
        for _rule_node in children(setup, "pad_to_hole_clearance"):
            pass  # informational only
        min_width = _float(child_value(setup, "min_track_width"))
        if min_width is not None and min_width < MIN_TRACK_WIDTH_MM:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="dfm_min_track_width",
                    message=(
                        f"board minimum track width {min_width}mm is below the JLCPCB 2-layer "
                        f"minimum of ~{MIN_TRACK_WIDTH_MM}mm"
                    ),
                    fix_hint="raise the minimum track width in board setup",
                )
            )
        min_clearance = _float(child_value(setup, "min_clearance"))
        if min_clearance is not None and min_clearance < MIN_CLEARANCE_MM:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="dfm_min_clearance",
                    message=(
                        f"board minimum clearance {min_clearance}mm is below the JLCPCB 2-layer "
                        f"minimum of ~{MIN_CLEARANCE_MM}mm"
                    ),
                )
            )

    edge = False
    for seg in children(root, "gr_line") + children(root, "gr_rect") + children(root, "gr_arc"):
        if child_value(seg, "layer") == "Edge.Cuts":
            edge = True
            break
    if not edge:
        findings.append(
            Finding(
                severity=Severity.error,
                rule="dfm_no_board_outline",
                message="no Edge.Cuts outline found; the fab cannot determine board dimensions",
                fix_hint="draw a closed board outline on the Edge.Cuts layer",
            )
        )

    for fp in pcb_footprints(pcb_path):
        ref = ""
        from ..kicad.project import footprint_reference

        ref = footprint_reference(fp)
        for pad in children(fp, "pad"):
            drill = first_child(pad, "drill")
            if drill is not None and len(drill) >= 2:
                d = _float(str(drill[1]))
                if d is not None and 0 < d < MIN_DRILL_MM:
                    findings.append(
                        Finding(
                            severity=Severity.warning,
                            rule="dfm_small_drill",
                            message=(
                                f"{ref} pad {pad[1] if len(pad) > 1 else '?'} drill {d}mm is below the "
                                f"JLCPCB minimum of ~{MIN_DRILL_MM}mm"
                            ),
                            location=Location(ref=ref),
                        )
                    )
            size = first_child(pad, "size")
            if size is not None and drill is not None and len(drill) >= 2 and len(size) >= 2:
                d = _float(str(drill[1]))
                sx = _float(str(size[1]))
                if d is not None and sx is not None and d > 0 and sx > 0:
                    ring = (sx - d) / 2
                    if ring < MIN_ANNULAR_RING_MM:
                        findings.append(
                            Finding(
                                severity=Severity.warning,
                                rule="dfm_small_annular_ring",
                                message=(
                                    f"{ref} pad {pad[1] if len(pad) > 1 else '?'} annular ring "
                                    f"~{ring:.3f}mm is below ~{MIN_ANNULAR_RING_MM}mm"
                                ),
                                location=Location(ref=ref),
                            )
                        )
    return findings
