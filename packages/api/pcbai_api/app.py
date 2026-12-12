# ruff: noqa: B008
"""Local FastAPI shell for PCBai.

The API intentionally mirrors the CLI/MCP surfaces and returns structured errors
when a core backend is not present. It binds to localhost by default via the CLI.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import threading
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from fastapi import Body, FastAPI, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from pcbai_core.fab.threed import footprint_model_report
from pcbai_core.features import feature_registry, product_edition
from pcbai_core.graph.build import cached_design_graph
from pcbai_core.kicad.cli import KiCadCli
from pcbai_core.kicad.project import (
    ProjectError,
    init_project,
    open_project,
    project_file_stems,
    schematic_hierarchy_files,
)
from pcbai_core.kicad.sexpr import SAtom, children, first_child, parse_file, write_node
from pcbai_core.models import Project
from pcbai_core.parts import provider_from_environment, provider_from_project
from pcbai_core.parts.select import PartsProviderError
from pcbai_core.parts.snapshot import (
    SnapshotPartsProvider,
    default_cache_dir,
    read_provenance,
    snapshot_date_from_provenance,
)
from pcbai_core.resources import resource_root
from pydantic import BaseModel

app = FastAPI(title="PCBai local API", version="0.1.0")

_MUTATION_LOCKS: dict[str, threading.Lock] = {}
_MUTATION_LOCKS_GUARD = threading.Lock()
_REGISTRY_LOCK = threading.RLock()


def mutation_lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _MUTATION_LOCKS_GUARD:
        return _MUTATION_LOCKS.setdefault(key, threading.Lock())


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
    except ValueError as exc:
        return JSONResponse(err("bad_request", str(exc)), status_code=400)
    except Exception as exc:
        if str(exc).startswith("not_implemented:"):
            code, status = "not_implemented", 501
        else:
            code = "not_found" if exc.__class__.__name__ == "ProjectError" else "backend_error"
            status = 404 if code == "not_found" else 500
        return JSONResponse(err(code, str(exc), {"type": exc.__class__.__name__}), status_code=status)


class ProjectSelectionError(ValueError):
    pass


class AmbiguousProjectError(ProjectSelectionError):
    pass


@app.exception_handler(ProjectSelectionError)
async def project_selection_handler(_request: Request, exc: ProjectSelectionError) -> JSONResponse:
    return JSONResponse(err("bad_request", str(exc)), status_code=400)


def project(path: str | Path) -> Project:
    return open_project(Path(path).expanduser())


def project_id_for(path: Path) -> str:
    return hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]


def _git_args(path: Path, *args: str) -> list[str]:
    # Repository-local core.fsmonitor can point at an executable. Projects opened
    # through the API are data, not trusted code, so command-line config must
    # disable that hook even when the repository config enables it.
    return ["git", "-c", "core.fsmonitor=false", "-C", str(path), *args]


def git_state_for(path: Path) -> dict[str, Any]:
    try:
        inside = subprocess.run(
            _git_args(path, "rev-parse", "--is-inside-work-tree"),
            capture_output=True,
            text=True,
            timeout=1,
            check=False,
        )
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return {"present": False, "branch": None, "dirty": None}
        branch_result = subprocess.run(
            _git_args(path, "branch", "--show-current"),
            capture_output=True,
            text=True,
            timeout=1,
            check=False,
        )
        branch = branch_result.stdout.strip()
        if not branch:
            head_result = subprocess.run(
                _git_args(path, "rev-parse", "--short", "HEAD"),
                capture_output=True,
                text=True,
                timeout=1,
                check=False,
            )
            branch = f"detached {head_result.stdout.strip()}" if head_result.returncode == 0 else "unknown"
        status = subprocess.run(
            _git_args(path, "status", "--porcelain"),
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return {"present": True, "branch": branch, "dirty": bool(status.stdout.strip()) if status.returncode == 0 else None}
    except (OSError, subprocess.TimeoutExpired):
        return {"present": False, "branch": None, "dirty": None}


def payload_for_project(p: Project) -> dict[str, Any]:
    source_paths = [p.pro_path, p.sch_path, p.pcb_path, p.path / "pcbai.yaml"]
    mtimes = [path.stat().st_mtime for path in source_paths if path.exists()]
    modified_at = datetime.fromtimestamp(max(mtimes), timezone.utc).isoformat() if mtimes else None
    gate_state = _registered_gate_status_for_project(p)
    gate_status = gate_state.get("status") if gate_state.get("status") != "missing" else None
    gate_generated_at = None
    report_path = _gate_report_path(p)
    if report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            report = {}
        if isinstance(report, dict):
            gate_generated_at = report.get("generated_at")
    return {
        "id": project_id_for(p.sch_path),
        "path": p.path,
        "name": p.name,
        "kicad_version": p.kicad_version,
        "git": git_state_for(p.path),
        "sch_path": p.sch_path,
        "pcb_path": p.pcb_path,
        "pro_path": p.pro_path,
        "pcbai_yaml": p.pcbai_yaml,
        "modified_at": modified_at,
        "gate_status": gate_status,
        "gate_generated_at": gate_generated_at,
    }


def project_payload(path: str) -> dict[str, Any]:
    return payload_for_project(project(path))


def register_project_payload(path: str) -> dict[str, Any]:
    p = project(path)
    register_project(p)
    return payload_for_project(p)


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
    with _REGISTRY_LOCK:
        path = registry_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            temporary.write_text(json.dumps(entries, indent=2), encoding="utf-8")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def register_project(p: Project) -> None:
    with _REGISTRY_LOCK:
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
    for entry in load_registry():
        try:
            payloads.append(project_payload(str(entry.get("open_path") or entry["path"])))
        except Exception:
            continue
    return payloads


def project_from_key(key: str, *, require_id: bool = False) -> Project:
    id_matches = []
    path_matches = []
    name_matches = []
    for entry in load_registry():
        if key == entry.get("id"):
            id_matches.append(entry)
        elif key == entry.get("path"):
            path_matches.append(entry)
        elif key == entry.get("name"):
            name_matches.append(entry)
    if require_id and not id_matches:
        raise ProjectSelectionError(f"project mutations require the unique project id, not a display name or path: {key}")
    matches = id_matches or ([] if require_id else (path_matches or name_matches))
    first_error: ProjectError | None = None
    resolved = []
    for entry in matches:
        try:
            resolved.append((entry, project(str(entry.get("open_path") or entry["path"]))))
        except ProjectError as exc:
            if first_error is None:
                first_error = exc
    ids = {entry.get("id") for entry, _project in resolved}
    if len(ids) > 1:
        raise AmbiguousProjectError(f"project key is ambiguous; use the unique project id instead of the display name: {key}")
    if resolved:
        return resolved[-1][1]
    candidate = Path(key).expanduser()
    if candidate.exists():
        return project(candidate)
    if first_error is not None:
        raise first_error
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
    return candidate is not None and bool(candidate) and secrets.compare_digest(candidate, api_token())


class BearerTokenMiddleware:
    """Pure ASGI bearer auth middleware; BaseHTTPMiddleware would buffer SSE bodies."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        if path in {"/health", "/auth/session", "/", "/app"} or path.startswith(("/app/", "/assets/", "/kicanvas/")):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        auth = headers.get("authorization", "")
        bearer = auth.removeprefix("Bearer ") if auth.startswith("Bearer ") else None
        if token_matches(bearer):
            await self.app(scope, receive, send)
            return
        response = JSONResponse(err("unauthorized", "A valid PCBai API token is required."), status_code=401)
        await response(scope, receive, send)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(BearerTokenMiddleware)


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


def web_dist_dir() -> Path:
    configured = os.environ.get("PCBAI_WEB_DIST")
    if configured:
        return Path(configured).expanduser().resolve()
    return resource_root() / "packages" / "web" / "dist"


def web_index_file() -> Path | None:
    index = web_dist_dir() / "index.html"
    return index if index.is_file() else None


@app.get("/", include_in_schema=False)
def web_root(request: Request) -> Response:
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"/app/{query}")


@app.get("/app", include_in_schema=False)
@app.get("/app/{asset_path:path}", include_in_schema=False)
def web_app(asset_path: str = "") -> Response:
    del asset_path
    index = web_index_file()
    if index is None:
        return JSONResponse(err("not_found", "The web app is not built; run pnpm --filter @pcbai/web build."), status_code=404)
    return FileResponse(index)


