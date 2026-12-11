"""Release package assembly and SHA-256 manifest."""

from __future__ import annotations

import csv
import hashlib
import html
import json
import re
import shutil
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

import mistune

from pcbai_core.kicad.cli import KiCadCli
from pcbai_core.models import GateReport


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(files: Sequence[str | Path], output: str | Path) -> Path:
    entries = []
    for item in sorted((Path(x) for x in files), key=lambda p: str(p)):
        entries.append(
            {"path": item.name, "sha256": sha256_file(item), "bytes": item.stat().st_size}
        )
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"files": entries}, indent=2, sort_keys=True), encoding="utf-8")
    return out


class ReleasePackage(TypedDict):
    package_dir: Path
    manifest: Path
    zip: Path
    files: list[Path]


def build_release_package(
    artifacts: Sequence[str | Path], output_dir: str | Path, name: str = "release"
) -> ReleasePackage:
    out = Path(output_dir)
    package = out / name
    package.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for src_raw in artifacts:
        src = Path(src_raw)
        dest = package / src.name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        copied.append(dest)
    manifest = write_manifest(copied, out / f"{name}-manifest.json")
    zip_path = out / f"{name}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file in copied:
            zf.write(file, file.relative_to(package))
        zf.write(manifest, manifest.name)
    return {"package_dir": package, "manifest": manifest, "zip": zip_path, "files": copied}


def _md_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _reported_part_date(report: GateReport) -> str:
    dates = set()
    for line in report.bom:
        if line.part is None:
            continue
        source = line.part.source
        day = source.snapshot_date or source.fetched_at.date().isoformat()
        kind = "snapshot" if source.snapshot_date else "fetch"
        dates.add(f"{day} {kind} ({source.provider})")
    if not dates:
        return "no supplier rows fitted"
    if len(dates) == 1:
        return next(iter(dates))
    return "mixed dates: " + "; ".join(sorted(dates)[:3]) + ("…" if len(dates) > 3 else "")


