"""Footprint 3D-model source reporting independent of exported GLB contents."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..kicad.project import footprint_reference, pcb_footprints
from ..kicad.sexpr import children
from ..models import Project


def _candidate_paths(raw: str, project: Project, ref: str) -> list[Path]:
    expanded = raw.replace("${REFERENCE}", ref).replace("${KIPRJMOD}", str(project.path))
    for version in ("10", "9", "8", "7", "6"):
        expanded = expanded.replace(f"${{KICAD{version}_3DMODEL_DIR}}", "/usr/share/kicad/3dmodels")
    # Only KiCad-documented path aliases are expanded. Arbitrary environment
    # expansion would disclose server-side secret values through this report.
    path = Path(expanded)
    if path.is_absolute():
        return [path]
    return [project.path / path, Path.cwd() / path]


def footprint_model_report(project: Project) -> list[dict[str, Any]]:
    """Return every footprint's declared 3D model paths and whether they resolve.

    KiCad GLB exports intentionally merge or omit mesh names, so this report uses
    the authoritative `.kicad_pcb` footprint `model` entries instead.
    """
    rows: list[dict[str, Any]] = []
    for fp in pcb_footprints(project.pcb_path):
        ref = footprint_reference(fp)
        models = []
        for model in children(fp, "model"):
            if len(model) < 2 or not isinstance(model[1], str):
                continue
            raw = model[1]
            candidates = _candidate_paths(raw, project, ref)
            existing = next((path for path in candidates if path.exists()), None)
            models.append({
                "path": raw,
                "resolved": str(existing or candidates[0]),
                "exists": existing is not None,
            })
        rows.append({
            "ref": ref,
            "models": models,
            "missing": len(models) == 0 or any(not model["exists"] for model in models),
        })
    return rows
