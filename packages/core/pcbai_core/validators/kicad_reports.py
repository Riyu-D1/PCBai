"""Adapters turning kicad-cli ERC/DRC JSON reports into PCBai Findings."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from ..kicad.cli import KiCadCli, read_json_report
from ..models import Confidence, Evidence, Finding, Location, Severity

_ERROR_SEVERITIES = {"error", "fatal"}
_WARNING_SEVERITIES = {"warning"}


def _severity(raw: str) -> Severity:
    raw = (raw or "").lower()
    if raw in _ERROR_SEVERITIES:
        return Severity.error
    if raw in _WARNING_SEVERITIES:
        return Severity.warning
    return Severity.info


def _location(item: dict[str, Any]) -> Location:
    pos = item.get("pos") or {}
    return Location(
        ref=item.get("reference") or item.get("ref"),
        net=item.get("net"),
        x=pos.get("x") if isinstance(pos, dict) else None,
        y=pos.get("y") if isinstance(pos, dict) else None,
        layer=item.get("layer"),
    )


def adapt_kicad_report(data: dict[str, Any], source: str) -> list[Finding]:
    """Adapt one kicad-cli JSON report dict to findings.

    KiCad 9/10 report shape: top-level ``violations`` list, each with
    ``severity``, ``type``, ``description`` and ``items`` entries carrying
    positions. We accept both the nested shape and a flat fallback.
    """
    findings: list[Finding] = []
    violations: list[dict[str, Any]] = []
    top_level = data.get("violations") or data.get("items") or []
    if isinstance(top_level, list):
        violations.extend(x for x in top_level if isinstance(x, dict))
    # ERC reports nest violations per schematic sheet in KiCad 10.
    sheets = data.get("sheets")
    if isinstance(sheets, list):
        for sheet in sheets:
            if not isinstance(sheet, dict):
                continue
            sheet_violations = sheet.get("violations")
            if isinstance(sheet_violations, list):
                for violation in sheet_violations:
                    if isinstance(violation, dict):
                        copy = dict(violation)
                        copy.setdefault("sheet", sheet.get("path"))
                        violations.append(copy)
    # DRC reports separate unconnected items and schematic parity violations in
    # KiCad 10. They use the same violation object shape and are errors by report.
    for key in ("unconnected_items", "schematic_parity"):
        section = data.get(key)
        if isinstance(section, list):
            violations.extend(x for x in section if isinstance(x, dict))
    for violation in violations:
        if not isinstance(violation, dict):
            continue
        severity = _severity(str(violation.get("severity", "info")))
        rule = str(violation.get("type") or violation.get("rule") or "unknown")
        description = str(violation.get("description") or violation.get("message") or "")
        items = violation.get("items")
        if isinstance(items, list) and items:
            for item in items:
                if not isinstance(item, dict):
                    continue
                findings.append(
                    Finding(
                        severity=severity,
                        rule=rule,
                        message=description or str(item.get("description", "")),
                        location=_location(item),
                        evidence=[Evidence(kind="kicad_report_item", uri_or_text=str(item)[:500])],
                        confidence=Confidence.high,
                        source=source,  # type: ignore[arg-type]
                    )
                )
        else:
            findings.append(
                Finding(
                    severity=severity,
                    rule=rule,
                    message=description,
                    location=_location(violation),
                    confidence=Confidence.high,
                    source=source,  # type: ignore[arg-type]
                )
            )
    return findings


def drc_metadata_path(report_path: Path) -> Path:
    return report_path.with_name(f"{report_path.stem}.pcbai.json")


def write_drc_metadata(report_path: Path, *, schematic_parity: bool) -> Path:
    path = drc_metadata_path(report_path)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"schematic_parity": schematic_parity}, indent=2) + "\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def adapt_erc(data: dict[str, Any]) -> list[Finding]:
    return adapt_kicad_report(data, source="kicad_erc")


def adapt_drc(data: dict[str, Any]) -> list[Finding]:
    return adapt_kicad_report(data, source="kicad_drc")


def run_erc(cli: KiCadCli, schematic: Path, workdir: Path) -> list[Finding]:
    """Run kicad-cli ERC, adapting findings. Unconnected-pin style zero-violation
    success is signalled by exit codes 0; nonzero with a written report is still parsed."""
    workdir.mkdir(parents=True, exist_ok=True)
    out = workdir / "erc.json"
    proc = cli.erc(schematic, out)
    if proc.returncode != 0 and not out.exists():
        from ..kicad.cli import KiCadError

        raise KiCadError(f"ERC failed without report: {proc.stderr.strip() or proc.stdout.strip()}")
    return adapt_erc(read_json_report(out))


def run_drc(cli: KiCadCli, pcb: Path, workdir: Path, schematic_parity: bool = False) -> list[Finding]:
    workdir.mkdir(parents=True, exist_ok=True)
    out = workdir / "drc.json"
    proc = cli.drc(pcb, out, schematic_parity=schematic_parity)
    if proc.returncode != 0 and not out.exists():
        from ..kicad.cli import KiCadError

        raise KiCadError(f"DRC failed without report: {proc.stderr.strip() or proc.stdout.strip()}")
    write_drc_metadata(out, schematic_parity=schematic_parity)
    return adapt_drc(read_json_report(out))
