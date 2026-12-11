"""Initial deterministic JLCPCB-oriented DFM heuristics.

These checks are intentionally conservative and based on JLCPCB's publicly
documented capabilities for standard 2-layer boards. They are heuristics, not
a substitute for the fab's own DFM review; every finding says so.
"""

from __future__ import annotations

from collections.abc import Sequence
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


def _pad_label(pad: Sequence[object]) -> str:
    if len(pad) > 1 and str(pad[1]):
        return str(pad[1])
    return "(unnumbered)"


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

    edge_points: list[tuple[float, float]] = []
    edge = False
    for seg in children(root, "gr_line") + children(root, "gr_rect") + children(root, "gr_arc"):
        if child_value(seg, "layer") != "Edge.Cuts":
            continue
        edge = True
        for tag in ("start", "end"):
            node = first_child(seg, tag)
            if node is not None and len(node) >= 3:
                x, y = _float(str(node[1])), _float(str(node[2]))
                if x is not None and y is not None:
                    edge_points.append((x, y))
    if not edge:
        findings.append(
            Finding(
                severity=Severity.error,
                rule="dfm_no_board_outline",
                message="no Edge.Cuts outline found; the fab cannot determine board dimensions",
                fix_hint="draw a closed board outline on the Edge.Cuts layer",
            )
        )
    elif edge_points:
        xs = [p[0] for p in edge_points]
        ys = [p[1] for p in edge_points]
        width = max(xs) - min(xs)
        height = max(ys) - min(ys)
        # JLCPCB documents maximum single-board dimensions well above typical
        # hobby boards; these conservative thresholds catch accidental
        # meter-scale outlines and panelization-sized boards, not real designs.
        if width > 500 or height > 500:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="dfm_board_too_large",
                    message=(
                        f"board outline is {width:.0f}x{height:.0f}mm; JLCPCB's standard service "
                        "does not accept boards this large"
                    ),
                    fix_hint="check the outline units, or split/panelize the design",
                )
            )
        elif min(width, height) < 5:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="dfm_board_very_small",
                    message=(
                        f"board outline is only {width:.1f}x{height:.1f}mm; very small boards "
                        "often need panelization for assembly"
                    ),
                    fix_hint="consider panelizing with mouse bites or V-cuts",
                )
            )

    # Assembly cost hint: SMD parts on both sides plus any through-hole means
    # more assembly steps at the fab. Informational only; never blocking.
    has_smd_top = False
    has_smd_bottom = False
    has_tht = False
    for fp in pcb_footprints(pcb_path):
        layer = child_value(fp, "layer", "F.Cu")
        for pad in children(fp, "pad"):
            ptype = str(pad[2]) if len(pad) > 2 else ""
            if ptype == "thru_hole":
                has_tht = True
            elif ptype == "smd":
                if layer.startswith("B."):
                    has_smd_bottom = True
                else:
                    has_smd_top = True
    if has_tht and has_smd_top and has_smd_bottom:
        findings.append(
            Finding(
                severity=Severity.info,
                rule="dfm_mixed_assembly",
                message=(
                    "board mixes through-hole parts with SMD on both sides; assembly cost and "
                    "process steps increase. THT parts may also be hand-soldered instead."
                ),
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
                                f"{ref} pad {_pad_label(pad)} drill {d}mm is below the "
                                f"JLCPCB minimum of ~{MIN_DRILL_MM}mm"
                            ),
                            location=Location(ref=ref),
                        )
                    )
            size = first_child(pad, "size")
            ptype = str(pad[2]) if len(pad) > 2 else ""
            if ptype != "np_thru_hole" and size is not None and drill is not None and len(drill) >= 2 and len(size) >= 2:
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
                                    f"{ref} pad {_pad_label(pad)} annular ring "
                                    f"~{ring:.3f}mm is below ~{MIN_ANNULAR_RING_MM}mm"
                                ),
                                location=Location(ref=ref),
                            )
                        )
    return findings
