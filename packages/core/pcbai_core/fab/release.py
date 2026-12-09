"""Release package assembly and SHA-256 manifest."""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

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


def render_gate_report_md(report: GateReport) -> str:
    """Render a GateReport as a human-readable Markdown summary."""
    lines = [
        f"# Gate report — {report.project}",
        "",
        f"- generated: {report.generated_at.isoformat()}",
        f"- status: **{report.status.value}**",
    ]
    if report.kicad_version:
        lines.append(f"- kicad version: {report.kicad_version}")
    lines += [
        "",
        "## Checks",
        "",
        f"- ERC: {report.erc.errors} errors, {report.erc.warnings} warnings",
        f"- DRC: {report.drc.errors} errors, {report.drc.warnings} warnings",
        f"- parity: {report.parity.errors} errors, {report.parity.warnings} warnings",
        f"- DFM findings: {len(report.dfm)}",
        "",
        "## BOM fit",
        "",
        "| line | designators | value | footprint | LCSC | status | notes |",
        "|---|---|---|---|---|---|---|",
    ]
    for line in report.bom:
        refs = ", ".join(line.designators[:6]) + ("…" if len(line.designators) > 6 else "")
        lcsc = line.lcsc or (line.part.lcsc if line.part else "—")
        notes = "; ".join(line.fit.notes[:2]).replace("|", "\\|")
        lines.append(
            f"| {len(line.designators)} | {refs} | {line.value} | {line.footprint} | "
            f"{lcsc} | {line.fit.status.value} | {notes} |"
        )
    if report.unfitted:
        lines += ["", "## Unfitted lines", ""]
        for line in report.unfitted:
            lines.append(
                f"- {', '.join(line.designators[:6])} ({line.value}): {line.fit.status.value} — "
                + "; ".join(line.fit.notes[:2])
            )
    if report.estimated_parts_cost is not None:
        lines += [
            "",
            "## Cost estimate",
            "",
            f"- parts only, {report.estimated_parts_cost.qty} boards: "
            f"${report.estimated_parts_cost.usd}",
            f"- source: {report.estimated_parts_cost.source}",
            "- PCB fab and assembly fees are not estimated: no documented source is wired in.",
        ]
    else:
        lines += [
            "",
            "## Cost estimate",
            "",
            "Not estimated: at least one fitted part has no price tiers in the provider data.",
        ]
    lines += [
        "",
        "## Blocking findings",
        "",
    ]
    if report.blocking:
        for finding in report.blocking:
            lines.append(f"- **{finding.rule}** ({finding.severity.value}): {finding.message}")
    else:
        lines.append("None.")
    lines += [
        "",
        "---",
        "This report is a draft. A human must review it and the pin-1 visual-check "
        "artifacts before ordering.",
    ]
    return "\n".join(lines) + "\n"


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