@app.get("/assets/{asset_path:path}", include_in_schema=False)
def web_asset(asset_path: str) -> Response:
    root = (web_dist_dir() / "assets").resolve()
    target = (root / asset_path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return JSONResponse(err("not_found", "Unknown web asset."), status_code=404)
    if not target.is_file():
        return JSONResponse(err("not_found", "Unknown web asset."), status_code=404)
    return FileResponse(target)


@app.get("/kicanvas/{asset_path:path}", include_in_schema=False)
def kicanvas_asset(asset_path: str) -> Response:
    root = (web_dist_dir() / "kicanvas").resolve()
    target = (root / asset_path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return JSONResponse(err("not_found", "Unknown KiCanvas asset."), status_code=404)
    if not target.is_file():
        return JSONResponse(err("not_found", "Unknown KiCanvas asset."), status_code=404)
    return FileResponse(target)


@app.get("/health")
def health() -> dict[str, Any]:
    return ok({"service": "pcbai-api", "version": "0.1.0"})


@app.post("/projects")
def create_project(path: str, name: str | None = None, overwrite: bool = False) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = init_project(path, name, overwrite)
        register_project(p)
        return payload_for_project(p)

    return respond(work)


@app.get("/environment")
def environment() -> JSONResponse:
    def work() -> dict[str, Any]:
        kicad: dict[str, Any] = {"available": False, "path": None, "version": None}
        try:
            cli = KiCadCli.discover()
            version = cli.version()
            major_match = re.match(r"\s*(\d+)\.", version)
            major = int(major_match.group(1)) if major_match else None
            kicad = {"available": major in {8, 9, 10}, "path": str(cli.executable), "version": version}
            if not kicad["available"]:
                kicad["message"] = f"KiCad {version} is unsupported; install KiCad 8-10 or set PCBAI_KICAD_CLI to a compatible kicad-cli"
        except Exception as exc:
            kicad["message"] = str(exc)
        provenance = read_provenance(default_cache_dir())
        snapshot_path = Path(str(provenance.get("path", ""))).expanduser() if provenance else None
        snapshot_available = False
        snapshot_rows = None
        snapshot_note = "no usable local snapshot provenance found"
        if snapshot_path and snapshot_path.exists():
            try:
                provider = SnapshotPartsProvider(snapshot_path, snapshot_date_from_provenance(provenance))
                provider.validate_usable()
                snapshot_rows = provider.count_rows()
                snapshot_available = True
                snapshot_note = "snapshot data is not live stock or pricing"
            except Exception as exc:
                snapshot_note = f"snapshot is present but not usable: {exc}"
        mcp: dict[str, Any] = {"available": False, "path": shutil.which("pcbai-mcp")}
        pcbai_cli = shutil.which("pcbai")
        if not pcbai_cli:
            mcp["message"] = "pcbai CLI is not on PATH, so the MCP server cannot be probed"
        else:
            try:
                proc = subprocess.run([pcbai_cli, "mcp", "doctor", "--json"], capture_output=True, text=True, timeout=15, check=False)
                doctor = json.loads(proc.stdout).get("data", {}) if proc.returncode == 0 else {}
                read_only = doctor.get("read_only_call") or {}
                mcp.update(
                    {
                        "available": bool(doctor.get("initialized") and read_only.get("succeeded")),
                        "tool_count": doctor.get("tool_count"),
                    }
                )
                if not mcp["available"]:
                    mcp["message"] = (proc.stderr or proc.stdout or "MCP doctor failed").strip()[-500:]
            except Exception as exc:
                mcp["message"] = str(exc)
        return {
            "kicad": kicad,
            "parts_snapshot": {
                "available": snapshot_available,
                "snapshot_date": snapshot_date_from_provenance(provenance),
                "row_count": snapshot_rows,
                "note": snapshot_note,
            },
            "mcp": mcp,
            "jlc_open_api": {
                "configured": bool(
                    (os.environ.get("JLC_OPEN_APP_ID") or os.environ.get("JLCPCB_APP_ID"))
                    and (os.environ.get("JLC_OPEN_ACCESS_KEY") or os.environ.get("JLCPCB_ACCESS_KEY"))
                    and (os.environ.get("JLC_OPEN_SECRET_KEY") or os.environ.get("JLCPCB_SECRET_KEY"))
                )
            },
        }

    return respond(work)


@app.get("/projects")
def list_projects() -> JSONResponse:
    return respond(list_registered_projects)


@app.post("/projects/open")
def open_existing_project(path: str) -> JSONResponse:
    return respond(lambda: register_project_payload(path))


def _repo_root() -> Path:
    return resource_root()


def _starter_specs() -> list[dict[str, Any]]:
    names = [
        "esp32s3-usbc-breakout",
        "rp2040-usbc-breakout",
        "stm32g0-sensor-node",
        "lipo-3v3-power",
        "rs485-can-interface",
        "audio-opamp-preamp",
        "hbridge-motor-driver",
        "relay-io-board",
    ]
    starters: list[dict[str, Any]] = []
    for name in names:
        path = _repo_root() / "examples" / name / "spec.yaml"
        if not path.exists():
            continue
        spec_text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(spec_text) or {}
        starters.append({
            "id": name,
            "title": name.replace("-", " "),
            "description": f"Starter spec for {name.replace('-', ' ')}; generated example, not hardware-proven.",
            "spec": spec_text,
            "blocks": [str(block.get("type")) for block in data.get("blocks", []) if isinstance(block, dict)],
        })
    return starters


@app.get("/spec/starters")
def starter_specs() -> JSONResponse:
    return respond(_starter_specs)


@app.get("/spec/blocks")
def block_documentation() -> JSONResponse:
    def work() -> list[dict[str, Any]]:
        from pcbai_core.gen.blocks import GENERATORS, block_ports

        rows: list[dict[str, Any]] = []
        for path in sorted((_repo_root() / "blocks").glob("*/block.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            btype = str(data.get("block") or path.parent.name)
            if btype not in GENERATORS:
                continue
            rows.append({
                "type": btype,
                "description": str(data.get("description") or ""),
                "ports": sorted(block_ports(btype, {})),
                "params": data.get("params") or {},
                "parts": [
                    {
                        "role": part.get("role"),
                        "value": part.get("value"),
                        "lcsc": part.get("lcsc"),
                        "mpn": part.get("mpn"),
                        "library_type": part.get("library_type"),
                    }
                    for part in data.get("parts", [])
                ],
                "layout_hints": data.get("layout_hints") or [],
                "warnings": data.get("warnings") or [],
            })
        return rows

    return respond(work)


@app.post("/spec/prompt")
def spec_prompt(payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.gen.spec import agent_spec_prompt

        intent = str(payload.get("intent") or "")
        if not intent.strip():
            raise ValueError("intent is required")
        return {
            "prompt": agent_spec_prompt(intent),
            "llm_enabled": bool(os.environ.get("PCBAI_LLM_BASE_URL") and os.environ.get("PCBAI_LLM_API_KEY")),
        }

    return respond(work)


@app.post("/spec/validate")
def validate_spec_text_endpoint(payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.gen.spec import validate_spec_text

        spec_text = str(payload.get("spec") or "")
        if not spec_text.strip():
            raise ValueError("spec is required")
        spec, errors = validate_spec_text(spec_text)
        return {
            "valid": spec is not None and not errors,
            "errors": errors,
            "summary": None if spec is None else {
                "board": spec.board.get("name"),
                "blocks": len(spec.blocks),
                "connections": len(spec.connections),
                "rails": len((spec.raw.get("power") or {}).get("rails") or []),
            },
        }

    return respond(work)


@app.post("/spec/draft")
def draft_spec_with_user_llm(payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        import urllib.error
        import urllib.request

        base_url = os.environ.get("PCBAI_LLM_BASE_URL", "").rstrip("/")
        api_key = os.environ.get("PCBAI_LLM_API_KEY", "")
        if not base_url or not api_key:
            raise ValueError("BYO LLM is disabled; set PCBAI_LLM_BASE_URL and PCBAI_LLM_API_KEY on the local API server")
        from urllib.parse import urlparse

        parsed_base = urlparse(base_url)
        local_http_hosts = {"localhost", "127.0.0.1", "::1"}
        if parsed_base.scheme != "https" and not (parsed_base.scheme == "http" and parsed_base.hostname in local_http_hosts):
            raise ValueError("PCBAI_LLM_BASE_URL must use HTTPS; plain HTTP is allowed only for localhost endpoints")
        intent = str(payload.get("intent") or "")
        if not intent.strip():
            raise ValueError("intent is required")
        from pcbai_core.gen.spec import agent_spec_prompt

        model = os.environ.get("PCBAI_LLM_MODEL", "gpt-4o-mini")
        request = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps({
                "model": model,
                "messages": [
                    {"role": "system", "content": "Return only valid PCBai spec_version: 1 YAML. No Markdown fence or explanation."},
                    {"role": "user", "content": agent_spec_prompt(intent)},
                ],
                "temperature": 0.2,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ValueError(f"LLM endpoint request failed: {exc.reason}") from exc
        try:
            text = str(body["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("LLM endpoint returned no chat completion content") from exc
        return {"spec": text.strip(), "model": model, "base_url": base_url}

    return respond(work)


@app.post("/projects/init-spec")
def create_project_from_spec(payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        path = str(payload.get("path", "")).strip()
        if not path:
            raise ValueError("path is required")
        spec_text = str(payload.get("spec", ""))
        try:
            parsed_spec = yaml.safe_load(spec_text) if spec_text.strip() else None
        except yaml.YAMLError as exc:
            raise ValueError(f"spec is not valid YAML: {exc}") from exc
        if parsed_spec is not None and not isinstance(parsed_spec, dict):
            raise ValueError("spec YAML must be a mapping")
        overwrite = bool(payload.get("overwrite", False))
        if parsed_spec is not None:
            from pcbai_core.commands.generation import GenerateProjectCommand
            from pcbai_core.commands.journal import apply_command
            from pcbai_core.kicad.project import write_pcbai_yaml

            command = GenerateProjectCommand(spec_text, overwrite=overwrite)
            try:
                with mutation_lock_for(Path(path).expanduser().resolve()):
                    entry = apply_command(Path(path), command, actor="human:api")
            except Exception as exc:
                raise ValueError(f"generation failed: {exc}") from exc
            generated = dict(command.result or {})
            p = project(path)
            register_project(p)
            data = dict(p.pcbai_yaml)
            data["intent"] = str(payload.get("intent") or data.get("intent") or "")
            write_pcbai_yaml(p.path, data)
            payload_out = project_payload(str(p.path))
            payload_out["generation"] = {
                "ok": generated.get("ok"),
                "warnings": generated.get("warnings", []),
                "unrouted_nets": generated.get("unrouted_nets", []),
                "router": generated.get("router"),
                "journal_entry_id": entry.command.id,
            }
            return payload_out

        p = init_project(path, payload.get("name"), overwrite)
        data = dict(p.pcbai_yaml)
        data["spec"] = parsed_spec
        from pcbai_core.kicad.project import write_pcbai_yaml

        write_pcbai_yaml(p.path, data)
        register_project(p)
        return payload_for_project(p)

    return respond(work)


@app.get("/projects/{key}")
def get_registered_project(key: str) -> JSONResponse:
    return respond(lambda: project_payload(str(project_from_key(key).sch_path)))


@app.get("/projects/{key}/graph")
def get_registered_graph(key: str) -> JSONResponse:
    return respond(lambda: cached_design_graph(project_from_key(key)))


@app.post("/projects/{key}/erc")
def run_registered_erc(key: str) -> JSONResponse:
    selected = project_from_key(key, require_id=True)
    return kicad_report(str(selected.sch_path), "erc", report_name=f"erc-{selected.name}.json")


@app.post("/projects/{key}/drc")
def run_registered_drc(key: str) -> JSONResponse:
    selected = project_from_key(key, require_id=True)
    return kicad_report(str(selected.sch_path), "drc", report_name=f"drc-{selected.name}.json")


@app.get("/projects/{key}/validation")
def get_registered_validation(key: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.models import Finding, FindingSource, Location, Severity

        p = project_from_key(key)
        graph = cached_design_graph(p)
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
                        source=FindingSource.pcbai,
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
                        source=FindingSource.pcbai,
                    )
                )
        report_dir = p.path / "build" / "pcbai" / "reports"
        if p.pcb_path.exists():
            from pcbai_core.kicad.cli import read_json_report
            from pcbai_core.validators.kicad_reports import adapt_drc, adapt_erc, drc_metadata_path

            candidates = [report_dir / f"drc-{p.name}.json", report_dir / "drc.json"]
            freshest_time = -1
            freshest_data: dict[str, Any] | None = None
            for drc_report in candidates:
                if not drc_report.exists():
                    continue
                try:
                    report_data = read_json_report(drc_report)
                except (OSError, json.JSONDecodeError):
                    continue
                schematic_parity_checked = True
                metadata_path = drc_metadata_path(drc_report)
                if metadata_path.exists():
                    try:
                        schematic_parity_checked = bool(json.loads(metadata_path.read_text(encoding="utf-8")).get("schematic_parity", True))
                    except (OSError, json.JSONDecodeError):
                        schematic_parity_checked = True
                sources = [p.pcb_path]
                if schematic_parity_checked:
                    sources.extend(schematic_hierarchy_files(p.sch_path))
                report_time = drc_report.stat().st_mtime_ns
                belongs_to_board = report_data.get("source") == p.pcb_path.name
                fresh_for_sources = all(source.exists() and report_time >= source.stat().st_mtime_ns for source in sources)
                if belongs_to_board and fresh_for_sources and report_time > freshest_time:
                    freshest_time = report_time
                    freshest_data = report_data
            if freshest_data is not None:
                findings.extend(adapt_drc(freshest_data))

            erc_candidates = [report_dir / f"erc-{p.name}.json", report_dir / "erc.json"]
            freshest_time = -1
            freshest_erc: dict[str, Any] | None = None
            for erc_report in erc_candidates:
                if not erc_report.exists():
                    continue
                try:
                    report_data = read_json_report(erc_report)
                except (OSError, json.JSONDecodeError):
                    continue
                report_time = erc_report.stat().st_mtime_ns
                belongs_to_schematic = report_data.get("source") == p.sch_path.name
                erc_sources = schematic_hierarchy_files(p.sch_path)
                if p.pro_path.exists():
                    erc_sources.append(p.pro_path)
                fresh_for_sources = all(
                    source.exists() and report_time >= source.stat().st_mtime_ns
                    for source in erc_sources
                )
                if belongs_to_schematic and fresh_for_sources and report_time > freshest_time:
                    freshest_time = report_time
                    freshest_erc = report_data
            if freshest_erc is not None:
                findings.extend(adapt_erc(freshest_erc))
        return {"project": str(p.path), "generated_at": datetime.now(timezone.utc), "findings": findings}

    return respond(work)


def configured_parts_provider(p: Project, auto_download_snapshot: bool = False) -> Any:
    try:
        return provider_from_environment()
    except Exception as env_error:
        try:
            return provider_from_project(p, auto_download_snapshot=auto_download_snapshot)
        except Exception as project_error:
            raise PartsProviderError(f"{project_error}; environment fallback: {env_error}") from env_error


def gate_parts_provider(p: Project, auto_download_snapshot: bool = False) -> Any:
    """Best-effort supplier for gate runs; core must still write a blocked report without one."""
    try:
        return configured_parts_provider(p, auto_download_snapshot=auto_download_snapshot)
    except PartsProviderError:
        return None


def fitted_bom_lines(p: Project, variant: str | None = None) -> list[Any]:
    from pcbai_core.parts import bom_lines_from_graph, fit_bom

    graph = cached_design_graph(p)
    try:
        provider = configured_parts_provider(p)
    except PartsProviderError as provider_error:
        lines = bom_lines_from_graph(graph, variant=variant)
        return [
            line.model_copy(update={"fit": line.fit.model_copy(update={"notes": [str(provider_error)]})})
            for line in lines
        ]
    return fit_bom(graph, provider, variant=variant)


def _snapshot_status_data() -> dict[str, Any]:
    from pcbai_core.parts.snapshot import (
        default_cache_dir,
        read_provenance,
        snapshot_age_days,
        snapshot_date_from_provenance,
    )

    cache_dir = default_cache_dir()
    record = read_provenance(cache_dir) or {}
    path = Path(str(record.get("path", ""))).expanduser() if record.get("path") else None
    age_days = snapshot_age_days(cache_dir)
    return {
        "configured": bool(path and path.exists()),
        "path": str(path) if path else None,
        "snapshot_date": snapshot_date_from_provenance(record),
        "published_at": record.get("published_at"),
        "fetched_at": record.get("fetched_at"),
        "row_count": record.get("row_count"),
        "sha256": record.get("sha256"),
        "size_bytes": record.get("size_bytes") or (path.stat().st_size if path and path.exists() else None),
        "url": record.get("url"),
        "age_days": age_days,
        "stale": age_days is not None and age_days > 7,
        "refresh_command": "pcbai parts update --force",
    }


@app.get("/parts/snapshot")
def parts_snapshot_status() -> JSONResponse:
    return respond(_snapshot_status_data)


@app.get("/settings/status")
def settings_status() -> JSONResponse:
    def work() -> Any:
        try:
            cli = KiCadCli.discover()
            kicad = {"available": True, "path": str(cli.executable), "version": cli.version(), "error": None}
        except Exception as exc:
            kicad = {"available": False, "path": None, "version": None, "error": str(exc)}
        jlc_keys = {
            "app_id": bool(os.environ.get("JLC_OPEN_APP_ID") or os.environ.get("JLCPCB_APP_ID")),
            "access_key": bool(os.environ.get("JLC_OPEN_ACCESS_KEY") or os.environ.get("JLCPCB_ACCESS_KEY")),
            "secret_key": bool(os.environ.get("JLC_OPEN_SECRET_KEY") or os.environ.get("JLCPCB_SECRET_KEY")),
        }
        llm_configured = bool(os.environ.get("PCBAI_LLM_BASE_URL") and os.environ.get("PCBAI_LLM_API_KEY"))
        return {
            "edition": product_edition(),
            "features": feature_registry(),
            "kicad": kicad,
            "parts_snapshot": _snapshot_status_data(),
            "jlc_api": {**jlc_keys, "configured": all(jlc_keys.values())},
            "llm": {
                "configured": llm_configured,
                "base_url": os.environ.get("PCBAI_LLM_BASE_URL") if llm_configured else None,
                "model": os.environ.get("PCBAI_LLM_MODEL", "gpt-4o-mini") if llm_configured else None,
            },
            "telemetry": {"enabled": False, "mode": "off"},
        }

    return respond(work)


@app.post("/parts/snapshot/refresh")
def refresh_parts_snapshot(payload: dict[str, Any] = Body(default={})) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.parts.snapshot import DEFAULT_BOUNI_VARIANT, download_bouni_snapshot

        variant = str(payload.get("variant") or DEFAULT_BOUNI_VARIANT)
        result = download_bouni_snapshot(force=True, variant=variant)
        return {
            "snapshot": result["path"],
            "sha256": result["sha256"],
            "size_bytes": result.get("size_bytes"),
            "row_count": result["row_count"],
            "variant": result["variant"],
            "url": result["url"],
            "provenance": result["provenance"],
            "published_at": result.get("published_at"),
        }

    return respond(work)


@app.get("/projects/{key}/parts/search")
def search_project_parts(
    key: str,
    q: str,
    package: str | None = None,
    in_stock: bool = True,
    limit: int = 10,
) -> JSONResponse:
    def work() -> Any:
        if not q.strip():
            raise ValueError("q must not be empty")
        provider = configured_parts_provider(project_from_key(key))
        return provider.search(q.strip(), package=package or None, in_stock=in_stock, limit=max(1, min(limit, 50)))

    return respond(work)


@app.get("/projects/{key}/library/components")
def block_library_components(key: str) -> JSONResponse:
    def work() -> list[dict[str, Any]]:
        p = project_from_key(key)
        from pcbai_core.gen.blocks import expand_block, known_block_types

        search_paths: list[str | Path] = [p.path / "blocks"]
        rows: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        errors: dict[str, str] = {}
        for block_type in known_block_types(search_paths):
            try:
                expansion = expand_block(block_type, "catalog", {}, search_paths=search_paths)
            except Exception as exc:  # catalog must stay available even if one experimental block is broken
                errors[block_type] = str(exc)
                continue
            for comp in expansion.components:
                lcsc = str(comp.fields.get("LCSC", ""))
                row_key = (comp.lib_id, comp.value, comp.footprint, lcsc)
                row = rows.setdefault(row_key, {
                    "lib_id": comp.lib_id,
                    "value": comp.value,
                    "footprint": comp.footprint,
                    "prefix": comp.prefix,
                    "lcsc": lcsc or None,
                    "mpn": comp.fields.get("MPN") or None,
                    "datasheet": comp.fields.get("Datasheet") or None,
                    "dnp": comp.dnp,
                    "placement": comp.placement,
                    "source_blocks": [],
                })
                if block_type not in row["source_blocks"]:
                    row["source_blocks"].append(block_type)
        result = sorted(rows.values(), key=lambda row: (str(row["prefix"]), str(row["value"]), str(row["lib_id"])))
        if errors:
            for row in result:
                row.setdefault("catalog_warnings", []).append(f"omitted broken block expansions: {', '.join(sorted(errors))}")
        return result

    return respond(work)


@app.post("/projects/{key}/components/add-lcsc")
def add_component_from_lcsc(key: str, payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.commands import (
            AddComponentCommand,
            ImportLcscLibraryCommand,
            SyncPcbCommand,
            apply_command,
        )
        from pcbai_core.library.lcsc import _symbol_names

        p = project_from_key(key, require_id=True)
        require_unambiguous_command_target(p)
        ref = str(payload.get("ref") or "").strip().upper()
        lcsc = str(payload.get("lcsc") or "").strip().upper()
        if not ref or not ref[0].isalpha() or not ref[-1].isdigit():
            raise ValueError("ref must be an annotated reference such as U9 or R12")
        if not lcsc.startswith("C") or not lcsc[1:].isdigit():
            raise ValueError("lcsc must be a part number such as C25804")
        from pcbai_core.pcb_sync import PcbSyncRouteError

        if bool(payload.get("route", True)):
            from pcbai_core.pcb_sync import validate_router_available

            validate_router_available(str(payload.get("router", "auto")))
        graph = cached_design_graph(p)
        if ref in graph.components:
            raise ValueError(f"component {ref} already exists")
        actor = str(payload.get("actor") or "human")
        overwrite = bool(payload.get("overwrite", False))
        import_parent = p.path / "library"
        target = import_parent / lcsc
        entries = []
        result: dict[str, Any] | None = None
        with mutation_lock_for(p.path):
            symbol_file = target / f"{lcsc}.kicad_sym"
            footprints = sorted((target / f"{lcsc}.pretty").glob("*.kicad_mod")) if (target / f"{lcsc}.pretty").exists() else []
            if overwrite or not symbol_file.exists() or not footprints:
                import_command = ImportLcscLibraryCommand(lcsc, import_parent, overwrite=overwrite)
                entries.append(apply_command(p.sch_path, import_command, actor=actor, git_commit=True))
                result = import_command.result
                symbols = [str(item) for item in (result or {}).get("symbols", [])]
                footprints = [Path(str(item)) for item in (result or {}).get("footprints", [])]
            else:
                symbols = _symbol_names(symbol_file)
            if not symbols:
                raise ValueError(f"LCSC import for {lcsc} produced no symbol names")
            if not footprints:
                raise ValueError(f"LCSC import for {lcsc} produced no footprints")
            footprint_name = f"{lcsc}:{footprints[0].stem}"
            value = str(payload.get("value") or lcsc)
            add_command = AddComponentCommand(
                ref=ref,
                lib_id=f"{lcsc}:{symbols[0]}",
                value=value,
                x=float(payload.get("x", 100.0)),
                y=float(payload.get("y", 100.0)),
                rotation=float(payload.get("rotation", 0.0)),
                footprint=footprint_name,
                lcsc=lcsc,
                fields={"MPN": str(payload.get("mpn") or value)},
            )
            entries.append(apply_command(p.sch_path, add_command, actor=actor, git_commit=True))
            sync_command = SyncPcbCommand(route=bool(payload.get("route", True)), router=str(payload.get("router", "auto")))
            try:
                entries.append(apply_command(p.sch_path, sync_command, actor=actor, git_commit=True))
            except PcbSyncRouteError as exc:
                raise PcbSyncRouteError(
                    f"{ref} was imported and inserted in the schematic, but {exc}. "
                    "Do not retry the same reference; finish wiring/labels in KiCad and rerun PCB sync."
                ) from exc
        return {
            "ref": ref,
            "lcsc": lcsc,
            "lib_id": add_command.lib_id,
            "footprint": footprint_name,
            "imported": bool(result),
            "import_result": result,
            "entries": entries,
            "sync": (sync_command.result or {}).get("sync"),
            "router": {"ok": (sync_command.result or {}).get("ok"), "unrouted_nets": (sync_command.result or {}).get("unrouted_nets", [])},
            "note": "The component is placed on the PCB and pads are synchronized from the schematic netlist. Wire/label connectivity belongs in KiCad; rerun sync after those edits to reroute.",
        }

    return respond(work)


@app.get("/projects/{key}/bom")
def get_registered_bom(key: str, variant: str | None = None) -> JSONResponse:
    def work() -> Any:
        return fitted_bom_lines(project_from_key(key), variant=variant)

    return respond(work)


@app.get("/projects/{key}/gate")
def get_registered_gate(key: str) -> JSONResponse:
    def work() -> Any:
        try:
            from pcbai_core.models import GateReport
        except ImportError as exc:
            raise RuntimeError("not_implemented: order gate backend is not present") from exc
        p = project_from_key(key)
        report_path = _gate_report_path(p)
        if not report_path.exists():
            raise FileNotFoundError("no gate report exists; use POST /projects/{key}/gate/run to evaluate the project")
        return GateReport.model_validate_json(report_path.read_text(encoding="utf-8"))

    return respond(work)


@app.post("/projects/{key}/gate/run")
def run_registered_gate(key: str, payload: dict[str, Any] = Body(default={})) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.fab.gate import run_gate

        boards = int(payload.get("boards", 5))
        margin = float(payload.get("margin", 0.2))
        if boards < 1:
            raise ValueError("boards must be at least 1")
        if margin < 0:
            raise ValueError("margin must not be negative")
        download_parts = bool(payload.get("download_parts", True))
        project = project_from_key(key, require_id=True)
        require_unambiguous_command_target(project)
        provider = gate_parts_provider(project, auto_download_snapshot=download_parts)
        return run_gate(project, boards=boards, margin=margin, provider=provider, auto_download_snapshot=download_parts, write_artifacts=True)

    return respond(work)


@app.post("/projects/{key}/release/check")
def check_registered_release(key: str) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.fab.release import validate_jlc_release

        p = project_from_key(key)
        report_path = _gate_report_path(p)
        if not report_path.exists():
            raise FileNotFoundError("no gate report exists; run the order gate first")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not (report.get("artifacts") or {}).get("manifest"):
            raise FileNotFoundError("no release manifest exists; run the order gate to build release artifacts")
        manifest_path = _artifact_path_for(p, "manifest")
        return validate_jlc_release(manifest_path.parent)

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
        try:
            is_file = candidate.exists()
        except OSError:
            is_file = False
        pcb_path = project_from_key(key).pcb_path
        if is_file:
            return parse_fab_review_file(candidate, pcb_path=pcb_path)
        return parse_fab_review(notes, pcb_path=pcb_path)

    return respond(work)


@app.get("/projects/{key}/plan")
def get_registered_plan(key: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        path = project_from_key(key).path / ".pcbai" / "PLAN.md"
        if not path.exists():
            return {"path": path, "markdown": None}
        return {"path": path, "markdown": path.read_text(encoding="utf-8")}

    return respond(work)


def _public_journal_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Strip undo snapshots from API responses while preserving their presence metadata."""
    public = dict(entry)
    raw_command = public.get("command")
    command = dict(raw_command) if isinstance(raw_command, dict) else {}
    inverse = command.pop("inverse", None)
    if inverse is not None:
        command["inverse_summary"] = {"present": True}
    public["command"] = command
    return public


def _public_journal(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_public_journal_entry(entry) for entry in entries]


def _journal_summary(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for entry in entries:
        raw_command = entry.get("command")
        command = raw_command if isinstance(raw_command, dict) else {}
        actor = str(command.get("actor") or entry.get("actor") or "unknown")
        row = grouped.setdefault(actor, {"actor": actor, "count": 0, "commands": {}, "latest_at": None})
        row["count"] += 1
        command_type = str(command.get("type") or "unknown")
        row["commands"][command_type] = row["commands"].get(command_type, 0) + 1
        applied_at = entry.get("applied_at")
        if applied_at and (row["latest_at"] is None or str(applied_at) > str(row["latest_at"])):
            row["latest_at"] = applied_at
    return sorted(grouped.values(), key=lambda row: str(row["actor"]))


def _shell_quote_path(path: Path, platform: str | None = None) -> str:
    if (platform or os.name) == "nt":
        return f'"{str(path).replace(chr(34), "")}"'
    return shlex.quote(str(path))


def _pending_plan_questions(markdown: str) -> list[str]:
    lines = markdown.splitlines()
    in_section = False
    questions: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip().lower()
            if in_section and title != "open questions for human":
                break
            in_section = title == "open questions for human"
            continue
        if not in_section or not stripped:
            continue
        if re.fullmatch(r"[-*]|\d+[.)]", stripped):
            continue
        text = re.sub(r"^(?:[-*]\s+|\d+[.)]\s+)", "", stripped)
        if text and text.lower() not in {"none", "none.", "n/a", "no open questions"}:
            questions.append(text)
    return questions


def _agent_brief(project: Project, plan_markdown: str | None, questions: list[str], journal: list[dict[str, Any]]) -> str:
    recent = journal[-5:]
    recent_lines = []
    for entry in recent:
        raw_command = entry.get("command")
        command = raw_command if isinstance(raw_command, dict) else {}
        recent_lines.append(
            f"- {entry.get('applied_at', 'unknown time')}: {command.get('type', 'unknown')} by {command.get('actor', 'unknown')}"
        )
    question_lines = [f"- {question}" for question in questions] or ["- none recorded"]
    plan_excerpt = (plan_markdown or "No .pcbai/PLAN.md exists yet.").strip()
    if len(plan_excerpt) > 3000:
        plan_excerpt = plan_excerpt[:3000].rstrip() + "\n…"
    return "\n".join([
        "# PCBai specialist brief",
        "",
        f"Project: {project.name}",
        f"Path: {project.path}",
        "",
        "Required first evidence:",
        f"- pcbai status {_shell_quote_path(project.path)} --json",
        f"- pcbai check {_shell_quote_path(project.path)} --json",
        "- MCP hosts: project_open, project_status, check_run, journal_read",
        "",
        "Current PLAN.md excerpt:",
        plan_excerpt,
        "",
        "Pending human questions:",
        *question_lines,
        "",
        "Recent journal activity:",
        *(recent_lines or ["- no journal entries"]),
        "",
        "Mutation constraints: use journalable PCBai commands only; do not sign the gate; do not claim hardware, supplier-live data, or fab acceptance without human-recorded evidence.",
    ])


@app.get("/projects/{key}/agents")
def get_registered_agents(key: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        project = project_from_key(key)
        plan_path = project.path / ".pcbai" / "PLAN.md"
        plan_markdown = plan_path.read_text(encoding="utf-8") if plan_path.exists() else None
        journal_path = project.path / ".pcbai" / "journal.jsonl"
        journal = [json.loads(line) for line in journal_path.read_text(encoding="utf-8").splitlines() if line.strip()] if journal_path.exists() else []
        questions = _pending_plan_questions(plan_markdown or "")
        brief = _agent_brief(project, plan_markdown, questions, journal)
        return {
            "plan_path": plan_path if plan_path.exists() else None,
            "plan_markdown": plan_markdown,
            "journal": _public_journal(journal[-20:]),
            "journal_entry_count": len(journal),
            "actors": _journal_summary(journal),
            "pending_questions": questions,
            "brief": brief,
            "display_brief": brief.replace(str(project.path), project.name),
        }

    return respond(work)


@app.get("/projects/{key}/fab-review/draft")
def get_registered_fab_review_draft(key: str, notes: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.review.fab_review import generate_draft_reply, parse_fab_review

        findings = parse_fab_review(notes)
        return {"draft_reply_md": generate_draft_reply(findings), "findings": findings}

    return respond(work)


@app.get("/projects/{key}/journal")
def get_registered_journal(key: str) -> JSONResponse:
    def work() -> list[dict[str, Any]]:
        p = project_from_key(key)
        jp = p.path / ".pcbai" / "journal.jsonl"
        entries = [json.loads(line) for line in jp.read_text(encoding="utf-8").splitlines() if line.strip()] if jp.exists() else []
        return _public_journal(entries)

    return respond(work)




def kicanvas_schematic_content(path: Path) -> str:
    """Return schematic text with sheet instance paths normalized for KiCanvas.

    KiCad stores a sheet instance as the full path including the sheet's own
    UUID. The bundled KiCanvas hierarchy builder expects the parent path and
    appends that UUID itself. This transformation is viewer-only; project
    files on disk remain valid KiCad files.
    """
    parsed = parse_file(path)
    if not parsed or not isinstance(parsed[0], list):
        return path.read_text(encoding="utf-8")
    root = parsed[0]
    changed = False
    for sheet in children(root, "sheet"):
        uuid_node = first_child(sheet, "uuid")
        if uuid_node is None or len(uuid_node) < 2:
            continue
        sheet_uuid = str(uuid_node[1])
        suffix = "/" + sheet_uuid
        for instances in children(sheet, "instances"):
            for project_node in children(instances, "project"):
                for path_node in children(project_node, "path"):
                    if len(path_node) < 2:
                        continue
                    value = str(path_node[1])
                    if value.endswith(suffix):
                        parent = value[: -len(suffix)] or "/"
                        path_node[1] = SAtom(parent, quoted=True)
                        changed = True
    if not changed:
        return path.read_text(encoding="utf-8")
    return write_node(root) + "\n"


@app.get("/projects/{key}/schematic")
def get_registered_schematic(key: str) -> FileResponse:
    return FileResponse(project_from_key(key).sch_path, media_type="text/plain")


@app.get("/projects/{key}/schematic/files")
def get_registered_schematic_files(key: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        project = project_from_key(key)
        project_root = project.path.resolve()
        files = []
        for path in schematic_hierarchy_files(project.sch_path):
            try:
                relative = path.resolve().relative_to(project_root)
            except ValueError:
                continue
            files.append({"name": relative.as_posix(), "content": kicanvas_schematic_content(path)})
        return {"files": files}

    return respond(work)


@app.get("/projects/{key}/board")
def get_registered_board(key: str) -> FileResponse:
    return FileResponse(project_from_key(key).pcb_path, media_type="text/plain")


def _command_for_payload(item: dict[str, Any], graph: Any | None = None) -> Any:
    from pcbai_core.commands import (
        AddComponentCommand,
        AssignLcscCommand,
        ClearLcscCommand,
        FlipFootprintCommand,
        MoveFootprintCommand,
        RotateFootprintCommand,
        SetDnpCommand,
        SetFieldCommand,
        SetFootprintPropCommand,
        SetValueCommand,
        SwapPartCommand,
        SyncPcbCommand,
    )

    command_type = str(item.get("type", ""))
    raw_params = item.get("params")
    params = raw_params if isinstance(raw_params, dict) else {}
    if command_type == "sync_pcb":
        route = bool(params.get("route", True))
        router = str(params.get("router", "auto"))
        if route:
            from pcbai_core.pcb_sync import validate_router_available

            validate_router_available(router)
        return SyncPcbCommand(route=route, router=router)
    ref = str(params.get("ref", ""))
    if not ref:
        raise ValueError(f"{command_type or 'command'} requires params.ref")
    if command_type == "add_component":
        lib_id = str(params.get("lib_id", "")).strip()
        value = str(params.get("value", "")).strip()
        if not lib_id or ":" not in lib_id:
            raise ValueError("add_component requires params.lib_id in Library:Symbol form")
        if not value:
            raise ValueError("add_component requires params.value")
        raw_fields = params.get("fields")
        fields: dict[Any, Any] = raw_fields if isinstance(raw_fields, dict) else {}
        return AddComponentCommand(
            ref=ref,
            lib_id=lib_id,
            value=value,
            x=float(params.get("x", 100.0)),
            y=float(params.get("y", 100.0)),
            rotation=float(params.get("rotation", 0.0)),
            footprint=None if params.get("footprint") is None else str(params.get("footprint")),
            lcsc=None if params.get("lcsc") is None else str(params.get("lcsc")),
            dnp=bool(params.get("dnp", False)),
            fields={str(key): str(value) for key, value in fields.items()},
        )
    if command_type == "set_field":
        key = str(params.get("key", ""))
        if not key:
            raise ValueError("set_field requires params.key")
        return SetFieldCommand(ref=ref, key=key, value=str(params.get("value", "")))
    if command_type == "set_value":
        return SetValueCommand(ref=ref, value=str(params.get("value", "")))
    if command_type == "clear_lcsc":
        return ClearLcscCommand(ref=ref)
    if command_type in {"assign_lcsc", "swap_part"}:
        lcsc = str(params.get("lcsc", "")).strip()
        if not lcsc:
            raise ValueError(f"{command_type} requires params.lcsc")
        if command_type == "swap_part":
            return SwapPartCommand(
                ref=ref,
                lcsc=lcsc,
                value=None if params.get("value") is None else str(params.get("value")),
                footprint=None if params.get("footprint") is None else str(params.get("footprint")),
            )
        return AssignLcscCommand(ref=ref, lcsc=lcsc)
    if command_type == "set_footprint":
        return SetFootprintPropCommand(ref=ref, footprint=str(params.get("footprint", "")))
    if command_type == "set_dnp":
        return SetDnpCommand(ref=ref, dnp=bool(params.get("dnp", True)))
    if command_type == "flip_footprint":
        return FlipFootprintCommand(ref=ref)
    if command_type == "move_footprint":
        return MoveFootprintCommand(
            ref=ref,
            x=float(params.get("x", 0)),
            y=float(params.get("y", 0)),
            rotation=float(params["rotation"]) if params.get("rotation") is not None else None,
        )
    if command_type == "rotate_footprint":
        raw_delta = params.get("delta", params.get("delta_deg", 90))
        delta = float(90 if raw_delta is None else raw_delta)
        return RotateFootprintCommand(ref=ref, delta=delta)
    raise ValueError(f"unsupported structured edit type: {command_type}")


def require_unambiguous_command_target(p: Any) -> None:
    """Reject command application in a directory containing multiple KiCad projects.

    Command journals are directory-scoped today. Applying them in a multi-project
    directory risks reopening the first project rather than the registered one,
    so the safe behavior is an explicit error until commands carry a project
    hint through the journal layer.
    """
    stems = sorted(project_file_stems(p.path))
    if len(stems) > 1:
        names = ", ".join(stems)
        raise ValueError(
            f"commands are disabled in a directory with multiple KiCad projects ({names}); "
            "move each project into its own directory before editing through PCBai"
        )


@app.post("/projects/{key}/commands")
def apply_registered_commands(key: str, payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.commands import apply_command, undo_last

        p = project_from_key(key, require_id=True)
        require_unambiguous_command_target(p)
        raw_commands = payload.get("commands")
        if not isinstance(raw_commands, list) or not raw_commands:
            raise ValueError("commands must be a non-empty list")
        actor = str(payload.get("actor") or "human")
        with mutation_lock_for(p.path):
            graph = cached_design_graph(p)
            commands = []
            for raw in raw_commands:
                if not isinstance(raw, dict):
                    raise ValueError("each command must be an object")
                commands.append(_command_for_payload(raw, graph))
            entries = []
            results = []
            try:
                for command in commands:
                    entries.append(apply_command(p.sch_path, command, actor=actor, git_commit=True))
                    results.append(getattr(command, "result", None))
            except Exception as exc:
                # One batch is one unit of intent: a failure must not strand a
                # partially-applied prefix. Undo the applied commands in reverse
                # order; the rollback is itself journaled. If an inverse is
                # missing the rollback stops there and the error says so.
                rollback_note = ""
                undone = 0
                for _ in entries:
                    try:
                        undo_last(p.sch_path, actor=actor)
                        undone += 1
                    except Exception as undo_exc:
                        rollback_note = f"; rollback incomplete after {undone} undo(s): {undo_exc}"
                        break
                if not rollback_note and undone:
                    rollback_note = f"; rolled back {undone} applied command(s)"
                raise type(exc)(f"{exc}{rollback_note}") from exc
        return {"applied": len(entries), "entries": entries, "results": results}

    return respond(work)


@app.post("/projects/{key}/undo")
def undo_registered_project(key: str, payload: dict[str, Any] = Body(default={})) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.commands import undo_last

        p = project_from_key(key, require_id=True)
        require_unambiguous_command_target(p)
        actor = str(payload.get("actor") or "human")
        count = int(payload.get("n", 1))
        if count < 1 or count > 20:
            raise ValueError("undo count must be between 1 and 20")
        with mutation_lock_for(p.path):
            return {"entries": [undo_last(p.sch_path, actor=actor) for _ in range(count)]}

    return respond(work)


def _gate_report_path(p: Project) -> Path:
    return p.path / "build" / "pcbai" / "gate" / "gate-report.json"


def _source_file_hashes(p: Project) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in (p.sch_path, p.pcb_path, p.pro_path):
        if path.exists():
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def _invalid_gate_status(report_path: Path, reason: str) -> dict[str, Any]:
    return {"status": "invalid", "signed_off": False, "invalidated_by": reason, "report": str(report_path)}


def _read_gate_report_data(report_path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _registered_gate_status_for_project(p: Project) -> dict[str, Any]:
    from pcbai_core.fab.gate import gate_status
    from pcbai_core.kicad.project import read_pcbai_yaml

    report_path = _gate_report_path(p)
    report_data: dict[str, Any] | None = None
    if report_path.exists():
        report_data = _read_gate_report_data(report_path)
        if report_data is None:
            return _invalid_gate_status(report_path, "gate report is unreadable or is not a JSON object")
        try:
            report_project = Path(str(report_data.get("project") or "")).expanduser().resolve()
            current_project = p.path.expanduser().resolve()
        except (OSError, RuntimeError, ValueError):
            report_project = Path()
            current_project = p.path.expanduser().resolve()
        if report_project != current_project:
            return _invalid_gate_status(report_path, "gate report belongs to a different project path")

    yaml_gate = (read_pcbai_yaml(p.path).get("gate") or {})
    had_signoff = report_path.with_suffix(".signoff.json").exists() or bool(yaml_gate.get("signed_off_by"))
    if not had_signoff and report_data is not None:
        had_signoff = report_data.get("status") == "signed_off"
    try:
        status = gate_status(report_path)
    except Exception as exc:
        status = _invalid_gate_status(report_path, f"gate report is unreadable: {exc}")
    if not had_signoff and status.get("status") != "invalid":
        status["invalidated_by"] = None
    recorded = (yaml_gate.get("source_sha256") or {})
    if status.get("status") != "invalid" and recorded and recorded != _source_file_hashes(p):
        report = status.get("report")
        current_status = "ready_for_signoff"
        if report and Path(report).exists():
            try:
                data = json.loads(Path(report).read_text(encoding="utf-8"))
                if data.get("blocking") or data.get("unfitted"):
                    current_status = "blocked"
            except json.JSONDecodeError:
                pass
        status.update({"status": current_status, "signed_off": False, "invalidated_by": "source files changed after signoff"})
    return status


@app.get("/projects/{key}/gate/status")
def registered_gate_status(key: str) -> JSONResponse:
    return respond(lambda: _registered_gate_status_for_project(project_from_key(key)))


@app.post("/projects/{key}/gate/sign")
def sign_registered_gate(key: str, payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.fab.gate import apply_signoff
        from pcbai_core.kicad.project import read_pcbai_yaml, write_pcbai_yaml

        name = str(payload.get("name", "")).strip()
        actor = str(payload.get("actor", "human"))
        if actor != "human" or not name:
            raise ValueError("gate signoff requires actor='human' and a non-empty human name")
        p = project_from_key(key, require_id=True)
        require_unambiguous_command_target(p)
        report_path = _gate_report_path(p)
        if not report_path.exists():
            raise FileNotFoundError("no gate report exists; run the order gate first")
        report = apply_signoff(report_path, name)
        data = read_pcbai_yaml(p.path)
        gate = dict(data.get("gate") or {})
        gate.update(
            {
                "signed_off_by": name,
                "at": datetime.now(timezone.utc).isoformat(),
                "artifact_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
                "source_sha256": _source_file_hashes(p),
            }
        )
        data["gate"] = gate
        write_pcbai_yaml(p.path, data)
        return report

    return respond(work)


def _artifact_path_for(p: Project, kind: str) -> Path:
    report_path = _gate_report_path(p)
    if not report_path.exists():
        raise FileNotFoundError("no gate report exists; artifacts have not been generated")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    raw = (report.get("artifacts") or {}).get(kind)
    if not raw:
        raise FileNotFoundError(f"artifact is absent from the gate report: {kind}")
    path = Path(raw)
    if not path.is_absolute():
        path = report_path.parent / path
    path = path.resolve()
    project_root = p.path.resolve()
    if project_root not in (path, *path.parents):
        raise ValueError("artifact path escapes the project directory")
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"artifact file does not exist: {kind}")
    return path


@app.post("/projects/{key}/visual-checks")
def save_visual_check(key: str, payload: dict[str, Any] = Body(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.kicad.project import read_pcbai_yaml, write_pcbai_yaml

        ref = str(payload.get("ref", "")).strip().upper()
        status = str(payload.get("status", "")).strip()
        if not ref:
            raise ValueError("ref is required")
        if status not in {"looks_right", "looks_wrong", "unchecked"}:
            raise ValueError("status must be looks_right, looks_wrong, or unchecked")
        p = project_from_key(key, require_id=True)
        require_unambiguous_command_target(p)
        data = read_pcbai_yaml(p.path)
        gate = dict(data.get("gate") or {})
        checks = dict(gate.get("visual_checks") or {})
        checks[ref] = {"status": status, "at": datetime.now(timezone.utc).isoformat(), "method": "manual_no_rendered_comparison"}
        gate["visual_checks"] = checks
        data["gate"] = gate
        write_pcbai_yaml(p.path, data)
        return {"ref": ref, **checks[ref]}

    return respond(work)


@app.get("/projects/{key}/pin1/{ref}.svg")
def get_pin1_artifact(key: str, ref: str) -> Any:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", ref):
        return JSONResponse(err("bad_request", "invalid reference designator"), status_code=400)
    p = project_from_key(key)
    filename = f"pin1-{ref.upper()}.svg"
    candidates = [p.path / "build" / "pcbai" / "order" / "pin1" / filename]
    order_dir = p.path / "order"
    if order_dir.exists():
        candidates.extend(sorted(order_dir.glob(f"*/pin1/{filename}")))
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return FileResponse(candidate, media_type="image/svg+xml")
    return JSONResponse(err("not_found", f"pin-1 artifact missing for {ref.upper()}; run the order gate"), status_code=404)


@app.get("/projects/{key}/artifacts/{kind}")
def get_registered_artifact(key: str, kind: str) -> Any:
    allowed = {"gerbers_zip", "bom_csv", "cpl_csv", "manifest"}
    if kind not in allowed:
        return JSONResponse(err("not_found", f"unknown artifact kind: {kind}"), status_code=404)
    p = project_from_key(key)
    try:
        return FileResponse(_artifact_path_for(p, kind))
    except FileNotFoundError as exc:
        return JSONResponse(err("not_found", str(exc)), status_code=404)
    except Exception as exc:
        return JSONResponse(err("backend_error", str(exc)), status_code=500)


def _board_glb_path(p: Project) -> Path:
    candidates = [
        p.path / "build" / "pcbai" / "order" / "board.glb",
        p.path / "build" / "pcbai" / "board.glb",
    ]
    candidates.extend(sorted((p.path / "order").glob("*/board.glb")) if (p.path / "order").exists() else [])
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    raise FileNotFoundError("board.glb has not been exported for this project")


@app.get("/projects/{key}/3d-model/footprints")
def get_registered_board_footprint_models(key: str) -> JSONResponse:
    def work() -> Any:
        return footprint_model_report(project_from_key(key))

    return respond(work)


@app.get("/projects/{key}/3d-model")
def get_registered_board_glb(key: str) -> Any:
    try:
        return FileResponse(_board_glb_path(project_from_key(key)), media_type="model/gltf-binary")
    except FileNotFoundError as exc:
        return JSONResponse(err("missing_artifact", str(exc), {"artifact": "board.glb"}), status_code=404)


@app.post("/projects/{key}/3d-model/export")
def export_registered_board_glb(key: str) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = project_from_key(key, require_id=True)
        require_unambiguous_command_target(p)
        target = p.path / "build" / "pcbai" / "board.glb"
        target.parent.mkdir(parents=True, exist_ok=True)
        proc = KiCadCli.discover().export_glb(p.pcb_path, target)
        return {"artifact": target, "exit_code": proc.returncode, "exists": target.exists()}

    return respond(work)


@app.get("/projects/{key}/bom/{line_index}/alternatives")
def get_bom_alternatives(key: str, line_index: int, variant: str | None = None) -> JSONResponse:
    def work() -> list[dict[str, Any]]:
        from pcbai_core.parts import (
            alternatives_for_line,
            bom_lines_from_graph,
        )

        graph = cached_design_graph(project_from_key(key))
        lines = bom_lines_from_graph(graph, variant=variant)
        if line_index < 0 or line_index >= len(lines):
            raise FileNotFoundError(f"no BOM line at index {line_index}")
        try:
            provider = provider_from_project(project_from_key(key))
        except PartsProviderError:
            provider = provider_from_environment()
        return [
            {"part": part, "fit": fit, "approval": "proposed_only"}
            for part, fit in alternatives_for_line(lines[line_index], provider)
        ]

    return respond(work)


def _watch_signature(p: Project) -> str:
    gate_report = p.path / "build" / "pcbai" / "gate" / "gate-report.json"
    paths = [
        p.sch_path,
        p.pcb_path,
        p.pro_path,
        p.path / "pcbai.yaml",
        p.path / ".pcbai" / "journal.jsonl",
        p.path / "build" / "pcbai" / "reports" / "drc.json",
        p.path / "build" / "pcbai" / "reports" / f"drc-{p.name}.json",
        p.path / "build" / "pcbai" / "reports" / "erc.json",
        p.path / "build" / "pcbai" / "reports" / f"erc-{p.name}.json",
        gate_report,
        gate_report.with_suffix(".signoff.json"),
    ]
    chunks = []
    for path in paths:
        try:
            stat = path.stat()
            chunks.append(f"{path.name}:{stat.st_mtime_ns}:{stat.st_size}")
        except FileNotFoundError:
            chunks.append(f"{path.name}:missing")
    return hashlib.sha256("|".join(chunks).encode()).hexdigest()


@app.get("/projects/{key}/events")
async def registered_project_events(key: str, request: Request) -> StreamingResponse:
    p = project_from_key(key)

    async def stream() -> AsyncIterator[str]:
        last = _watch_signature(p)
        last_write = time.monotonic()
        yield "event: connected\ndata: {}\n\n"
        while True:
            if await request.is_disconnected():
                break
            signature = _watch_signature(p)
            if signature != last:
                payload = json.dumps({"signature": signature, "at": datetime.now(timezone.utc).isoformat()})
                yield f"event: project-change\ndata: {payload}\n\n"
                last = signature
                last_write = time.monotonic()
            elif time.monotonic() - last_write >= 10:
                # Idle streams otherwise never write, so closed browser tabs can
                # leave one polling task per opened project alive indefinitely.
                yield ": heartbeat\n\n"
                last_write = time.monotonic()
            await asyncio.sleep(1.0)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/project")
def get_project(path: str = Query(...)) -> JSONResponse:
    return respond(lambda: project_payload(path))


@app.get("/project/status")
def get_status(path: str = Query(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        graph = cached_design_graph(project(path))
        return {**project_payload(path), "components": len(graph.components), "nets": len(graph.nets)}

    return respond(work)


@app.get("/project/check")
def check_project(path: str = Query(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        graph = cached_design_graph(project(path))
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


def kicad_report(path: str, kind: str, report_name: str | None = None) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = project(path)
        cli = KiCadCli.discover()
        outdir = p.path / "build" / "pcbai" / "reports"
        outdir.mkdir(parents=True, exist_ok=True)
        report = outdir / (report_name or f"{kind}.json")
        proc = cli.erc(p.sch_path, report) if kind == "erc" else cli.drc(p.pcb_path, report, schematic_parity=True)
        if kind == "drc" and report.exists():
            from pcbai_core.validators.kicad_reports import write_drc_metadata

            write_drc_metadata(report, schematic_parity=True)
        return {"report": report, "exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}

    return respond(work)


@app.get("/graph")
def get_graph(path: str = Query(...)) -> JSONResponse:
    return respond(lambda: cached_design_graph(project(path)))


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
    return respond(lambda: fitted_bom_lines(project(path)))


@app.post("/bom")
def generate_bom(path: str, output: str | None = None) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.fab.project import export_bom

        p = project(path)
        target = Path(output) if output else p.path / "build" / "pcbai" / "order" / "BOM.csv"
        return export_bom(p, target, configured_parts_provider(p))

    return respond(work)


@app.post("/cpl")
def generate_cpl(path: str, output: str | None = None) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.fab.project import export_cpl

        p = project(path)
        target = Path(output) if output else p.path / "build" / "pcbai" / "order" / "CPL.csv"
        return export_cpl(p, target)

    return respond(work)


@app.post("/gate")
def evaluate_gate(path: str, boards: int = 5, margin: float = 0.2) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.fab.gate import run_gate

        if boards < 1:
            raise ValueError("boards must be at least 1")
        if margin < 0:
            raise ValueError("margin must not be negative")
        p = project(path)
        provider = gate_parts_provider(p, auto_download_snapshot=True)
        return run_gate(p, boards=boards, margin=margin, provider=provider, auto_download_snapshot=True, write_artifacts=True)

    return respond(work)


@app.post("/generate")
def generate_design(path: str, spec_file: str, overwrite: bool = False) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.commands.generation import GenerateProjectCommand
        from pcbai_core.commands.journal import apply_command

        spec_path = Path(spec_file).expanduser()
        if not spec_path.exists():
            raise FileNotFoundError(f"spec file not found: {spec_path}")
        command = GenerateProjectCommand(spec_path.read_text(encoding="utf-8"), overwrite=overwrite)
        target = Path(path).expanduser().resolve()
        with mutation_lock_for(target):
            entry = apply_command(target, command, actor="human:api")
        result = dict(command.result or {})
        result["journal_entry_id"] = entry.command.id
        return result

    return respond(work)


@app.post("/route")
def route_board(path: str, router: str = "auto") -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.commands.journal import apply_command
        from pcbai_core.commands.pcb import RouteNetCommand

        p = project(path)
        command = RouteNetCommand(router=router, target_path=p.pcb_path.name)
        with mutation_lock_for(p.path):
            entry = apply_command(p.path, command, actor="human:api")
        result = dict(command.result or {})
        result["journal_entry_id"] = entry.command.id
        return result

    return respond(work)


@app.get("/pinmap")
def pinmap(path: str = Query(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        from pcbai_core.firmware.pinmap import build_pinmap, infer_mcu_ref

        graph = cached_design_graph(project(path))
        rows = build_pinmap(graph)
        return {"mcu_ref": infer_mcu_ref(graph), "rows": rows}

    return respond(work)


@app.post("/fab-review")
def fab_review(path: str, notes: str) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.review.fab_review import parse_fab_review, parse_fab_review_file

        candidate = Path(notes).expanduser()
        try:
            is_file = candidate.exists()
        except OSError:
            is_file = False
        pcb_path = project(path).pcb_path
        if is_file:
            return parse_fab_review_file(candidate, pcb_path=pcb_path)
        return parse_fab_review(notes, pcb_path=pcb_path)

    return respond(work)


@app.get("/library")
def inspect_library(action: str = "list", query: str | None = None) -> JSONResponse:
    def work() -> Any:
        from pcbai_core.gen.blocks import GENERATORS, block_ports, expand_block

        if action == "list":
            return {"block_types": sorted(GENERATORS)}
        if not query:
            raise ValueError("query is required for library ports/expand actions")
        if query not in GENERATORS:
            raise ValueError(f"unknown block type {query!r}")
        if action == "ports":
            return {"block_type": query, "ports": sorted(block_ports(query, {}))}
        if action == "expand":
            return asdict(expand_block(query, "api", {}))
        raise ValueError("action must be one of list, ports, or expand")

    return respond(work)


@app.get("/journal")
def read_journal(path: str = Query(...)) -> JSONResponse:
    def work() -> dict[str, Any]:
        p = project(path)
        jp = p.path / ".pcbai" / "journal.jsonl"
        import json

        entries = [json.loads(line) for line in jp.read_text(encoding="utf-8").splitlines() if line.strip()] if jp.exists() else []
        return {"journal": jp, "entries": entries}

    return respond(work)
