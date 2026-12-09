"""PCBai MCP stdio server.

The server speaks newline-delimited JSON-RPC 2.0 on stdin/stdout.  Tool results are
structured payloads; backend absence is reported explicitly instead of guessed.
"""

from __future__ import annotations

import importlib
import json
import platform
import shutil
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli
from pcbai_core.kicad.project import init_project, open_project
from pydantic import BaseModel

SERVER_NAME = "pcbai"
SERVER_VERSION = "0.1.0"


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


def ok(data: Any = None, **extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"ok": True}
    if data is not None:
        result["data"] = serialize(data)
    result.update(serialize(extra))
    return result


def err(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message, "details": serialize(details or {})}}


def core_function(candidates: list[str]) -> Callable[..., Any] | None:
    for dotted in candidates:
        module_name, _, attr = dotted.rpartition(".")
        try:
            value = getattr(importlib.import_module(module_name), attr)
        except (ImportError, AttributeError):
            continue
        if callable(value):
            return value
    return None


def call_core(command: str, candidates: list[str], *args: Any, **kwargs: Any) -> Any:
    fn = core_function(candidates)
    if fn is None:
        return err(
            "not_implemented",
            f"The core implementation for '{command}' is not present in this checkout.",
            {"command": command, "looked_for": candidates},
        )
    try:
        return ok(fn(*args, **kwargs))
    except Exception as exc:
        return err("backend_error", str(exc), {"type": exc.__class__.__name__})


def project(path: str | Path):
    return open_project(Path(path).expanduser())


def project_payload(path: str | Path) -> dict[str, Any]:
    p = project(path)
    return {
        "path": p.path,
        "name": p.name,
        "kicad_version": p.kicad_version,
        "schematic": p.sch_path,
        "pcb": p.pcb_path,
        "project_file": p.pro_path,
        "config": p.pcbai_yaml,
    }


def graph(path: str | Path):
    return build_design_graph(project(path))


