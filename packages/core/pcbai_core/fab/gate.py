"""Fabrication gate report, explicit signoff, and invalidation."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pcbai_core.models import (
    ArtifactSet,
    FitStatus,
    GateReport,
    GateStatus,
    Part,
    Project,
    RoutingMetrics,
    Severity,
)
from pcbai_core.parts.provider import PartsProvider


def evaluate_gate(report: GateReport) -> GateReport:
    blocking = [
        f
        for f in report.erc.findings + report.drc.findings + report.parity.findings + report.dfm + report.orderability
        if f.severity == Severity.error
    ]
    unfitted = [
        line
        for line in report.bom
        if line.fit.status in {FitStatus.unfitted, FitStatus.mismatch, FitStatus.out_of_stock}
    ]
    report.unfitted = unfitted
    report.blocking = blocking
    report.status = GateStatus.blocked if (blocking or unfitted or not report.stock_ok) else GateStatus.ready_for_signoff
    return report


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_gate_report(report: GateReport, output: str | Path) -> Path:
    out = Path(output)
    _atomic_write_text(out, report.model_dump_json(indent=2))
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



def _require_artifacts_present(report: dict[str, Any], report_path: Path) -> None:
    missing = [path for path, digest in _artifact_hashes(report, report_path).items() if digest == "missing"]
    if missing:
        raise ValueError("fabrication artifact is missing: " + ", ".join(sorted(missing)))


def _source_file_hashes(report: dict[str, Any]) -> dict[str, str]:
    """sha256 of the project's KiCad source files (schematic + pcb).

    A signoff is only meaningful for the exact source files it reviewed; any
    later edit must invalidate it. Missing files are simply absent from the
    mapping — both at signing and validation time — so renaming a project file
    shows up as a hash change rather than a crash.
    """
    hashes: dict[str, str] = {}
    project = Path(report.get("project") or "")
    if not project.is_dir():
        return hashes
    for pattern in ("*.kicad_sch", "*.kicad_pcb"):
        for file in sorted(project.glob(pattern)):
            if file.is_file():
                hashes[file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
    return hashes


def _source_files_match_report(report: dict[str, Any]) -> bool:
    expected = report.get("source_file_sha256") or {}
    return not expected or expected == _source_file_hashes(report)


def _require_source_files_current(report: dict[str, Any]) -> None:
    if not _source_files_match_report(report):
        raise ValueError(
            "source KiCad files changed after the gate report and fabrication artifacts were generated; rerun the gate before signing"
        )


def _write_signoff(report_path: Path, signer: str, output: Path) -> Path:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    _require_source_files_current(report)
    _require_artifacts_present(report, report_path)
    payload = {
        "signer": signer,
        "signed_at": datetime.now(timezone.utc).isoformat(),
        "report": str(report_path),
        "canonical_report_sha256": _canonical_report_hash(report),
        "artifact_sha256": _artifact_hashes(report, report_path),
        "source_file_sha256": _source_file_hashes(report),
    }
    _atomic_write_text(output, json.dumps(payload, indent=2, sort_keys=True))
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
    rp = Path(report_path)
    report = GateReport.model_validate_json(rp.read_text(encoding="utf-8"))
    data = report.model_dump(mode="json")
    stale_signed = report.status == GateStatus.signed_off and not validate_signoff(rp)
    if stale_signed:
        try:
            _require_source_files_current(data)
            _require_artifacts_present(data, rp)
        except ValueError as exc:
            raise ValueError(f"stale signoff cannot be renewed: {exc}") from exc
        if report.blocking or report.unfitted:
            raise ValueError("stale signoff cannot be renewed: gate is blocked")
    elif report.status != GateStatus.ready_for_signoff:
        raise ValueError("gate is not ready for signoff")
    _require_source_files_current(data)
    _require_artifacts_present(data, rp)
    report.status = GateStatus.signed_off
    write_gate_report(report, report_path)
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
        and signoff.get("source_file_sha256", {}) == _source_file_hashes(report)
        and _source_files_match_report(report)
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



def routing_metrics_for_board(pcb_path: Path, drc_report_path: Path | None = None) -> RoutingMetrics:
    """Measure the routed copper actually present in the board file."""
    from pcbai_core.kicad.sexpr import children, first_child, parse_file

    metrics = RoutingMetrics()
    try:
        parsed = parse_file(pcb_path)
    except Exception:
        return metrics
    if not parsed or not isinstance(parsed[0], list):
        return metrics
    pcb = parsed[0]
    metrics.vias = len(children(pcb, "via"))
    length = 0.0
    net_lengths: dict[str, float] = {}
    net_layers: dict[str, set[str]] = {}
    for segment in children(pcb, "segment"):
        start = first_child(segment, "start")
        end = first_child(segment, "end")
        net_node = first_child(segment, "net")
        layer_node = first_child(segment, "layer")
        if not start or not end or len(start) < 3 or len(end) < 3:
            continue
        try:
            segment_length = math.hypot(float(str(end[1])) - float(str(start[1])), float(str(end[2])) - float(str(start[2])))
        except (TypeError, ValueError):
            continue
        net = str(net_node[1]) if net_node and len(net_node) > 1 else ""
        layer = str(layer_node[1]) if layer_node and len(layer_node) > 1 else ""
        length += segment_length
        net_lengths[net] = net_lengths.get(net, 0.0) + segment_length
        net_layers.setdefault(net, set()).add(layer)
    metrics.segments = len(children(pcb, "segment"))
    metrics.track_length_mm = round(length, 3)
    if net_lengths:
        longest_net, longest_length = max(net_lengths.items(), key=lambda item: (item[1], item[0]))
        metrics.longest_net = longest_net
        metrics.longest_net_length_mm = round(longest_length, 3)
    metrics.nets_on_both_layers = sum(1 for layers in net_layers.values() if {"F.Cu", "B.Cu"}.issubset(layers))
    if drc_report_path and drc_report_path.exists():
        try:
            report = json.loads(drc_report_path.read_text(encoding="utf-8"))
            unconnected = report.get("unconnected_items")
            if isinstance(unconnected, list):
                metrics.unrouted_items = len(unconnected)
        except json.JSONDecodeError:
            pass
    return metrics

def artifact_set_from_paths(**kwargs: str | None) -> ArtifactSet:
    return ArtifactSet(**kwargs)


def _price_for_qty(part: Part, qty: int) -> float | None:
    if not part.price_tiers:
        return None
    tiers = sorted(part.price_tiers, key=lambda tier: tier.qty)
    unit = None
    for tier in tiers:
        if qty < tier.qty:
            break
        if tier.end_qty is not None and qty > tier.end_qty:
            continue
        unit = tier.usd
    if unit is None:
        if qty < tiers[0].qty:
            unit = tiers[0].usd
        else:
            return None
    return round(unit * qty, 6)


def _snapshot_date_and_age(provider: PartsProvider | None) -> tuple[str | None, float | None]:
    """Return the supplier-data date and age for snapshot-backed providers."""
    if provider is None or getattr(provider, "name", "") != "snapshot-sqlite":
        return None, None
    from pcbai_core.parts.snapshot import (
        default_cache_dir,
        read_provenance,
        snapshot_date_from_provenance,
    )

    date_text = getattr(provider, "snapshot_date", None)
    db_path = getattr(provider, "db_path", None)
    if not date_text:
        record = read_provenance(default_cache_dir())
        if record and db_path and str(db_path) == str(record.get("path")):
            date_text = snapshot_date_from_provenance(record)
    if not date_text and db_path and Path(db_path).exists():
        date_text = datetime.fromtimestamp(Path(db_path).stat().st_mtime, tz=timezone.utc).date().isoformat()
    if not date_text:
        return None, None
    try:
        date_value = datetime.fromisoformat(str(date_text).replace("Z", "+00:00"))
    except ValueError:
        return str(date_text), None
    if date_value.tzinfo is None:
        date_value = date_value.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - date_value).total_seconds() / 86400.0
    return str(date_text)[:10], age


def run_gate(
    project: Project,
    boards: int = 5,
    margin: float = 0.2,
    provider: PartsProvider | None = None,
    auto_download_snapshot: bool = False,
    write_artifacts: bool = True,
    version: str | None = None,
) -> GateReport:
    """Run the real pre-order gate for a KiCad project.

    ERC/DRC remain delegated to external kicad-cli. Parts data comes only from
    the configured provider and keeps fixture/snapshot provenance. Artifacts are
    exported only when the first gate evaluation is not blocked.
    """
    from pcbai_core.graph.build import build_design_graph
    from pcbai_core.kicad.cli import KiCadCli
    from pcbai_core.models import CostEstimate, LibraryType, Summary
    from pcbai_core.parts import (
        alternatives_for_line,
        bom_lines_from_graph,
        fit_bom,
        provider_from_environment,
        provider_from_project,
    )
    from pcbai_core.validators import check_dfm, check_orderability, check_parity, run_drc, run_erc
    from pcbai_core.validators.orderability import orientation_checks_for_bom

    from .project import export_bom, export_cpl, export_gerbers

    # Capture the exact source files this gate run starts from. If a designer
    # saves while validations or BOM fitting are running, signoff must compare
    # against these hashes rather than silently blessing the newer board.
    source_hashes = _source_file_hashes({"project": str(project.path)})
    graph = build_design_graph(project)
    reports_dir = project.path / "build" / "pcbai" / "reports"
    cli = KiCadCli.discover()
    erc = run_erc(cli, project.sch_path, reports_dir)
    drc = run_drc(cli, project.pcb_path, reports_dir, schematic_parity=True)
    parity = check_parity(graph)
    dfm = check_dfm(project.pcb_path, graph)
    provider_error: str | None = None
    if provider is None:
        try:
            provider = provider_from_environment()
        except Exception as env_provider_error:
            try:
                provider = provider_from_project(project, auto_download_snapshot=auto_download_snapshot)
            except Exception as project_provider_error:
                provider_error = (
                    f"no parts provider is configured in pcbai.yaml or the environment: "
                    f"{project_provider_error}; {env_provider_error}"
                )
    if provider is None:
        bom = bom_lines_from_graph(graph)
        for line in bom:
            line.fit.notes.append(f"parts provider unavailable: {provider_error}")
    else:
        bom = fit_bom(graph, provider, boards=boards, margin=margin)
        for line in bom:
            if line.fit.status in {FitStatus.unfitted, FitStatus.mismatch, FitStatus.out_of_stock}:
                try:
                    line.alternatives = [part for part, _fit in alternatives_for_line(line, provider, limit=3)]
                except NotImplementedError as exc:
                    line.fit.notes.append(f"alternative search unavailable: {exc}")

    total_cost: float | None = 0.0
    for line in bom:
        if line.part is None:
            continue
        qty = int(line.qty * boards * (1 + margin) + 0.999)
        line_cost = _price_for_qty(line.part, qty)
        if line_cost is None:
            total_cost = None
        elif total_cost is not None:
            total_cost += line_cost
    if total_cost == 0.0 and not any(line.part and line.part.price_tiers for line in bom):
        total_cost = None

    from .project import correction_details_for_placements

    footprints = {
        ref: comp.footprint for ref, comp in graph.components.items() if comp.footprint
    }
    placements = list(graph.placements.values())
    correction_details = correction_details_for_placements(placements, footprints)
    corrections = {ref: rule.rotation for ref, rule in correction_details.items()}
    rotation_states = {
        ref: ("verified" if rule.verified else "community") for ref, rule in correction_details.items()
    }
    orientation_checks = orientation_checks_for_bom(graph, bom)
    snapshot_date, snapshot_age = _snapshot_date_and_age(provider)
    orderability = check_orderability(
        graph,
        bom,
        boards=boards,
        margin=margin,
        rotation_corrections=corrections,
        rotation_states=rotation_states,
        snapshot_age_days=snapshot_age,
    )

    report = GateReport(
        project=str(project.path),
        kicad_version=str(project.kicad_version) if project.kicad_version else None,
        erc=Summary.from_findings(erc),
        drc=Summary.from_findings(drc),
        parity=Summary.from_findings(parity),
        routing=routing_metrics_for_board(project.pcb_path, reports_dir / "drc.json"),
        dfm=dfm,
        orderability=orderability,
        orientation_checks=orientation_checks,
        bom=bom,
        stock_ok=all(
            line.fit.status in {FitStatus.fitted, FitStatus.dnp}
            and line.part is not None
            and line.part.stock is not None
            for line in bom
        ) if bom else True,
        extended_part_count=sum(1 for line in bom if line.part and line.part.library_type == LibraryType.extended),
        boards=boards,
        margin=margin,
        source_file_sha256=source_hashes,
        estimated_parts_cost=(
            CostEstimate(qty=boards, usd=round(total_cost, 4), source=(f"parts cost (snapshot {snapshot_date}); {provider.name}; supplier price tiers captured at snapshot time" if snapshot_date and provider else f"{provider.name if provider else 'unavailable'}; supplier price tiers captured at provider fetch/snapshot time"))
            if total_cost is not None
            else None
        ),
    )
    evaluate_gate(report)
    if write_artifacts and report.status == GateStatus.ready_for_signoff:
        artifact_dir = project.path / "build" / "pcbai" / "order"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        bom_result = export_bom(project, artifact_dir / "jlc-bom.csv", provider, boards, margin, fitted_lines=bom)
        cpl_result = export_cpl(project, artifact_dir / "jlc-cpl.csv")
        gerbers = export_gerbers(project, artifact_dir)
        report.artifacts = ArtifactSet(
            gerbers_zip=str(gerbers["zip"]),
            bom_csv=str(bom_result["bom_csv"]),
            cpl_csv=str(cpl_result["cpl_csv"]),
        )

        # Pin-1 visual-check artifacts and the versioned release package.
        from .pin1 import generate_pin1_artifacts
        from .release import build_order_release

        pin1 = generate_pin1_artifacts(
            graph,
            project.pcb_path,
            bom,
            artifact_dir / "pin1",
            rotation_corrections=corrections,
            rotation_states=rotation_states,
        )
        if version is None:
            version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S")
        release = build_order_release(
            project.path / "order",
            version,
            gerbers_zip=gerbers["zip"],
            bom_csv=bom_result["bom_csv"],
            cpl_csv=cpl_result["cpl_csv"],
            gate_report=report,
            pcb_path=project.pcb_path,
            cli=cli,
            pin1_dir=pin1["output_dir"],
        )
        report.artifacts = ArtifactSet(
            gerbers_zip=str(gerbers["zip"]),
            bom_csv=str(bom_result["bom_csv"]),
            cpl_csv=str(cpl_result["cpl_csv"]),
            manifest=str(release["manifest"]),
        )
        # The manifest hashes must cover the final report, so rebuild the
        # release report copies now that artifacts are fully populated.
        build_order_release(
            project.path / "order",
            version,
            gerbers_zip=gerbers["zip"],
            bom_csv=bom_result["bom_csv"],
            cpl_csv=cpl_result["cpl_csv"],
            gate_report=report,
            pcb_path=project.pcb_path,
            cli=cli,
            pin1_dir=pin1["output_dir"],
        )
    gate_dir = project.path / "build" / "pcbai" / "gate"
    write_gate_report(report, gate_dir / "gate-report.json")
    return report


def gate_status(report_path: str | Path) -> dict[str, Any]:
    """Inspect a gate report without mutating it.

    Status reads happen when importing or listing untrusted local projects, so
    they must never rewrite a report through a filesystem link. Explicit
    invalidation remains available through ``invalidate_signoff``.
    """
    rp = Path(report_path)
    if not rp.exists():
        return {"status": "missing", "signed_off": False, "invalidated_by": "no gate report"}
    report = GateReport.model_validate_json(rp.read_text(encoding="utf-8"))
    invalidated = None
    status = report.status
    if report.status == GateStatus.signed_off and not validate_signoff(rp):
        invalidated = "report or artifacts changed"
        status = GateStatus.ready_for_signoff if not report.blocking and not report.unfitted else GateStatus.blocked
    return {
        "status": status.value,
        "signed_off": report.status == GateStatus.signed_off and invalidated is None,
        "invalidated_by": invalidated,
        "report": str(rp),
    }
