"""Fabrication export orchestration through external kicad-cli."""

from __future__ import annotations

import zipfile
from pathlib import Path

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
        for folder in (gerber_dir, drill_dir):
            for file in sorted(folder.rglob("*")):
                if file.is_file():
                    zf.write(file, file.relative_to(out))
    return {"gerber_dir": gerber_dir, "drill_dir": drill_dir, "zip": zip_path}
