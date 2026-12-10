"""Project-level fabrication export orchestration."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import TypedDict

from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli
from pcbai_core.models import BomLine, Placement, Project
from pcbai_core.parts import bom_lines_from_graph, fit_bom, provider_from_environment
from pcbai_core.parts.provider import PartsProvider

from .export import export_fabrication_files
from .jlc import write_jlc_bom, write_jlc_cpl


class BomExportResult(TypedDict):
    bom_csv: Path
    lines: list[BomLine]
    provider: str | None


class CplExportResult(TypedDict):
    cpl_csv: Path
    placements: int
    rotation_corrections: dict[str, float]


def rotation_corrections(rules_path: str | Path | None = None) -> list[tuple[re.Pattern[str], float]]:
    """Load footprint-regex rotation corrections.

    The CSV format is ``pattern,rotation`` with optional comment rows beginning
    with ``#``. Missing files mean no corrections; unknown orientations must be
    surfaced by orderability checks rather than guessed here.
    """
    path = Path(rules_path) if rules_path else Path(__file__).parents[4] / "rules" / "rotations.csv"
    if not path.exists():
        return []
    corrections = []
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.reader(fh):
            if not row or row[0].strip().startswith("#") or row[0].strip().lower() == "pattern":
                continue
            if len(row) >= 2:
                corrections.append((re.compile(row[0].strip(), re.I), float(row[1])))
    return corrections


def corrections_for_placements(
    placements: list[Placement], footprints: dict[str, str], rules_path: str | Path | None = None
) -> dict[str, float]:
    rules = rotation_corrections(rules_path)
    result: dict[str, float] = {}
    for placement in placements:
        footprint = footprints.get(placement.ref, "")
        for pattern, degrees in rules:
            if pattern.search(footprint):
                result[placement.ref] = degrees
                break
    return result


def export_bom(
    project: Project,
    output: str | Path,
    provider: PartsProvider | None = None,
    boards: int = 1,
    margin: float = 0.2,
    variant: str | None = None,
) -> BomExportResult:
    graph = build_design_graph(project)
    if provider is None:
        provider = provider_from_environment()
    lines = fit_bom(graph, provider, boards=boards, margin=margin, variant=variant)
    paths = write_jlc_bom(lines, output)
    return {"bom_csv": paths[0], "lines": lines, "provider": provider.name}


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