def report(path: str, kind: str) -> dict[str, Any]:
    p = project(path)
    cli = KiCadCli.discover()
    outdir = p.path / "build" / "pcbai" / "reports"
    outdir.mkdir(parents=True, exist_ok=True)
    target = outdir / f"{kind}.json"
    proc = cli.erc(p.sch_path, target) if kind == "erc" else cli.drc(p.pcb_path, target, schematic_parity=True)
    data = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    return {"report": target, "exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr, "kicad_report": data}


def invoke(callback: Callable[..., Any], **kwargs: Any) -> dict[str, Any]:
    try:
        return ok(callback(**kwargs))
    except Exception as exc:
        code = "not_found" if exc.__class__.__name__ in {"ProjectError", "FileNotFoundError"} else "backend_error"
        return err(code, str(exc), {"type": exc.__class__.__name__})


def status(path: str) -> dict[str, Any]:
    g = graph(path)
    return {**project_payload(path), "components": len(g.components), "nets": len(g.nets)}


def check(path: str) -> dict[str, Any]:
    g = graph(path)
    findings = []
    for ref, comp in sorted(g.components.items()):
        if not comp.footprint and not comp.dnp:
            findings.append({"severity": "warning", "rule": "missing-footprint", "message": f"{ref} has no footprint", "ref": ref})
        if ref not in g.placements and comp.in_pos and not comp.dnp:
            findings.append({"severity": "warning", "rule": "missing-placement", "message": f"{ref} is absent from the PCB", "ref": ref})
    return {"summary": {"errors": 0, "warnings": len(findings), "infos": 0}, "findings": findings}


def render(path: str, side: str = "top", width: int = 1600, output: str | None = None) -> dict[str, Any]:
    p = project(path)
    target = Path(output) if output else p.path / "build" / "pcbai" / "renders" / f"{p.name}-{side}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    KiCadCli.discover().render(p.pcb_path, target, side=side, width=width)
    return {"render": target, "side": side}


def gerbers(path: str, output: str | None = None) -> dict[str, Any]:
    p = project(path)
    target = Path(output) if output else p.path / "build" / "pcbai" / "gerbers"
    target.mkdir(parents=True, exist_ok=True)
    cli = KiCadCli.discover()
    cli.export_gerbers(p.pcb_path, target)
    cli.export_drill(p.pcb_path, target)
    return {"directory": target, "files": sorted(x.name for x in target.iterdir())}


def pinmap(path: str) -> dict[str, Any]:
    candidates = ["pcbai_core.firmware.pinmap.generate_pinmap", "pcbai_core.firmware.generate_pinmap"]
    fn = core_function(candidates)
    if fn:
        return fn(project(path))
    g = graph(path)
    return {name: [pin.model_dump(mode="json") for pin in net.pins] for name, net in g.nets.items()}


def journal(path: str) -> dict[str, Any]:
    p = project(path)
    jp = p.path / ".pcbai" / "journal.jsonl"
    entries = [json.loads(line) for line in jp.read_text(encoding="utf-8").splitlines() if line.strip()] if jp.exists() else []
    return {"journal": jp, "entries": entries}


def doctor() -> dict[str, Any]:
    result: dict[str, Any] = {
        "python": {"ok": sys.version_info >= (3, 10), "version": platform.python_version()},
        "git": {"ok": bool(shutil.which("git")), "path": shutil.which("git")},
        "kicad_cli": {"ok": False, "path": None},
    }
    try:
        cli = KiCadCli.discover()
        result["kicad_cli"] = {"ok": True, "path": str(cli.executable), "version": cli.version()}
    except Exception as exc:
        result["kicad_cli"]["message"] = str(exc)
    return result


def missing_project_backend(command: str, candidates: list[str]):
    return lambda path: call_core(command, candidates, project(path))


TOOLS: dict[str, tuple[str, Callable[..., Any]]] = {
    "pcbai_init_project": ("Create a blank KiCad/PCBai project.", lambda path, name=None, overwrite=False: ok(project_payload(init_project(path, name, overwrite).path))),
    "pcbai_open_project": ("Open and summarize a KiCad/PCBai project.", lambda path: invoke(lambda path: project_payload(path), path=path)),
    "pcbai_project_status": ("Return project and graph status.", lambda path: invoke(status, path=path)),
    "pcbai_check_project": ("Run deterministic local consistency checks.", lambda path: invoke(check, path=path)),
    "pcbai_run_erc": ("Run KiCad ERC through external kicad-cli.", lambda path: invoke(report, path=path, kind="erc")),
    "pcbai_run_drc": ("Run KiCad DRC through external kicad-cli.", lambda path: invoke(report, path=path, kind="drc")),
    "pcbai_render_board": ("Render the PCB through external kicad-cli.", lambda path, side="top", width=1600, output=None: invoke(render, path=path, side=side, width=width, output=output)),
    "pcbai_design_graph": ("Return the derived design graph.", lambda path: invoke(graph, path=path)),
    "pcbai_resolve_parts": ("Resolve BOM parts using the core parts backend.", lambda path: call_core("parts", ["pcbai_core.parts.resolve.resolve_parts", "pcbai_core.parts.resolve_parts"], project(path))),
    "pcbai_generate_bom": ("Generate a JLCPCB BOM using the core fabrication backend.", lambda path, output=None: call_core("bom", ["pcbai_core.fab.bom.generate_bom", "pcbai_core.fab.generate_bom"], project(path), Path(output) if output else None)),
    "pcbai_generate_cpl": ("Generate a JLCPCB CPL using the core fabrication backend.", lambda path, output=None: call_core("cpl", ["pcbai_core.fab.cpl.generate_cpl", "pcbai_core.fab.generate_cpl"], project(path), Path(output) if output else None)),
    "pcbai_export_gerbers": ("Export Gerber/drill files through external kicad-cli.", lambda path, output=None: invoke(gerbers, path=path, output=output)),
    "pcbai_evaluate_gate": ("Evaluate the release gate using core validators.", lambda path: call_core("gate", ["pcbai_core.validators.gate.evaluate_gate", "pcbai_core.validators.evaluate_gate"], project(path))),
    "pcbai_validate_spec": ("Validate a generation spec using core.", lambda path, spec_file=None: call_core("spec", ["pcbai_core.gen.spec.validate_spec", "pcbai_core.gen.validate_spec"], project(path), Path(spec_file) if spec_file else None)),
    "pcbai_generate_design": ("Generate a design using the deterministic core generator.", lambda path, spec_file=None: call_core("generate", ["pcbai_core.gen.generate.generate_design", "pcbai_core.gen.generate_design"], project(path), Path(spec_file) if spec_file else None)),
    "pcbai_route_board": ("Run autorouting using the configured router backend.", lambda path, router="auto": call_core("route", ["pcbai_core.route.route_board", "pcbai_core.routing.route.route_board"], project(path), router)),
    "pcbai_generate_pinmap": ("Generate a firmware pin map; falls back to net/pin extraction.", lambda path: invoke(pinmap, path=path)),
    "pcbai_review_fab_feedback": ("Review fabrication feedback using core.", lambda path, notes=None: call_core("fab-review", ["pcbai_core.review.fab.review_fab_feedback", "pcbai_core.review.review_fab_feedback"], project(path), Path(notes) if notes else None)),
    "pcbai_inspect_library": ("Inspect the deterministic block library using core.", lambda action="list", query=None: call_core("library", ["pcbai_core.gen.library.inspect_library", "pcbai_core.blocks.inspect_library"], action, query)),
    "pcbai_undo_command": ("Undo a journaled mutation using core.", lambda path, command_id=None: call_core("undo", ["pcbai_core.commands.undo.undo_command", "pcbai_core.commands.undo_command"], project(path), command_id)),
    "pcbai_read_journal": ("Read the project command journal.", lambda path: invoke(journal, path=path)),
    "pcbai_create_release": ("Create a release only with explicit human signoff.", lambda path, signoff: err("signoff_required", "signoff must be a non-empty human name or email") if not signoff else call_core("release", ["pcbai_core.fab.release.create_release", "pcbai_core.fab.create_release"], project(path), signoff)),
    "pcbai_doctor": ("Check local executable availability.", lambda: invoke(doctor)),
}


def tool_list() -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "description": description,
            "inputSchema": {"type": "object", "additionalProperties": True},
        }
        for name, (description, _) in sorted(TOOLS.items())
    ]


