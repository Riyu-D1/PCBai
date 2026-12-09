"""Official MCP SDK stdio server for PCBai.

The server keeps the currently opened project as process-local state. Tools return a
structured envelope; unavailable core algorithms are explicit ``not_implemented``
errors rather than fabricated results.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from pcbai_core.commands.base import COMMAND_TYPES
from pcbai_core.commands.journal import JournalError, apply_command, undo_last
from pcbai_core.fab.export import export_fabrication_files
from pcbai_core.fab.gate import apply_signoff, evaluate_gate, validate_signoff, write_gate_report
from pcbai_core.fab.jlc import write_jlc_bom, write_jlc_cpl
from pcbai_core.firmware.pinmap import write_firmware_docs
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli, KiCadError
from pcbai_core.kicad.project import (
    ProjectError,
    open_project,
    read_pcbai_yaml,
    write_pcbai_yaml,
)
from pcbai_core.models import (
    ArtifactSet,
    BomLine,
    Component,
    Finding,
    FindingSource,
    GateReport,
    LibraryType,
    Project,
    Severity,
    Summary,
)
from pcbai_core.parts.fit import find_alternatives, score_fit
from pcbai_core.parts.fixture import FixturePartsProvider
from pcbai_core.parts.jlc_api import JlcOpenApiClient
from pcbai_core.parts.provider import PartsProvider
from pcbai_core.parts.snapshot import SnapshotPartsProvider
from pcbai_core.review.fab_review import (
    generate_draft_reply,
    parse_fab_review,
    parse_fab_review_file,
    write_draft_reply,
)
from pcbai_core.validators import check_dfm, check_parity, check_review, run_drc, run_erc
from pydantic import BaseModel

SERVER_NAME = "pcbai"
SERVER_VERSION = "0.1.0"
GATE_REPORT_RELATIVE = Path("build/pcbai/gate-report.json")
FINDINGS_RELATIVE = Path(".pcbai/findings.json")


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ToolResult(BaseModel):
    ok: bool
    data: Any = None
    error: ErrorBody | None = None


class ToolFailure(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def serialize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): serialize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [serialize(item) for item in value]
    return value


def success(data: Any = None) -> ToolResult:
    return ToolResult(ok=True, data=serialize(data))


def failure(code: str, message: str, details: dict[str, Any] | None = None) -> CallToolResult:
    payload = {
        "ok": False,
        "error": {"code": code, "message": message, "details": serialize(details or {})},
    }
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload, indent=2, sort_keys=True))],
        structuredContent=payload,
        isError=True,
    )


def capture(callback: Callable[[], Any]) -> ToolResult:
    try:
        return success(callback())
    except ToolFailure as exc:
        return failure(exc.code, str(exc), exc.details)
    except NotImplementedError as exc:
        return failure("not_implemented", str(exc) or "the requested core algorithm is not implemented")
    except (ProjectError, FileNotFoundError) as exc:
        return failure("not_found", str(exc), {"type": exc.__class__.__name__})
    except (ValueError, JournalError) as exc:
        return failure("invalid_state", str(exc), {"type": exc.__class__.__name__})
    except Exception as exc:
        return failure("backend_error", str(exc), {"type": exc.__class__.__name__})


def not_implemented(feature: str) -> ToolResult:
    return failure(
        "not_implemented",
        f"{feature} is not implemented in pcbai-core yet; no result was fabricated.",
        {"feature": feature},
    )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def deep_merge(target: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_merge(target[key], value)
        else:
            target[key] = value
    return target


def ref_key(ref: str) -> tuple[str, int, str]:
    prefix = "".join(char for char in ref if char.isalpha())
    digits = "".join(char for char in ref if char.isdigit())
    return prefix, int(digits or 0), ref


class PCBaiState:
    def __init__(self) -> None:
        self.project: Project | None = None
        self.findings_by_source: dict[str, list[Finding]] = {}

    def open(self, path: str | Path) -> Project:
        self.project = open_project(path)
        self.findings_by_source = {}
        return self.project

    def require_project(self) -> Project:
        if self.project is None:
            raise ToolFailure(
                "no_project",
                "no project is open in this MCP server process; call project_open first",
            )
        self.project = open_project(self.project.path)
        return self.project

    def graph(self):
        return build_design_graph(self.require_project())

    def output_path(self, output: str | None, default: Path) -> Path:
        project = self.require_project()
        if output is None:
            path = default
        else:
            path = Path(output).expanduser()
            if not path.is_absolute():
                path = project.path / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def findings_path(self) -> Path:
        return self.require_project().path / FINDINGS_RELATIVE

    def record_findings(self, source: str, findings: list[Finding]) -> None:
        self.findings_by_source[source] = findings
        path = self.findings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        all_findings = [
            finding
            for source_name in sorted(self.findings_by_source)
            for finding in self.findings_by_source[source_name]
        ]
        payload = {
            "project": str(self.require_project().path),
            "generated_at": utc_now(),
            "sources": {
                source_name: serialize(Summary.from_findings(items))
                for source_name, items in sorted(self.findings_by_source.items())
            },
            "summary": serialize(Summary.from_findings(all_findings)),
        }
        path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    def gate_report_path(self, report_path: str | None = None) -> Path:
        project = self.require_project()
        if report_path is None:
            return project.path / GATE_REPORT_RELATIVE
        path = Path(report_path).expanduser()
        return path if path.is_absolute() else project.path / path


def project_payload(project: Project) -> dict[str, Any]:
    return {
        "path": project.path,
        "name": project.name,
        "kicad_version": project.kicad_version,
        "schematic": project.sch_path,
        "pcb": project.pcb_path,
        "project_file": project.pro_path,
        "plan": project.pcbai_yaml,
    }


def local_finding(rule: str, message: str, ref: str | None = None) -> Finding:
    from pcbai_core.models import Location

    return Finding(
        severity=Severity.warning,
        rule=rule,
        message=message,
        location=Location(ref=ref),
        source=FindingSource.pcbai,
    )


def provider_for_project(project: Project) -> PartsProvider:
    config = project.pcbai_yaml.get("parts") or {}
    if not isinstance(config, dict):
        raise ToolFailure("invalid_plan", "project plan parts section must be an object")
    provider_name = str(config.get("provider") or "fixture")
    raw_path = (
        config.get("database")
        or config.get("db_path")
        or config.get("fixture_db")
        or config.get("snapshot_db")
    )

    if provider_name in {"fixture", "fixture-sqlite"}:
        if not raw_path:
            raise ToolFailure(
                "backend_unavailable",
                "the fixture parts provider requires parts.database (or db_path) in pcbai.yaml",
            )
        path = Path(str(raw_path)).expanduser()
        if not path.is_absolute():
            path = project.path / path
        return FixturePartsProvider(path)

    if provider_name in {"snapshot", "snapshot-sqlite"}:
        if not raw_path:
            raise ToolFailure(
                "backend_unavailable",
                "the snapshot parts provider requires parts.database (or snapshot_db) in pcbai.yaml",
            )
        path = Path(str(raw_path)).expanduser()
        if not path.is_absolute():
            path = project.path / path
        return SnapshotPartsProvider(path, config.get("snapshot_date"))

    if provider_name in {"jlc_api", "jlc-open-api"}:
        app_id = os.environ.get("JLC_OPEN_APP_ID")
        access_key = os.environ.get("JLC_OPEN_ACCESS_KEY")
        secret_key = os.environ.get("JLC_OPEN_SECRET_KEY")
        if not (app_id and access_key and secret_key):
            raise ToolFailure(
                "backend_unavailable",
                "JLC Open API credentials are not configured in the environment",
            )
        return JlcOpenApiClient(app_id=app_id, access_key=access_key, secret_key=secret_key)

    raise ToolFailure(
        "backend_unavailable",
        f"unsupported parts provider {provider_name!r}",
        {"supported": ["fixture", "snapshot", "jlc_api"]},
    )


def bom_lines_for_project(project: Project) -> tuple[list[BomLine], str | None]:
    graph = build_design_graph(project)
    groups: dict[tuple[str, str, str | None, bool], list[Component]] = {}
    for component in graph.components.values():
        if not component.in_bom:
            continue
        key = (component.value, component.footprint, component.lcsc, component.dnp)
        groups.setdefault(key, []).append(component)

    provider: PartsProvider | None = None
    provider_error: str | None = None
    lines: list[BomLine] = []
    for (value, footprint, lcsc, _dnp), components in sorted(
        groups.items(), key=lambda item: ref_key(item[1][0].ref)
    ):
        part = None
        if lcsc and not components[0].dnp:
            if provider is None and provider_error is None:
                try:
                    provider = provider_for_project(project)
                except ToolFailure as exc:
                    provider_error = str(exc)
            if provider is not None:
                part = provider.get_part(lcsc)
        fit = score_fit(components[0], part)
        required = len(components)
        if part is not None and part.stock is not None and part.stock < required:
            fit.status = fit.status.out_of_stock
            fit.notes.append(f"stock {part.stock} is below required {required}")
        if lcsc and part is None and provider_error:
            fit.notes.append(f"parts provider unavailable: {provider_error}")
        lines.append(
            BomLine(
                designators=sorted((component.ref for component in components), key=ref_key),
                value=value,
                footprint=footprint,
                lcsc=lcsc,
                qty=len(components),
                part=part,
                fit=fit,
            )
        )
    return lines, provider_error


def assembly_placements(graph: Any) -> list[Any]:
    """Placements the assembler is meant to populate."""
    result = []
    for placement in graph.placements.values():
        component = graph.components.get(placement.ref)
        if component is not None and (component.dnp or not component.in_pos):
            continue
        result.append(placement)
    return result


def create_server() -> MCPServer:
    server = MCPServer(name=SERVER_NAME, version=SERVER_VERSION)
    state = PCBaiState()

    @server.tool(name="project_open", structured_output=True)
    def project_open(path: str) -> ToolResult:
        """Open a KiCad/PCBai project and make it this process's current project."""
        return capture(lambda: project_payload(state.open(path)))

    @server.tool(name="project_status", structured_output=True)
    def project_status() -> ToolResult:
        """Return current project, graph counts, plan, and gate-file status."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            graph = state.graph()
            gate_path = project.path / GATE_REPORT_RELATIVE
            gate_status = None
            if gate_path.exists():
                try:
                    gate_status = GateReport.model_validate_json(
                        gate_path.read_text(encoding="utf-8")
                    ).status
                except Exception:
                    gate_status = "unparseable"
                else:
                    gate_status = getattr(gate_status, "value", gate_status)
            return {
                **project_payload(project),
                "components": len(graph.components),
                "nets": len(graph.nets),
                "placements": len(graph.placements),
                "gate_report": gate_path if gate_path.exists() else None,
                "gate_status": gate_status,
            }

        return capture(run)

    @server.tool(name="design_graph", structured_output=True)
    def design_graph() -> ToolResult:
        """Return the complete derived design graph for the open project."""
        return capture(lambda: state.graph())

    @server.tool(name="component_get", structured_output=True)
    def component_get(ref: str) -> ToolResult:
        """Return one component by reference designator."""

        def run() -> Any:
            component = state.graph().components.get(ref)
            if component is None:
                raise ToolFailure("not_found", f"component {ref!r} was not found", {"ref": ref})
            return component

        return capture(run)

    @server.tool(name="net_get", structured_output=True)
    def net_get(name: str) -> ToolResult:
        """Return one net by exact net name."""

        def run() -> Any:
            net = state.graph().nets.get(name)
            if net is None:
                raise ToolFailure("not_found", f"net {name!r} was not found", {"net": name})
            return net

        return capture(run)

    @server.tool(name="render", structured_output=True)
    def render(side: str = "top", width: int = 1600, output: str | None = None) -> ToolResult:
        """Render the current PCB through kicad-cli."""

        def run() -> dict[str, Any]:
            if side not in {"top", "bottom"}:
                raise ToolFailure("invalid_arguments", "side must be 'top' or 'bottom'", {"side": side})
            project = state.require_project()
            target = state.output_path(
                output, project.path / "build" / "pcbai" / "renders" / f"{project.name}-{side}.png"
            )
            try:
                proc = KiCadCli.discover().render(project.pcb_path, target, side=side, width=width)
            except KiCadError as exc:
                raise ToolFailure("dependency_missing", str(exc)) from exc
            return {"render": target, "side": side, "exit_code": proc.returncode}

        return capture(run)

    @server.tool(name="check_run", structured_output=True)
    def check_run() -> ToolResult:
        """Run deterministic local parity and design-review checks."""

        def run() -> dict[str, Any]:
            graph = state.graph()
            findings = check_parity(graph) + check_review(graph)
            for ref, comp in sorted(graph.components.items()):
                if not comp.footprint and not comp.dnp:
                    findings.append(
                        local_finding("missing-footprint", f"{ref} has no footprint", ref)
                    )
                if ref not in graph.placements and comp.in_pos and not comp.dnp:
                    findings.append(
                        local_finding("missing-placement", f"{ref} is absent from the PCB", ref)
                    )
            state.record_findings("check", findings)
            return {"summary": Summary.from_findings(findings)}

        return capture(run)

    @server.tool(name="erc_run", structured_output=True)
    def erc_run() -> ToolResult:
        """Run kicad-cli ERC and return adapted structured findings."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            try:
                findings = run_erc(
                    KiCadCli.discover(), project.sch_path, project.path / "build" / "pcbai" / "reports"
                )
            except KiCadError as exc:
                raise ToolFailure("dependency_missing", str(exc)) from exc
            state.record_findings("erc", findings)
            return {
                "summary": Summary.from_findings(findings),
                "report": project.path / "build" / "pcbai" / "reports" / "erc.json",
            }

        return capture(run)

    @server.tool(name="drc_run", structured_output=True)
    def drc_run(schematic_parity: bool = True) -> ToolResult:
        """Run kicad-cli DRC and return adapted structured findings."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            try:
                findings = run_drc(
                    KiCadCli.discover(),
                    project.pcb_path,
                    project.path / "build" / "pcbai" / "reports",
                    schematic_parity=schematic_parity,
                )
            except KiCadError as exc:
                raise ToolFailure("dependency_missing", str(exc)) from exc
            state.record_findings("drc", findings)
            return {
                "summary": Summary.from_findings(findings),
                "report": project.path / "build" / "pcbai" / "reports" / "drc.json",
            }

        return capture(run)

    @server.tool(name="commands_apply", structured_output=True)
    def commands_apply(
        commands: list[dict[str, Any]], actor: str = "agent:mcp", git_commit: bool = False
    ) -> ToolResult:
        """Apply invertible core command objects and append them to the project journal."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            entries: list[Any] = []
            errors: list[dict[str, Any]] = []
            for index, spec in enumerate(commands):
                try:
                    if not isinstance(spec, dict):
                        raise ToolFailure("invalid_arguments", "each command must be an object")
                    command_type = spec.get("type")
                    params = spec.get("params") or {}
                    cls = COMMAND_TYPES.get(str(command_type))
                    if cls is None:
                        raise ToolFailure(
                            "invalid_arguments",
                            f"unknown command type {command_type!r}",
                            {"supported": sorted(COMMAND_TYPES)},
                        )
                    command = cls.from_params(params, None)  # type: ignore[attr-defined]
                    entries.append(apply_command(project.path, command, actor=actor, git_commit=git_commit))
                except Exception as exc:
                    errors.append(
                        {
                            "index": index,
                            "code": exc.code if isinstance(exc, ToolFailure) else "backend_error",
                            "message": str(exc),
                        }
                    )
                    break
            if errors:
                raise ToolFailure(
                    "command_failed",
                    "one or more commands failed; earlier commands in this call remain journaled",
                    {"errors": errors, "applied": entries},
                )
            return {"applied": len(entries), "entries": entries}

        return capture(run)

    @server.tool(name="undo", structured_output=True)
    def undo(actor: str = "agent:mcp") -> ToolResult:
        """Undo the most recent successful invertible command."""
        return capture(lambda: undo_last(state.require_project().path, actor=actor))

    @server.tool(name="parts_search", structured_output=True)
    def parts_search(query: str, limit: int = 10) -> ToolResult:
        """Search the configured deterministic parts provider."""

        def run() -> dict[str, Any]:
            provider = provider_for_project(state.require_project())
            return {"query": query, "parts": provider.search(query, limit=limit)}

        return capture(run)

    @server.tool(name="parts_get", structured_output=True)
    def parts_get(lcsc: str) -> ToolResult:
        """Get one supplier part by exact LCSC code."""

        def run() -> Any:
            part = provider_for_project(state.require_project()).get_part(lcsc)
            if part is None:
                raise ToolFailure("not_found", f"part {lcsc!r} was not found", {"lcsc": lcsc})
            return part

        return capture(run)

    @server.tool(name="parts_alternatives", structured_output=True)
    def parts_alternatives(ref: str, limit: int = 5) -> ToolResult:
        """Return fitted supplier alternatives for a schematic component."""

        def run() -> dict[str, Any]:
            graph = state.graph()
            component = graph.components.get(ref)
            if component is None:
                raise ToolFailure("not_found", f"component {ref!r} was not found", {"ref": ref})
            provider = provider_for_project(state.require_project())
            alternatives = find_alternatives(component, provider, limit=limit)
            return {
                "ref": ref,
                "alternatives": [
                    {"part": part, "fit": fit} for part, fit in alternatives
                ],
            }

        return capture(run)

    @server.tool(name="bom_fit", structured_output=True)
    def bom_fit() -> ToolResult:
        """Fit the design BOM against configured supplier part data."""

        def run() -> dict[str, Any]:
            lines, provider_error = bom_lines_for_project(state.require_project())
            unfitted = [
                line
                for line in lines
                if line.fit.status.value in {"unfitted", "mismatch", "out_of_stock"}
            ]
            return {
                "lines": lines,
                "summary": {
                    "total": len(lines),
                    "unfitted": len(unfitted),
                    "provider_error": provider_error,
                },
            }

        return capture(run)

    @server.tool(name="bom_export", structured_output=True)
    def bom_export(output: str | None = None, max_refs_per_row: int = 200) -> ToolResult:
        """Write a JLCPCB BOM CSV from the current fitted BOM."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            lines, provider_error = bom_lines_for_project(project)
            target = state.output_path(output, project.path / "build" / "pcbai" / "bom.csv")
            written = write_jlc_bom(lines, target, max_refs_per_row=max_refs_per_row)
            return {"files": written, "line_count": len(lines), "provider_error": provider_error}

        return capture(run)

    @server.tool(name="cpl_export", structured_output=True)
    def cpl_export(
        output: str | None = None, rotation_corrections: dict[str, float] | None = None
    ) -> ToolResult:
        """Write a JLCPCB CPL/position CSV from extracted PCB placements."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            target = state.output_path(output, project.path / "build" / "pcbai" / "cpl.csv")
            graph = state.graph()
            placements = assembly_placements(graph)
            path = write_jlc_cpl(placements, target, rotation_corrections)
            return {"file": path, "placements": len(placements)}

        return capture(run)

    @server.tool(name="gerbers_export", structured_output=True)
    def gerbers_export(output_dir: str | None = None) -> ToolResult:
        """Export Gerber and drill files through kicad-cli and zip them."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            out = Path(output_dir).expanduser() if output_dir else project.path / "build" / "pcbai" / "fabrication"
            if not out.is_absolute():
                out = project.path / out
            try:
                return export_fabrication_files(project.pcb_path, out)
            except KiCadError as exc:
                raise ToolFailure("dependency_missing", str(exc)) from exc

        return capture(run)

    @server.tool(name="gate_run", structured_output=True)
    def gate_run() -> ToolResult:
        """Run supported validations, evaluate the fabrication gate, and write its report."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            reports_dir = project.path / "build" / "pcbai" / "reports"
            try:
                cli = KiCadCli.discover()
            except KiCadError as exc:
                raise ToolFailure("dependency_missing", str(exc)) from exc
            graph = state.graph()
            erc_findings = run_erc(cli, project.sch_path, reports_dir)
            drc_findings = run_drc(cli, project.pcb_path, reports_dir, schematic_parity=True)
            parity_findings = check_parity(graph)
            dfm_findings = check_dfm(project.pcb_path, graph)
            bom, _ = bom_lines_for_project(project)
            artifacts = ArtifactSet(
                gerbers_zip=str(project.path / "build" / "pcbai" / "fabrication" / f"{project.name}-gerbers.zip")
                if (project.path / "build" / "pcbai" / "fabrication" / f"{project.name}-gerbers.zip").exists()
                else None,
                bom_csv=str(project.path / "build" / "pcbai" / "bom.csv")
                if (project.path / "build" / "pcbai" / "bom.csv").exists()
                else None,
                cpl_csv=str(project.path / "build" / "pcbai" / "cpl.csv")
                if (project.path / "build" / "pcbai" / "cpl.csv").exists()
                else None,
            )
            fitted_lines = [line for line in bom if line.fit.status.value != "dnp"]
            report = GateReport(
                project=str(project.path),
                kicad_version=str(project.kicad_version) if project.kicad_version else None,
                erc=Summary.from_findings(erc_findings),
                drc=Summary.from_findings(drc_findings),
                parity=Summary.from_findings(parity_findings),
                dfm=dfm_findings,
                bom=bom,
                stock_ok=bool(fitted_lines)
                and all(line.part is not None and (line.part.stock or 0) > 0 for line in fitted_lines),
                extended_part_count=sum(
                    1 for line in bom if line.part and line.part.library_type == LibraryType.extended
                ),
                artifacts=artifacts,
            )
            report = evaluate_gate(report)
            output = write_gate_report(report, project.path / GATE_REPORT_RELATIVE)
            findings = erc_findings + drc_findings + parity_findings + dfm_findings
            state.record_findings("gate", findings)
            return {"report": report, "report_file": output}

        return capture(run)

    @server.tool(name="gate_status", structured_output=True)
    def gate_status(report_path: str | None = None) -> ToolResult:
        """Read the current gate report and signoff validity."""

        def run() -> dict[str, Any]:
            path = state.gate_report_path(report_path)
            if not path.exists():
                raise ToolFailure("not_found", f"gate report does not exist: {path}")
            report = GateReport.model_validate_json(path.read_text(encoding="utf-8"))
            return {
                "report": report,
                "report_file": path,
                "signoff_valid": validate_signoff(path),
            }

        return capture(run)

    @server.tool(name="gate_sign", structured_output=True)
    def gate_sign(actor: str, name: str, report_path: str | None = None) -> ToolResult:
        """Apply fabrication signoff only for an exact human actor with a non-empty name."""
        if actor != "human":
            return failure(
                "forbidden",
                "gate_sign actor must be exactly 'human'; agents cannot sign fabrication output",
                {"actor": actor},
            )
        if not name.strip():
            return failure("invalid_arguments", "gate_sign requires a non-empty human name")
        try:
            path = state.gate_report_path(report_path)
            report = apply_signoff(path, name.strip())
        except Exception as exc:
            return failure("invalid_state", str(exc), {"type": exc.__class__.__name__})
        return success({"report": report, "report_file": path, "signer": name.strip()})

    @server.tool(name="spec_validate", structured_output=True)
    def spec_validate(spec: dict[str, Any] | None = None, spec_file: str | None = None) -> ToolResult:
        """Validate a generation spec when core spec support exists."""
        return not_implemented("spec_validate")

    @server.tool(name="spec_expand", structured_output=True)
    def spec_expand(spec: dict[str, Any] | None = None, spec_file: str | None = None) -> ToolResult:
        """Expand a generation spec when core spec support exists."""
        return not_implemented("spec_expand")

    @server.tool(name="generate", structured_output=True)
    def generate(spec: dict[str, Any] | None = None, spec_file: str | None = None) -> ToolResult:
        """Generate a design when the deterministic core generator exists."""
        return not_implemented("generate")

    @server.tool(name="route_run", structured_output=True)
    def route_run(router: str = "auto") -> ToolResult:
        """Run board routing when a core router bridge exists."""
        return not_implemented("route_run")

    @server.tool(name="pinmap_export", structured_output=True)
    def pinmap_export(output_dir: str | None = None, mcu_ref: str = "U1") -> ToolResult:
        """Write pinmap.json, pins.h, and BOARD.md derived from the design graph."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            out = Path(output_dir).expanduser() if output_dir else project.path / "build" / "pcbai" / "firmware"
            if not out.is_absolute():
                out = project.path / out
            return {"files": write_firmware_docs(state.graph(), out, mcu_ref=mcu_ref)}

        return capture(run)

    @server.tool(name="fab_review", structured_output=True)
    def fab_review(
        text: str | None = None, path: str | None = None, output: str | None = None
    ) -> ToolResult:
        """Parse fabrication feedback deterministically and draft a human-reviewable reply."""

        def run() -> dict[str, Any]:
            if text is None and path is None:
                raise ToolFailure("invalid_arguments", "fab_review requires either text or path")
            if text is not None:
                findings = parse_fab_review(text)
            else:
                assert path is not None
                review_path = Path(path).expanduser()
                if not review_path.is_absolute():
                    review_path = state.require_project().path / review_path
                findings = parse_fab_review_file(review_path)
            result: dict[str, Any] = {
                "findings": findings,
                "draft_reply": generate_draft_reply(findings),
            }
            if output is not None:
                target = state.output_path(
                    output, state.require_project().path / "build" / "pcbai" / "fab-review-reply.md"
                )
                result["draft_file"] = write_draft_reply(findings, target)
            return result

        return capture(run)

    @server.tool(name="library_import_lcsc", structured_output=True)
    def library_import_lcsc(lcsc: str, output_dir: str | None = None) -> ToolResult:
        """Import an LCSC symbol/footprint when the core library importer exists."""
        return not_implemented("library_import_lcsc")

    @server.tool(name="plan_read", structured_output=True)
    def plan_read() -> ToolResult:
        """Read the current project's pcbai.yaml plan."""
        return capture(lambda: read_pcbai_yaml(state.require_project().path))

    @server.tool(name="plan_update", structured_output=True)
    def plan_update(patch: dict[str, Any], merge: bool = True) -> ToolResult:
        """Update pcbai.yaml with a JSON object patch, using deep merge by default."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            if not isinstance(patch, dict):
                raise ToolFailure("invalid_arguments", "patch must be an object")
            plan = read_pcbai_yaml(project.path)
            updated = deep_merge(plan, patch) if merge else dict(patch)
            write_pcbai_yaml(project.path, updated)
            state.project = open_project(project.path)
            return updated

        return capture(run)

    @server.resource("pcbai://project/plan", name="project_plan", mime_type="application/yaml")
    def project_plan_resource() -> str:
        try:
            project = state.require_project()
            return yaml.safe_dump(read_pcbai_yaml(project.path), sort_keys=False)
        except Exception as exc:
            return json.dumps({"ok": False, "error": {"code": "unavailable", "message": str(exc)}})

    @server.resource("pcbai://project/gate-report", name="gate_report", mime_type="application/json")
    def gate_report_resource() -> str:
        try:
            project = state.require_project()
            path = project.path / GATE_REPORT_RELATIVE
            if not path.exists():
                return json.dumps(
                    {"ok": False, "error": {"code": "not_found", "message": "gate report has not been written"}}
                )
            return path.read_text(encoding="utf-8")
        except Exception as exc:
            return json.dumps({"ok": False, "error": {"code": "unavailable", "message": str(exc)}})

    @server.resource("pcbai://project/findings", name="findings", mime_type="application/json")
    def findings_resource() -> str:
        try:
            project = state.require_project()
            path = project.path / FINDINGS_RELATIVE
            if path.exists():
                return path.read_text(encoding="utf-8")
            return json.dumps(
                {
                    "project": str(project.path),
                    "generated_at": None,
                    "sources": {},
                    "summary": serialize(Summary()),
                },
                indent=2,
                sort_keys=True,
            )
        except Exception as exc:
            return json.dumps({"ok": False, "error": {"code": "unavailable", "message": str(exc)}})

    return server


server = create_server()


def main() -> None:
    """Run the official SDK stdio transport used by the ``pcbai-mcp`` entrypoint."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
