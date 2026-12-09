"""User-facing PCBai command line interface."""

from __future__ import annotations

import importlib
import json
import os
import platform
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import typer
import yaml
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli, KiCadError
from pcbai_core.kicad.project import ProjectError, init_project, open_project
from pydantic import BaseModel

app = typer.Typer(help="PCBai: KiCad/JLCPCB orderability and agent workflow tools.", no_args_is_help=True)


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
    if isinstance(value, dict):
        return {str(k): serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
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
    if isinstance(exc, (ProjectError, KiCadError, FileNotFoundError, yaml.YAMLError)):
        return {"ok": False, "error": {"code": exc.__class__.__name__, "message": str(exc), "details": {}}}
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


def project_at(path: Path):
    return open_project(path)


def core_function(candidates: list[str]) -> Callable[..., Any] | None:
    for dotted in candidates:
        module_name, _, attr = dotted.rpartition(".")
        try:
            fn = getattr(importlib.import_module(module_name), attr)
        except (ImportError, AttributeError):
            continue
        if callable(fn):
            return fn
    return None


def call_core(command: str, candidates: list[str], *args: Any, **kwargs: Any) -> Any:
    fn = core_function(candidates)
    if fn is None:
        raise SurfaceError(
            "not_implemented",
            f"The core implementation for '{command}' is not present in this checkout.",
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


def kicad_report(path: Path, kind: str) -> dict[str, Any]:
    project = project_at(path)
    cli = KiCadCli.discover()
    outdir = artifact_dir(path, "reports")
    report = outdir / f"{kind}.json"
    proc = cli.erc(project.sch_path, report) if kind == "erc" else cli.drc(project.pcb_path, report, schematic_parity=True)
    data = {}
    if report.exists():
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SurfaceError("invalid_backend_report", f"kicad-cli wrote invalid JSON: {exc}") from exc
    return {
        "report": report,
        "exit_code": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "kicad_report": data,
    }


PathArg = typer.Argument(Path("."), help="KiCad project directory or file.")
JsonOpt = typer.Option(False, "--json", help="Emit machine-readable JSON.")


@app.command()
def init(path: Path = typer.Argument(..., help="Directory to initialize."), name: str | None = typer.Option(None), overwrite: bool = typer.Option(False), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Create a blank KiCad project and pcbai.yaml."""
    run_surface(lambda: project_payload(init_project(path, name=name, overwrite=overwrite).path), json_output, lambda r: typer.echo(f"Initialized {r['data']['path']}"))


@app.command()
def open(path: Path = PathArg, json_output: bool = JsonOpt) -> None:  # noqa: A001
    """Open and summarize a project."""
    run_surface(lambda: project_payload(path), json_output, lambda r: typer.echo(f"{r['data']['name']} at {r['data']['path']}"))


@app.command()
def status(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Show project, graph, journal, and artifact status."""

    def work() -> dict[str, Any]:
        payload = project_payload(path)
        graph = graph_payload(path)
        root = Path(payload["path"])
        journal = root / ".pcbai" / "journal.jsonl"
        build = root / "build" / "pcbai"
        return {
            **payload,
            "components": len(graph.components),
            "nets": len(graph.nets),
            "journal_entries": sum(1 for _ in journal.open()) if journal.exists() else 0,
            "artifacts": sorted(p.name for p in build.iterdir()) if build.exists() else [],
        }

    run_surface(work, json_output, lambda r: typer.echo(f"{r['data']['components']} components, {r['data']['nets']} nets"))


@app.command()
def check(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Run lightweight deterministic project consistency checks."""

    def work() -> dict[str, Any]:
        graph = graph_payload(path)
        findings = []
        for ref, comp in sorted(graph.components.items()):
            if not comp.footprint and not comp.dnp:
                findings.append({"severity": "warning", "rule": "missing-footprint", "message": f"{ref} has no footprint", "ref": ref})
            if ref not in graph.placements and comp.in_pos and not comp.dnp:
                findings.append({"severity": "warning", "rule": "missing-placement", "message": f"{ref} is absent from the PCB", "ref": ref})
        return {"summary": {"errors": 0, "warnings": len(findings), "infos": 0}, "findings": findings}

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
def render(path: Path = PathArg, side: str = typer.Option("top"), output: Path | None = typer.Option(None), width: int = typer.Option(1600), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Render the board using external kicad-cli."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        target = output or artifact_dir(path, "renders") / f"{project.name}-{side}.png"
        KiCadCli.discover().render(project.pcb_path, target, side=side, width=width)
        return {"render": target, "side": side}

    run_surface(work, json_output)


@app.command()
def graph(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Emit the derived design graph."""
    run_surface(lambda: graph_payload(path), True)


@app.command()
def parts(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Resolve BOM parts through the core parts backend when available."""
    run_surface(lambda: call_core("parts", ["pcbai_core.parts.resolve.resolve_parts", "pcbai_core.parts.resolve_parts"], project_at(path)), json_output)


@app.command()
def bom(path: Path = PathArg, output: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Generate a JLCPCB BOM through the core fabrication backend when available."""
    run_surface(lambda: call_core("bom", ["pcbai_core.fab.bom.generate_bom", "pcbai_core.fab.generate_bom"], project_at(path), output), json_output)


@app.command()
def cpl(path: Path = PathArg, output: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Generate a JLCPCB CPL through the core fabrication backend when available."""
    run_surface(lambda: call_core("cpl", ["pcbai_core.fab.cpl.generate_cpl", "pcbai_core.fab.generate_cpl"], project_at(path), output), json_output)


@app.command()
def gerbers(path: Path = PathArg, output: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Export Gerber and drill files using external kicad-cli."""

    def work() -> dict[str, Any]:
        project = project_at(path)
        target = output or artifact_dir(path, "gerbers")
        cli = KiCadCli.discover()
        cli.export_gerbers(project.pcb_path, target)
        cli.export_drill(project.pcb_path, target)
        return {"directory": target, "files": sorted(p.name for p in target.iterdir())}

    run_surface(work, json_output)


@app.command()
def gate(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Evaluate the fabrication release gate through core when available."""
    run_surface(lambda: call_core("gate", ["pcbai_core.validators.gate.evaluate_gate", "pcbai_core.validators.evaluate_gate"], project_at(path)), json_output)


@app.command()
def spec(path: Path = PathArg, spec_file: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Validate a design specification through core when available."""
    run_surface(lambda: call_core("spec", ["pcbai_core.gen.spec.validate_spec", "pcbai_core.gen.validate_spec"], project_at(path), spec_file), json_output)


@app.command()
def generate(path: Path = PathArg, spec_file: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Generate a design through the deterministic generator when available."""
    run_surface(lambda: call_core("generate", ["pcbai_core.gen.generate.generate_design", "pcbai_core.gen.generate_design"], project_at(path), spec_file), json_output)


@app.command()
def route(path: Path = PathArg, router: str = typer.Option("auto"), json_output: bool = JsonOpt) -> None:
    """Run autorouting through the router backend when available."""
    run_surface(lambda: call_core("route", ["pcbai_core.route.route_board", "pcbai_core.routing.route.route_board"], project_at(path), router), json_output)


@app.command()
def pinmap(path: Path = PathArg, json_output: bool = JsonOpt) -> None:
    """Emit MCU pin mapping through core when available, otherwise derive net/pin data."""
    candidates = ["pcbai_core.firmware.pinmap.generate_pinmap", "pcbai_core.firmware.generate_pinmap"]
    if core_function(candidates):
        run_surface(lambda: call_core("pinmap", candidates, project_at(path)), json_output)
    else:
        run_surface(lambda: {name: [p.model_dump(mode="json") for p in net.pins] for name, net in graph_payload(path).nets.items()}, json_output)


@app.command(name="fab-review")
def fab_review(path: Path = PathArg, notes: Path | None = typer.Option(None), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Review fabrication feedback through core when available."""
    run_surface(lambda: call_core("fab-review", ["pcbai_core.review.fab.review_fab_feedback", "pcbai_core.review.review_fab_feedback"], project_at(path), notes), json_output)


@app.command()
def library(action: str = typer.Argument("list"), query: str | None = typer.Argument(None), json_output: bool = JsonOpt) -> None:
    """Inspect the deterministic block library through core when available."""
    run_surface(lambda: call_core("library", ["pcbai_core.gen.library.inspect_library", "pcbai_core.blocks.inspect_library"], action, query), json_output)


@app.command()
def undo(path: Path = PathArg, command_id: str | None = typer.Argument(None), json_output: bool = JsonOpt) -> None:
    """Undo a journaled mutation through core when available."""
    run_surface(lambda: call_core("undo", ["pcbai_core.commands.undo.undo_command", "pcbai_core.commands.undo_command"], project_at(path), command_id), json_output)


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
def release(path: Path = PathArg, signoff: str | None = typer.Option(None), json_output: bool = JsonOpt) -> None:  # noqa: B008
    """Build a fabrication release through core when available; never signs off implicitly."""
    if not signoff:
        result = {"ok": False, "error": {"code": "signoff_required", "message": "Release requires explicit --signoff <name-or-email>.", "details": {}}}
        emit(result, True)
        return
    run_surface(lambda: call_core("release", ["pcbai_core.fab.release.create_release", "pcbai_core.fab.create_release"], project_at(path), signoff), json_output)


@app.command()
def doctor(json_output: bool = JsonOpt) -> None:
    """Check local tool availability without contacting external services."""

    def work() -> dict[str, Any]:
        checks: dict[str, Any] = {
            "python": {"ok": sys.version_info >= (3, 10), "version": platform.python_version()},
            "kicad_cli": {"ok": False, "path": None},
            "git": {"ok": bool(shutil.which("git")), "path": shutil.which("git")},
        }
        try:
            cli = KiCadCli.discover()
            checks["kicad_cli"] = {"ok": True, "path": str(cli.executable), "version": cli.version()}
        except Exception as exc:
            checks["kicad_cli"]["message"] = str(exc)
        checks["environment"] = {k: bool(os.environ.get(k)) for k in ["PCBAI_KICAD_CLI", "LCSC_API_KEY"]}
        if not all(v["ok"] for k, v in checks.items() if isinstance(v, dict) and "ok" in v):
            raise SurfaceError("environment_incomplete", "One or more local tool checks failed.", checks)
        return checks

    run_surface(work, json_output)


@app.command()
def mcp(json_output: bool = JsonOpt) -> None:
    """Print instructions for running the MCP stdio server."""
    payload = success({"command": "pcbai-mcp", "transport": "stdio", "claude_setup": "claude mcp add pcbai -- pcbai-mcp"})
    emit(payload, True)


@app.command()
def serve(host: str = typer.Option("127.0.0.1"), port: int = typer.Option(8765), json_output: bool = JsonOpt) -> None:
    """Run the local FastAPI server."""
    if json_output:
        typer.echo(json.dumps(success({"hint": "Run without --json to start the blocking server.", "host": host, "port": port}), indent=2))
        return
    try:
        import uvicorn
    except ImportError:
        emit(failure(SurfaceError("missing_dependency", "uvicorn is not installed; install pcbai-api.")), True)
        return
    from pcbai_api.app import api_token

    typer.echo(f"PCBai API token: {api_token()}")
    typer.echo("Paste this token into the web app sign-in screen. Set PCBAI_API_TOKEN to use a fixed token.")
    uvicorn.run("pcbai_api.app:app", host=host, port=port, reload=False)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