def response(request_id: Any, result: Any = None, error: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    return payload


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    request_id = request.get("id")
    method = request.get("method")
    params = request.get("params") or {}
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return response(
            request_id,
            {
                "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "capabilities": {"tools": {}},
            },
        )
    if method == "ping":
        return response(request_id, {})
    if method == "tools/list":
        return response(request_id, {"tools": tool_list()})
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in TOOLS:
            result = err("unknown_tool", f"Unknown PCBai tool: {name}")
        else:
            try:
                result = serialize(TOOLS[name][1](**arguments))
            except TypeError as exc:
                result = err("invalid_arguments", str(exc))
            except Exception as exc:
                result = err("internal_error", str(exc), {"type": exc.__class__.__name__})
        return response(
            request_id,
            {
                "content": [{"type": "text", "text": json.dumps(result, indent=2, sort_keys=True)}],
                "structuredContent": result,
                "isError": not bool(result.get("ok")),
            },
        )
    return response(request_id, error={"code": -32601, "message": f"method not found: {method}"})


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            reply = handle(request)
        except Exception as exc:
            reply = response(None, error={"code": -32603, "message": str(exc), "data": traceback.format_exc(limit=2)})
        if reply is not None:
            sys.stdout.write(json.dumps(serialize(reply), separators=(",", ":")) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
