from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from pcbai_cli.main import app
from typer.testing import CliRunner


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


def test_fastapi_serves_built_web_shell_without_api_token(tmp_path: Path, monkeypatch) -> None:
    import pcbai_api.app as api_app
    from fastapi.testclient import TestClient

    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>pcbai web</body></html>", encoding="utf-8")
    (assets / "index.js").write_text("console.log('pcbai')", encoding="utf-8")
    monkeypatch.setattr(api_app, "web_dist_dir", lambda: dist)
    client = TestClient(api_app.app)
    assert client.get("/app/").status_code == 200
    assert client.get("/assets/index.js").status_code == 200
    assert client.get("/assets/../index.html").status_code in {401, 404}
    assert client.get("/projects").status_code == 401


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
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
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
    assert projects[0]["git"] == {"present": False, "branch": None, "dirty": None}
    assert client.get(f"/projects/{key}", headers=headers).status_code == 200
    graph = client.get(f"/projects/{key}/graph", headers=headers)
    assert graph.status_code == 200
    assert "components" in graph.json()["data"]
    assert client.get(f"/projects/{key}/validation", headers=headers).status_code == 200
    assert client.get(f"/projects/{key}/journal", headers=headers).json()["data"] == []
    assert client.get(f"/projects/{key}/schematic", headers=headers).text.startswith("(kicad_sch")
    assert client.get(f"/projects/{key}/board", headers=headers).text.startswith("(kicad_pcb")


