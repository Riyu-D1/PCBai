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
from typing import TYPE_CHECKING, Any

import yaml
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from pcbai_core.commands.base import COMMAND_TYPES
from pcbai_core.commands.journal import JournalError, apply_command, read_journal, undo_last
from pcbai_core.commands.pcb import RefillZonesCommand, SyncPcbCommand
from pcbai_core.fab.export import export_fabrication_files
from pcbai_core.fab.gate import apply_signoff, validate_signoff
from pcbai_core.fab.gate import run_gate as core_run_gate
from pcbai_core.fab.jlc import write_jlc_bom, write_jlc_cpl
from pcbai_core.firmware.pinmap import write_firmware_docs
from pcbai_core.graph.build import cached_design_graph
from pcbai_core.kicad.cli import KiCadCli, KiCadError
from pcbai_core.kicad.project import (
    ProjectError,
    open_project,
)
from pcbai_core.models import (
    BomLine,
    Component,
    DesignGraph,
    Finding,
    FindingSource,
    GateReport,
    Placement,
    Project,
    Severity,
    Summary,
)
from pcbai_core.parts.fit import find_alternatives, score_fit
from pcbai_core.parts.jlc_api import JlcOpenApiClient
from pcbai_core.parts.provider import PartsProvider
from pcbai_core.parts.select import PartsProviderError
from pcbai_core.review.fab_review import (
    generate_draft_reply,
    parse_fab_review,
    parse_fab_review_file,
    write_draft_reply,
)
from pcbai_core.validators import check_parity, check_review, run_drc, run_erc
from pydantic import BaseModel

SERVER_NAME = "pcbai"
SERVER_VERSION = "0.1.0"
GATE_REPORT_RELATIVE = Path("build/pcbai/gate/gate-report.json")
FINDINGS_RELATIVE = Path(".pcbai/findings.json")


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ToolResult(BaseModel):
    ok: bool
    data: Any = None
    error: ErrorBody | None = None


if TYPE_CHECKING:
    # Error paths return CallToolResult so the SDK preserves is_error; the MCP
    # runtime rejects that accurate union in tool signatures, so runtime type
    # resolution intentionally sees only the structured success model.
    ToolResponse = ToolResult | CallToolResult
else:
    ToolResponse = ToolResult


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
        structured_content=payload,
        is_error=True,
    )


def capture(callback: Callable[[], Any]) -> ToolResponse:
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


def not_implemented(feature: str) -> ToolResponse:
    return failure(
        "not_implemented",
        f"{feature} is not implemented in pcbai-core yet; no result was fabricated.",
        {"feature": feature},
    )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def plan_path(project: Project) -> Path:
    return project.path / ".pcbai" / "PLAN.md"


def read_plan(project: Project) -> dict[str, Any]:
    path = plan_path(project)
    return {
        "path": path,
        "exists": path.exists(),
        "content": path.read_text(encoding="utf-8") if path.exists() else "",
    }


def update_plan(project: Project, section: str, content: str, actor: str, append: bool = True) -> dict[str, Any]:
    if not section.strip():
        raise ToolFailure("invalid_arguments", "section must be non-empty")
    if actor != "manager" and not append:
        raise ToolFailure("forbidden", "non-manager actors may only append to PLAN.md", {"actor": actor})
    path = plan_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.exists() else "# PCBai plan\n"
    heading = f"## {section.strip()}"
    block = content.rstrip() + "\n"
    lines = existing.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.strip() == heading), None)
    if start is not None:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        if append:
            lines.insert(end, block)
        else:
            lines[start + 1:end] = [block]
        updated = "".join(lines)
    else:
        if not existing.endswith("\n"):
            existing += "\n"
        updated = existing + "\n" + heading + "\n\n" + block
    path.write_text(updated, encoding="utf-8")
    return read_plan(project)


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
        self.project = open_project(self.project.sch_path)
        return self.project

    def graph(self) -> DesignGraph:
        return cached_design_graph(self.require_project())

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


