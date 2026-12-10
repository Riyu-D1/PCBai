from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sqlite3
from pathlib import Path

import pytest
import yaml
from pcbai_cli.main import app, failure
from typer.testing import CliRunner


def payload(result):
    assert result.output.strip(), result.output
    return json.loads(result.output)


def make_project(tmp_path: Path) -> Path:
    runner = CliRunner()
    project = tmp_path / "board"
    result = runner.invoke(app, ["init", str(project), "--name", "board", "--json"])
    assert result.exit_code == 0, result.output
    assert payload(result)["ok"] is True
    return project


def make_fixture_db(tmp_path: Path) -> Path:
    db = tmp_path / "parts.sqlite"
    conn = sqlite3.connect(db)
    conn.executescript((Path(__file__).parents[1] / "fixtures" / "parts" / "seed.sql").read_text())
    conn.close()
    return db


def make_snapshot_db(path: Path, rows: int = 10_000) -> None:
    fixture_path = Path(__file__).parents[1] / "parts_fab" / "test_release_pin1_snapshot.py"
    spec = importlib.util.spec_from_file_location("snapshot_test_helpers", fixture_path)
    assert spec and spec.loader
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    helpers.make_snapshot_db(path, rows)


def configure_fixture(project: Path, db: Path) -> None:
    config_path = project / "pcbai.yaml"
    config = yaml.safe_load(config_path.read_text())
    config.setdefault("parts", {})["provider"] = "fixture"
    config["parts"]["database"] = str(db)
    config_path.write_text(yaml.safe_dump(config, sort_keys=False))


def make_component_project(tmp_path: Path) -> Path:
    core_conftest = Path(__file__).parents[1] / "core" / "conftest.py"
    spec = importlib.util.spec_from_file_location("pcbai_core_test_fixtures", core_conftest)
    assert spec and spec.loader
    fixtures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixtures)
    root = tmp_path / "component-board"
    root.mkdir()
    (root / "demo.kicad_sch").write_text(fixtures.SCH_WITH_PARTS, encoding="utf-8")
    (root / "demo.kicad_pcb").write_text(fixtures.PCB_WITH_PARTS, encoding="utf-8")
    (root / "demo.kicad_pro").write_text(json.dumps(fixtures.PRO), encoding="utf-8")
    (root / "pcbai.yaml").write_text(yaml.safe_dump({"parts": {"provider": "fixture"}}), encoding="utf-8")
    return root


