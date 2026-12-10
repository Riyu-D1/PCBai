"""Pin-1 visual-check artifacts for polarized components.

For every polarized or IC component, generate a standalone SVG crop of the
footprint's pad geometry — parsed directly from the project's .kicad_pcb file,
so the artifact reflects what is actually on the board — with pad 1 clearly
marked. A human compares these crops against the JLCPCB assembly preview (or
the LCSC footprint image) before ordering. These artifacts are a review aid,
not a verification: the gate still requires human sign-off.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict
from xml.sax.saxutils import escape

from pcbai_core.kicad.project import (
    footprint_reference,
    pcb_footprints,
    position,
)
from pcbai_core.kicad.sexpr import Node, children, first_child
from pcbai_core.models import BomLine, DesignGraph

_PAD_MM_TO_PX = 12.0  # scale for the crop rendering
_MARGIN_MM = 1.5


class PadGeometry(TypedDict):
    number: str
    x: float
    y: float
    rotation: float
    width: float
    height: float
    shape: str
    drill: float


class Pin1IndexEntry(TypedDict):
    ref: str
    value: str
    footprint: str
    lcsc: str | None
    svg: str
    rotation_correction_deg: float | None
    correction_status: str
    pad_count: int


class Pin1Artifacts(TypedDict):
    output_dir: Path
    svgs: list[str]
    refs: list[str]
    skipped: list[str]


def _float(value: object) -> float:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return 0.0


def footprint_pads(footprint_node: list[Node]) -> list[PadGeometry]:
    """Extract pad number, relative position, and size from a footprint node."""
    pads: list[PadGeometry] = []
    for pad in children(footprint_node, "pad"):
        number = str(pad[1]) if len(pad) > 1 else "?"
        x, y, rot = position(pad)
        size = first_child(pad, "size")
        sx = _float(size[1]) if size is not None and len(size) >= 2 else 1.0
        sy = _float(size[2]) if size is not None and len(size) >= 3 else sx
        shape = str(pad[3]) if len(pad) > 3 else "rect"
        drill = first_child(pad, "drill")
        d = _float(drill[1]) if drill is not None and len(drill) >= 2 else 0.0
        pads.append(
            {
                "number": number,
                "x": x,
                "y": y,
                "rotation": rot,
                "width": max(sx, 0.05),
                "height": max(sy, 0.05),
                "shape": shape,
                "drill": d,
            }
        )
    return pads


def render_pin1_svg(
    ref: str,
    value: str,
    footprint: str,
    pads: list[PadGeometry],
    rotation_correction_deg: float | None = None,
    correction_status: str = "none",
    lcsc: str | None = None,
) -> str:
    """Render a standalone SVG crop of one footprint with pad 1 highlighted."""
    if not pads:
        return ""
    xs = [p["x"] for p in pads]
    ys = [p["y"] for p in pads]
    ws = [p["width"] / 2 for p in pads]
    hs = [p["height"] / 2 for p in pads]
    min_x = min(x - w for x, w in zip(xs, ws, strict=True)) - _MARGIN_MM
    max_x = max(x + w for x, w in zip(xs, ws, strict=True)) + _MARGIN_MM
    min_y = min(y - h for y, h in zip(ys, hs, strict=True)) - _MARGIN_MM - 1.5
    max_y = max(y + h for y, h in zip(ys, hs, strict=True)) + _MARGIN_MM + 2.5
    width_mm = max_x - min_x
    height_mm = max_y - min_y
    title = f"{ref} {value} — {footprint}"
    if correction_status == "verified":
        correction = f"rotation correction {rotation_correction_deg:+.0f}° — human verified"
    elif correction_status == "community":
        correction = f"rotation correction {rotation_correction_deg:+.0f}° — community, UNVERIFIED"
    else:
        correction = "NO rotation correction on file — verify orientation visually"
    correction_width = (len("red = pad/pin 1. ") + len(correction)) * 7 + 12
    title_width = len(title) * 8 + 12
    width_px = max(width_mm * _PAD_MM_TO_PX, 120, title_width, correction_width)
    height_px = max(height_mm * _PAD_MM_TO_PX, 150)

    def px(mm_x: float) -> float:
        return (mm_x - min_x) / width_mm * width_px

    def py(mm_y: float) -> float:
        # KiCad y grows downward in board coordinates; keep the same orientation
        # so the crop matches what the JLCPCB preview shows.
        return (mm_y - min_y) / height_mm * height_px

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px:.0f}" height="{height_px:.0f}" '
        f'viewBox="0 0 {width_px:.0f} {height_px:.0f}">',
        '<rect width="100%" height="100%" fill="#1a1a2e"/>',
        f'<text x="6" y="14" fill="#ffffff" font-family="monospace" font-size="12">'
        f"{escape(title)}</text>",
    ]
    if lcsc:
        parts.append(
            f'<text x="6" y="28" fill="#9ab" font-family="monospace" font-size="10">'
            f"LCSC {escape(lcsc)}</text>"
        )
    for pad in sorted(pads, key=lambda p: (len(p["number"]), p["number"])):
        is_one = pad["number"] == "1"
        cx, cy = px(pad["x"]), py(pad["y"])
        w = pad["width"] / width_mm * width_px
        h = pad["height"] / height_mm * height_px
        fill = "#ff4444" if is_one else "#c8a040"
        if "circle" in pad["shape"] or "oval" in pad["shape"]:
            parts.append(
                f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{w / 2:.1f}" ry="{h / 2:.1f}" fill="{fill}"/>'
            )
        else:
            parts.append(
                f'<rect x="{cx - w / 2:.1f}" y="{cy - h / 2:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'fill="{fill}" transform="rotate({-pad["rotation"]:.0f} {cx:.1f} {cy:.1f})"/>'
            )
        parts.append(
            f'<text x="{cx:.1f}" y="{cy + 3:.1f}" fill="#000" font-family="monospace" '
            f'font-size="8" text-anchor="middle">{escape(str(pad["number"]))}</text>'
        )
    label_y = height_px - 8
    parts.append(
        f'<text x="6" y="{label_y:.0f}" fill="#ffdd57" font-family="monospace" font-size="10">'
        f"red = pad/pin 1. {correction}</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts)


def generate_pin1_artifacts(
    graph: DesignGraph,
    pcb_path: str | Path,
    bom: list[BomLine],
    output_dir: str | Path,
    rotation_corrections: dict[str, float] | None = None,
    rotation_states: dict[str, str] | None = None,
) -> Pin1Artifacts:
    """Generate per-component pin-1 SVG crops plus an index.

    Returns the output directory, the list of generated SVG files, and the refs
    covered. Components without pads on the PCB are reported as skipped rather
    than silently dropped.
    """
    from pcbai_core.validators.orderability import is_polarized

    corrections = rotation_corrections or {}
    states = rotation_states or {}
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for stale in out.glob("pin1-*.svg"):
        stale.unlink()

    fp_nodes: dict[str, list[Node]] = {}
    try:
        for fp in pcb_footprints(Path(pcb_path)):
            fp_nodes[footprint_reference(fp)] = fp
    except Exception:
        fp_nodes = {}

    polarized_lines = [line for line in bom if is_polarized(line)]
    generated: list[str] = []
    skipped: list[str] = []
    index_entries: list[Pin1IndexEntry] = []

    for line in polarized_lines:
        for ref in line.designators:
            node = fp_nodes.get(ref)
            pads = footprint_pads(node) if node is not None else []
            if not pads:
                skipped.append(ref)
                continue
            svg = render_pin1_svg(
                ref,
                line.value,
                line.footprint,
                pads,
                rotation_correction_deg=corrections.get(ref),
                correction_status=states.get(ref, "community" if ref in corrections else "none"),
                lcsc=line.lcsc,
            )
            if not svg:
                skipped.append(ref)
                continue
            filename = f"pin1-{ref}.svg"
            (out / filename).write_text(svg, encoding="utf-8")
            generated.append(filename)
            index_entries.append(
                {
                    "ref": ref,
                    "value": line.value,
                    "footprint": line.footprint,
                    "lcsc": line.lcsc,
                    "svg": filename,
                    "rotation_correction_deg": corrections.get(ref),
                    "correction_status": states.get(ref, "community" if ref in corrections else "none"),
                    "pad_count": len(pads),
                }
            )

    index = {
        "purpose": (
            "human visual verification of pin-1/orientation for polarized parts "
            "against the JLCPCB assembly preview before ordering"
        ),
        "warning": "review aid only — not a verification; the gate still requires human sign-off",
        "parts": index_entries,
        "skipped_no_pads": sorted(skipped),
    }
    (out / "pin1-index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")

    warning = str(index["warning"])
    lines = ["# Pin-1 visual check", "", warning, ""]
    for entry in index_entries:
        correction = entry["rotation_correction_deg"]
        state = entry["correction_status"]
        corr_text = f"{correction:+.0f}° ({state}{' (unverified)' if state == 'community' else ''})" if correction is not None else "none on file"
        lines.append(
            f"- **{entry['ref']}** ({entry['value']}, {entry['footprint']}"
            + (f", LCSC {entry['lcsc']}" if entry["lcsc"] else "")
            + f") — rotation correction: {corr_text} — [{entry['svg']}]({entry['svg']})"
        )
    if skipped:
        lines.append("")
        lines.append(f"Skipped (no pad geometry found on PCB): {', '.join(sorted(skipped))}")
    (out / "pin1-check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "output_dir": out,
        "svgs": generated,
        "refs": [e["ref"] for e in index_entries],
        "skipped": sorted(skipped),
    }
