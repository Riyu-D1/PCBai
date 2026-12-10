"""Fabrication export orchestration through external kicad-cli."""

from __future__ import annotations

import zipfile
from pathlib import Path

from pcbai_core.fab.release import jlc_plot_layer
from pcbai_core.kicad.cli import KiCadCli


def export_fabrication_files(
    pcb_path: str | Path, output_dir: str | Path, cli: KiCadCli | None = None
) -> dict[str, Path]:
    """Export gerbers and drill files using KiCad as an external process."""
    cli = cli or KiCadCli.discover()
    pcb = Path(pcb_path)
    out = Path(output_dir)
    gerber_dir = out / "gerbers"
    drill_dir = out / "drill"
    cli.export_gerbers(pcb, gerber_dir)
    cli.export_drill(pcb, drill_dir)
    zip_path = out / f"{pcb.stem}-gerbers.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(gerber_dir.rglob("*")):
            if file.is_file() and jlc_plot_layer(file.name) is not None:
                zf.write(file, file.name)
        for file in sorted(drill_dir.rglob("*")):
            if file.is_file() and file.suffix.lower() in {".drl", ".xln", ".nc"}:
                zf.write(file, file.name)
    return {"gerber_dir": gerber_dir, "drill_dir": drill_dir, "zip": zip_path}