def render_gate_report_md(report: GateReport) -> str:
    """Render a GateReport as a printable human-readable Markdown summary."""
    blockers = report.blocking
    basic = sum(1 for line in report.bom if line.part and line.part.library_type.value == "Basic")
    preferred = sum(1 for line in report.bom if line.part and line.part.library_type.value == "Preferred")
    extended = sum(1 for line in report.bom if line.part and line.part.library_type.value == "Extended")
    unknown = len(report.bom) - basic - preferred - extended
    orientation_counts = {
        state: sum(1 for check in report.orientation_checks if check.correction_status == state)
        for state in ("verified", "community", "none")
    }
    required_multiple = report.boards * (1 + report.margin)

    lines = [
        f"# Gate report — {report.project}",
        "",
        f"Generated: {report.generated_at.isoformat()}",
        "",
        "## Ordering readiness",
        "",
        f"- status: **{report.status.value}**",
        f"- blocking findings: {len(blockers)}",
        f"- ERC: {report.erc.errors} errors, {report.erc.warnings} warnings",
        f"- DRC: {report.drc.errors} errors, {report.drc.warnings} warnings; unrouted items: {report.routing.unrouted_items}",
        f"- schematic/PCB parity: {report.parity.errors} errors, {report.parity.warnings} warnings",
        "- human sign-off: required before ordering; PCBai never treats this report as fab acceptance",
        "",
    ]
    if report.kicad_version:
        lines.append(f"KiCad version: {report.kicad_version}")
        lines.append("")
    lines += [
        "## Parts",
        "",
        f"- supplier data date: {_reported_part_date(report)}",
        f"- library mix: {basic} Basic, {preferred} Preferred, {extended} Extended, {unknown} unknown/unfitted",
        f"- quantity basis: {report.boards} boards with {report.margin:.0%} stock margin ({required_multiple:.2f}× one-board quantity)",
        "- fixture/snapshot rows are provenance-labelled cached data, not live supplier stock",
        "",
        "| designators | value | footprint | LCSC | type | required | stock | status | notes |",
        "|---|---|---|---|---|---:|---:|---|---|",
    ]
    for line in report.bom:
        refs = ", ".join(line.designators[:8]) + ("…" if len(line.designators) > 8 else "")
        part = line.part
        required = int(line.qty * required_multiple + 0.999)
        notes = "; ".join(line.fit.notes[:2])
        lines.append(
            f"| {_md_cell(refs)} | {_md_cell(line.value)} | {_md_cell(line.footprint)} | {_md_cell(line.lcsc or '—')} | "
            f"{_md_cell(part.library_type.value if part else '—')} | {required} | {_md_cell(part.stock if part and part.stock is not None else '—')} | "
            f"{line.fit.status.value} | {_md_cell(notes)} |"
        )
    lines += ["", "### Alternatives for problem lines", ""]
    alternative_rows = [line for line in report.bom if line.alternatives]
    if alternative_rows:
        lines += [
            "| line | alternative | MPN | type | stock | source date |",
            "|---|---|---|---|---:|---|",
        ]
        for line in alternative_rows:
            refs = ",".join(line.designators[:4])
            for alt in line.alternatives:
                alt_date = alt.source.snapshot_date or alt.source.fetched_at.date().isoformat()
                lines.append(
                    f"| {_md_cell(refs)} | {_md_cell(alt.lcsc)} | {_md_cell(alt.mpn)} | {_md_cell(alt.library_type.value)} | "
                    f"{_md_cell(alt.stock if alt.stock is not None else '—')} | {_md_cell(alt_date)} |"
                )
    else:
        lines.append("No fitted alternatives recorded. Unfitted lines still require a human or agent part-selection decision.")

    lines += [
        "",
        "## Orientation",
        "",
        f"- corrections: {orientation_counts['verified']} verified, {orientation_counts['community']} community, {orientation_counts['none']} none",
        "- visual-check cards are linked only for parts that still require human orientation review",
        "",
    ]
    if report.orientation_checks:
        lines += [
            "| designators | footprint | correction | status | source | visual card |",
            "|---|---|---:|---|---|---|",
        ]
        for check in report.orientation_checks:
            refs = ", ".join(check.designators[:8]) + ("…" if len(check.designators) > 8 else "")
            correction = "—" if check.correction_degrees is None else f"{check.correction_degrees:g}°"
            source = check.source or "—"
            cards = []
            if check.visual_check_required:
                cards = [f"[{ref}](pin1/pin1-{ref}.svg)" for ref in check.designators[:8]]
            lines.append(
                f"| {_md_cell(refs)} | {_md_cell(check.footprint)} | {correction} | {_md_cell(check.correction_status)} | "
                f"{_md_cell(source)} | {_md_cell(' '.join(cards) or 'not required')} |"
            )
    else:
        lines.append("No polarized or rotation-sensitive parts were detected.")

    lines += [
        "",
        "## Layout metrics",
        "",
        f"- vias: {report.routing.vias}",
        f"- track segments: {report.routing.segments}",
        f"- track length: {report.routing.track_length_mm:.2f} mm",
        f"- longest net: {report.routing.longest_net or '—'} ({report.routing.longest_net_length_mm:.2f} mm)",
        f"- nets on both copper layers: {report.routing.nets_on_both_layers}",
        "",
        "## DFM",
        "",
    ]
    if report.dfm:
        for finding in report.dfm:
            lines.append(f"- **{finding.rule}** ({finding.severity.value}): {finding.message}")
    else:
        lines.append("No DFM findings.")

    lines += [
        "",
        "## Cost estimate",
        "",
    ]
    if report.estimated_parts_cost is not None:
        lines += [
            f"- parts only, {report.estimated_parts_cost.qty} boards: ${report.estimated_parts_cost.usd}",
            f"- source: {report.estimated_parts_cost.source}",
            "- PCB fabrication and assembly fees are not estimated: no documented source is wired in.",
        ]
    else:
        lines.append("Not estimated: at least one fitted part has no price tiers in the provider data.")

    lines += [
        "",
        "## Artifacts",
        "",
        "| artifact | path |",
        "|---|---|",
        f"| Gerbers zip | {_md_cell(report.artifacts.gerbers_zip or 'not generated')} |",
        f"| BOM.csv | {_md_cell(report.artifacts.bom_csv or 'not generated')} |",
        f"| CPL.csv | {_md_cell(report.artifacts.cpl_csv or 'not generated')} |",
        f"| manifest | {_md_cell(report.artifacts.manifest or 'not generated')} |",
        "",
        "## Sign-off",
        "",
    ]
    if report.status.value == "signed_off":
        lines.append("A human sign-off is recorded. Re-run the gate after any source-file change; stale sign-off is invalidated by PCBai.")
    else:
        lines.append('Not signed. After reviewing this report, the JLCPCB preview, and the pin-1 cards, a human may run `pcbai gate sign <project> --name "Human Name"`.')
    if blockers:
        lines += ["", "### Blocking findings", ""]
        for finding in blockers:
            lines.append(f"- **{finding.rule}** ({finding.severity.value}): {finding.message}")

    lines += [
        "",
        "---",
        "This report is a draft ordering aid. It is not evidence that a board was ordered, accepted by a fab, assembled, powered, or working.",
    ]
    return "\n".join(lines) + "\n"


