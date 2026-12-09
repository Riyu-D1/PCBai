"""Orderability validation: can every BOM line actually be ordered from JLCPCB?

Consumes fitted BOM lines (from the parts module) plus the DesignGraph and
emits Findings. Nothing here refreshes supplier data; it judges the provider
data the fit already produced, keeping its fixture/snapshot provenance.
"""

from __future__ import annotations

import re

from pcbai_core.models import (
    BomLine,
    DesignGraph,
    Evidence,
    Finding,
    FitStatus,
    LibraryType,
    Location,
    Severity,
)

_POLARIZED_PATTERNS = re.compile(
    r"(LED|diode|schottky|zener|tantal|electrolytic|aluminum polymer|"
    r"IC|microcontroller|mosfet|transistor|LDO|regulator|amplifier)",
    re.I,
)

_IC_REFS = re.compile(r"^(U|IC|Q|D)\d+", re.I)


def is_polarized(line: BomLine) -> bool:
    """Conservative polarization heuristic for pin-1 visual-check flagging."""
    if line.part is not None:
        haystack = " ".join(
            [line.part.description, line.part.category, line.part.package, line.part.mpn]
        )
        if _POLARIZED_PATTERNS.search(haystack):
            return True
    ref0 = line.designators[0] if line.designators else ""
    if _IC_REFS.match(ref0):
        return True
    return bool(re.search(r"(SOT|SOIC|SOP|TSSOP|QFN|QFP|LQFP|SOD|SMA|SMB|SMC|TO-)", line.footprint, re.I))


def check_orderability(
    graph: DesignGraph,
    bom: list[BomLine],
    boards: int = 1,
    margin: float = 0.2,
    rotation_corrections: dict[str, float] | None = None,
    snapshot_age_days: float | None = None,
) -> list[Finding]:
    """Validate that fitted BOM lines are actually orderable.

    Error findings block the gate; warnings require human attention but do not
    block on their own. Every finding names its evidence so the report can be
    audited back to the supplier row or the board file.
    """
    findings: list[Finding] = []
    corrections = rotation_corrections or {}
    needed_multiple = boards * (1 + margin)

    # Components that should be in the BOM but never made it into a line.
    grouped_refs = {ref for line in bom for ref in line.designators}
    for ref, comp in sorted(graph.components.items()):
        if comp.dnp or not comp.in_bom or not comp.footprint:
            continue
        if ref not in grouped_refs:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="orderability_not_in_bom",
                    message=f"{ref} ({comp.value}) is fitted but missing from the BOM",
                    location=Location(ref=ref),
                    fix_hint="check BOM grouping; every fitted in-BOM component must appear",
                )
            )

    for line in bom:
        ref0 = line.designators[0] if line.designators else "?"
        loc = Location(ref=ref0)
        evidence = list(line.fit.evidence)

        if not line.lcsc and line.part is None:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="orderability_no_lcsc",
                    message=(
                        f"{', '.join(line.designators[:4])} ({line.value}) has no LCSC part number; "
                        "JLCPCB cannot place it"
                    ),
                    location=loc,
                    evidence=evidence,
                    fix_hint="assign an LCSC part, or mark the line as hand-placed/DNP",
                )
            )
            continue

        if line.fit.status == FitStatus.unfitted:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="orderability_part_not_found",
                    message=(
                        f"{ref0} LCSC {line.lcsc or '?'} was not found in the parts provider "
                        f"({line.fit.notes[0] if line.fit.notes else 'no details'})"
                    ),
                    location=loc,
                    evidence=evidence,
                    fix_hint="verify the LCSC code or pick an alternative part",
                )
            )
            continue

        if line.fit.status == FitStatus.mismatch:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="orderability_package_or_pin_mismatch",
                    message=(
                        f"{ref0} ({line.value}) does not fit supplier part "
                        f"{line.part.lcsc if line.part else '?'}: "
                        + "; ".join(line.fit.notes)
                    ),
                    location=loc,
                    evidence=evidence,
                    fix_hint="fix the footprint or choose a part in the matching package",
                )
            )
            continue

        if line.fit.status == FitStatus.out_of_stock:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="orderability_out_of_stock",
                    message=(
                        f"{ref0} ({line.value}, {line.part.lcsc if line.part else line.lcsc}) "
                        f"is out of stock or below the required quantity: "
                        + "; ".join(line.fit.notes or ["insufficient stock"])
                    ),
                    location=loc,
                    evidence=evidence,
                    fix_hint="choose an in-stock alternative",
                )
            )
            continue

        # Fitted lines: attention items.
        part = line.part
        if part is not None:
            if part.library_type == LibraryType.extended:
                findings.append(
                    Finding(
                        severity=Severity.warning,
                        rule="orderability_extended_part",
                        message=(
                            f"{ref0} uses Extended part {part.lcsc}; JLCPCB charges a per-line "
                            "fee for Extended parts (see jlcpcb.com for current pricing)"
                        ),
                        location=loc,
                        evidence=evidence,
                        fix_hint="prefer a Basic/Preferred alternative when one exists",
                    )
                )
            if part.stock is not None:
                required = int(line.qty * needed_multiple + 0.999)
                if part.stock < required * 2:
                    findings.append(
                        Finding(
                            severity=Severity.info,
                            rule="orderability_low_stock_margin",
                            message=(
                                f"{ref0} stock {part.stock} covers the required {required} "
                                "with little margin; stock may change before ordering"
                            ),
                            location=loc,
                            evidence=evidence,
                        )
                    )

        if line.fit.package_match is None:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="orderability_package_unknown",
                    message=(
                        f"{ref0} footprint {line.footprint!r} could not be normalized to a known "
                        "package; package fit is unknown, not ok"
                    ),
                    location=loc,
                    evidence=evidence,
                    fix_hint="add the package to rules/package_aliases.yaml or verify manually",
                )
            )

        if is_polarized(line):
            correction_known = any(ref in corrections for ref in line.designators)
            severity = Severity.warning if not correction_known else Severity.info
            findings.append(
                Finding(
                    severity=severity,
                    rule="orderability_pin1_visual_check",
                    message=(
                        f"{ref0} ({line.value}) is polarized or an IC; a human must visually "
                        "verify pin-1/orientation against the JLCPCB assembly preview before "
                        "ordering"
                        + (
                            ""
                            if correction_known
                            else " — no rotation correction is on file for this footprint"
                        )
                    ),
                    location=loc,
                    evidence=evidence
                    + [Evidence(kind="artifact", uri_or_text="pin1-visual-check artifacts")],
                    fix_hint="review the generated pin-1 artifacts; record verified rotations in rules/rotations.csv",
                )
            )

    if snapshot_age_days is not None and snapshot_age_days > 7:
        findings.append(
            Finding(
                severity=Severity.warning,
                rule="orderability_stale_snapshot",
                message=(
                    f"the parts snapshot is {snapshot_age_days:.0f} days old; stock and prices "
                    "may have changed. Run the snapshot update flow before ordering"
                ),
                evidence=[Evidence(kind="provenance", uri_or_text="snapshot-provenance.json")],
            )
        )
    return findings
