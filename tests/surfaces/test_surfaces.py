from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from pcbai_cli.main import app
from pcbai_mcp.server import handle


def test_cli_init_open_status_check_json(tmp_path: Path) -> None:
    runner = CliRunner()
    project = tmp_path / "board"
    result = runner.invoke(app, ["init", str(project), "--name", "board", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["ok"] is True

    for command in (["open", str(project), "--json"], ["status", str(project), "--json"], ["check", str(project), "--json"]):
        result = runner.invoke(app, command)
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["ok"] is True


def test_cli_missing_backend_is_structured(tmp_path: Path) -> None:
    runner = CliRunner()
    project = tmp_path / "board"
    assert runner.invoke(app, ["init", str(project), "--name", "board"]).exit_code == 0
    result = runner.invoke(app, ["parts", str(project), "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "not_implemented"


def test_release_requires_signoff(tmp_path: Path) -> None:
    runner = CliRunner()
    project = tmp_path / "board"
    assert runner.invoke(app, ["init", str(project), "--name", "board"]).exit_code == 0
    result = runner.invoke(app, ["release", str(project), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.output)["error"]["code"] == "signoff_required"


def test_mcp_initialize_and_tools_list() -> None:
    init = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init is not None
    assert init["result"]["serverInfo"]["name"] == "pcbai"
    listing = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    assert listing is not None
    names = {tool["name"] for tool in listing["result"]["tools"]}
    assert "pcbai_open_project" in names
    assert "pcbai_create_release" in names
    assert "pcbai_doctor" in names


def test_mcp_unknown_tool_structured() -> None:
    result = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "missing", "arguments": {}}})
    assert result is not None
    assert result["result"]["isError"] is True
    assert result["result"]["structuredContent"]["error"]["code"] == "unknown_tool"


def test_fastapi_health_importable() -> None:
    from fastapi.testclient import TestClient

    from pcbai_api.app import app as api_app

    response = TestClient(api_app).get("/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_fastapi_project_endpoints_require_token(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    from pcbai_api.app import app as api_app

    client = TestClient(api_app)
    assert client.get("/project", params={"path": "/missing"}).status_code == 401
    assert client.get("/project", params={"path": "/missing"}, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/project", params={"path": "/missing"}, headers={"Authorization": "Bearer test-token"}).status_code == 404


def test_fastapi_auth_session_avoids_credential_cookies(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    from pcbai_api.app import app as api_app

    client = TestClient(api_app)
    assert client.post("/auth/session", json={"token": "wrong"}).status_code == 401
    response = client.post("/auth/session", json={"token": "test-token"})
    assert response.status_code == 200
    assert "pcbai_token" not in response.headers.get("set-cookie", "")
    assert client.get("/project", params={"path": "/missing"}).status_code == 401
    assert client.get("/project", params={"path": "/missing"}, headers={"Authorization": "Bearer test-token"}).status_code == 404


def test_fastapi_project_registry_and_nested_routes(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    from pcbai_api.app import app as api_app

    client = TestClient(api_app)
    headers = {"Authorization": "Bearer test-token"}
    project = tmp_path / "board"
    assert client.post("/projects", params={"path": str(project), "name": "board"}, headers=headers).status_code == 200
    listed = client.get("/projects", headers=headers)
    assert listed.status_code == 200
    projects = listed.json()["data"]
    assert len(projects) == 1
    key = projects[0]["id"]
    assert projects[0]["sch_path"].endswith("board.kicad_sch")
    assert client.get(f"/projects/{key}", headers=headers).status_code == 200
    graph = client.get(f"/projects/{key}/graph", headers=headers)
    assert graph.status_code == 200
    assert "components" in graph.json()["data"]
    assert client.get(f"/projects/{key}/validation", headers=headers).status_code == 200
    assert client.get(f"/projects/{key}/journal", headers=headers).json()["data"] == []
    assert client.get(f"/projects/{key}/schematic", headers=headers).text.startswith("(kicad_sch")
    assert client.get(f"/projects/{key}/board", headers=headers).text.startswith("(kicad_pcb")


def test_generated_api_token_file_is_owner_only(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PCBAI_API_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    from pcbai_api.app import api_token

    token = api_token()
    token_file = tmp_path / "home" / ".pcbai" / "api-token"
    assert token
    assert token_file.stat().st_mode & 0o777 == 0o600


def test_fastapi_registry_preserves_file_selected_sibling_board(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    from pcbai_api.app import app as api_app

    client = TestClient(api_app)
    headers = {"Authorization": "Bearer test-token"}
    project = tmp_path / "boards"
    assert client.post("/projects", params={"path": str(project), "name": "first"}, headers=headers).status_code == 200
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        (project / f"second.{suffix}").write_text((project / f"first.{suffix}").read_text(encoding="utf-8"), encoding="utf-8")
    response = client.post("/projects/open", params={"path": str(project / "second.kicad_pcb")}, headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["name"] == "second"
    listed = client.get("/projects", headers=headers).json()["data"]
    assert {item["name"] for item in listed} == {"first", "second"}


def test_fastapi_fab_review_requires_and_parses_message(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    from pcbai_api.app import app as api_app

    client = TestClient(api_app)
    headers = {"Authorization": "Bearer test-token"}
    project = tmp_path / "board"
    assert client.post("/projects", params={"path": str(project), "name": "board"}, headers=headers).status_code == 200
    key = client.get("/projects", headers=headers).json()["data"][0]["id"]
    response = client.get(f"/projects/{key}/fab-review", params={"notes": "R1 annular ring is too small."}, headers=headers)
    assert response.status_code == 200
    findings = response.json()["data"]
    assert findings[0]["ref"] == "R1"
    assert "annular ring" in findings[0]["message"]


def test_api_missing_backend_is_not_implemented() -> None:
    from pcbai_api.app import respond

    response = respond(lambda: (_ for _ in ()).throw(RuntimeError("not_implemented: test backend absent")))
    assert response.status_code == 501
    assert response.body and b"not_implemented" in response.body