class GateReportHTMLRenderer(mistune.HTMLRenderer):
    """HTML renderer for generated reports; Markdown images are never embedded."""

    def image(self, text: str, url: str, title: str | None = None) -> str:
        return html.escape(text)


def standalone_pin1_link_prefix(report: GateReport) -> str:
    """Return a file URI prefix for pin1 cards when exporting outside the release directory."""
    if report.artifacts.gerbers_zip:
        pin1_dir = Path(report.artifacts.gerbers_zip).parent / "pin1"
        if pin1_dir.exists():
            return pin1_dir.resolve().as_uri() + "/"
    return "pin1/"


def render_gate_report_html(report: GateReport, pin1_link_prefix: str = "pin1/") -> str:
    """Render a self-contained printable HTML gate report without kicad-cli."""
    markdown = render_gate_report_md(report)
    if pin1_link_prefix != "pin1/":
        markdown = markdown.replace("](pin1/", f"]({pin1_link_prefix}")
    renderer = GateReportHTMLRenderer(escape=True, allow_harmful_protocols=["file"])
    markdown_html = mistune.create_markdown(renderer=renderer, plugins=["table"])(markdown)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Gate report — {html.escape(report.project)}</title>
<style>
  @page {{ margin: 14mm; }}
  body {{ margin: 32px auto; max-width: 980px; padding: 0 20px; color: #17202a; font: 14px/1.45 system-ui, sans-serif; }}
  h1 {{ font-size: 26px; }} h2 {{ margin-top: 28px; border-bottom: 1px solid #d5dbdb; padding-bottom: 4px; font-size: 19px; }} h3 {{ font-size: 16px; }}
  table {{ border-collapse: collapse; width: 100%; margin: 10px 0 16px; font-size: 12px; }} th, td {{ border: 1px solid #aeb6bf; padding: 4px 6px; text-align: left; vertical-align: top; }} th {{ background: #f2f4f4; }}
  code {{ font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.92em; }} a {{ color: #1b618c; }}
  .print-note {{ border: 1px solid #aeb6bf; border-radius: 6px; padding: 10px 12px; margin-bottom: 18px; background: #f7f9f9; }}
  @media print {{ body {{ margin: 0; max-width: none; padding: 0; font-size: 10.5px; }} .print-note {{ display: none; }} table {{ font-size: 8.5px; }} h1 {{ font-size: 20px; }} h2 {{ font-size: 15px; break-after: avoid; }} tr {{ break-inside: avoid; }} }}
</style>
</head>
<body>
<div class="print-note">Use the browser print command and choose “Save as PDF”. Print controls are hidden in the exported PDF.</div>
{markdown_html}
</body>
</html>
"""


_STANDARD_JLC_LAYERS = ("F_Cu", "B_Cu", "F_Mask", "B_Mask", "F_Silkscreen", "B_Silkscreen", "Edge_Cuts")
_OPTIONAL_JLC_LAYERS = ("F_Paste", "B_Paste")
_DRILL_EXTENSIONS = {".drl", ".xln", ".nc"}
_BOM_HEADER = ["Comment", "Designator", "Footprint", "LCSC Part #"]
_CPL_HEADER = ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]
_MAX_INNER_COPPER_LAYER = 64


def _normalized_gerber_name(name: str) -> str:
    return Path(name).stem.upper().replace("-", "_").replace(".", "_")


def jlc_plot_layer(name: str) -> str | None:
    """Map a Gerber filename to the JLC-relevant KiCad copper/overlay layer."""
    normalized = _normalized_gerber_name(name)
    for layer in (*_STANDARD_JLC_LAYERS, *_OPTIONAL_JLC_LAYERS):
        if normalized.endswith("_" + layer.upper()) or normalized == layer.upper():
            return layer
    inner = re.search(r"(?:^|_)IN(\d+)_CU$", normalized)
    if inner:
        return f"In{inner.group(1)}_Cu"
    return None


def validate_jlc_gerber_zip(zip_path: str | Path) -> dict[str, object]:
    """Validate that a fabrication zip contains only the files JLCPCB's order form expects."""
    path = Path(zip_path)
    errors: list[str] = []
    files: list[str] = []
    stray: list[str] = []
    layers: set[str] = set()
    layer_files: dict[str, list[str]] = {}
    drills: list[str] = []
    if not path.exists():
        return {"ok": False, "zip": path, "errors": [f"zip does not exist: {path}"], "files": [], "layers": [], "drill_files": [], "stray_files": []}
    try:
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                name = info.filename.replace("\\", "/")
                files.append(name)
                if "/" in name:
                    stray.append(f"{name} (not at zip root)")
                    continue
                suffix = Path(name).suffix.lower()
                if suffix in _DRILL_EXTENSIONS:
                    drills.append(name)
                    continue
                layer = jlc_plot_layer(name)
                if layer is not None:
                    layers.add(layer)
                    layer_files.setdefault(layer, []).append(name)
                else:
                    stray.append(name)
    except zipfile.BadZipFile:
        return {"ok": False, "zip": path, "errors": [f"not a valid zip file: {path}"], "files": files, "layers": [], "drill_files": drills, "stray_files": stray}

    for layer in sorted(layer_files):
        if len(layer_files[layer]) > 1:
            errors.append(f"duplicate Gerber plots for layer {layer}: " + ", ".join(sorted(layer_files[layer])))
    missing = [layer for layer in _STANDARD_JLC_LAYERS if layer not in layers]
    if missing:
        errors.append("missing required Gerber layers: " + ", ".join(missing))
    inner_numbers = sorted(int(layer[2:-3]) for layer in layers if layer.startswith("In") and layer.endswith("_Cu"))
    if inner_numbers and inner_numbers[-1] > _MAX_INNER_COPPER_LAYER:
        errors.append(f"inner copper layer numbers must not exceed {_MAX_INNER_COPPER_LAYER}")
    else:
        for expected in range(1, (inner_numbers[-1] if inner_numbers else 0) + 1):
            if expected not in inner_numbers:
                errors.append(f"missing inner copper layer In{expected}_Cu")
    if not drills:
        errors.append("missing Excellon drill file")
    if stray:
        errors.append("stray files in upload zip: " + ", ".join(sorted(stray)))
    if len(files) != len(set(files)):
        errors.append("duplicate files in upload zip")
    return {
        "ok": not errors,
        "zip": path,
        "errors": errors,
        "files": sorted(files),
        "layers": sorted(layers),
        "drill_files": sorted(drills),
        "stray_files": sorted(stray),
    }


def _validate_csv_header(path: Path, expected: list[str], label: str) -> list[str]:
    if not path.exists():
        return [f"missing {label}: {path.name}"]
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            header = next(csv.reader(fh), [])
    except (OSError, UnicodeError, csv.Error) as exc:
        return [f"cannot read {label}: {exc}"]
    if header != expected:
        return [f"{label} header must be exactly {expected!r}, got {header!r}"]
    return []


def validate_jlc_release(path: str | Path) -> dict[str, object]:
    """Validate the exact trio uploaded to JLCPCB: gerber zip, BOM.csv, and CPL.csv."""
    root = Path(path)
    errors: list[str] = []
    if root.is_dir():
        zips = sorted(root.glob("*.zip"))
        if len(zips) != 1:
            errors.append(f"expected exactly one gerber zip in {root}, found {len(zips)}")
            zip_path = zips[0] if zips else None
        else:
            zip_path = zips[0]
        directory = root
    else:
        zip_path = root
        directory = root.parent
    zip_result: dict[str, object] = {"ok": False, "errors": ["no zip selected"], "files": [], "layers": [], "drill_files": [], "stray_files": []}
    if zip_path is not None:
        zip_result = validate_jlc_gerber_zip(zip_path)
        errors.extend(zip_result["errors"])  # type: ignore[arg-type]
    errors.extend(_validate_csv_header(directory / "BOM.csv", _BOM_HEADER, "BOM.csv"))
    errors.extend(_validate_csv_header(directory / "CPL.csv", _CPL_HEADER, "CPL.csv"))
    return {
        "ok": not errors,
        "path": root,
        "zip": zip_path,
        "bom_csv": directory / "BOM.csv",
        "cpl_csv": directory / "CPL.csv",
        "errors": errors,
        "zip_check": zip_result,
    }


class OrderRelease(TypedDict):
    dir: Path
    manifest: Path
    files: list[Path]
    exported: dict[str, str]
    notes: list[str]


def build_order_release(
    order_root: str | Path,
    version: str,
    gerbers_zip: str | Path | None,
    bom_csv: str | Path | None,
    cpl_csv: str | Path | None,
    gate_report: GateReport,
    pcb_path: str | Path | None = None,
    cli: KiCadCli | None = None,
    pin1_dir: str | Path | None = None,
) -> OrderRelease:
    """Assemble the versioned order release package.

    Produces ``<order_root>/<version>/`` containing (when available) the gerbers
    zip, BOM.csv, CPL.csv, gate-report.json/md, pin-1 visual-check artifacts,
    preview-top.png / preview-bottom.png renders, and board.glb, plus a
    manifest.json with the sha256 of every file. Previews and the GLB are only
    produced when kicad-cli successfully exports them — their absence is
    recorded in the result rather than faked.
    """
    out = Path(order_root) / str(version)
    out.mkdir(parents=True, exist_ok=True)

    files: list[Path] = []
    notes: list[str] = []

    def _copy(src: str | Path | None, dest_name: str | None = None) -> None:
        if src is None:
            return
        srcp = Path(src)
        if not srcp.exists():
            notes.append(f"missing input artifact: {srcp}")
            return
        dest = out / (dest_name or srcp.name)
        if srcp.resolve() != dest.resolve():
            shutil.copy2(srcp, dest)
        files.append(dest)

    _copy(gerbers_zip)
    _copy(bom_csv, "BOM.csv")
    _copy(cpl_csv, "CPL.csv")

    report_json = out / "gate-report.json"
    report_json.write_text(gate_report.model_dump_json(indent=2), encoding="utf-8")
    files.append(report_json)
    report_md = out / "gate-report.md"
    report_md.write_text(render_gate_report_md(gate_report), encoding="utf-8")
    files.append(report_md)
    report_html = out / "gate-report.html"
    report_html.write_text(render_gate_report_html(gate_report), encoding="utf-8")
    files.append(report_html)

    if pin1_dir is not None and Path(pin1_dir).exists():
        pin1_out = out / "pin1"
        if pin1_out.resolve() != Path(pin1_dir).resolve():
            if pin1_out.exists():
                shutil.rmtree(pin1_out)
            shutil.copytree(pin1_dir, pin1_out)
        for item in sorted(pin1_out.rglob("*")):
            if item.is_file():
                files.append(item)

    exported: dict[str, str] = {}
    if pcb_path is not None and cli is not None:
        for side in ("top", "bottom"):
            preview = out / f"preview-{side}.png"
            try:
                proc = cli.render(Path(pcb_path), preview, side=side)
                if preview.exists():
                    files.append(preview)
                    exported[f"preview_{side}"] = str(preview)
                else:
                    notes.append(
                        f"kicad-cli pcb render ({side}) wrote no file: "
                        f"{proc.stderr.strip() or proc.stdout.strip()}"
                    )
            except Exception as exc:  # render is optional; record, never fake
                notes.append(f"preview-{side}.png unavailable: {exc}")
        glb = out / "board.glb"
        try:
            cli.export_glb(Path(pcb_path), glb)
            if glb.exists():
                files.append(glb)
                exported["board_glb"] = str(glb)
        except Exception as exc:
            notes.append(f"board.glb unavailable: {exc}")
    else:
        notes.append("previews and board.glb not requested (no pcb path / kicad-cli)")

    git_sha = None
    try:
        import subprocess

        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(Path(order_root)),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            git_sha = proc.stdout.strip()
    except Exception:
        pass

    entries = []
    for item in sorted(files, key=lambda p: str(p)):
        entries.append(
            {
                "path": str(item.relative_to(out)),
                "sha256": sha256_file(item),
                "bytes": item.stat().st_size,
            }
        )
    import datetime as _dt

    manifest = {
        "version": str(version),
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "git_sha": git_sha,
        "files": entries,
        "notes": notes,
    }
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "dir": out,
        "manifest": manifest_path,
        "files": files,
        "exported": exported,
        "notes": notes,
    }