def test_project_read_commands_json(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    commands = [
        ["open", str(project), "--json"],
        ["status", str(project), "--json"],
        ["check", str(project), "--json"],
        ["graph", str(project), "--json"],
        ["journal", str(project), "--json"],
        ["doctor", "--json"],
        ["mcp", "serve", "--json"],
        ["serve", "--json"],
    ]
    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code == 0, (command, result.output)
        assert payload(result)["ok"] is True, command


def test_route_file_hint_selects_nondefault_project(tmp_path: Path) -> None:
    runner = CliRunner()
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

    result = runner.invoke(app, ["route", str(target / "zeta.kicad_pcb"), "--json"])
    assert result.exit_code == 0, result.output
    assert (target / "alpha.kicad_pcb").read_bytes() == alpha_before
    assert "zeta.kicad_pcb" in (target / ".pcbai" / "journal.jsonl").read_text(encoding="utf-8")


def test_pinmap_requires_real_mcu_instead_of_overwriting_firmware(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    result = runner.invoke(app, ["pinmap", str(project), "--json"])
    assert result.exit_code != 0
    assert "no MCU could be inferred" in result.output
    assert not (project / "build" / "pcbai" / "firmware" / "pins.h").exists()


def test_parts_and_bom_commands_use_fixture_provider(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    db = make_fixture_db(tmp_path)
    configure_fixture(project, db)

    result = runner.invoke(app, ["parts", "search", "10k", "--project", str(project), "--json"])
    assert result.exit_code == 0, result.output
    search_data = payload(result)["data"]
    assert search_data["provider"] == "fixture-sqlite"
    assert search_data["results"][0]["lcsc"] == "C25804"
    assert search_data["results"][0]["source"]["fixture"] is True

    result = runner.invoke(app, ["parts", "get", "C25804", "--project", str(project), "--json"])
    assert result.exit_code == 0, result.output
    assert payload(result)["data"]["part"]["mpn"] == "RC0603FR-0710KL"

    result = runner.invoke(app, ["bom", "fit", str(project), "--json"])
    assert result.exit_code == 0, result.output
    assert payload(result)["data"]["provider"] == "fixture-sqlite"
    assert payload(result)["data"]["lines"] == []

    component_project = make_component_project(tmp_path)
    configure_fixture(component_project, db)
    result = runner.invoke(app, ["parts", "alternatives", str(component_project), "--ref", "R1", "--json"])
    assert result.exit_code == 0, result.output
    alternatives = payload(result)["data"]["alternatives"]
    assert alternatives[0]["part"]["lcsc"] == "C25804"
    assert alternatives[0]["fit"]["status"] == "fitted"

    result = runner.invoke(app, ["bom", "export", str(project), "--json"])
    assert result.exit_code == 0, result.output
    bom_csv = Path(payload(result)["data"]["bom_csv"])
    assert bom_csv.read_text().startswith("Comment,Designator,Footprint,LCSC Part #")


    variant_result = runner.invoke(app, ["bom", "export", str(project), "--variant", "alt", "--json"])
    assert variant_result.exit_code == 0, variant_result.output
    variant_csv = Path(payload(variant_result)["data"]["bom_csv"])
    assert variant_csv.name == "jlc-bom-alt.csv"
    assert variant_csv != bom_csv


def test_cpl_and_fab_review_are_real_file_producing_commands(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)

    result = runner.invoke(app, ["cpl", "export", str(project), "--json"])
    assert result.exit_code == 0, result.output
    assert Path(payload(result)["data"]["cpl_csv"]).read_text().startswith("Designator,Mid X,Mid Y,Layer,Rotation")

    message = tmp_path / "fab-message.txt"
    message.write_text("R1 annular ring is too small.\n")
    result = runner.invoke(app, ["fab-review", str(project), "--message", str(message), "--json"])
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert data["findings"][0]["ref"] == "R1"
    assert "human" in Path(data["draft_reply"]).read_text().lower()


def test_generation_is_real_and_unsupported_algorithms_are_structured(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    source_spec = Path(__file__).parents[2] / "examples" / "fast-test" / "spec.yaml"
    spec = tmp_path / "spec.yaml"
    spec_data = yaml.safe_load(source_spec.read_text(encoding="utf-8"))
    spec_data["parts"] = {"provider": "fixture", "database": str(make_fixture_db(tmp_path))}
    spec.write_text(yaml.safe_dump(spec_data, sort_keys=False), encoding="utf-8")
    implemented = [
        ["spec", "validate", str(spec), "--json"],
        ["spec", "expand", str(spec), "--json"],
        ["generate", str(spec), "--out", str(tmp_path / "generated"), "--json"],
    ]
    for command in implemented:
        result = runner.invoke(app, command)
        assert result.exit_code == 0, (command, result.output)
        assert payload(result)["ok"] is True
    expand_result = runner.invoke(app, ["spec", "expand", str(spec), "--json"])
    assert expand_result.exit_code == 0, expand_result.output
    expand_data = payload(expand_result)["data"]
    assert expand_data["parts_fit"]
    assert expand_data["parts_fit"][0]["fit"]["status"] in {"fitted", "mismatch", "out_of_stock", "unfitted"}
    assert expand_data["parts_fit"][0]["proposed_only"] is True

    assert (tmp_path / "generated" / "fast-test.kicad_sch").exists()
    assert (tmp_path / "generated" / "fast-test.kicad_pcb").exists()

    route_result = runner.invoke(app, ["route", str(project), "--json"])
    assert route_result.exit_code == 1, route_result.output
    route_body = payload(route_result)
    assert route_body["ok"] is False
    assert route_body["error"]["code"] != "not_implemented"
    assert "stored generation spec" in route_body["error"]["message"]

    import_result = runner.invoke(app, ["library", "import-lcsc", "not-a-part", "--json"])
    assert import_result.exit_code == 1, import_result.output
    import_body = payload(import_result)
    assert import_body["ok"] is False
    assert import_body["error"]["code"] != "not_implemented"
    assert "invalid LCSC part number" in import_body["error"]["message"]


def test_events_add_writes_yaml_and_project_readme(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    (project / "README.md").write_text("# board\n\nProject notes.\n\n## Hardware events\n\n## Later section\n\nKeep me last.\n", encoding="utf-8")

    result = runner.invoke(app, ["events", "add", "ordered", str(project), "--note", "JLCPCB order fixture reference", "--json"])
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert data["event"]["type"] == "ordered"
    assert data["event"]["recorded_by"] == "human"
    saved = yaml.safe_load((project / "pcbai.yaml").read_text(encoding="utf-8"))
    assert saved["events"][0]["note"] == "JLCPCB order fixture reference"
    readme = (project / "README.md").read_text(encoding="utf-8")
    assert "Project notes." in readme
    assert "## Hardware events" in readme
    assert "ordered — JLCPCB order fixture reference" in readme

    second = runner.invoke(app, ["events", "add", "powered", str(project), "--note", "first power applied by human", "--json"])
    assert second.exit_code == 0, second.output
    readme = (project / "README.md").read_text(encoding="utf-8")
    assert readme.count("## Hardware events") == 1
    assert len(yaml.safe_load((project / "pcbai.yaml").read_text(encoding="utf-8"))["events"]) == 2
    assert readme.index("powered — first power applied by human") < readme.index("## Later section")
    assert "Keep me last." in readme

    preview = runner.invoke(app, ["events", "add", "dfm_preview_checked", str(project), "--note", "JLCPCB preview accepted files; no payment or order", "--json"])
    assert preview.exit_code == 0, preview.output
    assert payload(preview)["data"]["event"]["type"] == "dfm_preview_checked"
    assert len(yaml.safe_load((project / "pcbai.yaml").read_text(encoding="utf-8"))["events"]) == 3

    invalid = runner.invoke(app, ["events", "add", "works", str(project), "--note", "wrong wording", "--json"])
    assert invalid.exit_code == 1
    assert payload(invalid)["error"]["code"] == "invalid_arguments"


def test_events_add_refuses_shared_multi_project_directory(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        shutil.copyfile(project / f"board.{suffix}", project / f"zeta.{suffix}")

    result = runner.invoke(app, ["events", "add", "dfm_preview_checked", str(project / "zeta.kicad_sch"), "--note", "preview observed by human", "--json"])

    assert result.exit_code == 1
    assert "multiple KiCad projects" in payload(result)["error"]["message"]
    assert "events" not in yaml.safe_load((project / "pcbai.yaml").read_text(encoding="utf-8"))


def test_release_check_reports_invalid_upload_set(tmp_path: Path) -> None:
    runner = CliRunner()
    directory = tmp_path / "release"
    directory.mkdir()
    import zipfile

    with zipfile.ZipFile(directory / "demo-gerbers.zip", "w") as zf:
        zf.writestr("demo-F_Cu.gtl", "G04 fixture\n")
    (directory / "BOM.csv").write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")
    (directory / "CPL.csv").write_text("Designator,Mid X,Mid Y,Layer,Rotation\n", encoding="utf-8")

    result = runner.invoke(app, ["release", str(directory), "--check", "--json"])
    assert result.exit_code == 1, result.output
    body = payload(result)
    assert body["ok"] is False
    assert body["error"]["code"] == "invalid_release"
    assert "missing required Gerber layers" in "\n".join(body["error"]["details"]["errors"])


def test_gate_report_export_html(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    report = project / "build" / "pcbai" / "gate" / "gate-report.json"
    report.parent.mkdir(parents=True)
    pin1 = project / "build" / "pcbai" / "order" / "pin1"
    pin1.mkdir(parents=True)
    (pin1 / "pin1-U1.svg").write_text("<svg/>", encoding="utf-8")
    report.write_text(json.dumps({"project": "board", "boards": 5, "margin": 0.2, "artifacts": {"gerbers_zip": str(project / "build" / "pcbai" / "order" / "board-gerbers.zip")}, "orientation_checks": [{"designators": ["U1"], "footprint": "SOT-23", "visual_check_required": True}]}), encoding="utf-8")
    output = tmp_path / "printable.html"

    result = runner.invoke(app, ["gate", "report", str(project), "--format", "html", "--output", str(output), "--json"])
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert data["format"] == "html"
    text = output.read_text(encoding="utf-8")
    assert "Save as PDF" in text
    assert "<h2>Ordering readiness</h2>" in text
    assert "5 boards with 20% stock margin" in text
    expected_href = (project / "build" / "pcbai" / "order" / "pin1").resolve().as_uri() + "/pin1-U1.svg"
    assert f'<a href="{expected_href}">U1</a>' in text


def test_gate_report_export_does_not_print_or_destroy_stale_signoff(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    report = project / "build" / "pcbai" / "gate" / "gate-report.json"
    report.parent.mkdir(parents=True)
    report.write_text(json.dumps({"project": str(project), "status": "signed_off"}), encoding="utf-8")
    signoff = report.with_suffix(".signoff.json")
    signoff.write_text("{}", encoding="utf-8")
    output = tmp_path / "gate.md"

    result = runner.invoke(app, ["gate", "report", str(project), "--output", str(output), "--json"])

    assert result.exit_code == 0, result.output
    assert "signed_off" not in output.read_text(encoding="utf-8")
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "signed_off"
    assert signoff.exists()


def test_gate_report_export_refuses_to_overwrite_json_input(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    report = project / "build" / "pcbai" / "gate" / "gate-report.json"
    report.parent.mkdir(parents=True)
    original = json.dumps({"project": "board"})
    report.write_text(original, encoding="utf-8")

    result = runner.invoke(app, ["gate", "report", str(project), "--output", str(report), "--json"])

    assert result.exit_code != 0
    assert report.read_text(encoding="utf-8") == original


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_gate_sign_and_release_when_kicad_cli_available(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    configure_fixture(project, make_fixture_db(tmp_path))

    result = runner.invoke(app, ["gate", "run", str(project), "--json"])
    assert result.exit_code == 0, result.output
    assert payload(result)["data"]["status"] == "ready_for_signoff"

    result = runner.invoke(app, ["gate", "status", str(project), "--json"])
    assert result.exit_code == 0, result.output
    assert payload(result)["data"]["status"] == "ready_for_signoff"

    result = runner.invoke(app, ["gate", "sign", str(project), "--name", "CLI Test Human", "--json"])
    assert result.exit_code == 0, result.output
    assert payload(result)["data"]["status"] == "signed_off"

    result = runner.invoke(app, ["release", str(project), "--signoff", "CLI Test Human", "--json"])
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert Path(data["manifest"]).exists()
    assert Path(data["zip"]).exists()
    assert "gate-report.signoff.json" in [Path(file).name for file in data["files"]]
    assert "manifest.json" in [Path(file).name for file in data["files"]]


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_release_rejects_signed_report_when_fabrication_files_are_missing(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    configure_fixture(project, make_fixture_db(tmp_path))

    result = runner.invoke(app, ["gate", "run", str(project), "--json"])
    assert result.exit_code == 0, result.output
    report_path = project / "build" / "pcbai" / "gate" / "gate-report.json"
    report_data = json.loads(report_path.read_text(encoding="utf-8"))
    for value in (report_data.get("artifacts") or {}).values():
        if value and Path(value).is_file() and not str(value).endswith("manifest.json"):
            Path(value).unlink()

    result = runner.invoke(app, ["gate", "sign", str(project), "--name", "CLI Test Human", "--json"])
    assert result.exit_code == 0, result.output

    result = runner.invoke(app, ["release", str(project), "--signoff", "CLI Test Human", "--json"])
    assert result.exit_code != 0
    assert "missing fabrication artifacts" in result.output


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_kicad_commands_report_external_backend(tmp_path: Path) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    for command in [
        ["erc", str(project), "--json"],
        ["drc", str(project), "--json"],
        ["render", str(project), "--json"],
        ["gerbers", "export", str(project), "--json"],
    ]:
        result = runner.invoke(app, command)
        assert result.exit_code == 0, (command, result.output)
        assert payload(result)["ok"] is True
        if command[:2] == ["gerbers", "export"]:
            from pcbai_core.fab.release import validate_jlc_gerber_zip

            zip_check = validate_jlc_gerber_zip(payload(result)["data"]["zip"])
            assert zip_check["ok"] is True, zip_check


def test_every_leaf_command_help_offers_json() -> None:
    runner = CliRunner()
    commands = [
        ["init"], ["open"], ["status"], ["check"], ["erc"], ["drc"], ["render"], ["graph"],
        ["parts", "update"], ["parts", "search"], ["parts", "get"], ["parts", "alternatives"],
        ["bom", "fit"], ["bom", "export"], ["cpl", "export"], ["gerbers", "export"],
        ["gate", "run"], ["gate", "status"], ["gate", "report"], ["gate", "sign"], ["events", "add"], ["spec", "validate"], ["spec", "expand"],
        ["generate"], ["route"], ["pinmap"], ["fab-review"], ["library", "import-lcsc"],
        ["undo"], ["journal"], ["release"], ["doctor"], ["mcp", "serve"], ["serve"],
    ]
    for command in commands:
        result = runner.invoke(app, [*command, "--help"])
        assert result.exit_code == 0, (command, result.output)
        plain = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
        assert "--json" in re.sub(r"\s+", "", plain), command


def test_parts_update_accepts_direct_sqlite_url(tmp_path: Path) -> None:
    runner = CliRunner()
    source = tmp_path / "upstream.sqlite"
    cache = tmp_path / "cache"
    import importlib.util

    fixture_path = Path(__file__).parents[1] / "parts_fab" / "test_release_pin1_snapshot.py"
    spec = importlib.util.spec_from_file_location("snapshot_test_helpers", fixture_path)
    assert spec and spec.loader
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    helpers.make_snapshot_db(source, 10_000)

    result = runner.invoke(
        app,
        ["parts", "update", "--url", source.as_uri(), "--cache-dir", str(cache), "--json"],
    )
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert data["variant"] == "direct"
    assert data["row_count"] == 10_000
    assert Path(data["snapshot"]).exists()


def test_backend_not_implemented_exception_maps_to_structured_code() -> None:
    body = failure(NotImplementedError("provider search is not implemented"))
    assert body["ok"] is False
    assert body["error"]["code"] == "not_implemented"
    assert "provider search" in body["error"]["message"]


def test_spec_from_text_returns_prompt_without_calling_llm() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["spec", "from-text", "ESP32-S3 USB-C breakout", "--json"])
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert "spec_version: 1" in data["prompt"]
    assert "esp32s3_wroom1" in data["prompt"]
    assert "does not call an LLM" in data["note"]


def test_doctor_accepts_optional_freerouting_jar(tmp_path):
    jar = tmp_path / "freerouting.jar"
    jar.write_bytes(b"not a real jar")
    runner = CliRunner()
    result = runner.invoke(app, ["doctor", "--json"], env={"PCBAI_FREEROUTING": str(jar)})
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert data["freerouting"]["ok"] is True
    assert data["freerouting"]["path"] == str(jar)


def test_bom_fit_first_run_bootstrap_is_explicitly_disableable(tmp_path: Path, monkeypatch) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    cache = tmp_path / "cache"
    db = tmp_path / "snapshot.sqlite"
    make_snapshot_db(db)
    calls = []

    def fake_download(cache_root, variant="current-parts", **kwargs):
        calls.append((cache_root, variant))
        from pcbai_core.parts.snapshot import SnapshotSpec, sha256_file, write_provenance

        write_provenance(
            cache_root,
            SnapshotSpec(url="https://snapshot.invalid/base", filename="snapshot.sqlite"),
            db,
            sha256_file(db),
            row_count=0,
            published_at="Wed, 03 Dec 2026 04:05:06 GMT",
        )
        return {"path": str(db)}

    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(cache))
    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fake_download)

    result = runner.invoke(app, ["bom", "fit", str(project), "--json"])
    assert result.exit_code == 0, result.output
    assert payload(result)["data"]["provider"] == "snapshot-sqlite"
    assert calls == [(cache, "current-parts")]

    result = runner.invoke(app, ["bom", "fit", str(project), "--no-download-parts", "--json"])
    assert result.exit_code == 0, result.output  # cached first download is reused without network

    other_cache = tmp_path / "empty-cache"
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(other_cache))
    result = runner.invoke(app, ["bom", "fit", str(project), "--no-download-parts", "--json"])
    assert result.exit_code != 0
    assert "pcbai parts update" in result.output


def test_gate_run_first_run_bootstrap_without_kicad_work(tmp_path: Path, monkeypatch) -> None:
    runner = CliRunner()
    project = make_project(tmp_path)
    cache = tmp_path / "cache"
    db = tmp_path / "snapshot.sqlite"
    make_snapshot_db(db)

    def fake_download(cache_root, variant="current-parts", **kwargs):
        from pcbai_core.parts.snapshot import SnapshotSpec, sha256_file, write_provenance

        write_provenance(
            cache_root,
            SnapshotSpec(url="https://snapshot.invalid/base", filename="snapshot.sqlite"),
            db,
            sha256_file(db),
            row_count=0,
            published_at="Wed, 03 Dec 2026 04:05:06 GMT",
        )
        return {"path": str(db)}

    import pcbai_cli.main as cli_main

    captured = {}

    def fake_run_gate(project_arg, **kwargs):
        captured["provider"] = kwargs["provider"].name
        return {"ok": True, "provider": kwargs["provider"].name}

    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(cache))
    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fake_download)
    monkeypatch.setattr(cli_main, "run_gate", fake_run_gate)

    result = runner.invoke(app, ["gate", "run", str(project), "--json"])
    assert result.exit_code == 0, result.output
    assert captured["provider"] == "snapshot-sqlite"
    assert "snapshot-sqlite" in result.output

    other_cache = tmp_path / "empty-cache"
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(other_cache))
    result = runner.invoke(app, ["gate", "run", str(project), "--no-download-parts", "--json"])
    assert result.exit_code != 0
    assert "pcbai parts update" in result.output


def test_doctor_reports_community_edition_and_empty_feature_registry() -> None:
    result = CliRunner().invoke(app, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert data["edition"] == "community"
    assert data["features"] == []

def test_doctor_reports_jlc_open_api_key_state_without_live_claim(tmp_path: Path, monkeypatch) -> None:
    runner = CliRunner()
    for key in ["JLC_OPEN_APP_ID", "JLCPCB_APP_ID", "JLC_OPEN_ACCESS_KEY", "JLCPCB_ACCESS_KEY", "JLC_OPEN_SECRET_KEY", "JLCPCB_SECRET_KEY"]:
        monkeypatch.delenv(key, raising=False)

    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    jlc = payload(result)["data"]["jlc_open_api"]
    assert jlc["configured"] is False
    assert jlc["keys"] == {"app_id": False, "access_key": False, "secret_key": False}
    assert jlc["live_access_tested"] is False
    assert "https://api.jlcpcb.com" in jlc["access"]

    monkeypatch.setenv("JLC_OPEN_APP_ID", "id")
    monkeypatch.setenv("JLC_OPEN_ACCESS_KEY", "access")
    monkeypatch.setenv("JLC_OPEN_SECRET_KEY", "secret")
    result = runner.invoke(app, ["doctor", "--json"])
    jlc = payload(result)["data"]["jlc_open_api"]
    assert jlc["configured"] is True
    assert jlc["live_access_tested"] is False


def test_project_fixture_provider_wins_over_cached_default_snapshot(tmp_path: Path, monkeypatch) -> None:
    from pcbai_cli.main import provider_for
    from pcbai_core.kicad.project import open_project
    from pcbai_core.parts.snapshot import SnapshotSpec, sha256_file, write_provenance

    project = make_project(tmp_path)
    fixture_db = make_fixture_db(tmp_path)
    configure_fixture(project, fixture_db)

    cache = tmp_path / "cache"
    snapshot_db = tmp_path / "snapshot.sqlite"
    sqlite3.connect(snapshot_db).close()
    write_provenance(
        cache,
        SnapshotSpec(url="https://snapshot.invalid/base", filename="snapshot.sqlite"),
        snapshot_db,
        sha256_file(snapshot_db),
        row_count=0,
    )
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(cache))
    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)

    provider = provider_for(open_project(project))

    assert provider.name == "fixture-sqlite"


def test_first_snapshot_download_is_announced_before_human_cli_download(tmp_path: Path, monkeypatch, capsys) -> None:
    from types import SimpleNamespace

    from pcbai_cli.main import announce_first_snapshot_download

    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(tmp_path / "empty-cache"))

    announce_first_snapshot_download(SimpleNamespace(pcbai_yaml={}), True)

    assert "downloading the public Bouni/z2amiller parts snapshot" in capsys.readouterr().err


def test_parts_update_default_cache_honors_cache_environment(tmp_path: Path, monkeypatch) -> None:
    runner = CliRunner()
    source = tmp_path / "upstream.sqlite"
    cache = tmp_path / "env-cache"
    import importlib.util

    fixture_path = Path(__file__).parents[1] / "parts_fab" / "test_release_pin1_snapshot.py"
    spec = importlib.util.spec_from_file_location("snapshot_test_helpers", fixture_path)
    assert spec and spec.loader
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    helpers.make_snapshot_db(source, 10_000)
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(cache))

    result = runner.invoke(app, ["parts", "update", "--url", source.as_uri(), "--json"])

    assert result.exit_code == 0, result.output
    data = payload(result)["data"]
    assert data["cache_dir"] == str(cache)
    assert str(data["snapshot"]).startswith(str(cache))
    assert (cache / "snapshot-provenance.json").exists()


def test_mcp_doctor_starts_stdio_server_and_calls_read_only_tool() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["mcp", "doctor", "--json"])
    assert result.exit_code == 0, result.output
    body = payload(result)
    assert body["ok"] is True, body
    data = body["data"]
    assert data["server_started"] is True
    assert data["initialized"] is True
    assert "project_open" in data["tools"]
    assert "project_status" in data["tools"]
    assert data["read_only_call"]["tool"] == "project_status"
    assert data["read_only_call"]["succeeded"] is True
    assert data["read_only_call"]["result"]["ok"] is True
