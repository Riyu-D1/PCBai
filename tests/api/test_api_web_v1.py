from __future__ import annotations

import importlib.util
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import yaml
from fastapi.testclient import TestClient


def fixture_module():
    path = Path(__file__).parents[1] / "core" / "conftest.py"
    spec = importlib.util.spec_from_file_location("pcbai_core_test_fixtures", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_client(tmp_path: Path, monkeypatch, raise_server_exceptions: bool = True) -> TestClient:
    monkeypatch.setenv("PCBAI_API_TOKEN", "test-token")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    from pcbai_api.app import app

    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def make_snapshot_db(path: Path, rows: int = 10_000) -> None:
    fixture_path = Path(__file__).parents[1] / "parts_fab" / "test_release_pin1_snapshot.py"
    spec = importlib.util.spec_from_file_location("snapshot_test_helpers", fixture_path)
    assert spec and spec.loader
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    helpers.make_snapshot_db(path, rows)


def write_minimal_gate_report(project: Path) -> Path:
    gate_dir = project / "build" / "pcbai" / "gate"
    order_dir = project / "build" / "pcbai" / "order"
    gate_dir.mkdir(parents=True, exist_ok=True)
    order_dir.mkdir(parents=True, exist_ok=True)
    bom = order_dir / "jlc-bom.csv"
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")
    report = {
        "project": str(project),
        "generated_at": "2026-01-01T00:00:00Z",
        "kicad_version": "10",
        "erc": {"errors": 0, "warnings": 0, "infos": 0, "findings": []},
        "drc": {"errors": 0, "warnings": 0, "infos": 0, "findings": []},
        "parity": {"errors": 0, "warnings": 0, "infos": 0, "findings": []},
        "dfm": [],
        "bom": [],
        "unfitted": [],
        "stock_ok": True,
        "extended_part_count": 0,
        "estimated_parts_cost": None,
        "artifacts": {"gerbers_zip": None, "bom_csv": str(bom), "cpl_csv": None, "manifest": None},
        "blocking": [],
        "status": "ready_for_signoff",
    }
    path = gate_dir / "gate-report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


def auth() -> dict[str, str]:
    return {"Authorization": "Bearer test-token"}


def test_commands_apply_and_undo_through_api(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    response = client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth())
    assert response.status_code == 200
    fixtures = fixture_module()
    (project / "demo.kicad_sch").write_text(fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (project / "demo.kicad_pcb").write_text(fixtures.PCB_WITH_PARTS, encoding="utf-8")
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.post(
        f"/projects/{key}/commands",
        json={"actor": "human", "commands": [{"type": "set_value", "params": {"ref": "R1", "value": "4k7"}}]},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["applied"] == 1
    assert '(property "Value" "4k7"' in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert '(property "Value" "4k7"' in (project / "demo.kicad_pcb").read_text(encoding="utf-8")

    response = client.post(f"/projects/{key}/undo", json={"actor": "human", "n": 1}, headers=auth())
    assert response.status_code == 200, response.text
    assert '(property "Value" "10k"' in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    journal = client.get(f"/projects/{key}/journal", headers=auth()).json()["data"]
    assert [entry["command"]["type"] for entry in journal] == ["set_value", "undo"]


def test_commands_batch_rolls_back_applied_prefix_on_failure(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    fixtures = fixture_module()
    (project / "demo.kicad_sch").write_text(fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (project / "demo.kicad_pcb").write_text(fixtures.PCB_WITH_PARTS, encoding="utf-8")
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.post(
        f"/projects/{key}/commands",
        json={
            "actor": "human",
            "commands": [
                {"type": "set_value", "params": {"ref": "R1", "value": "4k7"}},
                {"type": "set_value", "params": {"ref": "R99", "value": "1k"}},
            ],
        },
        headers=auth(),
    )

    assert response.status_code != 200
    # The first command applied successfully before the second failed; an
    # atomic batch must not leave that partial prefix behind.
    assert '(property "Value" "10k"' in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert '(property "Value" "4k7"' not in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    journal = client.get(f"/projects/{key}/journal", headers=auth()).json()["data"]
    types = [entry["command"]["type"] for entry in journal]
    assert types.count("undo") >= 1, f"expected rollback undo entries in {types}"


def test_duplicate_registered_project_names_are_rejected_as_ambiguous(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    first = tmp_path / "first"
    second = tmp_path / "second"
    assert client.post("/projects", params={"path": str(first), "name": "demo"}, headers=auth()).status_code == 200
    assert client.post("/projects", params={"path": str(second), "name": "demo"}, headers=auth()).status_code == 200

    response = client.get("/projects/demo", headers=auth())

    assert response.status_code == 400
    assert "ambiguous" in response.json()["error"]["message"]
    assert "id" in response.json()["error"]["message"]


def test_moved_project_name_resolves_to_the_reopened_valid_project(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    old = tmp_path / "old"
    moved = tmp_path / "moved"
    assert client.post("/projects", params={"path": str(old), "name": "demo"}, headers=auth()).status_code == 200
    shutil.move(str(old), str(moved))
    assert client.post("/projects/open", params={"path": str(moved / "demo.kicad_sch")}, headers=auth()).status_code == 200

    response = client.get("/projects/demo", headers=auth())

    assert response.status_code == 200
    assert Path(response.json()["data"]["path"]) == moved


def test_ambiguous_project_name_is_structured_error_on_file_and_drc_routes(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch, raise_server_exceptions=False)
    first = tmp_path / "first"
    second = tmp_path / "second"
    assert client.post("/projects", params={"path": str(first), "name": "demo"}, headers=auth()).status_code == 200
    assert client.post("/projects", params={"path": str(second), "name": "demo"}, headers=auth()).status_code == 200

    schematic = client.get("/projects/demo/schematic", headers=auth())
    assert schematic.status_code == 400, schematic.text
    assert schematic.json()["error"]["code"] == "bad_request"
    assert "ambiguous" in schematic.json()["error"]["message"]

    drc = client.post("/projects/demo/drc", headers=auth())
    assert drc.status_code == 400, drc.text
    assert drc.json()["error"]["code"] == "bad_request"
    assert "unique project id" in drc.json()["error"]["message"]


def test_mutations_require_unique_project_id_instead_of_display_name(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    first = tmp_path / "first"
    second = tmp_path / "second"
    assert client.post("/projects", params={"path": str(first), "name": "demo"}, headers=auth()).status_code == 200
    assert client.post("/projects", params={"path": str(second), "name": "demo"}, headers=auth()).status_code == 200
    moved = tmp_path / "moved"
    shutil.move(str(first), str(moved))

    command = {"type": "set_value", "params": {"ref": "R1", "value": "4k7"}}
    by_name = client.post("/projects/demo/commands", json={"actor": "human", "commands": [command]}, headers=auth())
    assert by_name.status_code == 400
    assert "unique project id" in by_name.json()["error"]["message"]

    fixtures = fixture_module()
    (second / "demo.kicad_sch").write_text(fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (second / "demo.kicad_pcb").write_text(fixtures.PCB_WITH_PARTS, encoding="utf-8")
    project_id = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    by_id = client.post(f"/projects/{project_id}/commands", json={"actor": "human", "commands": [command]}, headers=auth())
    assert by_id.status_code == 200, by_id.text


def test_commands_reject_multi_project_directories_instead_of_editing_wrong_board(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    response = client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth())
    assert response.status_code == 200
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        source = project / f"demo.{suffix}"
        source.write_bytes(source.read_bytes())
        (project / f"other.{suffix}").write_bytes(source.read_bytes())
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.post(
        f"/projects/{key}/commands",
        json={"actor": "human", "commands": [{"type": "set_value", "params": {"ref": "R1", "value": "4k7"}}]},
        headers=auth(),
    )
    assert response.status_code == 400
    assert "multiple KiCad projects" in response.text

    undo = client.post(f"/projects/{key}/undo", json={"actor": "human", "n": 1}, headers=auth())
    assert undo.status_code == 400
    assert "multiple KiCad projects" in undo.text


def test_missing_glb_is_explicit_structured_state(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    response = client.get(f"/projects/{key}/3d-model", headers=auth())
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "missing_artifact"
    assert body["error"]["details"]["artifact"] == "board.glb"


def test_init_from_spec_generates_real_project(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    spec_text = (Path(__file__).parents[2] / "examples" / "fast-test" / "spec.yaml").read_text(encoding="utf-8")
    response = client.post(
        "/projects/init-spec",
        json={"path": str(tmp_path / "specdemo"), "intent": "test board", "spec": spec_text},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["generation"]["ok"] is True
    assert (tmp_path / "specdemo" / "fast-test.kicad_sch").exists()
    assert (tmp_path / "specdemo" / "fast-test.kicad_pcb").exists()
    saved = yaml.safe_load((tmp_path / "specdemo" / "pcbai.yaml").read_text(encoding="utf-8"))
    assert saved["spec"]["spec_version"] == 1
    assert saved["intent"] == "test board"

    bad = client.post(
        "/projects/init-spec",
        json={"path": str(tmp_path / "bad"), "spec": "- not\n- a mapping\n"},
        headers=auth(),
    )
    assert bad.status_code == 400


def test_gate_signoff_requires_human_name_and_artifact_uses_authorization(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    gate_dir = project / "build" / "pcbai" / "gate"
    order_dir = project / "build" / "pcbai" / "order"
    gate_dir.mkdir(parents=True)
    order_dir.mkdir(parents=True)
    bom = order_dir / "jlc-bom.csv"
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")
    report = {
        "project": str(project),
        "generated_at": "2026-01-01T00:00:00Z",
        "kicad_version": "10",
        "erc": {"errors": 0, "warnings": 0, "infos": 0, "findings": []},
        "drc": {"errors": 0, "warnings": 0, "infos": 0, "findings": []},
        "parity": {"errors": 0, "warnings": 0, "infos": 0, "findings": []},
        "dfm": [],
        "bom": [],
        "unfitted": [],
        "stock_ok": True,
        "extended_part_count": 0,
        "estimated_parts_cost": None,
        "artifacts": {"gerbers_zip": None, "bom_csv": str(bom), "cpl_csv": None, "manifest": None},
        "blocking": [],
        "status": "ready_for_signoff",
    }
    (gate_dir / "gate-report.json").write_text(json.dumps(report), encoding="utf-8")

    loaded = client.get(f"/projects/{key}/gate", headers=auth())
    assert loaded.status_code == 200
    assert loaded.json()["data"]["status"] == "ready_for_signoff"
    unsigned_status = client.get(f"/projects/{key}/gate/status", headers=auth())
    assert unsigned_status.status_code == 200
    assert unsigned_status.json()["data"]["invalidated_by"] is None

    missing = client.post(f"/projects/{key}/gate/sign", json={"actor": "human", "name": ""}, headers=auth())
    assert missing.status_code == 400
    agent = client.post(f"/projects/{key}/gate/sign", json={"actor": "agent:reviewer", "name": "Not Human"}, headers=auth())
    assert agent.status_code == 400
    signed = client.post(f"/projects/{key}/gate/sign", json={"actor": "human", "name": "Riyu"}, headers=auth())
    assert signed.status_code == 200, signed.text
    assert signed.json()["data"]["status"] == "signed_off"
    saved = yaml.safe_load((project / "pcbai.yaml").read_text(encoding="utf-8"))
    assert saved["gate"]["signed_off_by"] == "Riyu"

    assert client.get(f"/projects/{key}/artifacts/bom_csv").status_code == 401
    artifact = client.get(f"/projects/{key}/artifacts/bom_csv", headers=auth())
    assert artifact.status_code == 200
    assert artifact.text.startswith("Comment,Designator")

    pin1_dir = order_dir / "pin1"
    pin1_dir.mkdir()
    (pin1_dir / "pin1-U1.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    pin1 = client.get(f"/projects/{key}/pin1/U1.svg", headers=auth())
    assert pin1.status_code == 200
    assert pin1.headers["content-type"].startswith("image/svg+xml")
    assert client.get(f"/projects/{key}/pin1/ZZ9.svg", headers=auth()).status_code == 404

    sch = project / "demo.kicad_sch"
    sch.write_text(sch.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    invalidated = client.get(f"/projects/{key}/gate/status", headers=auth())
    assert invalidated.status_code == 200
    assert invalidated.json()["data"]["signed_off"] is False
    assert invalidated.json()["data"]["invalidated_by"] == "source files changed after signoff"
    listed = client.get("/projects", headers=auth())
    assert listed.status_code == 200
    assert listed.json()["data"][0]["gate_status"] == "ready_for_signoff"


def test_visual_check_persists_to_project_yaml(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    response = client.post(
        f"/projects/{key}/visual-checks",
        json={"ref": "U1", "status": "looks_right"},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    saved = yaml.safe_load((project / "pcbai.yaml").read_text(encoding="utf-8"))
    assert saved["gate"]["visual_checks"]["U1"]["status"] == "looks_right"
    assert saved["gate"]["visual_checks"]["U1"]["method"] == "manual_no_rendered_comparison"



def test_bom_uses_configured_fixture_provider_and_preserves_provenance(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    fixtures = fixture_module()
    sch = fixtures.SCH_WITH_PARTS
    needle = '    (property "LCSC" "C25804" (at 100 106 0))\n'
    sch = sch.replace(needle, needle + '''    (instances
      (project "demo"
        (path "/11111111-1111-1111-1111-111111111111"
          (reference "R1")
          (unit 1)
          (variant (name "alt")
            (field (name "LCSC") (value "C999999"))))))
''', 1)
    (project / "demo.kicad_sch").write_text(sch, encoding="utf-8")
    (project / "demo.kicad_pcb").write_text(fixtures.PCB_WITH_PARTS, encoding="utf-8")
    db = tmp_path / "parts.db"
    from pcbai_core.parts.fixture import initialize_fixture_db

    initialize_fixture_db(db, [{
        "lcsc": "C25804", "mpn": "RC0603FR-0710KL", "manufacturer": "YAGEO",
        "description": "10k fixture resistor", "package": "0603", "category": "Resistors",
        "library_type": "Basic", "stock": 123, "price_tiers_json": '[{"qty":1,"usd":0.001}]',
        "datasheet_url": "https://example.invalid/datasheet.pdf", "pin_count": 2,
        "fetched_at": "2026-01-01T00:00:00+00:00", "source_url": "https://example.invalid/provenance",
    }])
    monkeypatch.setenv("PCBAI_PARTS_FIXTURE", str(db))
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.get(f"/projects/{key}/bom", headers=auth())
    assert response.status_code == 200, response.text
    r1 = next(line for line in response.json()["data"] if line["designators"] == ["R1"])
    assert r1["fit"]["status"] == "fitted"
    assert r1["part"]["source"]["fixture"] is True
    assert r1["part"]["source"]["provider"] == "fixture-sqlite"

    variant_response = client.get(f"/projects/{key}/bom?variant=alt", headers=auth())
    assert variant_response.status_code == 200, variant_response.text
    variant_r1 = next(line for line in variant_response.json()["data"] if line["designators"] == ["R1"])
    assert variant_r1["lcsc"] == "C999999"
    assert variant_r1["fit"]["status"] == "unfitted"


def test_legacy_route_accepts_kicad_file_path_and_journals_undo(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    source = Path(__file__).parents[2] / "examples" / "fast-test"
    target = tmp_path / "fast-test"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("build", "order", "fixture-parts.sqlite"))

    response = client.post("/route", params={"path": str(target / "fast-test.kicad_pcb")}, headers=auth())
    assert response.status_code == 200, response.text
    journal = target / ".pcbai" / "journal.jsonl"
    assert journal.exists()
    assert "route_net" in journal.read_text(encoding="utf-8")


def test_legacy_route_file_hint_selects_nondefault_project(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    source = Path(__file__).parents[2] / "examples" / "fast-test"
    target = tmp_path / "shared"
    target.mkdir()
    for stem in ("alpha", "zeta"):
        for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro", "kicad_prl"):
            src_file = source / f"fast-test.{suffix}"
            if src_file.exists():
                shutil.copyfile(src_file, target / f"{stem}.{suffix}")
    shutil.copyfile(source / "pcbai.yaml", target / "pcbai.yaml")
    shutil.copyfile(source / "fp-lib-table", target / "fp-lib-table")
    alpha_before = (target / "alpha.kicad_pcb").read_bytes()

    response = client.post("/route", params={"path": str(target / "zeta.kicad_pcb")}, headers=auth())
    assert response.status_code == 200, response.text
    assert (target / "alpha.kicad_pcb").read_bytes() == alpha_before
    journal = (target / ".pcbai" / "journal.jsonl").read_text(encoding="utf-8")
    assert "zeta.kicad_pcb" in journal


def test_legacy_pinmap_library_and_fab_review_endpoints_are_real(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    example = Path(__file__).parents[2] / "examples" / "esp32s3-usbc-breakout"

    pinmap = client.get("/pinmap", params={"path": str(example)}, headers=auth())
    assert pinmap.status_code == 200, pinmap.text
    pin_rows = pinmap.json()["data"]["rows"]
    assert pin_rows
    assert {"net", "mcu_ref", "pin", "pin_name"} <= set(pin_rows[0])

    no_mcu = client.get("/pinmap", params={"path": str(Path(__file__).parents[2] / "examples" / "fast-test")}, headers=auth())
    assert no_mcu.status_code == 200, no_mcu.text
    assert no_mcu.json()["data"]["mcu_ref"] is None
    assert no_mcu.json()["data"]["rows"] == []

    library = client.get("/library", params={"action": "list"}, headers=auth())
    assert library.status_code == 200, library.text
    assert "usbc_sink_5v" in library.json()["data"]["block_types"]
    ports = client.get("/library", params={"action": "ports", "query": "usbc_sink_5v"}, headers=auth())
    assert ports.status_code == 200, ports.text
    assert "VBUS" in ports.json()["data"]["ports"]
    unknown = client.get("/library", params={"action": "ports", "query": "not-a-block"}, headers=auth())
    assert unknown.status_code == 400
    assert "unknown block type" in unknown.text

    review = client.post(
        "/fab-review",
        params={"path": str(example), "notes": "Minimum trace is too small near U1."},
        headers=auth(),
    )
    assert review.status_code == 200, review.text
    findings = review.json()["data"]
    assert findings[0]["proposed_action"]

    long_notes = "spacing violation " + "x" * 300 + " near U1"
    long_review = client.post(
        "/fab-review",
        params={"path": str(example), "notes": long_notes},
        headers=auth(),
    )
    assert long_review.status_code == 200, long_review.text
    assert long_review.json()["data"][0]["message"] == long_notes


def test_schematic_files_endpoint_returns_hierarchy_root_first(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    root_text = """(kicad_sch (version 20260206) (generator pcbai) (uuid 11111111-1111-1111-1111-111111111111)
  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)
    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))
    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))
)
"""
    child_text = '(kicad_sch (version 20260206) (generator pcbai) (uuid 33333333-3333-3333-3333-333333333333))\n'
    (project / "demo.kicad_sch").write_text(root_text, encoding="utf-8")
    (project / "demo-child.kicad_sch").write_text(child_text, encoding="utf-8")

    response = client.get(f"/projects/{key}/schematic/files", headers=auth())
    assert response.status_code == 200, response.text
    files = response.json()["data"]["files"]
    assert [item["name"] for item in files] == ["demo.kicad_sch", "demo-child.kicad_sch"]
    assert files[1]["content"] == child_text








def test_validation_ignores_drc_report_for_sibling_board(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    report_path = project / "build" / "pcbai" / "reports" / "drc.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({
        "source": "other.kicad_pcb",
        "violations": [{
            "severity": "error",
            "type": "clearance",
            "description": "Wrong board violation",
            "items": [{"reference": "U9", "pos": {"x": 1, "y": 2}, "layer": "F.Cu"}],
        }],
    }), encoding="utf-8")

    response = client.get(f"/projects/{key}/validation", headers=auth())

    assert response.status_code == 200, response.text
    assert not any(item["source"] == "kicad_drc" for item in response.json()["data"]["findings"])


def test_validation_ignores_drc_report_stale_after_schematic_edit(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    report_path = project / "build" / "pcbai" / "reports" / "drc.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({
        "source": "demo.kicad_pcb",
        "violations": [{
            "severity": "error",
            "type": "schematic_parity",
            "description": "Old parity mismatch",
            "items": [{"reference": "U1", "pos": {"x": 1, "y": 2}, "layer": "F.Cu"}],
        }],
    }), encoding="utf-8")
    schematic_path = project / "demo.kicad_sch"
    newer = report_path.stat().st_mtime_ns + 1_000_000_000
    os.utime(schematic_path, ns=(newer, newer))

    response = client.get(f"/projects/{key}/validation", headers=auth())

    assert response.status_code == 200, response.text
    assert not any(item["source"] == "kicad_drc" for item in response.json()["data"]["findings"])




def test_validation_keeps_board_only_drc_findings_after_schematic_edit(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    report_path = project / "build" / "pcbai" / "reports" / "drc.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({
        "source": "demo.kicad_pcb",
        "violations": [{
            "severity": "error",
            "type": "clearance",
            "description": "Board-only clearance violation",
            "items": [{"reference": "U1", "pos": {"x": 1, "y": 2}, "layer": "F.Cu"}],
        }],
    }), encoding="utf-8")
    (report_path.parent / "drc.pcbai.json").write_text(json.dumps({"schematic_parity": False}), encoding="utf-8")
    schematic_path = project / "demo.kicad_sch"
    newer = report_path.stat().st_mtime_ns + 1_000_000_000
    os.utime(schematic_path, ns=(newer, newer))

    response = client.get(f"/projects/{key}/validation", headers=auth())

    assert response.status_code == 200, response.text
    assert any(item["source"] == "kicad_drc" and item["rule"] == "clearance" for item in response.json()["data"]["findings"])


def test_server_root_redirects_into_app_and_preserves_token_query(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)

    response = client.get("/?token=abc", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "/app/?token=abc"


def test_kicanvas_assets_are_public_and_contained(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    dist = tmp_path / "dist"
    (dist / "kicanvas").mkdir(parents=True)
    (dist / "kicanvas" / "kicanvas.js").write_bytes(b"export {};\n")
    import pcbai_api.app as api_app

    monkeypatch.setattr(api_app, "web_dist_dir", lambda: dist)

    response = client.get("/kicanvas/kicanvas.js")
    assert response.status_code == 200
    assert response.text == "export {};\n"
    assert client.get("/kicanvas/%2e%2e/secret").status_code == 404
    assert client.get("/projects").status_code == 401






def test_registered_drc_uses_selected_sibling_project(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    source = Path(__file__).parents[2] / "examples" / "fast-test"
    target = tmp_path / "shared"
    target.mkdir()
    for stem in ("alpha", "zeta"):
        for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro", "kicad_prl"):
            src_file = source / f"fast-test.{suffix}"
            if src_file.exists():
                shutil.copyfile(src_file, target / f"{stem}.{suffix}")
    for stem in ("alpha", "zeta"):
        opened = client.post("/projects/open", params={"path": str(target / f"{stem}.kicad_sch")}, headers=auth())
        assert opened.status_code == 200, opened.text
    seen: list[str] = []

    class FakeKiCad:
        def drc(self, pcb: Path, output: Path, schematic_parity: bool = False):
            seen.append(pcb.name)
            output.write_text(json.dumps({
                "source": pcb.name,
                "violations": [{
                    "severity": "error",
                    "type": "clearance",
                    "description": f"{pcb.name} clearance violation",
                    "items": [{"reference": "U1", "pos": {"x": 1, "y": 2}, "layer": "F.Cu"}],
                }],
                "unconnected_items": [],
                "schematic_parity": [],
            }), encoding="utf-8")
            return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    fake = FakeKiCad()
    import pcbai_api.app as api_app

    monkeypatch.setattr(api_app.KiCadCli, "discover", lambda: fake)

    projects = client.get("/projects", headers=auth()).json()["data"]
    ids = {item["name"]: item["id"] for item in projects}
    zeta_response = client.post(f"/projects/{ids['zeta']}/drc", headers=auth())
    alpha_response = client.post(f"/projects/{ids['alpha']}/drc", headers=auth())

    assert zeta_response.status_code == 200, zeta_response.text
    assert alpha_response.status_code == 200, alpha_response.text
    assert seen == ["zeta.kicad_pcb", "alpha.kicad_pcb"]
    report_dir = target / "build" / "pcbai" / "reports"
    assert (report_dir / "drc-zeta.json").exists()
    assert (report_dir / "drc-alpha.json").exists()

    validation = client.get("/projects/zeta/validation", headers=auth())
    assert validation.status_code == 200, validation.text
    zeta_findings = validation.json()["data"]["findings"]
    assert any(item["source"] == "kicad_drc" and "zeta.kicad_pcb" in item["message"] for item in zeta_findings)


def test_registered_project_payload_preserves_selected_sibling_board(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    source = Path(__file__).parents[2] / "examples" / "fast-test"
    target = tmp_path / "shared"
    target.mkdir()
    for stem in ("alpha", "zeta"):
        for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro", "kicad_prl"):
            src_file = source / f"fast-test.{suffix}"
            if src_file.exists():
                shutil.copyfile(src_file, target / f"{stem}.{suffix}")
        opened = client.post("/projects/open", params={"path": str(target / f"{stem}.kicad_sch")}, headers=auth())
        assert opened.status_code == 200, opened.text

    projects = client.get("/projects", headers=auth()).json()["data"]
    zeta_id = {item["name"]: item["id"] for item in projects}["zeta"]
    response = client.get(f"/projects/{zeta_id}", headers=auth())

    assert response.status_code == 200, response.text
    assert response.json()["data"]["name"] == "zeta"
    assert response.json()["data"]["id"] == zeta_id


def test_registered_gate_refuses_shared_multi_project_directory(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    source = Path(__file__).parents[2] / "examples" / "fast-test"
    target = tmp_path / "shared"
    target.mkdir()
    for stem in ("alpha", "zeta"):
        for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro", "kicad_prl"):
            src_file = source / f"fast-test.{suffix}"
            if src_file.exists():
                shutil.copyfile(src_file, target / f"{stem}.{suffix}")
        opened = client.post("/projects/open", params={"path": str(target / f"{stem}.kicad_sch")}, headers=auth())
        assert opened.status_code == 200, opened.text

    monkeypatch.setattr("pcbai_core.fab.gate.run_gate", lambda *args, **kwargs: {"status": "ready_for_signoff"})
    projects = client.get("/projects", headers=auth()).json()["data"]
    zeta_id = {item["name"]: item["id"] for item in projects}["zeta"]
    response = client.post(f"/projects/{zeta_id}/gate/run", json={"boards": 1}, headers=auth())

    assert response.status_code == 400
    assert "multiple KiCad projects" in response.json()["error"]["message"]


def test_validation_includes_only_fresh_drc_report_findings(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    report_path = project / "build" / "pcbai" / "reports" / "drc.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({
        "source": "demo.kicad_pcb",
        "violations": [{
            "severity": "error",
            "type": "clearance",
            "description": "Clearance violation",
            "items": [{"reference": "U1", "net": "VCC", "pos": {"x": 1, "y": 2}, "layer": "F.Cu"}],
        }]
    }), encoding="utf-8")

    response = client.get(f"/projects/{key}/validation", headers=auth())
    assert response.status_code == 200, response.text
    findings = response.json()["data"]["findings"]
    assert any(item["source"] == "kicad_drc" and item["location"]["ref"] == "U1" for item in findings)

    pcb_path = project / "demo.kicad_pcb"
    newer = report_path.stat().st_mtime_ns + 1_000_000_000
    os.utime(pcb_path, ns=(newer, newer))
    response = client.get(f"/projects/{key}/validation", headers=auth())
    findings = response.json()["data"]["findings"]
    assert not any(item["source"] == "kicad_drc" for item in findings)


def test_validation_includes_only_fresh_erc_report_findings(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    report_path = project / "build" / "pcbai" / "reports" / "erc-demo.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps({
        "source": "demo.kicad_sch",
        "sheets": [{
            "path": "/",
            "violations": [{
                "severity": "error",
                "type": "pin_not_connected",
                "description": "Pin not connected",
                "items": [{"reference": "U1", "pos": {"x": 1, "y": 2}}],
            }],
        }],
    }), encoding="utf-8")

    response = client.get(f"/projects/{key}/validation", headers=auth())
    assert response.status_code == 200, response.text
    findings = response.json()["data"]["findings"]
    assert any(item["source"] == "kicad_erc" and item["rule"] == "pin_not_connected" and item["location"]["ref"] == "U1" for item in findings)

    pro_path = project / "demo.kicad_pro"
    newer = report_path.stat().st_mtime_ns + 1_000_000_000
    os.utime(pro_path, ns=(newer, newer))
    response = client.get(f"/projects/{key}/validation", headers=auth())
    findings = response.json()["data"]["findings"]
    assert not any(item["source"] == "kicad_erc" for item in findings)

    schematic_path = project / "demo.kicad_sch"
    newer = report_path.stat().st_mtime_ns + 1_000_000_000
    os.utime(schematic_path, ns=(newer, newer))
    response = client.get(f"/projects/{key}/validation", headers=auth())
    findings = response.json()["data"]["findings"]
    assert not any(item["source"] == "kicad_erc" for item in findings)


def test_schematic_files_endpoint_does_not_disclose_outside_sheet_paths(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    outside = tmp_path / "secret.kicad_sch"
    outside.write_text('(kicad_sch (version 20260206) (generator pcbai) (uuid 44444444-4444-4444-4444-444444444444))\n', encoding="utf-8")
    (project / "demo.kicad_sch").write_text("""(kicad_sch (version 20260206) (generator pcbai) (uuid 11111111-1111-1111-1111-111111111111)
  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)
    (property "Sheetname" "outside" (at 10 10 0) (effects (font (size 1.27 1.27))))
    (property "Sheetfile" "../secret.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))
)
""", encoding="utf-8")

    response = client.get(f"/projects/{key}/schematic/files", headers=auth())
    assert response.status_code == 200, response.text
    files = response.json()["data"]["files"]
    assert [item["name"] for item in files] == ["demo.kicad_sch"]
    assert "44444444-4444-4444-4444-444444444444" not in response.text


def test_schematic_files_endpoint_preserves_subdirectory_sheet_names(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    (project / "sheets").mkdir()
    child_text = '(kicad_sch (version 20260206) (generator pcbai) (uuid 55555555-5555-5555-5555-555555555555))\n'
    (project / "sheets" / "child.kicad_sch").write_text(child_text, encoding="utf-8")
    (project / "demo.kicad_sch").write_text("""(kicad_sch (version 20260206) (generator pcbai) (uuid 11111111-1111-1111-1111-111111111111)
  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)
    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))
    (property "Sheetfile" "sheets/child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))
)
""", encoding="utf-8")

    response = client.get(f"/projects/{key}/schematic/files", headers=auth())
    assert response.status_code == 200, response.text
    files = response.json()["data"]["files"]
    assert [item["name"] for item in files] == ["demo.kicad_sch", "sheets/child.kicad_sch"]
    assert files[1]["content"] == child_text


def test_schematic_files_endpoint_normalizes_sheet_paths_for_kicanvas(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    root_uuid = "11111111-1111-1111-1111-111111111111"
    sheet_uuid = "22222222-2222-2222-2222-222222222222"
    full_path = f"/{root_uuid}/{sheet_uuid}"
    (project / "demo.kicad_sch").write_text(f"""(kicad_sch (version 20260206) (generator pcbai) (uuid {root_uuid})
  (sheet (at 10 10) (size 20 20) (uuid {sheet_uuid})
    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))
    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27))))
    (instances (project "demo" (path "{full_path}" (page "2")))))
)
""", encoding="utf-8")

    response = client.get(f"/projects/{key}/schematic/files", headers=auth())
    assert response.status_code == 200, response.text
    content = response.json()["data"]["files"][0]["content"]
    assert f'(path "{full_path}"' not in content
    assert f'(path "/{root_uuid}"' in content
    assert full_path in (project / "demo.kicad_sch").read_text(encoding="utf-8")


def test_settings_status_reports_local_configuration_without_secrets(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    monkeypatch.setenv("PCBAI_LLM_BASE_URL", "https://llm.example/v1")
    monkeypatch.setenv("PCBAI_LLM_API_KEY", "secret-test-key")
    monkeypatch.setenv("JLCPCB_APP_ID", "app")
    monkeypatch.delenv("JLCPCB_ACCESS_KEY", raising=False)
    monkeypatch.delenv("JLCPCB_SECRET_KEY", raising=False)

    response = client.get("/settings/status", headers=auth())

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["edition"] == "community"
    assert data["features"] == []
    assert data["kicad"]["available"] is True
    assert data["llm"]["configured"] is True
    assert data["llm"]["base_url"] == "https://llm.example/v1"
    assert "secret-test-key" not in response.text
    assert data["jlc_api"]["configured"] is False
    assert data["jlc_api"]["app_id"] is True
    assert data["telemetry"] == {"enabled": False, "mode": "off"}
    assert "parts_snapshot" in data


def test_parts_snapshot_status_and_refresh_endpoints(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    cache = tmp_path / "cache"
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(cache))

    status = client.get("/parts/snapshot", headers=auth())
    assert status.status_code == 200
    assert status.json()["data"]["configured"] is False
    assert status.json()["data"]["refresh_command"] == "pcbai parts update --force"

    snapshot_file = tmp_path / "snapshot.sqlite"
    snapshot_file.write_bytes(b"sqlite")

    def fake_download(force=False, variant="current-parts"):
        assert force is True
        return {
            "path": str(snapshot_file),
            "sha256": "abc123",
            "row_count": 10,
            "variant": variant,
            "url": "https://snapshot.invalid/base",
            "provenance": str(cache / "snapshot-provenance.json"),
            "published_at": "Wed, 03 Dec 2026 04:05:06 GMT",
        }

    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fake_download)
    refreshed = client.post("/parts/snapshot/refresh", json={}, headers=auth())
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["data"]["published_at"] == "Wed, 03 Dec 2026 04:05:06 GMT"
    assert refreshed.json()["data"]["row_count"] == 10


def test_api_configured_provider_can_bootstrap_snapshot_first_run(tmp_path: Path, monkeypatch) -> None:
    cache = tmp_path / "cache"
    snapshot_file = tmp_path / "snapshot.sqlite"
    make_snapshot_db(snapshot_file)
    calls = []

    def fake_download(cache_root, variant="current-parts", **kwargs):
        calls.append((cache_root, variant))
        from pcbai_core.parts.snapshot import SnapshotSpec, sha256_file, write_provenance

        write_provenance(
            cache_root,
            SnapshotSpec(url="https://snapshot.invalid/base", filename="snapshot.sqlite"),
            snapshot_file,
            sha256_file(snapshot_file),
            row_count=10_000,
            published_at="Wed, 03 Dec 2026 04:05:06 GMT",
        )
        return {"path": str(snapshot_file)}

    monkeypatch.setenv("PCBAI_CACHE_DIR", str(cache))
    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)
    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fake_download)

    from types import SimpleNamespace

    from pcbai_api.app import configured_parts_provider

    project = SimpleNamespace(path=tmp_path, pcbai_yaml={})
    provider = configured_parts_provider(project, auto_download_snapshot=True)

    assert provider.name == "snapshot-sqlite"
    assert provider.snapshot_date == "2026-12-03"
    assert calls == [(cache, "current-parts")]


def test_api_explicit_environment_parts_provider_wins_without_snapshot_download(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    from pcbai_api.app import configured_parts_provider

    fixture_db = tmp_path / "fixture.sqlite"
    fixture_db.write_bytes(b"sqlite")
    monkeypatch.setenv("PCBAI_PARTS_FIXTURE", str(fixture_db))
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(tmp_path / "empty-cache"))
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)

    def fail_download(*args, **kwargs):
        raise AssertionError("explicit environment provider must not trigger snapshot download")

    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fail_download)
    project = SimpleNamespace(path=tmp_path, pcbai_yaml={})

    provider = configured_parts_provider(project, auto_download_snapshot=True)

    assert provider.name == "fixture-sqlite"


def test_project_parts_search_uses_configured_provider(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    response = client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth())
    assert response.status_code == 200
    db = tmp_path / "parts.db"
    from pcbai_core.parts.fixture import initialize_fixture_db

    initialize_fixture_db(db, [{
        "lcsc": "C25804", "mpn": "RC0603FR-0710KL", "manufacturer": "YAGEO",
        "description": "10k chip resistor", "package": "0603", "category": "Resistors",
        "library_type": "Basic", "stock": 123, "price_tiers_json": '[{"qty":1,"usd":0.001}]',
        "datasheet_url": "https://example.invalid/datasheet.pdf", "pin_count": 2,
        "fetched_at": "2026-01-01T00:00:00+00:00", "source_url": "https://example.invalid/provenance",
    }])
    monkeypatch.setenv("PCBAI_PARTS_FIXTURE", str(db))
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.get(f"/projects/{key}/parts/search?q=resistor&package=0603", headers=auth())

    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    assert [row["lcsc"] for row in rows] == ["C25804"]
    assert rows[0]["source"]["fixture"] is True


def test_board_and_schematic_inspector_command_types_are_supported(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    response = client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth())
    assert response.status_code == 200
    fixtures = fixture_module()
    (project / "demo.kicad_sch").write_text(fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (project / "demo.kicad_pcb").write_text(fixtures.PCB_WITH_PARTS, encoding="utf-8")
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.post(
        f"/projects/{key}/commands",
        json={"actor": "human", "commands": [
            {"type": "set_footprint", "params": {"ref": "R1", "footprint": "Resistor_SMD:R_0603_1608Metric"}},
            {"type": "set_dnp", "params": {"ref": "R1", "dnp": True}},
            {"type": "swap_part", "params": {"ref": "R1", "lcsc": "C999999"}},
            {"type": "flip_footprint", "params": {"ref": "R1"}},
        ]},
        headers=auth(),
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["applied"] == 4
    assert '(property "Footprint" "Resistor_SMD:R_0603_1608Metric"' in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert '(property "LCSC" "C999999"' in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert "(dnp yes)" in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert '(layer "B.Cu")' in (project / "demo.kicad_pcb").read_text(encoding="utf-8")
    journal = client.get(f"/projects/{key}/journal", headers=auth()).json()["data"]
    assert [entry["command"]["type"] for entry in journal[-4:]] == ["set_footprint", "set_dnp", "swap_part", "flip_footprint"]

    response = client.post(
        f"/projects/{key}/commands",
        json={"actor": "human", "commands": [{"type": "clear_lcsc", "params": {"ref": "R1"}}]},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    journal = client.get(f"/projects/{key}/journal", headers=auth()).json()["data"]
    assert journal[-1]["command"]["type"] == "clear_lcsc"


def test_3d_model_report_uses_footprint_model_paths(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    response = client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth())
    assert response.status_code == 200
    fixtures = fixture_module()
    monkeypatch.setenv("PCBAI_TEST_SECRET", "secret-value-that-must-not-leak")
    pcb = fixtures.PCB_WITH_PARTS.replace('(property "LCSC" "C25804")', '(property "LCSC" "C25804")\n    (model "${KIPRJMOD}/missing-r1.step")\n    (model "${PCBAI_TEST_SECRET}/secret.step")', 1)
    (project / "demo.kicad_sch").write_text(fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (project / "demo.kicad_pcb").write_text(pcb, encoding="utf-8")
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.get(f"/projects/{key}/3d-model/footprints", headers=auth())

    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    by_ref = {row["ref"]: row for row in rows}
    assert by_ref["R1"]["missing"] is True
    assert by_ref["R1"]["models"][0]["path"] == "${KIPRJMOD}/missing-r1.step"
    assert by_ref["R1"]["models"][0]["exists"] is False
    assert by_ref["R1"]["models"][1]["path"] == "${PCBAI_TEST_SECRET}/secret.step"
    assert "secret-value-that-must-not-leak" not in by_ref["R1"]["models"][1]["resolved"]
    assert by_ref["C1"]["missing"] is True
    assert by_ref["C1"]["models"] == []


def test_invalid_command_batch_is_rejected_before_any_file_write(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    response = client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth())
    assert response.status_code == 200
    fixtures = fixture_module()
    (project / "demo.kicad_sch").write_text(fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (project / "demo.kicad_pcb").write_text(fixtures.PCB_WITH_PARTS, encoding="utf-8")
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    response = client.post(
        f"/projects/{key}/commands",
        json={"actor": "human", "commands": [
            {"type": "set_value", "params": {"ref": "R1", "value": "4.7k"}},
            {"type": "assign_lcsc", "params": {"ref": "R1", "lcsc": ""}},
        ]},
        headers=auth(),
    )

    assert response.status_code == 400
    assert '(property "Value" "10k"' in (project / "demo.kicad_sch").read_text(encoding="utf-8")


def test_spec_starters_blocks_validation_and_prompt_endpoints(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    starters = client.get("/spec/starters", headers=auth())
    assert starters.status_code == 200
    names = [item["id"] for item in starters.json()["data"]]
    assert len(names) == 8
    assert "rp2040-usbc-breakout" in names
    assert "relay-io-board" in names

    blocks = client.get("/spec/blocks", headers=auth())
    assert blocks.status_code == 200
    data = blocks.json()["data"]
    assert len(data) >= 22
    assert {item["type"] for item in data} >= {"rp2040_core", "buck_3v3", "qwiic_connector"}

    prompt = client.post("/spec/prompt", json={"intent": "USB-C RP2040 breakout"}, headers=auth())
    assert prompt.status_code == 200
    assert "spec_version" in prompt.json()["data"]["prompt"]
    assert "USB-C RP2040 breakout" in prompt.json()["data"]["prompt"]

    spec_text = next(item["spec"] for item in starters.json()["data"] if item["id"] == "rp2040-usbc-breakout")
    valid = client.post("/spec/validate", json={"spec": spec_text}, headers=auth())
    assert valid.status_code == 200
    assert valid.json()["data"]["valid"] is True
    assert valid.json()["data"]["summary"]["blocks"] >= 4

    invalid = client.post("/spec/validate", json={"spec": "spec_version: 1\nboard:\n  name: broken\n"}, headers=auth())
    assert invalid.status_code == 200
    assert invalid.json()["data"]["valid"] is False
    assert invalid.json()["data"]["errors"]


def test_spec_draft_requires_byo_llm_and_uses_openai_compatible_endpoint(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    disabled = client.post("/spec/draft", json={"intent": "relay board"}, headers=auth())
    assert disabled.status_code == 400
    assert "BYO LLM is disabled" in disabled.text

    monkeypatch.setenv("PCBAI_LLM_BASE_URL", "https://llm.local/v1")
    monkeypatch.setenv("PCBAI_LLM_API_KEY", "test-key")
    monkeypatch.setenv("PCBAI_LLM_MODEL", "test-model")
    calls: list[dict[str, object]] = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return json.dumps({"choices": [{"message": {"content": "spec_version: 1\n"}}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        calls.append({"url": request.full_url, "timeout": timeout, "auth": request.headers.get("Authorization")})
        return FakeResponse()

    import urllib.request

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    drafted = client.post("/spec/draft", json={"intent": "relay board"}, headers=auth())
    assert drafted.status_code == 200, drafted.text
    body = drafted.json()["data"]
    assert body["spec"] == "spec_version: 1"
    assert body["model"] == "test-model"
    assert calls == [{"url": "https://llm.local/v1/chat/completions", "timeout": 45, "auth": "Bearer test-key"}]

    monkeypatch.setenv("PCBAI_LLM_BASE_URL", "http://llm.local/v1")
    insecure = client.post("/spec/draft", json={"intent": "relay board"}, headers=auth())
    assert insecure.status_code == 400
    assert "must use HTTPS" in insecure.json()["error"]["message"]


def test_block_component_catalog_and_add_component_command(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    custom_block = project / "blocks" / "catalog_resistor"
    custom_block.mkdir(parents=True)
    (custom_block / "block.yaml").write_text(
        """block: catalog_resistor
spec_version: 1
components:
  - key: r1
    prefix: R
    lib_id: pcbai:R
    value: 330
    footprint: R_0603_1608Metric
    fields:
      LCSC: C23138
      MPN: 0603WAF3300T5E
connections:
  - {component: r1, pin: "1", endpoint: port:a}
  - {component: r1, pin: "2", endpoint: net:led_a}
""",
        encoding="utf-8",
    )

    catalog = client.get(f"/projects/{key}/library/components", headers=auth())
    assert catalog.status_code == 200
    rows = catalog.json()["data"]
    assert rows
    resistor = next(row for row in rows if row["lib_id"] == "pcbai:R" and row["lcsc"])
    assert resistor["source_blocks"]
    custom = next(row for row in rows if row["value"] == "330")
    assert "catalog_resistor" in custom["source_blocks"]
    assert custom["mpn"] == "0603WAF3300T5E"

    response = client.post(
        f"/projects/{key}/commands",
        json={"actor": "human", "commands": [{"type": "add_component", "params": {
            "ref": "R91", "lib_id": "pcbai:R", "value": "10k", "x": 100, "y": 100,
            "footprint": "R_0603_1608Metric", "lcsc": "C25804",
        }}]},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    schematic = (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert '"Reference" "R91"' in schematic
    assert '"LCSC" "C25804"' in schematic
    assert schematic.count('(pin "1"') >= 1
    assert '(reference "R91")' in schematic
    assert (project / "pcbai.pretty" / "R_0603_1608Metric.kicad_mod").exists()
    fp_table_text = (project / "fp-lib-table").read_text(encoding="utf-8")
    assert '(name "pcbai")' in fp_table_text

    undo = client.post(f"/projects/{key}/undo", json={"actor": "human", "n": 1}, headers=auth())
    assert undo.status_code == 200
    assert '"Reference" "R91"' not in (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert not (project / "pcbai.pretty" / "R_0603_1608Metric.kicad_mod").exists()
    assert not (project / "fp-lib-table").exists()


def test_add_component_from_lcsc_imports_external_library_and_adds_symbol(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    repo = Path(__file__).parents[2]

    def fake_import(lcsc: str, output_dir: str | Path, overwrite: bool = False, timeout_s: int = 120):
        target = Path(output_dir)
        target.mkdir(parents=True, exist_ok=True)
        symbol_file = target / f"{lcsc}.kicad_sym"
        symbol_text = (repo / "packages/core/pcbai_core/gen/data/pcbai.kicad_sym").read_text(encoding="utf-8")
        symbol_file.write_text(symbol_text.replace('(symbol "pcbai:R"', '(symbol "R"', 1), encoding="utf-8")
        footprint_dir = target / f"{lcsc}.pretty"
        footprint_dir.mkdir(exist_ok=True)
        footprint = footprint_dir / "R_0603_1608Metric.kicad_mod"
        footprint.write_bytes((repo / "packages/core/pcbai_core/gen/data/footprints/R_0603_1608Metric.kicad_mod").read_bytes())
        return {
            "lcsc": lcsc,
            "output_dir": target,
            "symbol_file": symbol_file,
            "symbols": ["R"],
            "footprint_dir": footprint_dir,
            "footprints": [footprint],
            "converter": "fake-test-importer",
        }

    import pcbai_core.library

    monkeypatch.setattr(pcbai_core.library, "import_lcsc", fake_import)
    response = client.post(
        f"/projects/{key}/components/add-lcsc",
        json={"ref": "R92", "lcsc": "C999999", "value": "4k7", "x": 110, "y": 120, "route": False},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["imported"] is True
    assert data["lib_id"] == "C999999:R"
    schematic = (project / "demo.kicad_sch").read_text(encoding="utf-8")
    assert '"Reference" "R92"' in schematic
    assert '"LCSC" "C999999"' in schematic
    journal = client.get(f"/projects/{key}/journal", headers=auth()).json()["data"]
    assert [entry["command"]["type"] for entry in journal[-3:]] == ["import_lcsc_library", "add_component", "sync_pcb"]
    fp_table = (project / "fp-lib-table").read_text(encoding="utf-8")
    sym_table = (project / "sym-lib-table").read_text(encoding="utf-8")
    assert '(name "C999999")' in fp_table
    assert 'library/C999999/C999999.pretty' in fp_table
    assert '(name "C999999")' in sym_table
    assert 'library/C999999/C999999.kicad_sym' in sym_table

    assert client.post(f"/projects/{key}/undo", json={"actor": "human", "n": 3}, headers=auth()).status_code == 200
    restored_table = project / "fp-lib-table"
    assert not restored_table.exists() or '(name "C999999")' not in restored_table.read_text(encoding="utf-8")
    assert not (project / "library" / "C999999").exists()


def test_failed_lcsc_sync_error_names_inserted_component(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    repo = Path(__file__).parents[2]

    def fake_import(lcsc: str, output_dir: str | Path, overwrite: bool = False, timeout_s: int = 120):
        target = Path(output_dir)
        target.mkdir(parents=True, exist_ok=True)
        symbol_file = target / f"{lcsc}.kicad_sym"
        symbol_text = (repo / "packages/core/pcbai_core/gen/data/pcbai.kicad_sym").read_text(encoding="utf-8")
        symbol_file.write_text(symbol_text.replace('(symbol "pcbai:R"', '(symbol "R"', 1), encoding="utf-8")
        footprint_dir = target / f"{lcsc}.pretty"
        footprint_dir.mkdir(exist_ok=True)
        footprint = footprint_dir / "R_0603_1608Metric.kicad_mod"
        footprint.write_bytes((repo / "packages/core/pcbai_core/gen/data/footprints/R_0603_1608Metric.kicad_mod").read_bytes())
        return {
            "lcsc": lcsc,
            "output_dir": target,
            "symbol_file": symbol_file,
            "symbols": ["R"],
            "footprint_dir": footprint_dir,
            "footprints": [footprint],
            "converter": "fake-test-importer",
        }

    import pcbai_core.library
    import pcbai_core.pcb_sync

    def failed_route(*args, **kwargs):
        raise pcbai_core.pcb_sync.PcbSyncRouteError("autorouting failed or is incomplete (unrouted nets: PWR); synchronization was rolled back")

    monkeypatch.setattr(pcbai_core.library, "import_lcsc", fake_import)
    monkeypatch.setattr(pcbai_core.pcb_sync, "validate_router_available", lambda _router: None)
    monkeypatch.setattr(pcbai_core.pcb_sync, "_route_synchronized_project", failed_route)

    response = client.post(
        f"/projects/{key}/components/add-lcsc",
        json={"ref": "R92", "lcsc": "C999999", "value": "4k7", "route": True},
        headers=auth(),
    )

    assert response.status_code == 500
    detail = response.json()["error"]["message"]
    assert "R92 was imported and inserted in the schematic" in detail
    assert "Do not retry the same reference" in detail
    assert '"Reference" "R92"' in (project / "demo.kicad_sch").read_text(encoding="utf-8")


def test_agents_surface_summarizes_plan_journal_questions_and_brief(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo board"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    pcbai_dir = project / ".pcbai"
    pcbai_dir.mkdir(exist_ok=True)
    (pcbai_dir / "PLAN.md").write_text(
        "# Goal\n\nAdd a sensor.\n\n# Open questions for human\n\n- 3.3 V or 5 V sensor footprint?\n-\n1.\n\n# Decisions\n\n- none\n",
        encoding="utf-8",
    )
    (pcbai_dir / "journal.jsonl").write_text(
        '{"applied_at":"2026-12-10T00:00:00Z","command":{"id":"1","type":"set_value","actor":"agent:coder","params":{"ref":"R1"}},"result":"applied"}\n'
        '{"applied_at":"2026-12-10T00:01:00Z","command":{"id":"2","type":"set_value","actor":"agent:coder","params":{"ref":"R2"}},"result":"applied"}\n'
        '{"applied_at":"2026-12-10T00:02:00Z","command":{"id":"3","type":"move_footprint","actor":"human","params":{"ref":"R1"}},"result":"applied"}\n',
        encoding="utf-8",
    )

    response = client.get(f"/projects/{key}/agents", headers=auth())
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["plan_markdown"].startswith("# Goal")
    assert data["pending_questions"] == ["3.3 V or 5 V sensor footprint?"]
    coder = next(row for row in data["actors"] if row["actor"] == "agent:coder")
    assert coder["count"] == 2
    assert coder["commands"] == {"set_value": 2}
    assert "3.3 V or 5 V sensor footprint?" in data["brief"]
    assert "move_footprint by human" in data["brief"]
    from pcbai_api.app import _shell_quote_path

    assert f"pcbai status {_shell_quote_path(project)} --json" in data["brief"]
    assert "do not sign the gate" in data["brief"]



def test_agent_brief_windows_command_line_quoting() -> None:
    from pcbai_api.app import _shell_quote_path

    for raw in ("C:/boards/demo board", "C:/boards/demo", "C:/boards/Sensor(v2)"):
        # Path stringifies with native separators, so the expectation follows
        # the host rendering; the contract is verbatim double-quoted content.
        assert _shell_quote_path(Path(raw), platform="nt") == f'"{str(Path(raw))}"'
    assert not _shell_quote_path(Path("C:/boards/demo board"), platform="nt").startswith("'")


def test_desktop_cors_preflight_is_not_blocked_by_bearer_middleware(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    response = client.options(
        "/projects",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers.get("access-control-allow-origin") == "*"


def test_missing_project_plan_is_an_empty_state_not_console_error(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo board"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]
    response = client.get(f"/projects/{key}/plan", headers=auth())
    assert response.status_code == 200, response.text
    assert response.json()["data"]["markdown"] is None


def test_commands_endpoint_accepts_sync_pcb_without_component_ref(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    source = Path("examples/fast-test")
    project = tmp_path / "fast-test"
    project.mkdir()
    for path in source.glob("fast-test.kicad*"):
        shutil.copyfile(path, project / path.name)
    shutil.copyfile(source / "fp-lib-table", project / "fp-lib-table")
    shutil.copytree(source / "pcbai.pretty", project / "pcbai.pretty")
    assert client.post("/projects/open", params={"path": str(project)}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    import pcbai_core.pcb_sync as pcb_sync

    monkeypatch.setattr(pcb_sync, "schematic_netlist_pinsets", lambda _path: {})
    response = client.post(
        f"/projects/{key}/commands",
        json={"actor": "human", "commands": [{"type": "sync_pcb", "params": {"route": False}}]},
        headers=auth(),
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["entries"][0]["command"]["type"] == "sync_pcb"
    assert response.json()["data"]["results"][0]["ok"] is True


def test_commands_endpoint_router_preflight_prevents_partial_add_sync_batch(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    key = client.get("/projects", headers=auth()).json()["data"][0]["id"]

    import pcbai_core.pcb_sync as pcb_sync

    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (False, "node missing"))
    monkeypatch.setattr(pcb_sync, "find_freerouting", lambda: (None, "freerouting missing"))
    response = client.post(
        f"/projects/{key}/commands",
        json={
            "actor": "human",
            "commands": [
                {"type": "add_component", "params": {"ref": "R90", "lib_id": "pcbai:R", "value": "1k", "footprint": "pcbai:R_0603_1608Metric"}},
                {"type": "sync_pcb", "params": {"route": True, "router": "auto"}},
            ],
        },
        headers=auth(),
    )

    assert response.status_code != 200
    assert '"R90"' not in (project / "demo.kicad_sch").read_text(encoding="utf-8")


def test_environment_reports_local_capabilities(tmp_path: Path, monkeypatch) -> None:
    for name in ("JLC_OPEN_APP_ID", "JLCPCB_APP_ID", "JLC_OPEN_ACCESS_KEY", "JLCPCB_ACCESS_KEY", "JLC_OPEN_SECRET_KEY", "JLCPCB_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    client = make_client(tmp_path, monkeypatch)

    response = client.get("/environment", headers=auth())

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert set(data) == {"kicad", "parts_snapshot", "mcp", "jlc_open_api"}
    assert isinstance(data["kicad"]["available"], bool)
    assert isinstance(data["parts_snapshot"]["available"], bool)
    assert isinstance(data["mcp"]["available"], bool)
    assert data["jlc_open_api"]["configured"] is False


def test_environment_rejects_unsupported_kicad_major_version(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)

    class FakeKiCadCli:
        executable = Path("/opt/kicad/bin/kicad-cli")

        def version(self) -> str:
            return "7.0.11"

    monkeypatch.setattr("pcbai_api.app.KiCadCli.discover", lambda: FakeKiCadCli())

    data = client.get("/environment", headers=auth()).json()["data"]

    assert data["kicad"]["available"] is False
    assert data["kicad"]["version"] == "7.0.11"
    assert "KiCad 8-10" in data["kicad"]["message"]


def test_environment_reports_degraded_mcp_and_configured_jlc(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    monkeypatch.setattr("pcbai_api.app.shutil.which", lambda name: None)
    monkeypatch.setenv("JLCPCB_APP_ID", "app")
    monkeypatch.setenv("JLCPCB_ACCESS_KEY", "access")
    monkeypatch.setenv("JLCPCB_SECRET_KEY", "secret")

    data = client.get("/environment", headers=auth()).json()["data"]

    assert data["mcp"]["available"] is False
    assert "pcbai CLI is not on PATH" in data["mcp"]["message"]
    assert data["jlc_open_api"]["configured"] is True


def test_project_list_survives_malformed_gate_report(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    report = project / "build" / "pcbai" / "gate" / "gate-report.json"
    report.parent.mkdir(parents=True)
    for content in (
        json.dumps(["blocked"]).encode("utf-8"),
        b"\xff\xfe\x00",
        json.dumps({"project": "bad\0path", "status": "blocked"}).encode("utf-8"),
    ):
        report.write_bytes(content)

        response = client.get("/projects", headers=auth())

        assert response.status_code == 200, response.text
        item = response.json()["data"][0]
        assert item["name"] == "demo"
        assert item["gate_status"] == "invalid"


def test_copied_cli_signed_project_does_not_inherit_original_approval(tmp_path: Path, monkeypatch) -> None:
    from pcbai_core.fab.gate import apply_signoff

    client = make_client(tmp_path, monkeypatch)
    source = tmp_path / "source"
    assert client.post("/projects", params={"path": str(source), "name": "source"}, headers=auth()).status_code == 200
    report_path = write_minimal_gate_report(source)
    apply_signoff(report_path, "Riyu")

    copied = tmp_path / "copied"
    shutil.copytree(source, copied)
    assert client.post("/projects/open", params={"path": str(copied)}, headers=auth()).status_code == 200
    schematic = copied / "copied.kicad_sch"
    if not schematic.exists():
        schematic = next(copied.glob("*.kicad_sch"))
    schematic.write_text(schematic.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    projects = client.get("/projects", headers=auth()).json()["data"]
    item = next(project for project in projects if project["path"] == str(copied) or project.get("root") == str(copied))
    status = client.get(f"/projects/{item['id']}/gate/status", headers=auth())

    assert status.status_code == 200, status.text
    assert status.json()["data"]["status"] == "invalid"
    assert status.json()["data"]["signed_off"] is False


def test_imported_symlinked_report_does_not_rewrite_victim_report(tmp_path: Path, monkeypatch) -> None:
    from pcbai_core.fab.gate import apply_signoff

    client = make_client(tmp_path, monkeypatch)
    victim = tmp_path / "victim"
    assert client.post("/projects", params={"path": str(victim), "name": "victim"}, headers=auth()).status_code == 200
    victim_report = write_minimal_gate_report(victim)
    apply_signoff(victim_report, "Riyu")
    before = victim_report.read_bytes()

    imported = tmp_path / "imported"
    assert client.post("/projects", params={"path": str(imported), "name": "imported"}, headers=auth()).status_code == 200
    malicious_gate = imported / "build" / "pcbai" / "gate"
    malicious_gate.mkdir(parents=True)
    (malicious_gate / "gate-report.json").symlink_to(victim_report)

    response = client.get("/projects", headers=auth())

    assert response.status_code == 200, response.text
    assert victim_report.read_bytes() == before


def test_environment_validates_snapshot_rows_and_date(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    cache = tmp_path / "home" / ".cache" / "pcbai"
    cache.mkdir(parents=True)
    snapshot = cache / "current-parts-fts5.db"
    make_snapshot_db(snapshot, 10_000)
    (cache / "snapshot-provenance.json").write_text(
        json.dumps({"path": str(snapshot), "published_at": "2026-12-10T00:00:00+00:00"}),
        encoding="utf-8",
    )

    data = client.get("/environment", headers=auth()).json()["data"]

    assert data["parts_snapshot"]["available"] is True
    assert data["parts_snapshot"]["row_count"] == 10_000
    assert data["parts_snapshot"]["snapshot_date"] == "2026-12-10"


def test_project_list_includes_modified_time_and_gate_state(tmp_path: Path, monkeypatch) -> None:
    client = make_client(tmp_path, monkeypatch)
    project = tmp_path / "demo"
    assert client.post("/projects", params={"path": str(project), "name": "demo"}, headers=auth()).status_code == 200
    report = project / "build" / "pcbai" / "gate" / "gate-report.json"
    report.parent.mkdir(parents=True)
    report.write_text(json.dumps({"project": str(project), "status": "blocked", "generated_at": "2026-12-11T00:00:00+00:00"}), encoding="utf-8")

    response = client.get("/projects", headers=auth())

    assert response.status_code == 200, response.text
    item = response.json()["data"][0]
    assert item["gate_status"] == "blocked"
    assert item["gate_generated_at"] == "2026-12-11T00:00:00+00:00"
    assert datetime.fromisoformat(item["modified_at"].replace("Z", "+00:00")).tzinfo is not None
