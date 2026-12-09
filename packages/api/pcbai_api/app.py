"""Local FastAPI shell for PCBai.

The API intentionally mirrors the CLI/MCP surfaces and returns structured errors
when a core backend is not present. It binds to localhost by default via the CLI.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import json
import os
import secrets
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli
from pcbai_core.kicad.project import init_project, open_project
from pydantic import BaseModel

app = FastAPI(title="PCBai local API", version="0.1.0")


def serialize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize(v) for v in value]
    return value


def ok(data: Any = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": True}
    if data is not None:
        payload["data"] = serialize(data)
    return payload


def err(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message, "details": serialize(details or {})}}


def respond(fn: Callable[[], Any]) -> JSONResponse:
    try:
        return JSONResponse(ok(fn()))
    except FileNotFoundError as exc:
        return JSONResponse(err("not_found", str(exc)), status_code=404)
    except Exception as exc:
        if str(exc).startswith("not_implemented:"):
            code, status = "not_implemented", 501
        else:
            code = "not_found" if exc.__class__.__name__ == "ProjectError" else "backend_error"
            status = 404 if code == "not_found" else 500
        return JSONResponse(err(code, str(exc), {"type": exc.__class__.__name__}), status_code=status)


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


def not_implemented(command: str, candidates: list[str]) -> JSONResponse:
    return JSONResponse(
        err("not_implemented", f"The core implementation for '{command}' is not present in this checkout.", {"looked_for": candidates}),
        status_code=501,
    )


def call_core(command: str, candidates: list[str], *args: Any) -> JSONResponse:
    fn = core_function(candidates)
    if fn is None:
        return not_implemented(command, candidates)
    return respond(lambda: fn(*args))


def project(path: str):
    return open_project(Path(path).expanduser())


def project_id_for(path: Path) -> str:
    return hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]


def project_payload(path: str) -> dict[str, Any]:
    p = project(path)
    register_project(p)
    return {
        "id": project_id_for(p.sch_path),
        "path": p.path,
        "name": p.name,
        "kicad_version": p.kicad_version,
        "sch_path": p.sch_path,
        "pcb_path": p.pcb_path,
        "pro_path": p.pro_path,
        "pcbai_yaml": p.pcbai_yaml,
    }


def registry_file() -> Path:
    return Path.home() / ".pcbai" / "projects.json"


def load_registry() -> list[dict[str, Any]]:
    path = registry_file()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def write_registry(entries: list[dict[str, Any]]) -> None:
    path = registry_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2), encoding="utf-8")


def register_project(p: Any) -> None:
    project_id = project_id_for(p.sch_path)
    entries = [entry for entry in load_registry() if entry.get("id") != project_id]
    entries.append(
        {
            "id": project_id,
            "path": str(p.path),
            "open_path": str(p.sch_path),
            "name": p.name,
            "opened_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    write_registry(entries)


def list_registered_projects() -> list[dict[str, Any]]:
    payloads = []
    kept = []
    for entry in load_registry():
        try:
            payloads.append(project_payload(str(entry.get("open_path") or entry["path"])))
            kept.append(entry)
        except Exception:
            continue
    if len(kept) != len(load_registry()):
        write_registry(kept)
    return payloads


def project_from_key(key: str):
    for entry in load_registry():
        if key in {entry.get("id"), entry.get("name"), entry.get("path")}:
            return project(str(entry.get("open_path") or entry["path"]))
    candidate = Path(key).expanduser()
    if candidate.exists():
        return project(candidate)
    raise FileNotFoundError(f"unknown or unopened project: {key}")


def api_token() -> str:
    configured = os.environ.get("PCBAI_API_TOKEN")
    if configured:
        return configured
    token_file = Path.home() / ".pcbai" / "api-token"
    if token_file.exists():
        return token_file.read_text(encoding="utf-8").strip()
    token_file.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        token_file.parent.chmod(0o700)
    token = secrets.token_urlsafe(32)
    try:
        fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return token_file.read_text(encoding="utf-8").strip()
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(token + "\n")
    return token


def token_matches(candidate: str | None) -> bool:
    return bool(candidate) and secrets.compare_digest(candidate, api_token())


@app.middleware("http")
async def require_local_token(request: Request, call_next):
    if request.url.path in {"/health", "/auth/session"}:
        return await call_next(request)
    auth = request.headers.get("authorization", "")
    bearer = auth.removeprefix("Bearer ") if auth.startswith("Bearer ") else None
    if token_matches(bearer):
        return await call_next(request)
    return JSONResponse(err("unauthorized", "A valid PCBai API token is required."), status_code=401)


@app.get("/auth/session")
def read_auth_session(request: Request) -> JSONResponse:
    auth = request.headers.get("authorization", "")
    bearer = auth.removeprefix("Bearer ") if auth.startswith("Bearer ") else None
    if not token_matches(bearer):
        return JSONResponse(err("unauthorized", "No authenticated PCBai session."), status_code=401)
    return JSONResponse(ok({"authenticated": True}))


@app.post("/auth/session")
async def create_auth_session(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not token_matches(str(body.get("token", ""))):
        return JSONResponse(err("unauthorized", "Invalid PCBai API token."), status_code=401)
    return JSONResponse(ok({"authenticated": True}))


@app.get("/health")
def health() -> dict[str, Any]:
    return ok({"service": "pcbai-api", "version": "0.1.0"})


@app.post("/projects")
def create_project(path: str, name: str | None = None, overwrite: bool = False) -> JSONResponse:
    return respond(lambda: project_payload(str(init_project(path, name, overwrite).path)))


@app.get("/projects")
def list_projects() -> JSONResponse:
    return respond(list_registered_projects)


@app.post("/projects/open")
def open_existing_project(path: str) -> JSONResponse:
    return respond(lambda: project_payload(path))


@app.get("/projects/{key}")
def get_registered_project(key: str) -> JSONResponse:
    return respond(lambda: project_payload(str(project_from_key(key).path)))


@app.get("/projects/{key}/graph")
def get_registered_graph(key: str) -> JSONResponse:
    return respond(lambda: build_design_graph(project_from_key(key)))


@app.get("/projects/{key}/validation")
def get_registered_validation(key: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.models import Finding, Location, Severity

        p = project_from_key(key)
        graph = build_design_graph(p)
        findings = []
        for ref, comp in sorted(graph.components.items()):
            if not comp.footprint and not comp.dnp:
                findings.append(
                    Finding(
                        id=f"missing-footprint-{ref}",
                        severity=Severity.warning,
                        rule="missing-footprint",
                        message=f"{ref} has no footprint",
                        location=Location(ref=ref),
                        source="pcbai",
                    )
                )
            if ref not in graph.placements and comp.in_pos and not comp.dnp:
                findings.append(
                    Finding(
                        id=f"missing-placement-{ref}",
                        severity=Severity.warning,
                        rule="missing-placement",
                        message=f"{ref} is absent from the PCB",
                        location=Location(ref=ref),
                        source="pcbai",
                    )
                )
        return {"project": str(p.path), "generated_at": datetime.now(timezone.utc), "findings": findings}

    return respond(work)


@app.get("/projects/{key}/bom")
def get_registered_bom(key: str) -> JSONResponse:
    def work() -> Any:
        try:
            from pcbai_core.parts.bom import bom_lines_from_graph
        except ImportError as exc:
            raise RuntimeError("not_implemented: BOM extraction backend is not present") from exc
        return bom_lines_from_graph(build_design_graph(project_from_key(key)))

    return respond(work)


@app.get("/projects/{key}/gate")
def get_registered_gate(key: str) -> JSONResponse:
    def work() -> Any:
        try:
            from pcbai_core.fab.gate import run_gate
        except ImportError as exc:
            raise RuntimeError("not_implemented: order gate backend is not present") from exc
        project = project_from_key(key)
        report_path = project.path / "build" / "pcbai" / "gate" / "gate-report.json"
        if report_path.exists():
            from pcbai_core.models import GateReport

            return GateReport.model_validate_json(report_path.read_text(encoding="utf-8"))
        provider = None
        try:
            from pcbai_core.parts.select import provider_from_project

            provider = provider_from_project(project)
        except Exception:
            provider = None
        return run_gate(project, provider=provider, write_artifacts=False)

    return respond(work)


@app.get("/projects/{key}/fab-review")
def get_registered_fab_review(key: str, notes: str | None = None) -> JSONResponse:
    def work() -> Any:
        if notes is None or not notes.strip():
            raise ValueError("fab review requires the fab message text or a path to it")
        try:
            from pcbai_core.review.fab_review import parse_fab_review, parse_fab_review_file
        except ImportError as exc:
            raise RuntimeError("not_implemented: fab review backend is not present") from exc
        candidate = Path(notes).expanduser()
        if candidate.exists():
            return parse_fab_review_file(candidate)
        return parse_fab_review(notes)

    return respond(work)


@app.get("/projects/{key}/journal")
def get_registered_journal(key: str) -> JSONResponse:
    def work() -> list[dict[str, Any]]:
        p = project_from_key(key)
        jp = p.path / ".pcbai" / "journal.jsonl"
        return [json.loads(line) for line in jp.read_text(encoding="utf-8").splitlines() if line.strip()] if jp.exists() else []

    return respond(work)


@app.get("/projects/{key}/schematic")
def get_registered_schematic(key: str) -> FileResponse:
    return FileResponse(project_from_key(key).sch_path, media_type="text/plain")


@app.get("/projects/{key}/board")
def get_registered_board(key: str) -> FileResponse:
    return FileResponse(project_from_key(key).pcb_path, media_type="text/plain")


@app.get("/project")
def get_project(path: str = Query(...)) -> JSONResponse:
    return respond(lambda: project_payload(path))


@app.get("/project/status")
def get_status(path: str = Query(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        graph = build_design_graph(project(path))
        return {**project_payload(path), "components": len(graph.components), "nets": len(graph.nets)}

    return respond(work)


@app.get("/project/check")
def check_project(path: str = Query(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        graph = build_design_graph(project(path))
        findings = []
        for ref, comp in sorted(graph.components.items()):
            if not comp.footprint and not comp.dnp:
                findings.append({"severity": "warning", "rule": "missing-footprint", "message": f"{ref} has no footprint", "ref": ref})
            if ref not in graph.placements and comp.in_pos and not comp.dnp:
                findings.append({"severity": "warning", "rule": "missing-placement", "message": f"{ref} is absent from the PCB", "ref": ref})
        return {"summary": {"errors": 0, "warnings": len(findings), "infos": 0}, "findings": findings}

    return respond(work)


@app.post("/erc")
def run_erc(path: str) -> JSONResponse:
    return kicad_report(path, "erc")


@app.post("/drc")
def run_drc(path: str) -> JSONResponse:
    return kicad_report(path, "drc")


def kicad_report(path: str, kind: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = project(path)
        cli = KiCadCli.discover()
        outdir = p.path / "build" / "pcbai" / "reports"
        outdir.mkdir(parents=True, exist_ok=True)
        report = outdir / f"{kind}.json"
        proc = cli.erc(p.sch_path, report) if kind == "erc" else cli.drc(p.pcb_path, report, schematic_parity=True)
        return {"report": report, "exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}

    return respond(work)


@app.get("/graph")
def get_graph(path: str = Query(...)) -> JSONResponse:
    return respond(lambda: build_design_graph(project(path)))


@app.post("/render")
def render(path: str, side: str = "top", width: int = 1600, output: str | None = None) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = project(path)
        target = Path(output) if output else p.path / "build" / "pcbai" / "renders" / f"{p.name}-{side}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        KiCadCli.discover().render(p.pcb_path, target, side=side, width=width)
        return {"render": target, "side": side}

    return respond(work)


@app.post("/gerbers")
def export_gerbers(path: str, output: str | None = None) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = project(path)
        target = Path(output) if output else p.path / "build" / "pcbai" / "gerbers"
        target.mkdir(parents=True, exist_ok=True)
        cli = KiCadCli.discover()
        cli.export_gerbers(p.pcb_path, target)
        cli.export_drill(p.pcb_path, target)
        return {"directory": target, "files": sorted(x.name for x in target.iterdir())}

    return respond(work)


@app.post("/parts")
def resolve_parts(path: str) -> JSONResponse:
    return call_core("parts", ["pcbai_core.parts.resolve.resolve_parts", "pcbai_core.parts.resolve_parts"], project(path))


@app.post("/bom")
def generate_bom(path: str, output: str | None = None) -> JSONResponse:
    return call_core("bom", ["pcbai_core.fab.bom.generate_bom", "pcbai_core.fab.generate_bom"], project(path), Path(output) if output else None)


@app.post("/cpl")
def generate_cpl(path: str, output: str | None = None) -> JSONResponse:
    return call_core("cpl", ["pcbai_core.fab.cpl.generate_cpl", "pcbai_core.fab.generate_cpl"], project(path), Path(output) if output else None)


@app.post("/gate")
def evaluate_gate(path: str) -> JSONResponse:
    return call_core("gate", ["pcbai_core.validators.gate.evaluate_gate", "pcbai_core.validators.evaluate_gate"], project(path))


@app.post("/generate")
def generate_design(path: str, spec_file: str | None = None) -> JSONResponse:
    return call_core("generate", ["pcbai_core.gen.generate.generate_design", "pcbai_core.gen.generate_design"], project(path), Path(spec_file) if spec_file else None)


@app.post("/route")
def route_board(path: str, router: str = "auto") -> JSONResponse:
    return call_core("route", ["pcbai_core.route.route_board", "pcbai_core.routing.route.route_board"], project(path), router)


@app.get("/pinmap")
def pinmap(path: str = Query(...)) -> JSONResponse:
    candidates = ["pcbai_core.firmware.pinmap.generate_pinmap", "pcbai_core.firmware.generate_pinmap"]
    fn = core_function(candidates)
    if fn:
        return respond(lambda: fn(project(path)))

    def fallback() -> dict[str, Any]:
        graph = build_design_graph(project(path))
        return {name: [pin.model_dump(mode="json") for pin in net.pins] for name, net in graph.nets.items()}

    return respond(fallback)


@app.post("/fab-review")
def fab_review(path: str, notes: str | None = None) -> JSONResponse:
    return call_core("fab-review", ["pcbai_core.review.fab.review_fab_feedback", "pcbai_core.review.review_fab_feedback"], project(path), Path(notes) if notes else None)


@app.get("/library")
def inspect_library(action: str = "list", query: str | None = None) -> JSONResponse:
    return call_core("library", ["pcbai_core.gen.library.inspect_library", "pcbai_core.blocks.inspect_library"], action, query)


@app.get("/journal")
def read_journal(path: str = Query(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = project(path)
        jp = p.path / ".pcbai" / "journal.jsonl"
        import json

        entries = [json.loads(line) for line in jp.read_text(encoding="utf-8").splitlines() if line.strip()] if jp.exists() else []
        return {"journal": jp, "entries": entries}

    return respond(work)


@app.post("/release")
def create_release(path: str, signoff: str | None = None) -> JSONResponse:
    if not signoff:
        return JSONResponse(err("signoff_required", "Release requires explicit human signoff."), status_code=400)
    return call_core("release", ["pcbai_core.fab.release.create_release", "pcbai_core.fab.create_release"], project(path), signoff)
