"""BOM/CPL consistency validation.

Takes BOM and CPL (component placement / position) CSV text and cross-checks
them: every placed, in-BOM component should appear in both files with matching
quantities, and every CPL line should reference a BOM line.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable

from ..models import Finding, Severity


def _rows(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def _col(row: dict[str, str], *names: str) -> str:
    lowered = {k.lower(): v for k, v in row.items()}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return ""


def split_designators(cell: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,\s]+", cell) if part.strip()]


def bom_designators(bom_csv: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for row in _rows(bom_csv):
        refs = split_designators(_col(row, "designator", "reference", "refs", "ref"))
        for ref in refs:
            out[ref] = row
    return out


def cpl_designators(cpl_csv: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for row in _rows(cpl_csv):
        ref = _col(row, "designator", "ref", "reference")
        if ref:
            out[ref] = row
    return out


def check_bom_cpl(bom_csv: str, cpl_csv: str, dnp_refs: Iterable[str] = ()) -> list[Finding]:
    findings: list[Finding] = []
    bom = bom_designators(bom_csv)
    cpl = cpl_designators(cpl_csv)
    dnp = set(dnp_refs)

    if not bom:
        findings.append(
            Finding(severity=Severity.error, rule="bom_empty", message="BOM has no component lines")
        )
        return findings

    for ref in sorted(bom):
        if ref in dnp:
            continue
        if ref not in cpl:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="bom_cpl_missing_placement",
                    message=f"{ref} is in the BOM but missing from the CPL/position file",
                    fix_hint="re-export the position file after placing all fitted components",
                )
            )
    for ref in sorted(cpl):
        if ref not in bom:
            findings.append(
                Finding(
                    severity=Severity.warning,
                    rule="cpl_extra_component",
                    message=f"{ref} is in the CPL but not in the BOM (unfitted or missing LCSC line?)",
                )
            )

    for ref in sorted(set(bom) & set(cpl)):
        row = cpl[ref]
        try:
            float(_col(row, "mid x", "x", "posx") or "nan")
            float(_col(row, "mid y", "y", "posy") or "nan")
        except ValueError:
            findings.append(
                Finding(
                    severity=Severity.error,
                    rule="cpl_bad_coordinates",
                    message=f"{ref} has non-numeric placement coordinates in the CPL",
                )
            )
    return findings