def provider_for_project(project: Project, auto_download_snapshot: bool = False) -> PartsProvider:
    from pcbai_core.parts.select import provider_from_environment, provider_from_project

    try:
        return provider_from_environment()
    except PartsProviderError:
        pass
    try:
        return provider_from_project(project, auto_download_snapshot=auto_download_snapshot)
    except PartsProviderError as exc:
        raise ToolFailure("backend_unavailable", str(exc)) from exc


def bom_lines_for_project(project: Project, auto_download_snapshot: bool = False) -> tuple[list[BomLine], str | None]:
    graph = cached_design_graph(project)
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
                    provider = provider_for_project(project, auto_download_snapshot=auto_download_snapshot)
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


def assembly_placements(graph: DesignGraph) -> list[Placement]:
    """Placements the assembler is meant to populate."""
    result = []
    for placement in graph.placements.values():
        component = graph.components.get(placement.ref)
        if component is not None and (component.dnp or not component.in_pos):
            continue
        result.append(placement)
    return result

DIRECTORY_COMMAND_TYPES = {"import_lcsc_library"}


def create_server() -> MCPServer:
    server = MCPServer(name=SERVER_NAME, version=SERVER_VERSION)
    state = PCBaiState()

    @server.tool(name="project_open", structured_output=True)
    def project_open(path: str) -> ToolResponse:
        """Open a KiCad/PCBai project and make it this process's current project."""
        return capture(lambda: project_payload(state.open(path)))

    @server.tool(name="project_status", structured_output=True)
    def project_status() -> ToolResponse:
        """Return current project, graph counts, plan, and gate-file status."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            graph = state.graph()
            gate_path = project.path / GATE_REPORT_RELATIVE
            gate_status: str | None = None
            if gate_path.exists():
                try:
                    gate_status = GateReport.model_validate_json(
                        gate_path.read_text(encoding="utf-8")
                    ).status.value
                except Exception:
                    gate_status = "unparseable"
            return {
                **project_payload(project),
                "components": len(graph.components),
                "nets": len(graph.nets),
                "placements": len(graph.placements),
                "journal_len": len(read_journal(project.path)),
                "gate_report": gate_path if gate_path.exists() else None,
                "gate_status": gate_status,
            }

        return capture(run)

    @server.tool(name="design_graph", structured_output=True)
    def design_graph(
        include: list[str] | None = None, offset: int = 0, limit: int | None = None
    ) -> ToolResponse:
        """Return the derived design graph, optionally limited to selected collections."""

        def run() -> dict[str, Any]:
            graph = serialize(state.graph())
            allowed = {"components", "nets", "placements", "board_outline", "layers"}
            selected = include or sorted(key for key in graph if key in allowed)
            unknown = sorted(set(selected) - allowed)
            if unknown:
                raise ToolFailure("invalid_arguments", "unknown design_graph include values", {"unknown": unknown})
            result: dict[str, Any] = {}
            for key in selected:
                value = graph.get(key, {})
                if isinstance(value, dict):
                    items = sorted(value.items())
                    end = None if limit is None else offset + limit
                    value = dict(items[offset:end])
                result[key] = value
            result["pagination"] = {"offset": offset, "limit": limit}
            return result

        return capture(run)

    @server.tool(name="component_get", structured_output=True)
    def component_get(ref: str) -> ToolResponse:
        """Return one component by reference designator."""

        def run() -> Any:
            component = state.graph().components.get(ref)
            if component is None:
                raise ToolFailure("not_found", f"component {ref!r} was not found", {"ref": ref})
            return component

        return capture(run)

    @server.tool(name="net_get", structured_output=True)
    def net_get(name: str) -> ToolResponse:
        """Return one net by exact net name."""

        def run() -> Any:
            net = state.graph().nets.get(name)
            if net is None:
                raise ToolFailure("not_found", f"net {name!r} was not found", {"net": name})
            return net

        return capture(run)

    @server.tool(name="render", structured_output=True)
    def render(
        target: str = "pcb_top",
        crop: dict[str, Any] | None = None,
        width: int = 1600,
        output: str | None = None,
    ) -> ToolResponse:
        """Render schematic or PCB views through kicad-cli."""

        def run() -> dict[str, Any]:
            if crop:
                raise ToolFailure(
                    "not_implemented",
                    "crop rendering is not implemented; render the full view instead",
                    {"crop": crop},
                )
            project = state.require_project()
            try:
                cli = KiCadCli.discover()
            except KiCadError as exc:
                raise ToolFailure("dependency_missing", str(exc)) from exc
            if target == "sch":
                out_dir = state.output_path(output, project.path / "build" / "pcbai" / "renders" / "schematic")
                out_dir.mkdir(parents=True, exist_ok=True)
                proc = cli.run(["sch", "export", "svg", "--output", str(out_dir), str(project.sch_path)], check=True)
                expected = out_dir / f"{project.sch_path.stem}.svg"
                svg_path: Path | None
                if expected.exists():
                    svg_path = expected
                else:
                    svgs = sorted(out_dir.glob("*.svg"), key=lambda path: path.stat().st_mtime_ns, reverse=True)
                    svg_path = svgs[0] if svgs else None
                return {"png_path": None, "svg_path": svg_path, "exit_code": proc.returncode}
            if target not in {"pcb_top", "pcb_bottom", "pcb_3d"}:
                raise ToolFailure(
                    "invalid_arguments",
                    "target must be one of sch, pcb_top, pcb_bottom, pcb_3d",
                    {"target": target},
                )
            path = state.output_path(
                output, project.path / "build" / "pcbai" / "renders" / f"{project.name}-{target}.png"
            )
            args = ["pcb", "render", "--width", str(width), "--output", str(path)]
            if target == "pcb_bottom":
                args.extend(["--side", "bottom"])
            if target == "pcb_3d":
                args.extend(["--perspective", "--rotate", "-45,0,45"])
            args.append(str(project.pcb_path))
            proc = cli.run(args, check=True)
            return {"png_path": path, "svg_path": None, "exit_code": proc.returncode}

        return capture(run)

    @server.tool(name="check_run", structured_output=True)
    def check_run() -> ToolResponse:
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
    def erc_run() -> ToolResponse:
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
    def drc_run(schematic_parity: bool = True) -> ToolResponse:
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

    @server.tool(name="refill_zones", structured_output=True)
    def refill_zones_tool(actor: str = "agent:mcp") -> ToolResponse:
        """Refill copper zones as one journaled, undoable PCB command."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            entry = apply_command(project.sch_path, RefillZonesCommand(), actor=actor)
            return {"entry": entry}

        return capture(run)

    @server.tool(name="pcb_sync", structured_output=True)
    def pcb_sync(route: bool = True, router: str = "auto", actor: str = "agent:mcp") -> ToolResponse:
        """Synchronize schematic connectivity into the PCB, insert missing footprints, and optionally reroute."""

        def run() -> dict[str, Any]:
            if router not in {"auto", "tscircuit", "freerouting"}:
                raise ToolFailure("invalid_arguments", "router must be auto, tscircuit, or freerouting")
            project = state.require_project()
            command = SyncPcbCommand(route=route, router=router)
            entry = apply_command(project.sch_path, command, actor=actor)
            result = dict(command.result or {})
            journal_entry = entry.model_dump(mode="json")
            journal_entry["command"].pop("inverse", None)
            result["journal_entry"] = journal_entry
            return result

        return capture(run)

    @server.tool(name="commands_apply", structured_output=True)
    def commands_apply(
        commands: list[dict[str, Any]], actor: str = "agent:mcp", git_commit: bool = False
    ) -> ToolResponse:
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
                    if command.type == "generate_project":
                        raise ToolFailure(
                            "invalid_arguments",
                            "generate_project is not valid in commands_apply because its output directory cannot be scoped here; use the generate tool",
                        )
                    execution_target = project.path if command.type in DIRECTORY_COMMAND_TYPES else project.sch_path
                    entries.append(apply_command(execution_target, command, actor=actor, git_commit=git_commit))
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

    @server.tool(name="spec_blocks", structured_output=True)
    def spec_blocks() -> ToolResponse:
        """List the tested generation block catalog with parameters and ports."""

        def run() -> dict[str, Any]:
            root = None
            for parent in Path(__file__).resolve().parents:
                candidate = parent / "blocks"
                if candidate.is_dir() and any(candidate.glob("*/block.yaml")):
                    root = candidate
                    break
            if root is None:
                raise ToolFailure(
                    "dependency_missing",
                    "generation block catalog not found; install PCBai editable from the repository checkout",
                )
            blocks = []
            for path in sorted(root.glob("*/block.yaml")):
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                if not isinstance(data, dict):
                    continue
                blocks.append(
                    {
                        "type": data.get("block"),
                        "spec_version": data.get("spec_version"),
                        "description": data.get("description"),
                        "params": data.get("params") or {},
                        "ports": data.get("ports") or {},
                        "layout_hints": data.get("layout_hints") or {},
                        "rationale": data.get("rationale"),
                        "catalog_file": str(path),
                    }
                )
            return {"blocks": blocks, "count": len(blocks)}

        return capture(run)

    @server.tool(name="journal_read", structured_output=True)
    def journal_read(
        limit: int | None = None,
        actor: str | None = None,
        include_inverse: bool = False,
    ) -> ToolResponse:
        """Read journaled project mutations; large inverse snapshots are summarized unless requested."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            if limit is not None and limit < 1:
                raise ToolFailure("invalid_arguments", "limit must be positive when provided")
            entries = list(read_journal(project.path))
            if actor is not None:
                entries = [entry for entry in entries if entry.command.actor == actor]
            if limit is not None:
                entries = entries[-limit:]
            payload = []
            for entry in entries:
                item = entry.model_dump(mode="json")
                command = item.get("command")
                if isinstance(command, dict):
                    inverse = command.pop("inverse", None)
                    if include_inverse:
                        if inverse is not None:
                            command["inverse"] = inverse
                    elif inverse is not None:
                        summary: dict[str, Any] = {"present": True}
                        if isinstance(inverse, dict):
                            summary["keys"] = sorted(str(key) for key in inverse)
                            snapshot = inverse.get("snapshot")
                            if isinstance(snapshot, str):
                                summary["snapshot_chars"] = len(snapshot)
                        command["inverse_summary"] = summary
                payload.append(item)
            return {"entries": payload, "count": len(payload)}

        return capture(run)

    @server.tool(name="undo", structured_output=True)
    def undo(n: int = 1, actor: str = "agent:mcp") -> ToolResponse:
        """Undo up to n recent successful invertible commands."""

        def run() -> dict[str, Any]:
            if n < 1:
                raise ToolFailure("invalid_arguments", "n must be at least 1", {"n": n})
            entries = []
            for _ in range(n):
                try:
                    entries.append(undo_last(state.require_project().sch_path, actor=actor))
                except JournalError as exc:
                    if entries and "nothing to undo" in str(exc):
                        break
                    raise
            return {"applied_inverses": len(entries), "entries": entries}

        return capture(run)

    @server.tool(name="parts_search", structured_output=True)
    def parts_search(
        query: str,
        package: str | None = None,
        part_class: str | None = None,
        in_stock: bool | None = None,
        limit: int = 10,
    ) -> ToolResponse:
        """Search the configured deterministic parts provider with explicit filters."""

        def run() -> dict[str, Any]:
            provider = provider_for_project(state.require_project())
            parts = provider.search(
                query,
                limit=limit,
                package=package,
                part_class=part_class,
                in_stock=in_stock,
            )
            return {"query": query, "parts": parts}

        return capture(run)

    @server.tool(name="parts_get", structured_output=True)
    def parts_get(lcsc: str, live: bool = False) -> ToolResponse:
        """Get one supplier part by exact LCSC code; live=true requires configured JLC credentials."""

        def run() -> Any:
            if live:
                app_id = os.environ.get("JLC_OPEN_APP_ID") or os.environ.get("JLCPCB_APP_ID")
                access_key = os.environ.get("JLC_OPEN_ACCESS_KEY") or os.environ.get("JLCPCB_ACCESS_KEY")
                secret_key = os.environ.get("JLC_OPEN_SECRET_KEY") or os.environ.get("JLCPCB_SECRET_KEY")
                if not (app_id and access_key and secret_key):
                    raise ToolFailure("backend_unavailable", "live JLC Open API credentials are not configured")
                provider: PartsProvider = JlcOpenApiClient(app_id=app_id, access_key=access_key, secret_key=secret_key)
            else:
                provider = provider_for_project(state.require_project())
            part = provider.get_part(lcsc)
            if part is None:
                raise ToolFailure("not_found", f"part {lcsc!r} was not found", {"lcsc": lcsc})
            return part

        return capture(run)

    @server.tool(name="parts_alternatives", structured_output=True)
    def parts_alternatives(ref: str, limit: int = 5) -> ToolResponse:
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
    def bom_fit(download_parts: bool = True) -> ToolResponse:
        """Fit the design BOM against supplier data, optionally downloading the dated snapshot on first use."""

        def run() -> dict[str, Any]:
            lines, provider_error = bom_lines_for_project(state.require_project(), auto_download_snapshot=download_parts)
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
    def bom_export(output: str | None = None, max_refs_per_row: int = 200) -> ToolResponse:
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
    ) -> ToolResponse:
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
    def gerbers_export(output_dir: str | None = None) -> ToolResponse:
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
    def gate_run(boards: int = 5, margin: float = 0.2, download_parts: bool = True) -> ToolResponse:
        """Run the full pre-order gate and write its canonical report."""

        def run() -> dict[str, Any]:
            if boards < 1:
                raise ToolFailure("invalid_arguments", "boards must be at least 1", {"boards": boards})
            if margin < 0:
                raise ToolFailure("invalid_arguments", "margin must not be negative", {"margin": margin})
            project = state.require_project()
            try:
                provider = provider_for_project(project, auto_download_snapshot=download_parts)
            except ToolFailure:
                provider = None
            report = core_run_gate(project, boards=boards, margin=margin, provider=provider, write_artifacts=True)
            findings = report.erc.findings + report.drc.findings + report.parity.findings + report.dfm
            state.record_findings("gate", findings)
            return {"report": report, "report_file": project.path / GATE_REPORT_RELATIVE}

        return capture(run)

    @server.tool(name="gate_status", structured_output=True)
    def gate_status(report_path: str | None = None) -> ToolResponse:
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
    def gate_sign(actor: str, name: str, report_path: str | None = None) -> ToolResponse:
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

    def read_spec_input(spec: dict[str, Any] | None, spec_file: str | None) -> tuple[dict[str, Any], str]:
        if spec is not None:
            import yaml

            return spec, yaml.safe_dump(spec, sort_keys=False)
        if spec_file:
            path = Path(spec_file).expanduser()
            if not path.exists():
                raise ToolFailure("not_found", f"spec file does not exist: {path}")
            import yaml

            text = path.read_text(encoding="utf-8")
            data = yaml.safe_load(text)
            if not isinstance(data, dict):
                raise ToolFailure("invalid_arguments", "spec YAML must contain a mapping")
            return data, text
        raise ToolFailure("invalid_arguments", "provide either spec or spec_file")

    @server.tool(name="spec_validate", structured_output=True)
    def spec_validate(spec: dict[str, Any] | None = None, spec_file: str | None = None) -> ToolResponse:
        """Validate a versioned generation spec."""

        def run() -> dict[str, Any]:
            from pcbai_core.gen.spec import validate_spec

            data, _ = read_spec_input(spec, spec_file)
            validated, errors = validate_spec(data)
            return {
                "ok": validated is not None and not errors,
                "errors": errors,
                "spec_version": validated.raw.get("spec_version") if validated else None,
                "blocks": len(validated.blocks) if validated else 0,
            }

        return capture(run)

    @server.tool(name="spec_expand", structured_output=True)
    def spec_expand(spec: dict[str, Any] | None = None, spec_file: str | None = None) -> ToolResponse:
        """Expand a valid generation spec into components and nets without writing files."""

        def run() -> dict[str, Any]:
            from pcbai_core.gen.expand import expand_spec
            from pcbai_core.gen.spec import validate_spec

            data, _ = read_spec_input(spec, spec_file)
            validated, errors = validate_spec(data)
            if validated is None or errors:
                raise ToolFailure("invalid_spec", "spec validation failed; expansion was not run", {"errors": errors})
            design = expand_spec(validated)
            warnings = list(design.warnings)
            parts_fit: list[dict[str, Any]] = []
            try:
                from pcbai_core.gen.parts_fit import parts_fit_for_expanded_design
                from pcbai_core.parts.select import provider_from_environment, provider_from_project

                parts_config = validated.raw.get("parts")
                database = parts_config.get("database") if isinstance(parts_config, dict) else None
                database_is_location = isinstance(database, str) and (Path(database).expanduser().is_absolute() or database.startswith("~"))
                if parts_config and (spec_file or database_is_location):
                    spec_path = Path(spec_file).expanduser().resolve() if spec_file else None
                    dummy = Project(
                        path=spec_path.parent if spec_path else Path.cwd(),
                        name=spec_path.stem if spec_path else "inline-spec",
                        sch_path=spec_path or Path.cwd() / "inline-spec.kicad_sch",
                        pcb_path=spec_path or Path.cwd() / "inline-spec.kicad_pcb",
                        pro_path=spec_path or Path.cwd() / "inline-spec.kicad_pro",
                        pcbai_yaml={"parts": parts_config},
                    )
                    provider = provider_from_project(dummy)
                else:
                    provider = provider_from_environment()
                parts_fit = parts_fit_for_expanded_design(design, provider)
            except Exception as exc:
                warnings.append(f"parts fit unavailable: {exc}")
            return {
                "components": [
                    {
                        "ref": component.ref,
                        "value": component.value,
                        "footprint": component.footprint,
                        "lcsc": component.fields.get("LCSC"),
                        "block": component.block_id,
                    }
                    for component in design.components
                ],
                "nets": {name: [list(pin) for pin in pins] for name, pins in sorted(design.nets.items())},
                "power_nets": sorted(design.power_nets),
                "parts_fit": parts_fit,
                "warnings": warnings,
            }

        return capture(run)

    @server.tool(name="generate", structured_output=True)
    def generate(
        spec: dict[str, Any] | None = None,
        spec_file: str | None = None,
        out_dir: str | None = None,
        route: bool = False,
        overwrite: bool = False,
    ) -> ToolResponse:
        """Generate a KiCad project from a valid spec; overwrite=true replaces the existing design files."""

        def run() -> dict[str, Any]:
            from pcbai_core.commands.generation import GenerateProjectCommand

            _, text = read_spec_input(spec, spec_file)
            if out_dir:
                output = Path(out_dir).expanduser()
            else:
                output = state.require_project().path / "build" / "pcbai" / "generated"
            command = GenerateProjectCommand(text, route=route, overwrite=overwrite)
            entry = apply_command(output, command, actor="agent:mcp")
            result = dict(command.result or {})
            journal_entry = entry.model_dump(mode="json")
            journal_entry["command"].pop("inverse", None)
            return {
                "project": result.get("project_dir"),
                "files": result.get("files", []),
                "warnings": result.get("warnings", []),
                "findings": [],
                "unrouted_nets": result.get("unrouted_nets", []),
                "router": result.get("router"),
                "journal_entry": journal_entry,
            }

        return capture(run)

    @server.tool(name="route_run", structured_output=True)
    def route_run(router: str = "auto") -> ToolResponse:
        """Route or re-route a generated project using its stored spec; existing copper is replaced."""

        def run() -> dict[str, Any]:
            if router not in {"auto", "tscircuit", "freerouting"}:
                raise ToolFailure("invalid_arguments", "router must be auto, tscircuit, or freerouting")
            from pcbai_core.commands.pcb import RouteNetCommand

            project = state.require_project()
            command = RouteNetCommand(router=router, target_path=project.pcb_path.name)
            entry = apply_command(project.sch_path, command, actor="agent:mcp")
            result = dict(command.result or {})
            journal_entry = entry.model_dump(mode="json")
            journal_entry["command"].pop("inverse", None)
            result["journal_entry"] = journal_entry
            return result

        return capture(run)

    @server.tool(name="pinmap_export", structured_output=True)
    def pinmap_export(output_dir: str | None = None, mcu_ref: str | None = None) -> ToolResponse:
        """Write pinmap.json, pins.h, and BOARD.md derived from the design graph."""

        def run() -> dict[str, Any]:
            project = state.require_project()
            out = Path(output_dir).expanduser() if output_dir else project.path / "build" / "pcbai" / "firmware"
            if not out.is_absolute():
                out = project.path / out
            files = write_firmware_docs(state.graph(), out, mcu_ref=mcu_ref)
            return {
                "pinmap_json": files.get("pinmap_json") or files.get("pinmap"),
                "pins_h": files.get("pins_h"),
                "board_md": files.get("board_md"),
                "files": files,
            }

        return capture(run)

    @server.tool(name="fab_review", structured_output=True)
    def fab_review(
        message: str | None = None,
        text: str | None = None,
        path: str | None = None,
        image_path: str | None = None,
        refs: list[str] | None = None,
        output: str | None = None,
    ) -> ToolResponse:
        """Parse fabrication feedback deterministically and draft a human-reviewable reply."""

        def run() -> dict[str, Any]:
            source_text = message if message is not None else text
            if source_text is None and path is None:
                raise ToolFailure("invalid_arguments", "fab_review requires either message/text or path")
            if source_text is not None:
                findings = parse_fab_review(source_text)
            else:
                assert path is not None
                review_path = Path(path).expanduser()
                if not review_path.is_absolute():
                    review_path = state.require_project().path / review_path
                findings = parse_fab_review_file(review_path)
            if refs:
                wanted = {ref.upper() for ref in refs}
                findings = [
                    finding
                    for finding in findings
                    if wanted.intersection(finding.refs or ([finding.ref] if finding.ref else []))
                ]
            result: dict[str, Any] = {
                "findings": findings,
                "draft_reply_md": generate_draft_reply(findings),
                "image_path": image_path,
            }
            if output is not None:
                target = state.output_path(
                    output, state.require_project().path / "build" / "pcbai" / "fab-review-reply.md"
                )
                result["draft_file"] = write_draft_reply(findings, target)
            return result

        return capture(run)

    @server.tool(name="library_import_lcsc", structured_output=True)
    def library_import_lcsc(lcsc: str, output_dir: str | None = None, overwrite: bool = False) -> ToolResponse:
        """Import an LCSC symbol/footprint through external easyeda2kicad."""

        def run() -> dict[str, Any]:
            from pcbai_core.commands.library import ImportLcscLibraryCommand

            project = state.require_project()
            target_parent = Path(output_dir).expanduser() if output_dir else project.path / "build" / "pcbai" / "library"
            if not target_parent.is_absolute():
                target_parent = project.path / target_parent
            command = ImportLcscLibraryCommand(lcsc, target_parent, overwrite=overwrite)
            entry = apply_command(project.path, command, actor="agent:mcp")
            result = dict(command.result or {})
            journal_entry = entry.model_dump(mode="json")
            journal_entry["command"].pop("inverse", None)
            result["journal_entry"] = journal_entry
            return result

        return capture(run)

    @server.tool(name="plan_read", structured_output=True)
    def plan_read() -> ToolResponse:
        """Read the project's single agent coordination plan, .pcbai/PLAN.md."""
        return capture(lambda: read_plan(state.require_project()))

    @server.tool(name="plan_update", structured_output=True)
    def plan_update(
        section: str,
        content: str,
        actor: str = "manager",
        append: bool = True,
    ) -> ToolResponse:
        """Update a PLAN.md section; non-manager actors are append-only."""
        return capture(lambda: update_plan(state.require_project(), section, content, actor, append))

    @server.resource("pcbai://project/plan", name="project_plan", mime_type="text/markdown")
    def project_plan_resource() -> str:
        try:
            plan = read_plan(state.require_project())
            if plan["exists"]:
                return str(plan["content"])
            return "# PCBai plan\n\nNo plan has been written yet.\n"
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
