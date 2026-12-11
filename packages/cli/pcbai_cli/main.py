"""User-facing PCBai command line interface."""

# ruff: noqa: B008

from __future__ import annotations

import builtins
import enum
import importlib
import json
import os
import platform
import shlex
import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

import typer
import yaml
from pcbai_core.commands.journal import JournalError, apply_command, undo_last
from pcbai_core.diff import DiffError, diff_project
from pcbai_core.events import record_project_event
from pcbai_core.fab.gate import apply_signoff, run_gate, validate_signoff
from pcbai_core.fab.gate import gate_status as core_gate_status
from pcbai_core.fab.integrations import export_interactive_bom, export_kikit_panel
from pcbai_core.fab.project import export_bom, export_cpl, export_gerbers, record_verified_rotation
from pcbai_core.fab.release import (
    build_release_package,
    render_gate_report_html,
    render_gate_report_md,
    standalone_pin1_link_prefix,
    validate_jlc_release,
)
from pcbai_core.features import feature_registry, product_edition
from pcbai_core.firmware.pinmap import build_pinmap, write_firmware_docs
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli, KiCadError
from pcbai_core.kicad.ipc import detect_ipc_adapter
from pcbai_core.kicad.project import ProjectError, init_project, open_project
from pcbai_core.models import GateReport, GateStatus, Project, Summary
from pcbai_core.parts import alternatives_for_line, bom_lines_from_graph, fit_bom
from pcbai_core.parts.easyeda_geometry import DEFAULT_CACHE_DIR, compare_package_geometry
from pcbai_core.parts.fixture import FixturePartsProvider
from pcbai_core.parts.jlc_api import JlcOpenApiClient
from pcbai_core.parts.provider import PartsProvider
from pcbai_core.parts.select import PartsProviderError, provider_from_environment
from pcbai_core.parts.snapshot import SnapshotPartsProvider, download_bouni_snapshot
from pcbai_core.review.fab_review import parse_fab_review_file, write_draft_reply
from pcbai_core.validators import check_dfm, check_parity, check_review, run_drc, run_erc
from pydantic import BaseModel
from typer.core import TyperGroup


class LegacyPartsGroup(TyperGroup):
    """Accept the pre-subcommand ``pcbai parts <project>`` form as a structured legacy error."""

    def resolve_command(self, ctx, args):  # type: ignore[no-untyped-def]
        if args and self.get_command(ctx, args[0]) is None and Path(args[0]).exists():
            legacy = self.get_command(ctx, "legacy")
            if legacy is not None:
                return "legacy", legacy, args
        return super().resolve_command(ctx, args)


app = typer.Typer(help="PCBai: KiCad/JLCPCB orderability and agent workflow tools.", no_args_is_help=True)
parts_app = typer.Typer(cls=LegacyPartsGroup, help="Parts provider operations.", no_args_is_help=True)
bom_app = typer.Typer(help="BOM fitting and export.", no_args_is_help=True)
cpl_app = typer.Typer(help="Component placement list export.", no_args_is_help=True)
gerbers_app = typer.Typer(help="Gerber/drill export.", no_args_is_help=True)
gate_app = typer.Typer(help="Pre-order gate operations.", no_args_is_help=True)
spec_app = typer.Typer(help="Design spec operations.", no_args_is_help=True)
library_app = typer.Typer(help="Library import operations.", no_args_is_help=True)
mcp_app = typer.Typer(help="MCP server operations.", no_args_is_help=True)
rotations_app = typer.Typer(help="Rotation correction operations.", no_args_is_help=True)
events_app = typer.Typer(help="Human-recorded hardware events.", no_args_is_help=True)

app.add_typer(parts_app, name="parts")
app.add_typer(bom_app, name="bom")
app.add_typer(cpl_app, name="cpl")
app.add_typer(gerbers_app, name="gerbers")
app.add_typer(gate_app, name="gate")
app.add_typer(spec_app, name="spec")
app.add_typer(library_app, name="library")
app.add_typer(mcp_app, name="mcp")
app.add_typer(rotations_app, name="rotations")
app.add_typer(events_app, name="events")


