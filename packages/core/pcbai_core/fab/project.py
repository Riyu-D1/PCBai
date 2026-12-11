"""Project-level fabrication export orchestration."""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli
from pcbai_core.models import BomLine, Placement, Project
from pcbai_core.parts import bom_lines_from_graph, fit_bom, provider_from_environment
from pcbai_core.parts.provider import PartsProvider
from pcbai_core.resources import resource_root

from .export import export_fabrication_files
from .jlc import write_jlc_bom, write_jlc_cpl


@dataclass(frozen=True)
class RotationRule:
    pattern: re.Pattern[str]
    rotation: float
    offset_x: float = 0.0
    offset_y: float = 0.0
    source: str = ""
    verified: bool = False
    verified_by: str = ""
    verified_at: str = ""
    row_number: int = 0


def default_rotations_path() -> Path:
    return resource_root() / "rules" / "rotations.csv"


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def load_rotation_rules(rules_path: str | Path | None = None) -> list[RotationRule]:
    """Load footprint-regex rotation corrections with provenance metadata.

    Rows use ``Pattern,Rotation,Offset X,Offset Y,Source,Verified,Verified By,
    Verified At``. Two-column legacy rows are still accepted and treated as
    unverified local corrections. Missing files mean no corrections.
    """
    path = Path(rules_path) if rules_path else default_rotations_path()
    if not path.exists():
        return []
    rules: list[RotationRule] = []
    with path.open(newline="", encoding="utf-8") as fh:
        for row_number, row in enumerate(csv.reader(fh), start=1):
            if not row or row[0].strip().startswith("#") or row[0].strip().lower() == "pattern":
                continue
            if len(row) < 2:
                continue
            try:
                rotation = float(row[1])
                offset_x = float(row[2]) if len(row) > 2 and str(row[2]).strip() else 0.0
                offset_y = float(row[3]) if len(row) > 3 and str(row[3]).strip() else 0.0
            except ValueError:
                continue
            rules.append(
                RotationRule(
                    pattern=re.compile(row[0].strip(), re.I),
                    rotation=rotation,
                    offset_x=offset_x,
                    offset_y=offset_y,
                    source=row[4].strip() if len(row) > 4 else "local",
                    verified=_truthy(row[5] if len(row) > 5 else None),
                    verified_by=row[6].strip() if len(row) > 6 else "",
                    verified_at=row[7].strip() if len(row) > 7 else "",
                    row_number=row_number,
                )
            )
    return rules


def _exact_pattern(rule: RotationRule, footprint: str) -> bool:
    return rule.pattern.pattern.lower() in {
        f"^{re.escape(footprint).lower()}$",
        f"^{footprint.lower()}$",
    }


def correction_for_footprint(footprint: str, rules_path: str | Path | None = None) -> RotationRule | None:
    footprint_name = footprint.split(":")[-1]
    matches = [rule for rule in load_rotation_rules(rules_path) if rule.pattern.search(footprint_name)]
    if not matches:
        return None
    exact_verified = [rule for rule in matches if rule.verified and _exact_pattern(rule, footprint_name)]
    if exact_verified:
        return exact_verified[-1]
    verified = [rule for rule in matches if rule.verified]
    if verified:
        return verified[0]
    return matches[0]


def record_verified_rotation(footprint: str, degrees: float, verified_by: str, rules_path: str | Path | None = None) -> RotationRule:
    footprint = footprint.strip()
    verified_by = verified_by.strip()
    if not footprint:
        raise ValueError("footprint must not be empty")
    if not verified_by:
        raise ValueError("verifier name must not be empty")
    if not math.isfinite(degrees):
        raise ValueError("rotation degrees must be finite")
    degrees = degrees % 360.0
    path = Path(rules_path) if rules_path else default_rotations_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ["Pattern", "Rotation", "Offset X", "Offset Y", "Source", "Verified", "Verified By", "Verified At"]
    needs_header = not path.exists() or not path.read_text(encoding="utf-8").strip()
    pattern = f"^{re.escape(footprint)}$"
    verified_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        if needs_header:
            writer.writerow(header)
        writer.writerow([pattern, f"{degrees:g}", "0", "0", "human", "yes", verified_by, verified_at])
    rule = correction_for_footprint(footprint, path)
    if rule is None:
        raise ValueError("recorded rotation could not be reloaded")
    return rule


class BomExportResult(TypedDict):
    bom_csv: Path
    lines: list[BomLine]
    provider: str | None


class CplExportResult(TypedDict):
    cpl_csv: Path
    placements: int
    rotation_corrections: dict[str, float]


def rotation_corrections(rules_path: str | Path | None = None) -> list[tuple[re.Pattern[str], float]]:
    """Load rotation corrections in the legacy ``(pattern, degrees)`` form."""
    return [(rule.pattern, rule.rotation) for rule in load_rotation_rules(rules_path)]


def corrections_for_placements(
    placements: list[Placement], footprints: dict[str, str], rules_path: str | Path | None = None
) -> dict[str, float]:
    result: dict[str, float] = {}
    for placement in placements:
        footprint = footprints.get(placement.ref, "")
        rule = correction_for_footprint(footprint, rules_path) if footprint else None
        if rule is not None:
            result[placement.ref] = rule.rotation
    return result


def correction_details_for_placements(
    placements: list[Placement], footprints: dict[str, str], rules_path: str | Path | None = None
) -> dict[str, RotationRule]:
    result: dict[str, RotationRule] = {}
    for placement in placements:
        footprint = footprints.get(placement.ref, "")
        rule = correction_for_footprint(footprint, rules_path) if footprint else None
        if rule is not None:
            result[placement.ref] = rule
    return result


def export_bom(
    project: Project,
    output: str | Path,
    provider: PartsProvider | None = None,
    boards: int = 1,
    margin: float = 0.2,
    variant: str | None = None,
    fitted_lines: list[BomLine] | None = None,
) -> BomExportResult:
    if fitted_lines is None:
        graph = build_design_graph(project)
        if provider is None:
            provider = provider_from_environment()
        lines = fit_bom(graph, provider, boards=boards, margin=margin, variant=variant)
    else:
        lines = fitted_lines
    paths = write_jlc_bom(lines, output)
    return {"bom_csv": paths[0], "lines": lines, "provider": provider.name if provider else None}


def export_bom_unfitted(
    project: Project, output: str | Path
) -> BomExportResult:
    """Export grouped BOM lines without supplier fitting.

    This is useful for format inspection, but the output lines remain explicitly
    unfitted; callers must not present them as orderable.
    """
    lines = bom_lines_from_graph(build_design_graph(project))
    paths = write_jlc_bom(lines, output)
    return {"bom_csv": paths[0], "lines": lines, "provider": None}


def export_cpl(
    project: Project,
    output: str | Path,
    rules_path: str | Path | None = None,
) -> CplExportResult:
    graph = build_design_graph(project)
    placements = []
    footprints = {}
    for ref, placement in graph.placements.items():
        comp = graph.components.get(ref)
        if comp and (comp.dnp or not comp.in_pos):
            continue
        placements.append(placement)
        footprints[ref] = comp.footprint if comp else ""
    corrections = corrections_for_placements(placements, footprints, rules_path)
    path = write_jlc_cpl(placements, output, corrections)
    return {"cpl_csv": path, "placements": len(placements), "rotation_corrections": corrections}


def export_gerbers(project: Project, output_dir: str | Path) -> dict[str, Path]:
    return export_fabrication_files(project.pcb_path, output_dir, KiCadCli.discover())
