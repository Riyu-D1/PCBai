"""JLCPCB BOM/CPL writers."""

from __future__ import annotations

import csv
from collections.abc import Iterator
from pathlib import Path

from pcbai_core.models import BomLine, FitStatus, Placement

BOM_HEADER = ["Comment", "Designator", "Footprint", "LCSC Part #"]
CPL_HEADER = ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]


def write_jlc_bom(
    lines: list[BomLine], output: str | Path, max_refs_per_row: int = 200
) -> list[Path]:
    """Write JLC BOM CSV, splitting rows with more than 200 designators."""
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    written = [out]
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(BOM_HEADER)
        for line in lines:
            if line.fit.status == FitStatus.dnp:
                continue
            refs = sorted(line.designators, key=_ref_key)
            for chunk in _chunks(refs, max_refs_per_row):
                writer.writerow(
                    [
                        line.value,
                        ",".join(chunk),
                        line.footprint,
                        line.lcsc or (line.part.lcsc if line.part else ""),
                    ]
                )
    return written


def write_jlc_cpl(
    placements: list[Placement],
    output: str | Path,
    rotation_corrections: dict[str, float] | None = None,
) -> Path:
    """Write centroid/position CSV with deterministic rotation correction.

    ``rotation_corrections`` maps designator to additive degrees. Corrected
    rotation is normalized into [0, 360). X/Y are centroid coordinates in mm.
    """
    corrections = rotation_corrections or {}
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(CPL_HEADER)
        for p in sorted(placements, key=lambda item: _ref_key(item.ref)):
            x, y = p.pads_centroid or (p.x_mm, p.y_mm)
            rotation = (p.rotation_deg + corrections.get(p.ref, 0.0)) % 360.0
            writer.writerow(
                [p.ref, f"{x:.3f}", f"{y:.3f}", p.side, f"{rotation:.1f}".rstrip("0").rstrip(".")]
            )
    return out


def parse_kicad_pos_csv(path: str | Path) -> list[Placement]:
    """Parse kicad-cli position CSV exports without treating them as truth beyond placement."""
    rows: list[Placement] = []
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            ref = row.get("Ref") or row.get("Designator") or row.get("Reference") or ""
            if not ref:
                continue
            try:
                x = float(row.get("PosX") or row.get("Mid X") or row.get("X") or 0)
                y = float(row.get("PosY") or row.get("Mid Y") or row.get("Y") or 0)
                rot = float(row.get("Rot") or row.get("Rotation") or 0)
            except ValueError:
                continue
            side_raw = (row.get("Side") or row.get("Layer") or "top").lower()
            rows.append(
                Placement(
                    ref=ref,
                    x_mm=x,
                    y_mm=y,
                    rotation_deg=rot,
                    side="Bottom" if side_raw.startswith("bot") else "Top",
                )
            )
    return rows


def _chunks(items: list[str], n: int) -> Iterator[list[str]]:
    for index in range(0, len(items), n):
        yield items[index : index + n]


def _ref_key(ref: str) -> tuple[str, int, str]:
    prefix = "".join(c for c in ref if c.isalpha())
    digits = "".join(c for c in ref if c.isdigit())
    return prefix, int(digits or 0), ref