class SurfaceError(RuntimeError):
    """An expected user-facing failure."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def serialize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [serialize(v) for v in value]
    return value


def success(data: Any = None, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": True}
    if data is not None:
        payload["data"] = serialize(data)
    payload.update(serialize(extra))
    return payload


def failure(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, SurfaceError):
        return {"ok": False, "error": {"code": exc.code, "message": exc.message, "details": serialize(exc.details)}}
    if isinstance(exc, NotImplementedError):
        return {"ok": False, "error": {"code": "not_implemented", "message": str(exc) or "the requested core algorithm is not implemented", "details": {}}}
    if isinstance(exc, (ProjectError, KiCadError, FileNotFoundError, yaml.YAMLError, JournalError, DiffError)):
        return {"ok": False, "error": {"code": exc.__class__.__name__, "message": str(exc), "details": {}}}
    if isinstance(exc, (PartsProviderError, ValueError)):
        return {"ok": False, "error": {"code": "backend_unavailable", "message": str(exc), "details": {}}}
    return {"ok": False, "error": {"code": "internal_error", "message": str(exc), "details": {}}}


def emit(payload: dict[str, Any], json_output: bool, human: Callable[[], None] | None = None) -> None:
    if json_output or human is None:
        typer.echo(json.dumps(serialize(payload), indent=2, sort_keys=True))
    else:
        human()
    if not payload.get("ok"):
        raise typer.Exit(1)


def run_surface(fn: Callable[[], Any], json_output: bool, human: Callable[[dict[str, Any]], None] | None = None) -> None:
    try:
        result = success(fn())
    except Exception as exc:  # deliberately converts all expected backend failures into structured output
        result = failure(exc)
    if json_output or human is None:
        emit(result, True)
    else:
        emit(result, False, lambda: human(result))


def project_at(path: Path) -> Project:
    return open_project(path)


def core_function(candidates: list[str]) -> Callable[..., Any] | None:
    for dotted in candidates:
        module_name, _, attr = dotted.rpartition(".")
        try:
            fn = getattr(importlib.import_module(module_name), attr)
        except (ImportError, AttributeError):
            continue
        if callable(fn):
            return cast(Callable[..., Any], fn)
    return None


def call_core(command: str, candidates: list[str], *args: Any, **kwargs: Any) -> Any:
    fn = core_function(candidates)
    if fn is None:
        raise SurfaceError(
            "not_implemented",
            f"The core implementation for '{command}' is not present in this checkout; no result was fabricated.",
            {"command": command, "looked_for": candidates},
        )
    return fn(*args, **kwargs)


def project_payload(path: Path) -> dict[str, Any]:
    project = project_at(path)
    return {
        "path": project.path,
        "name": project.name,
        "kicad_version": project.kicad_version,
        "schematic": project.sch_path,
        "pcb": project.pcb_path,
        "project_file": project.pro_path,
        "config": project.pcbai_yaml,
    }


def graph_payload(path: Path) -> Any:
    return build_design_graph(project_at(path))


def artifact_dir(path: Path, kind: str) -> Path:
    project = project_at(path)
    out = project.path / "build" / "pcbai" / kind
    out.mkdir(parents=True, exist_ok=True)
    return out


def provider_for(project: Project | None = None, auto_download_snapshot: bool = False) -> PartsProvider:
    try:
        return provider_from_environment()
    except PartsProviderError:
        if project is None:
            from pcbai_core.parts.snapshot import default_snapshot_provider

            try:
                return default_snapshot_provider(auto_download=auto_download_snapshot)
            except ValueError as exc:
                raise SurfaceError("backend_unavailable", str(exc)) from exc
    config = project.pcbai_yaml.get("parts") or {}
    if not isinstance(config, dict):
        raise SurfaceError("invalid_project_config", "pcbai.yaml parts section must be an object")
    provider_name = str(config.get("provider") or "snapshot")
    raw_path = config.get("database") or config.get("db_path") or config.get("fixture_db") or config.get("snapshot_db")
    path = Path(str(raw_path)).expanduser() if raw_path else None
    if path is not None and not path.is_absolute():
        path = project.path / path
    if provider_name in {"fixture", "fixture-sqlite"}:
        if path is None:
            raise SurfaceError("backend_unavailable", "fixture provider requires parts.database in pcbai.yaml")
        return FixturePartsProvider(path)
    if provider_name in {"snapshot", "snapshot-sqlite"}:
        if path is None:
            from pcbai_core.parts.snapshot import default_snapshot_provider

            try:
                return default_snapshot_provider(auto_download=auto_download_snapshot)
            except ValueError as exc:
                raise SurfaceError("backend_unavailable", str(exc)) from exc
        return SnapshotPartsProvider(path, config.get("snapshot_date"))
    if provider_name in {"jlc_api", "jlc-open-api"}:
        app_id = os.environ.get("JLC_OPEN_APP_ID") or os.environ.get("JLCPCB_APP_ID")
        access_key = os.environ.get("JLC_OPEN_ACCESS_KEY") or os.environ.get("JLCPCB_ACCESS_KEY")
        secret_key = os.environ.get("JLC_OPEN_SECRET_KEY") or os.environ.get("JLCPCB_SECRET_KEY")
        if not (app_id and access_key and secret_key):
            raise SurfaceError("backend_unavailable", "JLC Open API credentials are not configured")
        return JlcOpenApiClient(app_id=app_id, access_key=access_key, secret_key=secret_key)
    raise SurfaceError("backend_unavailable", f"unsupported parts provider {provider_name!r}")


def announce_first_snapshot_download(project: Project, enabled: bool) -> None:
    """Explain a potentially large first-run network download before it starts."""
    if not enabled or os.environ.get("PCBAI_PARTS_FIXTURE") or os.environ.get("PCBAI_PARTS_SNAPSHOT"):
        return
    config = project.pcbai_yaml.get("parts") or {}
    if not isinstance(config, dict):
        return
    if config.get("database") or config.get("db_path") or config.get("fixture_db") or config.get("snapshot_db"):
        return
    provider_name = str(config.get("provider") or "snapshot")
    if provider_name not in {"snapshot", "snapshot-sqlite"}:
        return
    from pcbai_core.parts.snapshot import default_cache_dir, read_provenance

    record = read_provenance(default_cache_dir())
    path = Path(str(record.get("path", ""))).expanduser() if record else None
    if path is not None and path.exists():
        return
    typer.echo(
        "No parts database is configured; downloading the public Bouni/z2amiller parts snapshot "
        "(hundreds of MB) into the local cache. Use --no-download-parts to refuse this download.",
        err=True,
    )


def fitted_bom(path: Path, boards: int, margin: float, variant: str | None = None, download_parts: bool = False, announce_download: bool = True) -> dict[str, Any]:
    project = project_at(path)
    graph = build_design_graph(project)
    if announce_download:
        announce_first_snapshot_download(project, download_parts)
    provider = provider_for(project, auto_download_snapshot=download_parts)
    lines = fit_bom(graph, provider, boards=boards, margin=margin, variant=variant)
    return {"lines": lines, "provider": provider.name, "boards": boards, "margin": margin, "variant": variant}


def kicad_report(path: Path, kind: str) -> dict[str, Any]:
    project = project_at(path)
    cli = KiCadCli.discover()
    outdir = artifact_dir(path, "reports")
    if kind == "erc":
        findings = run_erc(cli, project.sch_path, outdir)
    else:
        findings = run_drc(cli, project.pcb_path, outdir, schematic_parity=True)
    report = outdir / f"{kind}.json"
    data = {}
    if report.exists():
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SurfaceError("invalid_backend_report", f"kicad-cli wrote invalid JSON: {exc}") from exc
    return {
        "report": report,
        "summary": Summary.from_findings(findings),
        "findings": findings,
        "kicad_report": data,
    }


def read_spec_input(spec_file: Path) -> Any:
    if not spec_file.exists():
        raise FileNotFoundError(f"spec file not found: {spec_file}")
    return yaml.safe_load(spec_file.read_text(encoding="utf-8"))


PathArg = typer.Argument(Path("."), help="KiCad project directory or file.")
JsonOpt = typer.Option(False, "--json", help="Emit machine-readable JSON.")


@app.command()
def init(path: Path = typer.Argument(..., help="Directory to initialize."), name: str | None = typer.Option(None), overwrite: bool = typer.Option(False), json_output: bool = JsonOpt) -> None:
    """Create a blank KiCad project and pcbai.yaml."""
    run_surface(lambda: project_payload(init_project(path, name=name, overwrite=overwrite).path), json_output, lambda r: typer.echo(f"Initialized {r['data']['path']}"))


@app.command()
def open(path: Path = PathArg, json_output: bool = JsonOpt) -> None:  # noqa: A001
    """Open and summarize a project."""
    run_surface(lambda: project_payload(path), json_output, lambda r: typer.echo(f"{r['data']['name']} at {r['data']['path']}"))


@app.command()
def status(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Show project, graph, journal, gate, and artifact status."""

    def work() -> dict[str, Any]:
        payload = project_payload(path)
        graph = graph_payload(path)
        root = Path(payload["path"])
        journal = root / ".pcbai" / "journal.jsonl"
        build = root / "build" / "pcbai"
        report = root / "build" / "pcbai" / "gate" / "gate-report.json"
        return {
            **payload,
            "components": len(graph.components),
            "nets": len(graph.nets),
            "placements": len(graph.placements),
            "journal_entries": sum(1 for _ in journal.open()) if journal.exists() else 0,
            "gate": core_gate_status(report) if report.exists() else {"status": "missing"},
            "artifacts": sorted(p.name for p in build.iterdir()) if build.exists() else [],
        }

    run_surface(work, json_output, lambda r: typer.echo(f"{r['data']['components']} components, {r['data']['nets']} nets"))


