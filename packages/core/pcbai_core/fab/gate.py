"""Fabrication gate report, explicit signoff, and invalidation."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pcbai_core.models import ArtifactSet, FitStatus, GateReport, GateStatus, Severity


def evaluate_gate(report: GateReport) -> GateReport:
    blocking = [
        f
        for f in report.erc.findings + report.drc.findings + report.parity.findings + report.dfm
        if f.severity == Severity.error
    ]
    unfitted = [
        line
        for line in report.bom
        if line.fit.status in {FitStatus.unfitted, FitStatus.mismatch, FitStatus.out_of_stock}
    ]
    report.unfitted = unfitted
    report.blocking = blocking
    report.status = GateStatus.blocked if (blocking or unfitted) else GateStatus.ready_for_signoff
    return report


def write_gate_report(report: GateReport, output: str | Path) -> Path:
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return out


def _canonical_report_hash(report: dict[str, Any]) -> str:
    clone = dict(report)
    clone.pop("status", None)
    encoded = json.dumps(clone, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _artifact_hashes(report: dict[str, Any], report_path: Path) -> dict[str, str]:
    artifacts = report.get("artifacts") or {}
    hashes: dict[str, str] = {}
    for value in artifacts.values():
        if not value:
            continue
        path = Path(value)
        if not path.is_absolute():
            path = report_path.parent / path
        if path.exists() and path.is_file():
            hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            hashes[str(path)] = "missing"
    return hashes


def _write_signoff(report_path: Path, signer: str, output: Path) -> Path:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    payload = {
        "signer": signer,
        "signed_at": datetime.now(timezone.utc).isoformat(),
        "report": str(report_path),
        "canonical_report_sha256": _canonical_report_hash(report),
        "artifact_sha256": _artifact_hashes(report, report_path),
    }
    output.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return output


def signoff_gate(
    report_path: str | Path, signer: str, signoff_path: str | Path | None = None
) -> Path:
    """Record explicit human signoff for a ready gate."""
    rp = Path(report_path)
    report = json.loads(rp.read_text(encoding="utf-8"))
    if report.get("status") != GateStatus.ready_for_signoff.value:
        raise ValueError("gate is not ready for signoff")
    out = Path(signoff_path) if signoff_path else rp.with_suffix(".signoff.json")
    return _write_signoff(rp, signer, out)


def apply_signoff(report_path: str | Path, signer: str) -> GateReport:
    report = GateReport.model_validate_json(Path(report_path).read_text(encoding="utf-8"))
    if report.status != GateStatus.ready_for_signoff:
        raise ValueError("gate is not ready for signoff")
    report.status = GateStatus.signed_off
    write_gate_report(report, report_path)
    rp = Path(report_path)
    _write_signoff(rp, signer, rp.with_suffix(".signoff.json"))
    return report


def validate_signoff(report_path: str | Path) -> bool:
    """Return whether the signoff still matches report content and referenced artifacts."""
    rp = Path(report_path)
    sp = rp.with_suffix(".signoff.json")
    if not sp.exists() or not rp.exists():
        return False
    try:
        signoff = json.loads(sp.read_text(encoding="utf-8"))
        report = json.loads(rp.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    valid = (
        signoff.get("canonical_report_sha256") == _canonical_report_hash(report)
        and signoff.get("artifact_sha256") == _artifact_hashes(report, rp)
        and report.get("status") == GateStatus.signed_off.value
    )
    return bool(valid)


def invalidate_signoff(report_path: str | Path) -> GateReport:
    """Invalidate a stale signoff and move the gate out of signed-off state."""
    rp = Path(report_path)
    report = GateReport.model_validate_json(rp.read_text(encoding="utf-8"))
    if report.status == GateStatus.signed_off and not validate_signoff(rp):
        report.status = (
            GateStatus.ready_for_signoff
            if not report.blocking and not report.unfitted
            else GateStatus.blocked
        )
        write_gate_report(report, rp)
        rp.with_suffix(".signoff.json").unlink(missing_ok=True)
    return report


def artifact_set_from_paths(**kwargs: str | None) -> ArtifactSet:
    return ArtifactSet(**kwargs)