def test_fastapi_registry_reads_do_not_mutate_or_reorder(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    from pcbai_api.app import app as api_app
    from pcbai_api.app import registry_file

    client = TestClient(api_app)
    headers = {"Authorization": "Bearer test-token"}
    for name in ("first", "second"):
        project = tmp_path / name
        assert client.post("/projects", params={"path": str(project), "name": name}, headers=headers).status_code == 200
    before = registry_file().read_bytes()
    before_names = [item["name"] for item in client.get("/projects", headers=headers).json()["data"]]
    key = client.get("/projects", headers=headers).json()["data"][0]["id"]

    assert client.get(f"/projects/{key}", headers=headers).status_code == 200
    assert client.get(f"/projects/{key}/graph", headers=headers).status_code == 200
    after_names = [item["name"] for item in client.get("/projects", headers=headers).json()["data"]]

    assert after_names == before_names
    assert registry_file().read_bytes() == before


def test_generated_api_token_file_is_owner_only(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PCBAI_API_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    from pcbai_api.app import api_token

    token = api_token()
    token_file = tmp_path / "home" / ".pcbai" / "api-token"
    assert token
    assert token_file.read_text(encoding="utf-8").strip() == token
    if os.name != "nt":
        assert token_file.stat().st_mode & 0o777 == 0o600


def test_fastapi_registry_name_lookup_skips_stale_moved_project(tmp_path: Path, monkeypatch) -> None:
    import shutil

    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    from pcbai_api.app import app as api_app

    client = TestClient(api_app)
    headers = {"Authorization": "Bearer test-token"}
    old = tmp_path / "old"
    moved = tmp_path / "moved"
    assert client.post("/projects", params={"path": str(old), "name": "board"}, headers=headers).status_code == 200
    shutil.move(str(old), str(moved))
    assert client.post("/projects/open", params={"path": str(moved)}, headers=headers).status_code == 200

    response = client.get("/projects/board", headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["path"] == str(moved)


def test_fastapi_registry_preserves_file_selected_sibling_board(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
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
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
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


def test_fastapi_gate_passes_project_object_and_configured_supplier(tmp_path: Path, monkeypatch) -> None:
    from pcbai_api import app as api_module
    from pcbai_core.parts import initialize_fixture_db

    project_dir = tmp_path / "board"
    project_dir.mkdir()
    initialize_fixture_db(
        project_dir / "parts.sqlite",
        [
            {
                "lcsc": "C1",
                "mpn": "x",
                "manufacturer": "fixture",
                "description": "fixture",
                "package": "0603",
                "category": "test",
                "library_type": "Basic",
                "stock": 1,
                "price_tiers_json": "[]",
                "datasheet_url": None,
                "pin_count": 2,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "source_url": "https://example.invalid/provenance",
            }
        ],
    )
    project_obj = SimpleNamespace(
        path=project_dir,
        pcbai_yaml={"parts": {"provider": "fixture", "database": "parts.sqlite"}},
    )
    seen = {}

    def fake_run_gate(project, provider=None, write_artifacts=False, boards=5, margin=0.2, **kwargs):
        seen["project"] = project
        seen["provider"] = provider
        seen["write_artifacts"] = write_artifacts
        return {"status": "blocked"}

    monkeypatch.setattr("pcbai_core.fab.gate.run_gate", fake_run_gate)
    monkeypatch.setattr(api_module, "project_from_key", lambda key, **_kwargs: project_obj)
    response = api_module.run_registered_gate("anything", {})
    assert response.status_code == 200
    assert seen["project"] is project_obj
    assert seen["provider"] is not None
    assert seen["provider"].name == "fixture-sqlite"
    assert seen["write_artifacts"] is True


def test_fastapi_gate_reads_existing_signed_report_without_rerunning(tmp_path: Path, monkeypatch) -> None:
    from pcbai_api import app as api_module
    from pcbai_core.fab import apply_signoff, evaluate_gate, write_gate_report
    from pcbai_core.models import GateReport

    project_dir = tmp_path / "board"
    report_path = project_dir / "build" / "pcbai" / "gate" / "gate-report.json"
    report = evaluate_gate(GateReport(project=str(project_dir), stock_ok=True))
    write_gate_report(report, report_path)
    apply_signoff(report_path, "human:test")
    project_obj = SimpleNamespace(path=project_dir, pcbai_yaml={})

    def fail_run_gate(*args, **kwargs):
        raise AssertionError("GET gate must not rerun and overwrite an existing report")

    monkeypatch.setattr("pcbai_core.fab.gate.run_gate", fail_run_gate)
    monkeypatch.setattr(api_module, "project_from_key", lambda key, **_kwargs: project_obj)
    response = api_module.get_registered_gate("anything")
    assert response.status_code == 200
    assert response.body and b"signed_off" in response.body
    assert b"human:test" not in response.body  # signer lives in the sidecar, not the report


def test_fastapi_gate_still_returns_blocked_report_when_parts_unavailable(tmp_path: Path, monkeypatch) -> None:
    from pcbai_api import app as api_module

    monkeypatch.setenv("PCBAI_CACHE_DIR", str(tmp_path / "empty-cache"))
    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)
    project_obj = SimpleNamespace(path=tmp_path, pcbai_yaml={})
    seen = {}

    def fake_run_gate(project, provider=None, write_artifacts=False, boards=5, margin=0.2, **kwargs):
        seen["provider"] = provider
        seen["auto"] = kwargs.get("auto_download_snapshot")
        return {"status": "blocked"}

    def fail_download(*args, **kwargs):
        raise OSError("network unavailable in test")

    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fail_download)
    monkeypatch.setattr("pcbai_core.fab.gate.run_gate", fake_run_gate)
    monkeypatch.setattr(api_module, "project_from_key", lambda key, **_kwargs: project_obj)
    monkeypatch.setattr(api_module, "project", lambda path: project_obj)

    registered = api_module.run_registered_gate("anything", {"download_parts": False})
    legacy = api_module.evaluate_gate(str(tmp_path))

    assert registered.status_code == 200
    assert legacy.status_code == 200
    assert seen["provider"] is None
    assert seen["auto"] is True  # the legacy endpoint retains its first-run download behavior


def test_fastapi_release_check_validates_manifest_directory(tmp_path: Path, monkeypatch) -> None:
    import zipfile

    from pcbai_api import app as api_module

    project_dir = tmp_path / "board"
    release_dir = project_dir / "order" / "vtest"
    release_dir.mkdir(parents=True)
    zip_path = release_dir / "demo-gerbers.zip"
    names = [
        "demo-F_Cu.gtl",
        "demo-B_Cu.gbl",
        "demo-F_Mask.gts",
        "demo-B_Mask.gbs",
        "demo-F_Silkscreen.gto",
        "demo-B_Silkscreen.gbo",
        "demo-Edge_Cuts.gm1",
        "demo-F_Paste.gtp",
        "demo-B_Paste.gbp",
        "demo.drl",
    ]
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name in names:
            zf.writestr(name, "G04 fixture\n")
    (release_dir / "BOM.csv").write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")
    (release_dir / "CPL.csv").write_text("Designator,Mid X,Mid Y,Layer,Rotation\n", encoding="utf-8")
    manifest = release_dir / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    report_path = project_dir / "build" / "pcbai" / "gate" / "gate-report.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({"artifacts": {"manifest": str(manifest)}}), encoding="utf-8")

    monkeypatch.setattr(api_module, "project_from_key", lambda key, **_kwargs: SimpleNamespace(path=project_dir))
    response = api_module.check_registered_release("anything")
    assert response.status_code == 200
    body = json.loads(response.body)
    assert body["ok"] is True
    assert body["data"]["ok"] is True
    assert body["data"]["errors"] == []


def test_fastapi_release_check_requires_release_manifest(tmp_path: Path, monkeypatch) -> None:
    from pcbai_api import app as api_module

    project_dir = tmp_path / "board"
    report_path = project_dir / "build" / "pcbai" / "gate" / "gate-report.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({"artifacts": {}}), encoding="utf-8")
    monkeypatch.setattr(api_module, "project_from_key", lambda key, **_kwargs: SimpleNamespace(path=project_dir))
    response = api_module.check_registered_release("anything")
    assert response.status_code == 404
    assert b"no release manifest" in response.body


def test_fastapi_release_check_rejects_manifest_outside_project(tmp_path: Path, monkeypatch) -> None:
    from pcbai_api import app as api_module

    project_dir = tmp_path / "board"
    outside = tmp_path / "outside" / "manifest.json"
    outside.parent.mkdir(parents=True)
    outside.write_text("{}", encoding="utf-8")
    report_path = project_dir / "build" / "pcbai" / "gate" / "gate-report.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({"artifacts": {"manifest": str(outside)}}), encoding="utf-8")
    monkeypatch.setattr(api_module, "project_from_key", lambda key, **_kwargs: SimpleNamespace(path=project_dir))
    response = api_module.check_registered_release("anything")
    assert response.status_code == 400
    assert b"escapes the project directory" in response.body


def test_fastapi_registered_erc_uses_project_named_report(tmp_path: Path, monkeypatch) -> None:
    from pcbai_api import app as api_module
    from pcbai_core.kicad.cli import KiCadCli

    project_dir = tmp_path / "board"
    project_dir.mkdir()
    sch = project_dir / "board.kicad_sch"
    sch.write_text("(kicad_sch)", encoding="utf-8")
    calls = []

    class FakeCli:
        def erc(self, schematic, report):
            calls.append((schematic, report))
            Path(report).write_text("{}", encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(KiCadCli, "discover", classmethod(lambda cls: FakeCli()))
    selected = SimpleNamespace(sch_path=sch, path=project_dir, name="board")
    monkeypatch.setattr(api_module, "project_from_key", lambda key, **_kwargs: selected)
    monkeypatch.setattr(api_module, "project", lambda path: selected)
    response = api_module.run_registered_erc("anything")
    assert response.status_code == 200
    body = json.loads(response.body)
    assert body["ok"] is True
    assert calls == [(sch, project_dir / "build" / "pcbai" / "reports" / "erc-board.json")]