@app.command()
def diff(revision: str = typer.Argument(..., help="Git revision to compare against, for example HEAD~1."), path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Diff netlist, components, and placements between a git revision and the worktree."""

    def work() -> dict[str, Any]:
        return diff_project(path, revision)

    run_surface(work, json_output, lambda r: typer.echo(
        f"components +{r['data']['summary']['components_added']}/-{r['data']['summary']['components_removed']}/~{r['data']['summary']['components_changed']}; "
        f"nets +{r['data']['summary']['nets_added']}/-{r['data']['summary']['nets_removed']}/~{r['data']['summary']['nets_changed']}; "
        f"moved {r['data']['summary']['placements_moved']}"
    ))


@app.command()
def check(path: Path = PathArg, validators: str | None = typer.Option(None, "--validators", help="Comma-separated validators: parity,review,dfm,erc,drc,local."), json_output: bool = JsonOpt) -> None:
    """Run deterministic project consistency checks."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        graph = build_design_graph(project)
        selected = {x.strip().lower() for x in validators.split(",") if x.strip()} if validators else {"local", "parity", "review"}
        unknown = selected - {"local", "parity", "review", "dfm", "erc", "drc"}
        if unknown:
            raise SurfaceError("invalid_arguments", "unknown validators", {"unknown": sorted(unknown)})
        findings = []
        if "parity" in selected:
            findings.extend(check_parity(graph))
        if "review" in selected:
            findings.extend(check_review(graph))
        if "dfm" in selected:
            findings.extend(check_dfm(project.pcb_path, graph))
        if "local" in selected:
            from pcbai_core.models import Finding, FindingSource, Location, Severity

            for ref, comp in sorted(graph.components.items()):
                if not comp.footprint and not comp.dnp:
                    findings.append(Finding(severity=Severity.warning, rule="missing-footprint", message=f"{ref} has no footprint", location=Location(ref=ref), source=FindingSource.pcbai))
                if ref not in graph.placements and comp.in_pos and not comp.dnp:
                    findings.append(Finding(severity=Severity.warning, rule="missing-placement", message=f"{ref} is absent from the PCB", location=Location(ref=ref), source=FindingSource.pcbai))
        if "erc" in selected or "drc" in selected:
            cli = KiCadCli.discover()
            reports = project.path / "build" / "pcbai" / "reports"
            if "erc" in selected:
                findings.extend(run_erc(cli, project.sch_path, reports))
            if "drc" in selected:
                findings.extend(run_drc(cli, project.pcb_path, reports, schematic_parity=True))
        return {"validators": sorted(selected), "summary": Summary.from_findings(findings), "findings": findings}

    run_surface(work, json_output)


@app.command()
def erc(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Run KiCad schematic ERC through external kicad-cli."""
    run_surface(lambda: kicad_report(path, "erc"), json_output)


@app.command()
def drc(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Run KiCad PCB DRC through external kicad-cli."""
    run_surface(lambda: kicad_report(path, "drc"), json_output)


@app.command()
def render(path: Path = PathArg, side: str = typer.Option("top"), output: Path | None = typer.Option(None), width: int = typer.Option(1600), json_output: bool = JsonOpt) -> None:
    """Render the board using external kicad-cli."""

    def work() -> dict[str, Any]:
        if side not in {"top", "bottom"}:
            raise SurfaceError("invalid_arguments", "side must be top or bottom", {"side": side})
        project = project_at(path)
        target = output or artifact_dir(path, "renders") / f"{project.name}-{side}.png"
        proc = KiCadCli.discover().render(project.pcb_path, target, side=side, width=width)
        return {"render": target, "side": side, "exit_code": proc.returncode}

    run_surface(work, json_output)


@app.command()
def graph(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Emit the derived design graph."""
    run_surface(lambda: graph_payload(path), json_output)


@parts_app.command(name="legacy", hidden=True)
def parts_legacy(path: Path = typer.Argument(...), json_output: bool = JsonOpt) -> None:
    """Compatibility shim for the removed pre-subcommand parts command."""
    result = failure(
        SurfaceError(
            "not_implemented",
            "The legacy 'pcbai parts <project>' command is not part of the v1 CLI surface; use 'pcbai bom fit', 'parts search', 'parts get', or 'parts alternatives'. No result was fabricated.",
            {"command": "parts", "path": path},
        )
    )
    emit(result, True)


@parts_app.command()
def update(url: str = typer.Option("https://z2amiller.github.io/kicad-jlcpcb-tools", "--url", help="Published snapshot base URL."), variant: str = typer.Option("current-parts", "--variant", help="current-parts, all-parts, basic-preferred, or empty."), sha256: str | None = typer.Option(None), cache_dir: Path | None = typer.Option(None, "--cache-dir", help="Snapshot cache directory; defaults to PCBAI_CACHE_DIR or the user cache."), force: bool = typer.Option(False), json_output: bool = JsonOpt) -> None:
    """Download, reassemble, and verify a parts-provider snapshot."""

    def work() -> dict[str, Any]:
        from pcbai_core.parts.snapshot import default_cache_dir

        cache_root = cache_dir.expanduser() if cache_dir else default_cache_dir()
        direct = url.startswith("file:") or url.lower().endswith((".sqlite", ".sqlite3", ".db"))
        if direct:
            from pcbai_core.parts.snapshot import SnapshotSpec, update_snapshot

            result = update_snapshot(
                SnapshotSpec(url=url, sha256=sha256, filename="parts_snapshot.sqlite", description="direct snapshot URL"),
                cache_dir=cache_root,
                force=force,
                validate_rows=True,
            )
            result["variant"] = "direct"
            result["url"] = url
        else:
            result = download_bouni_snapshot(cache_root, force=force, sha256=sha256, base_url=url, variant=variant)
        return {
            "snapshot": result["path"],
            "sha256": result["sha256"],
            "size_bytes": result.get("size_bytes"),
            "row_count": result["row_count"],
            "variant": result["variant"],
            "url": result["url"],
            "provenance": result["provenance"],
            "cache_dir": cache_root,
            "published_at": result.get("published_at"),
        }

    run_surface(work, json_output)


@parts_app.command(name="verify-footprints")
def verify_footprints(
    path: Path = PathArg,
    cache_dir: Path = typer.Option(DEFAULT_CACHE_DIR, "--cache-dir"),
    refresh: bool = typer.Option(False, "--refresh"),
    json_output: bool = JsonOpt,
) -> None:
    """Compare project LCSC packages with unofficial EasyEDA CAD geometry."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        graph = build_design_graph(project)
        seen: set[tuple[str, str]] = set()
        checks = []
        for comp in sorted(graph.components.values(), key=lambda item: item.ref):
            if comp.dnp or not comp.in_bom or not comp.lcsc or not comp.footprint:
                continue
            key = (comp.lcsc, comp.footprint)
            if key in seen:
                continue
            seen.add(key)
            checks.append(asdict(compare_package_geometry(comp.lcsc, comp.footprint, cache_dir=cache_dir, refresh=refresh, board_path=project.pcb_path)))
        return {
            "checks": checks,
            "summary": {
                "total": len(checks),
                "match": sum(1 for check in checks if check["status"] == "match"),
                "review": sum(1 for check in checks if check["status"] == "review"),
                "mismatch": sum(1 for check in checks if check["status"] == "mismatch"),
                "unavailable": sum(1 for check in checks if check["status"] == "unavailable"),
            },
            "endpoint": "https://easyeda.com/api/products/{lcsc}/components",
            "endpoint_status": "unofficial public endpoint; cached responses are stored per LCSC",
            "attribution": "Package CAD data is from the JLCEDA/EasyEDA Official Library: https://lceda.cn/ and https://easyeda.com",
            "cache_dir": cache_dir.expanduser(),
        }

    run_surface(work, json_output)


@parts_app.command()
def search(query: str = typer.Argument(...), project: Path | None = typer.Option(None, "--project"), limit: int = typer.Option(10), json_output: bool = JsonOpt) -> None:
    """Search the configured parts provider."""

    def work() -> dict[str, Any]:
        proj = project_at(project) if project else None
        provider = provider_for(proj)
        return {"provider": provider.name, "query": query, "results": provider.search(query, limit=limit)}

    run_surface(work, json_output)


@parts_app.command()
def get(lcsc: str = typer.Argument(...), project: Path | None = typer.Option(None, "--project"), json_output: bool = JsonOpt) -> None:
    """Fetch one part by LCSC code from the configured provider."""

    def work() -> dict[str, Any]:
        proj = project_at(project) if project else None
        provider = provider_for(proj)
        part = provider.get_part(lcsc)
        if part is None:
            raise SurfaceError("not_found", f"part {lcsc!r} was not found", {"lcsc": lcsc, "provider": provider.name})
        return {"provider": provider.name, "part": part}

    run_surface(work, json_output)


@parts_app.command()
def alternatives(path: Path = PathArg, ref: str = typer.Option(..., "--ref"), limit: int = typer.Option(5), json_output: bool = JsonOpt) -> None:
    """Propose supplier alternatives for one component without applying them."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        graph = build_design_graph(project)
        component = graph.components.get(ref)
        if component is None:
            raise SurfaceError("not_found", f"component {ref!r} was not found", {"ref": ref})
        provider = provider_for(project)
        line = next((line for line in bom_lines_from_graph(graph) if ref in line.designators), None)
        if line is None:
            raise SurfaceError("invalid_state", f"component {ref!r} is not in the orderable BOM", {"ref": ref})
        rows = [
            {"part": part, "fit": fit, "fit_reason": "; ".join(fit.notes)}
            for part, fit in alternatives_for_line(line, provider, limit=limit)
        ]
        return {"provider": provider.name, "ref": ref, "component": component, "alternatives": rows}

    run_surface(work, json_output)


@bom_app.command()
def fit(path: Path = PathArg, boards: int = typer.Option(1), margin: float = typer.Option(0.2), variant: str | None = typer.Option(None, "--variant"), download_parts: bool = typer.Option(True, "--download-parts/--no-download-parts", help="Allow the first-run dated snapshot download when no supplier database is configured."), json_output: bool = JsonOpt) -> None:
    """Fit every BOM line against configured supplier data."""
    run_surface(lambda: fitted_bom(path, boards, margin, variant, download_parts=download_parts, announce_download=not json_output), json_output)


@bom_app.command(name="export")
def bom_export(path: Path = PathArg, output: Path | None = typer.Option(None), boards: int = typer.Option(1), margin: float = typer.Option(0.2), variant: str | None = typer.Option(None, "--variant"), json_output: bool = JsonOpt) -> None:
    """Write a JLCPCB BOM CSV using fitted supplier data."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        target = output or artifact_dir(path, "order") / (f"jlc-bom-{variant}.csv" if variant else "jlc-bom.csv")
        return {**export_bom(project, target, provider_for(project), boards=boards, margin=margin, variant=variant)}

    run_surface(work, json_output)


@cpl_app.command(name="export")
def cpl_export(path: Path = PathArg, output: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:
    """Write a JLCPCB CPL CSV."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        target = output or artifact_dir(path, "order") / "jlc-cpl.csv"
        return {**export_cpl(project, target)}

    run_surface(work, json_output)


@gerbers_app.command(name="export")
def gerbers_export(path: Path = PathArg, output_dir: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:
    """Export Gerber and drill files using external kicad-cli."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        target = output_dir or artifact_dir(path, "order")
        result = export_gerbers(project, target)
        return {**result, "files": sorted(str(p) for p in target.rglob("*") if p.is_file())}

    run_surface(work, json_output)


@app.command()
def panelize(
    path: Path = PathArg,
    output: Path | None = typer.Option(None),
    rows: int = typer.Option(2, min=1),
    cols: int = typer.Option(2, min=1),
    json_output: bool = JsonOpt,
) -> None:
    """Create a 2-up (or custom grid) V-cut panel using external KiKit."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        target = output or artifact_dir(path, "order") / f"{project.path.name}-panel.kicad_pcb"
        return {**export_kikit_panel(project, target, rows=rows, cols=cols)}

    run_surface(work, json_output)


@app.command(name="ibom")
def interactive_bom(path: Path = PathArg, output_dir: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:
    """Generate a self-contained InteractiveHtmlBom page using its external CLI."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        target = output_dir or artifact_dir(path, "order") / "ibom"
        return {**export_interactive_bom(project, target)}

    run_surface(work, json_output)


@events_app.command(name="add")
def events_add(event: str = typer.Argument(...), path: Path = PathArg, note: str = typer.Option(..., "--note"), json_output: bool = JsonOpt) -> None:
    """Record that a human confirmed a hardware or fab-preview event in reality."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        try:
            return record_project_event(project, event, note)
        except ValueError as exc:
            raise SurfaceError("invalid_arguments", str(exc)) from exc

    run_surface(work, json_output)


@gate_app.command()
def run(path: Path = PathArg, boards: int = typer.Option(5), margin: float = typer.Option(0.2), download_parts: bool = typer.Option(True, "--download-parts/--no-download-parts", help="Allow the first-run dated snapshot download when no supplier database is configured."), json_output: bool = JsonOpt) -> None:
    """Run validators, fit the BOM, and write the gate report."""

    def work() -> Any:
        project = project_at(path)
        if not json_output:
            announce_first_snapshot_download(project, download_parts)
        return run_gate(project, boards=boards, margin=margin, provider=provider_for(project, auto_download_snapshot=download_parts))

    run_surface(work, json_output)


@gate_app.command(name="status")
def gate_status_command(path: Path = PathArg, report: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:
    """Read gate status and detect invalidated signoff."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        report_path = report or project.path / "build" / "pcbai" / "gate" / "gate-report.json"
        if not report_path.is_absolute():
            report_path = project.path / report_path
        return core_gate_status(report_path)

    run_surface(work, json_output)


@gate_app.command(name="report")
def gate_report_export(path: Path = PathArg, output: Path | None = typer.Option(None), report: Path | None = typer.Option(None), format: str = typer.Option("markdown", "--format", help="markdown or html"), json_output: bool = JsonOpt) -> None:
    """Export a printable Markdown or browser-printable HTML gate report."""

    def work() -> dict[str, Any]:
        fmt = format.lower()
        if fmt not in {"markdown", "md", "html"}:
            raise SurfaceError("invalid_arguments", "--format must be markdown or html")
        project = project_at(path)
        report_path = report or project.path / "build" / "pcbai" / "gate" / "gate-report.json"
        if not report_path.is_absolute():
            report_path = project.path / report_path
        if not report_path.exists():
            raise SurfaceError("missing_artifact", "gate report JSON does not exist; run pcbai gate run first", {"report": str(report_path)})
        gate_report = GateReport.model_validate_json(report_path.read_text(encoding="utf-8"))
        if gate_report.status == GateStatus.signed_off and not validate_signoff(report_path):
            effective_status = GateStatus.ready_for_signoff if not gate_report.blocking and not gate_report.unfitted else GateStatus.blocked
            gate_report = gate_report.model_copy(update={"status": effective_status})
        suffix = ".html" if fmt == "html" else ".md"
        target = output or report_path.with_suffix(suffix)
        if not target.is_absolute():
            target = project.path / target
        if target.resolve() == report_path.resolve():
            raise SurfaceError("invalid_arguments", "--output must not overwrite the gate report JSON input")
        target.parent.mkdir(parents=True, exist_ok=True)
        text = render_gate_report_html(gate_report, pin1_link_prefix=standalone_pin1_link_prefix(gate_report)) if fmt == "html" else render_gate_report_md(gate_report)
        target.write_text(text, encoding="utf-8")
        return {"report": report_path, "output": target, "format": fmt, "bytes": target.stat().st_size}

    run_surface(work, json_output)


@gate_app.command()
def sign(path: Path = PathArg, name: str = typer.Option(..., "--name"), report: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:
    """Record explicit human signoff for a ready gate."""

    def work() -> dict[str, Any]:
        if not name.strip():
            raise SurfaceError("invalid_arguments", "--name must identify the accountable human")
        project = project_at(path)
        report_path = report or project.path / "build" / "pcbai" / "gate" / "gate-report.json"
        if not report_path.is_absolute():
            report_path = project.path / report_path
        signed = apply_signoff(report_path, name.strip())
        return {"report": report_path, "status": signed.status, "signed_off_by": name.strip()}

    run_surface(work, json_output)




@spec_app.command(name="from-text")
def spec_from_text(intent: str = typer.Argument(...), json_output: bool = JsonOpt) -> None:
    """Print the deterministic prompt template for a host agent to draft Spec YAML."""

    def work() -> dict[str, Any]:
        from pcbai_core.gen.spec import agent_spec_prompt

        return {
            "intent": intent,
            "prompt": agent_spec_prompt(intent),
            "note": "PCBai does not call an LLM; paste the host agent's YAML into spec validate or the web project form.",
        }

    run_surface(work, json_output)


@spec_app.command()
def validate(spec_file: Path = typer.Argument(...), json_output: bool = JsonOpt) -> None:
    """Validate a versioned design specification."""

    def work() -> dict[str, Any]:
        from pcbai_core.gen.spec import validate_spec

        spec, errors = validate_spec(read_spec_input(spec_file), search_paths=[spec_file.parent / "blocks"])
        if errors or spec is None:
            raise SurfaceError("invalid_spec", "spec validation failed; no design was generated", {"errors": errors})
        return {
            "valid": True,
            "spec_version": spec.raw.get("spec_version"),
            "board": spec.board.get("name"),
            "blocks": len(spec.blocks),
            "connections": len(spec.connections),
        }

    run_surface(work, json_output)


@spec_app.command()
def expand(spec_file: Path = typer.Argument(...), json_output: bool = JsonOpt) -> None:
    """Expand a valid design specification into components and nets."""

    def work() -> dict[str, Any]:
        from pcbai_core.gen.expand import expand_spec
        from pcbai_core.gen.spec import validate_spec

        spec, errors = validate_spec(read_spec_input(spec_file), search_paths=[spec_file.parent / "blocks"])
        if errors or spec is None:
            raise SurfaceError("invalid_spec", "spec validation failed; expansion was not run", {"errors": errors})
        design = expand_spec(spec, search_paths=[spec_file.parent / "blocks"])
        warnings = list(design.warnings)
        parts_fit: list[dict[str, Any]] = []
        try:
            from pcbai_core.gen.parts_fit import parts_fit_for_expanded_design
            from pcbai_core.models import Project
            from pcbai_core.parts.select import provider_from_environment, provider_from_project

            if spec.raw.get("parts"):
                dummy = Project(
                    path=spec_file.parent.resolve(),
                    name=spec_file.stem,
                    sch_path=spec_file,
                    pcb_path=spec_file,
                    pro_path=spec_file,
                    pcbai_yaml={"parts": spec.raw.get("parts")},
                )
                provider = provider_from_project(dummy)
            else:
                provider = provider_from_environment()
            parts_fit = parts_fit_for_expanded_design(design, provider)
        except Exception as exc:
            warnings.append(f"parts fit unavailable: {exc}")
        return {
            "components": [{"ref": c.ref, "value": c.value, "footprint": c.footprint, "lcsc": c.fields.get("LCSC")} for c in design.components],
            "nets": {name: [list(pin) for pin in pins] for name, pins in sorted(design.nets.items())},
            "power_nets": sorted(design.power_nets),
            "parts_fit": parts_fit,
            "warnings": warnings,
        }

    run_surface(work, json_output)


@app.command()
def generate(spec_file: Path = typer.Argument(...), out: Path = typer.Option(..., "--out"), route: bool = typer.Option(True, "--route/--no-route"), overwrite: bool = typer.Option(False, "--overwrite"), json_output: bool = JsonOpt) -> None:
    """Generate a KiCad project deterministically from a valid spec."""

    def work() -> dict[str, Any]:
        from pcbai_core.commands.generation import GenerateProjectCommand

        if not spec_file.exists():
            raise FileNotFoundError(f"spec file not found: {spec_file}")
        command = GenerateProjectCommand(spec_file.read_text(encoding="utf-8"), route=route, overwrite=overwrite)
        entry = apply_command(out, command, actor="human:cli")
        result = dict(command.result or {})
        journal_entry = entry.model_dump(mode="json")
        journal_entry["command"].pop("inverse", None)
        result["journal_entry"] = journal_entry
        return result

    run_surface(work, json_output)


@app.command()
def route(path: Path = PathArg, router: str = typer.Option("auto"), json_output: bool = JsonOpt) -> None:
    """Run autorouting; auto tries tscircuit, then optional external Freerouting."""
    def work() -> dict[str, Any]:
        from pcbai_core.commands.pcb import RouteNetCommand

        project = open_project(path)
        command = RouteNetCommand(router=router, target_path=project.pcb_path.name)
        entry = apply_command(project.sch_path, command, actor="human:cli")
        result = dict(command.result or {})
        journal_entry = entry.model_dump(mode="json")
        journal_entry["command"].pop("inverse", None)
        result["journal_entry"] = journal_entry
        return result

    run_surface(work, json_output)


@app.command()
def sync(path: Path = PathArg, route: bool = typer.Option(True, "--route/--no-route"), router: str = typer.Option("auto"), json_output: bool = JsonOpt) -> None:
    """Synchronize schematic connectivity into the PCB and optionally reroute it."""

    def work() -> dict[str, Any]:
        from pcbai_core.commands.pcb import SyncPcbCommand

        project = open_project(path)
        command = SyncPcbCommand(route=route, router=router)
        entry = apply_command(project.sch_path, command, actor="human:cli")
        result = dict(command.result or {})
        journal_entry = entry.model_dump(mode="json")
        journal_entry["command"].pop("inverse", None)
        result["journal_entry"] = journal_entry
        return result

    run_surface(work, json_output)


@app.command()
def pinmap(path: Path = PathArg, mcu_ref: str | None = typer.Option(None, "--mcu-ref"), output_dir: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:
    """Write pinmap.json, pins.h, and BOARD.md from the design graph."""

    def work() -> dict[str, Any]:
        graph = graph_payload(path)
        out = output_dir or artifact_dir(path, "firmware")
        paths = write_firmware_docs(graph, out, mcu_ref=mcu_ref)
        return {"output_dir": out, "rows": build_pinmap(graph, mcu_ref), **paths}

    run_surface(work, json_output)


@app.command(name="fab-review")
def fab_review(path: Path = PathArg, message: Path = typer.Option(..., "--message", help="Text file containing fabrication feedback."), output: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:
    """Parse fabrication feedback and write a draft reply for human review."""

    def work() -> dict[str, Any]:
        findings = parse_fab_review_file(message, pcb_path=open_project(path).pcb_path)
        target = output or artifact_dir(path, "fab-review") / "draft-reply.md"
        reply = write_draft_reply(findings, target)
        return {"findings": findings, "draft_reply": reply, "message": message}

    run_surface(work, json_output)


@library_app.command(name="import-lcsc")
def library_import_lcsc(lcsc: str = typer.Argument(...), output_dir: Path | None = typer.Option(None), overwrite: bool = typer.Option(False, "--overwrite"), json_output: bool = JsonOpt) -> None:
    """Import an LCSC symbol/footprint through the external easyeda2kicad executable."""

    def work() -> dict[str, Any]:
        from pcbai_core.commands.library import ImportLcscLibraryCommand

        root = Path.cwd()
        target_parent = output_dir or root / "build" / "pcbai" / "library"
        command = ImportLcscLibraryCommand(lcsc, target_parent, overwrite=overwrite)
        entry = apply_command(root, command, actor="human:cli")
        result = dict(command.result or {})
        journal_entry = entry.model_dump(mode="json")
        journal_entry["command"].pop("inverse", None)
        result["journal_entry"] = journal_entry
        return result

    run_surface(work, json_output)


@app.command()
def undo(path: Path = PathArg, n: int = typer.Argument(1), json_output: bool = JsonOpt) -> None:
    """Undo the newest successful invertible journal entries."""

    def work() -> dict[str, Any]:
        if n < 1:
            raise SurfaceError("invalid_arguments", "n must be at least 1", {"n": n})
        entries = [undo_last(path, actor="human:cli") for _ in range(n)]
        return {"undone": len(entries), "entries": entries}

    run_surface(work, json_output)


@app.command()
def journal(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Show the local command journal."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        journal_path = project.path / ".pcbai" / "journal.jsonl"
        entries = []
        if journal_path.exists():
            for line in journal_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    entries.append(json.loads(line))
        return {"journal": journal_path, "entries": entries}

    run_surface(work, json_output)


@app.command()
def release(path: Path = PathArg, version: str = typer.Option("draft"), signoff: str | None = typer.Option(None), check: bool = typer.Option(False, "--check", help="Validate a release directory or gerber zip instead of building a release."), json_output: bool = JsonOpt) -> None:
    """Build a fabrication release package, or validate JLCPCB upload readiness with --check."""

    def work() -> dict[str, Any]:
        if check:
            validation = validate_jlc_release(path)
            if not validation["ok"]:
                raise SurfaceError("invalid_release", "release is not ready for JLCPCB upload", validation)
            return validation
        if not signoff or not signoff.strip():
            raise SurfaceError("signoff_required", "Release requires explicit --signoff <name-or-email>.")
        project = project_at(path)
        report_path = project.path / "build" / "pcbai" / "gate" / "gate-report.json"
        if not report_path.exists():
            raise SurfaceError("invalid_state", "No gate report exists; run pcbai gate run first.", {"report": report_path})
        status = core_gate_status(report_path)
        if status.get("status") != GateStatus.signed_off.value:
            raise SurfaceError("invalid_state", "Gate is not signed off; run pcbai gate sign first.", status)
        report_data = json.loads(report_path.read_text(encoding="utf-8"))
        artifacts = [report_path]
        signoff_path = report_path.with_suffix(".signoff.json")
        if signoff_path.exists():
            artifacts.append(signoff_path)
        missing_fabrication: list[str] = []
        for key in ("gerbers_zip", "bom_csv", "cpl_csv"):
            value = (report_data.get("artifacts") or {}).get(key)
            artifact = Path(value) if value else None
            if artifact and artifact.exists() and artifact.is_file():
                artifacts.append(artifact)
            else:
                missing_fabrication.append(key)
        if missing_fabrication:
            raise SurfaceError("invalid_state", "The signed gate report is missing fabrication artifacts: " + ", ".join(missing_fabrication))
        manifest_value = (report_data.get("artifacts") or {}).get("manifest")
        manifest = Path(manifest_value) if manifest_value else None
        if manifest and manifest.exists() and manifest.is_file():
            artifacts.append(manifest)
        result = build_release_package(artifacts, project.path / "order", name=version)
        return {**result, "version": version, "signoff": signoff.strip()}

    run_surface(work, json_output)


@app.command()
def doctor(json_output: bool = JsonOpt) -> None:
    """Check local tool availability without contacting external services."""

    def work() -> dict[str, Any]:
        node = shutil.which("node")
        git = shutil.which("git")

        def executable_version(executable: str | None, args: list[str]) -> str | None:
            if not executable:
                return None
            import subprocess

            try:
                proc = subprocess.run([executable, *args], capture_output=True, text=True, check=False)
            except OSError:
                return None
            return (proc.stdout or proc.stderr).strip().splitlines()[0] if (proc.stdout or proc.stderr).strip() else None

        checks: dict[str, Any] = {
            "edition": product_edition(),
            "features": feature_registry(),
            "python": {"ok": sys.version_info >= (3, 10), "version": platform.python_version()},
            "kicad_cli": {"ok": False, "path": None},
            "git": {"ok": bool(git), "path": git, "version": executable_version(git, ["--version"])},
            "node": {"ok": bool(node), "path": node, "version": executable_version(node, ["--version"])},
        }
        try:
            cli = KiCadCli.discover()
            checks["kicad_cli"] = {"ok": True, "path": str(cli.executable), "version": cli.version()}
            checks["kicad_ipc"] = detect_ipc_adapter(cli.executable)
        except Exception as exc:
            checks["kicad_cli"]["message"] = str(exc)
            checks["kicad_ipc"] = detect_ipc_adapter(None)
        freerouting_path = os.environ.get("PCBAI_FREEROUTING") or shutil.which("freerouting-cli") or shutil.which("freerouting")
        freerouting_version = None
        if freerouting_path and freerouting_path.lower().endswith(".jar"):
            java = shutil.which("java")
            if java:
                freerouting_version = executable_version(java, ["-jar", freerouting_path, "-h"])
        elif freerouting_path:
            freerouting_version = executable_version(freerouting_path, ["-h"])
        checks["freerouting"] = {
            "ok": bool(freerouting_path),
            "path": freerouting_path,
            "required": False,
            "version": freerouting_version,
        }
        checks["parts_provider"] = {"ok": True, "provider": None}
        try:
            provider = provider_for(None)
            checks["parts_provider"]["provider"] = provider.name
        except Exception as exc:
            checks["parts_provider"] = {"ok": False, "message": str(exc)}
        snapshot_env = os.environ.get("PCBAI_PARTS_SNAPSHOT")
        snapshot: dict[str, Any] = {"configured": bool(snapshot_env), "path": snapshot_env, "source": "environment" if snapshot_env else "default-cache"}
        if snapshot_env:
            snapshot_path = Path(snapshot_env).expanduser()
            snapshot["exists"] = snapshot_path.exists()
            if snapshot_path.exists():
                mtime = datetime.fromtimestamp(snapshot_path.stat().st_mtime, timezone.utc)
                snapshot["mtime"] = mtime
                snapshot["age_days"] = round((datetime.now(timezone.utc) - mtime).total_seconds() / 86400, 3)
        else:
            from pcbai_core.parts.snapshot import (
                default_cache_dir,
                read_provenance,
                snapshot_age_days,
                snapshot_date_from_provenance,
            )

            cache_dir = default_cache_dir()
            record = read_provenance(cache_dir) or {}
            record_path = Path(str(record.get("path", ""))).expanduser() if record.get("path") else None
            age_days = snapshot_age_days(cache_dir)
            snapshot.update(
                {
                    "configured": bool(record_path and record_path.exists()),
                    "path": str(record_path) if record_path else None,
                    "exists": bool(record_path and record_path.exists()),
                    "snapshot_date": snapshot_date_from_provenance(record),
                    "published_at": record.get("published_at"),
                    "row_count": record.get("row_count"),
                    "size_bytes": record.get("size_bytes") or (record_path.stat().st_size if record_path and record_path.exists() else None),
                    "sha256": record.get("sha256"),
                    "age_days": age_days,
                    "stale": age_days is not None and age_days > 7,
                    "refresh_command": "pcbai parts update --force",
                }
            )
        checks["parts_snapshot"] = snapshot
        jlc_keys = {
            "app_id": bool(os.environ.get("JLC_OPEN_APP_ID") or os.environ.get("JLCPCB_APP_ID")),
            "access_key": bool(os.environ.get("JLC_OPEN_ACCESS_KEY") or os.environ.get("JLCPCB_ACCESS_KEY")),
            "secret_key": bool(os.environ.get("JLC_OPEN_SECRET_KEY") or os.environ.get("JLCPCB_SECRET_KEY")),
        }
        checks["jlc_open_api"] = {
            "configured": all(jlc_keys.values()),
            "keys": jlc_keys,
            "access": "apply for free developer access at https://api.jlcpcb.com; when parts.provider is jlc-open-api, configured keys enable live stock/price lookups for parts get and gate/BOM fitting",
            "live_access_tested": False,
        }
        checks["environment"] = {k: bool(os.environ.get(k)) for k in ["PCBAI_KICAD_CLI", "PCBAI_PARTS_SNAPSHOT", "PCBAI_PARTS_FIXTURE", "JLCPCB_APP_ID", "JLC_OPEN_APP_ID"]}
        checks["generated_at"] = datetime.now(timezone.utc)
        return checks

    run_surface(work, json_output)


@rotations_app.command(name="verify")
def rotations_verify(
    footprint: str = typer.Argument(..., help="KiCad footprint name verified by a human."),
    deg: float = typer.Option(..., "--deg", help="Verified JLC rotation correction in degrees."),
    by: str = typer.Option(..., "--by", help="Name of the human who verified the orientation."),
    rules: Path | None = typer.Option(None, "--rules", help="Rotation CSV to update; defaults to rules/rotations.csv."),
    json_output: bool = JsonOpt,
) -> None:
    """Record that a human verified one footprint's JLC orientation."""

    def work() -> dict[str, Any]:
        rule = record_verified_rotation(footprint, deg, by, rules)
        return {
            "footprint": footprint,
            "rotation": rule.rotation,
            "verified": rule.verified,
            "verified_by": rule.verified_by,
            "verified_at": rule.verified_at,
            "rules": rules or None,
        }

    run_surface(work, json_output)


@mcp_app.command(name="doctor")
def mcp_doctor(
    json_output: bool = JsonOpt,
    server_command: str | None = typer.Option(None, "--server-command", help="Override the MCP server command used by the host."),
) -> None:
    """Start the stdio server, list tools, and perform one read-only call."""

    def work() -> dict[str, Any]:
        try:
            import anyio
            from mcp import ClientSession
            from mcp.client.stdio import StdioServerParameters, stdio_client
        except ImportError as exc:
            raise SurfaceError("missing_dependency", "pcbai-mcp and its MCP SDK dependency are not installed") from exc

        if server_command:
            argv = shlex.split(server_command)
        else:
            executable = shutil.which("pcbai-mcp")
            argv = [executable] if executable else [sys.executable, "-m", "pcbai_mcp.server"]
        if not argv or not argv[0]:
            raise SurfaceError("bad_request", "MCP server command is empty")

        async def probe() -> dict[str, Any]:
            params = StdioServerParameters(command=argv[0], args=argv[1:], env=None)
            with builtins.open(os.devnull, "w", encoding="utf-8") as errlog:
                async with (
                    stdio_client(params, errlog=errlog) as (read_stream, write_stream),
                    ClientSession(read_stream, write_stream) as session,
                ):
                    await session.initialize()
                    tools_result = await session.list_tools()
                    tool_names = sorted(tool.name for tool in tools_result.tools)
                    with tempfile.TemporaryDirectory(prefix="pcbai-mcp-doctor-") as temp:
                        from pcbai_core.kicad.project import init_project

                        project = init_project(Path(temp) / "doctor", name="pcbai-mcp-doctor")
                        await session.call_tool("project_open", {"path": str(project.path)})
                        read_only = await session.call_tool("project_status", {})
                    structured = getattr(read_only, "structured_content", None) or getattr(read_only, "structuredContent", None) or {}
                    succeeded = not bool(getattr(read_only, "isError", False)) and bool(structured.get("ok", False))
                    return {
                        "command": argv,
                        "server_started": True,
                        "initialized": True,
                        "tools": tool_names,
                        "tool_count": len(tool_names),
                        "read_only_call": {
                            "tool": "project_status",
                            "succeeded": succeeded,
                            "result": structured,
                        },
                    }

        try:
            return anyio.run(probe)
        except Exception as exc:
            raise SurfaceError(
                "mcp_doctor_failed",
                f"MCP server did not complete startup/list-tools/read-only-call: {exc}",
                {"command": argv},
            ) from exc

    run_surface(work, json_output)


@mcp_app.command(name="serve")
def mcp_serve(json_output: bool = JsonOpt) -> None:
    """Run the PCBai MCP stdio server."""
    if json_output:
        emit(success({"command": "pcbai mcp serve", "transport": "stdio", "note": "omit --json to start the blocking server"}), True)
        return
    try:
        from pcbai_mcp.server import main as serve_main
    except ImportError:
        emit(failure(SurfaceError("missing_dependency", "pcbai-mcp is not installed")), True)
        return
    serve_main()


@app.command()
def serve(host: str = typer.Option("127.0.0.1"), port: int = typer.Option(8765), json_output: bool = JsonOpt) -> None:
    """Run the local FastAPI server used by the web app."""
    if json_output:
        typer.echo(json.dumps(success({"hint": "Run without --json to start the blocking server.", "host": host, "port": port}), indent=2))
        return
    try:
        import uvicorn
    except ImportError:
        emit(failure(SurfaceError("missing_dependency", "uvicorn is not installed; install pcbai-api.")), True)
        return
    try:
        from pcbai_api.app import api_token
    except ImportError:
        emit(failure(SurfaceError("missing_dependency", "pcbai-api is not installed")), True)
        return

    token = api_token()
    web_index = Path(__file__).resolve().parents[2] / "web" / "dist" / "index.html"
    if web_index.is_file():
        from urllib.parse import quote

        typer.echo(f"PCBai: http://{host}:{port}/app/?token={quote(token, safe='')}")
    else:
        typer.echo(f"PCBai API token: {token}")
        typer.echo("Build the web app with `pnpm --filter @pcbai/web build` to get a one-click local URL.")
    uvicorn.run("pcbai_api.app:app", host=host, port=port, reload=False, access_log=False)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
