from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import anyio
import pytest
from pcbai_core.fab import evaluate_gate, write_gate_report
from pcbai_core.models import GateReport, GateStatus
from pcbai_core.parts import initialize_fixture_db
from pcbai_mcp.server import create_server

EXPECTED_TOOLS = {
    "project_open",
    "project_status",
    "design_graph",
    "component_get",
    "net_get",
    "render",
    "check_run",
    "erc_run",
    "drc_run",
    "commands_apply",
    "refill_zones",
    "pcb_sync",
    "journal_read",
    "undo",
    "parts_search",
    "parts_get",
    "parts_alternatives",
    "bom_fit",
    "bom_export",
    "cpl_export",
    "gerbers_export",
    "gate_run",
    "gate_status",
    "gate_sign",
    "spec_validate",
    "spec_expand",
    "spec_blocks",
    "generate",
    "route_run",
    "pinmap_export",
    "fab_review",
    "library_import_lcsc",
    "plan_read",
    "plan_update",
}


def call_result(server: Any, name: str, arguments: dict[str, Any] | None = None) -> Any:
    async def invoke() -> Any:
        return await server.call_tool(name, arguments or {})

    return anyio.run(invoke)


def call(server: Any, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    return call_result(server, name, arguments).structured_content


def read_resource(server: Any, uri: str) -> str:
    async def invoke() -> str:
        contents = await server.read_resource(uri)
        return list(contents)[0].content

    return anyio.run(invoke)


def open_project(server: Any, path: Path) -> None:
    result = call(server, "project_open", {"path": str(path)})
    assert result["ok"] is True, result


def test_exact_tool_and_resource_inventory() -> None:
    server = create_server()

    async def invoke() -> tuple[set[str], set[str]]:
        tools = await server.list_tools()
        resources = await server.list_resources()
        return {tool.name for tool in tools}, {str(resource.uri) for resource in resources}

    tool_names, resource_uris = anyio.run(invoke)
    assert tool_names == EXPECTED_TOOLS
    assert resource_uris == {
        "pcbai://project/plan",
        "pcbai://project/gate-report",
        "pcbai://project/findings",
    }


def test_spec_blocks_lists_generation_catalog_without_project() -> None:
    server = create_server()

    result = call(server, "spec_blocks")

    assert result["ok"] is True, result
    blocks = {block["type"]: block for block in result["data"]["blocks"]}
    assert result["data"]["count"] == len(blocks)
    assert "header_gpio" in blocks
    assert "i2c_pullups" in blocks
    assert "pins" in blocks["header_gpio"]["params"]
    assert "sda" in blocks["i2c_pullups"]["ports"]


def test_project_state_graph_checks_plan_and_resources(mcp_project_dir: Path) -> None:
    server = create_server()
    assert call(server, "project_status")["error"]["code"] == "no_project"

    open_project(server, mcp_project_dir)
    status = call(server, "project_status")
    assert status["ok"] is True
    assert status["data"]["components"] == 2
    assert status["data"]["nets"] == 2
    assert status["data"]["journal_len"] == 0

    graph = call(server, "design_graph")
    assert graph["ok"] is True
    assert sorted(graph["data"]["components"]) == ["C1", "R1"]
    paged = call(server, "design_graph", {"include": ["components"], "offset": 1, "limit": 1})
    assert list(paged["data"]["components"]) == ["R1"]
    assert call(server, "component_get", {"ref": "R1"})["data"]["value"] == "10k"
    assert call(server, "component_get", {"ref": "X1"})["error"]["code"] == "not_found"
    assert len(call(server, "net_get", {"name": "GND"})["data"]["pins"]) == 2

    check = call(server, "check_run")
    assert check["ok"] is True
    assert "summary" in check["data"]
    assert (mcp_project_dir / ".pcbai" / "findings.json").exists()

    update = call(server, "plan_update", {"section": "Current state", "content": "test board", "actor": "manager"})
    assert update["ok"] is True
    assert "test board" in update["data"]["content"]
    assert call(server, "plan_read")["data"]["exists"] is True
    assert "test board" in read_resource(server, "pcbai://project/plan")
    forbidden = call(server, "plan_update", {"section": "Current state", "content": "replace", "actor": "coder", "append": False})
    assert forbidden["error"]["code"] == "forbidden"
    findings = json.loads(read_resource(server, "pcbai://project/findings"))
    assert "summary" in findings
    missing_gate = json.loads(read_resource(server, "pcbai://project/gate-report"))
    assert missing_gate["error"]["code"] == "not_found"


def copy_fast_test_project(source: Path, target: Path, stem: str) -> None:
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        shutil.copyfile(source / f"fast-test.{suffix}", target / f"{stem}.{suffix}")


def test_mcp_batches_keep_directory_commands_on_project_root(mcp_project_dir: Path, monkeypatch) -> None:
    import pcbai_mcp.server as server_module

    roots: list[Path] = []

    def fake_apply(root: Path, command: Any, actor: str = "agent:test", git_commit: bool = False) -> dict[str, str]:
        roots.append(Path(root))
        return {"type": command.type}

    monkeypatch.setattr(server_module, "apply_command", fake_apply)
    server = create_server()
    open_project(server, mcp_project_dir)
    result = call(server, "commands_apply", {"commands": [
        {"type": "set_value", "params": {"ref": "R1", "value": "4.7k"}},
        {"type": "import_lcsc_library", "params": {"lcsc": "C25804", "output_dir": "library"}},
    ]})
    assert result["ok"] is True, result
    assert roots == [mcp_project_dir / "demo.kicad_sch", mcp_project_dir]

    rejected = call(server, "commands_apply", {"commands": [
        {"type": "generate_project", "params": {"spec_text": "spec_version: 1", "route": False}},
    ]})
    assert rejected["ok"] is False
    assert "use the generate tool" in str(rejected["error"])


def test_mcp_commands_use_open_project_file_hint_and_undo_rejects_shared_directory(tmp_path: Path) -> None:
    source = Path(__file__).parents[2] / "examples" / "fast-test"
    target = tmp_path / "shared"
    target.mkdir()
    copy_fast_test_project(source, target, "alpha")
    copy_fast_test_project(source, target, "zeta")
    shutil.copyfile(source / "pcbai.yaml", target / "pcbai.yaml")
    shutil.copyfile(source / "fp-lib-table", target / "fp-lib-table")
    # Project files are optional in PCBai's reader; stem detection must not
    # depend on .kicad_pro files being present.
    (target / "alpha.kicad_pro").unlink()
    (target / "zeta.kicad_pro").unlink()
    alpha_before = (target / "alpha.kicad_sch").read_text(encoding="utf-8")

    server = create_server()
    open_project(server, target / "zeta.kicad_pcb")
    applied = call(server, "commands_apply", {"commands": [{"type": "set_value", "params": {"ref": "R1", "value": "4.7k"}}]})
    assert applied["ok"] is True, applied
    assert (target / "alpha.kicad_sch").read_text(encoding="utf-8") == alpha_before
    assert "4.7k" in (target / "zeta.kicad_sch").read_text(encoding="utf-8")
    assert (target / ".pcbai" / "journal.jsonl").exists()

    undone = call(server, "undo")
    assert undone["ok"] is False
    assert "multiple KiCad projects" in undone["error"]["message"]


def test_plan_update_does_not_confuse_shared_heading_prefixes(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)
    first = call(server, "plan_update", {"section": "Board bring-up", "content": "check power", "actor": "manager"})
    assert first["ok"] is True
    second = call(server, "plan_update", {"section": "Board", "content": "board scope", "actor": "manager"})
    assert second["ok"] is True, second
    content = second["data"]["content"]
    assert "## Board bring-up" in content
    assert "## Board\n" in content
    assert "board scope" in content


def test_commands_apply_and_undo_are_journaled(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)

    applied = call(
        server,
        "commands_apply",
        {
            "commands": [
                {
                    "type": "set_symbol_property",
                    "params": {"ref": "R1", "key": "LCSC", "value": "C99999"},
                }
            ],
            "actor": "agent:test",
        },
    )
    assert applied["ok"] is True, applied
    assert applied["data"]["applied"] == 1
    assert "C99999" in (mcp_project_dir / "demo.kicad_sch").read_text(encoding="utf-8")

    undone = call(server, "undo", {"actor": "agent:test"})
    assert undone["ok"] is True
    assert undone["data"]["entries"][0]["command"]["type"] == "undo"
    assert "C25804" in (mcp_project_dir / "demo.kicad_sch").read_text(encoding="utf-8")

    bad = call(server, "commands_apply", {"commands": [{"type": "unknown", "params": {}}]})
    assert bad["ok"] is False
    assert bad["error"]["code"] == "command_failed"


def test_parts_bom_cpl_and_pinmap_exports(mcp_project_dir: Path, tmp_path: Path) -> None:
    db = mcp_project_dir / "parts.sqlite"
    initialize_fixture_db(
        db,
        [
            {
                "lcsc": "C25804",
                "mpn": "RC0603FR-0710KL",
                "manufacturer": "YAGEO",
                "description": "10k resistor 0603",
                "package": "0603",
                "category": "Resistors",
                "library_type": "Basic",
                "stock": 100,
                "price_tiers_json": json.dumps([{"qty": 1, "usd": 0.001}]),
                "datasheet_url": "https://example.invalid/datasheet.pdf",
                "pin_count": 2,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "source_url": "https://example.invalid/provenance",
            }
        ],
    )
    server = create_server()
    open_project(server, mcp_project_dir)
    (mcp_project_dir / "pcbai.yaml").write_text("parts:\n  provider: fixture\n  database: parts.sqlite\n", encoding="utf-8")

    part = call(server, "parts_get", {"lcsc": "25804"})
    assert part["ok"] is True
    assert part["data"]["lcsc"] == "C25804"
    search = call(server, "parts_search", {"query": "10k 0603"})
    assert search["ok"] is True
    assert search["data"]["parts"][0]["lcsc"] == "C25804"

    fit = call(server, "bom_fit")
    assert fit["ok"] is True
    assert fit["data"]["summary"]["total"] == 2
    r1_line = next(line for line in fit["data"]["lines"] if line["designators"] == ["R1"])
    assert r1_line["fit"]["status"] == "fitted"

    bom = call(server, "bom_export")
    cpl = call(server, "cpl_export")
    pinmap_error = call(server, "pinmap_export")
    assert bom["ok"] is True and Path(bom["data"]["files"][0]).exists()
    assert cpl["ok"] is True and Path(cpl["data"]["file"]).exists()
    assert pinmap_error["ok"] is False

    open_project(server, Path(__file__).parents[2] / "examples" / "esp32s3-usbc-breakout")
    pinmap = call(server, "pinmap_export", {"output_dir": str(tmp_path / "esp32-pinmap")})
    assert pinmap["ok"] is True
    assert all(Path(path).exists() for path in pinmap["data"]["files"].values())
    assert Path(pinmap["data"]["pinmap_json"]).name == "pinmap.json"
    assert Path(pinmap["data"]["pins_h"]).name == "pins.h"
    assert Path(pinmap["data"]["board_md"]).name == "BOARD.md"


def _fixture_row(lcsc: str, package: str, stock: int | None, description: str = "resistor") -> dict[str, Any]:
    return {
        "lcsc": lcsc,
        "mpn": lcsc,
        "manufacturer": "FixtureCo",
        "description": description,
        "package": package,
        "category": "Resistors",
        "library_type": "Basic",
        "stock": stock,
        "price_tiers_json": "[]",
        "datasheet_url": None,
        "pin_count": 2,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "https://example.invalid/provenance",
    }


def test_parts_search_filters_before_limit_and_unknown_stock_is_not_out_of_stock(mcp_project_dir: Path) -> None:
    rows = [_fixture_row(f"C1000{idx}", "0402", 10) for idx in range(8)]
    rows.extend(
        [
            _fixture_row("C20001", "0603", 10),
            _fixture_row("C20002", "0603", 0),
            _fixture_row("C20003", "0603", None),
        ]
    )
    initialize_fixture_db(mcp_project_dir / "parts.sqlite", rows)
    (mcp_project_dir / "pcbai.yaml").write_text("parts:\n  provider: fixture\n  database: parts.sqlite\n", encoding="utf-8")
    server = create_server()
    open_project(server, mcp_project_dir)

    filtered = call(server, "parts_search", {"query": "resistor", "package": "0603", "limit": 1})
    assert filtered["ok"] is True, filtered
    assert filtered["data"]["parts"][0]["lcsc"] == "C20001"

    out = call(server, "parts_search", {"query": "resistor", "in_stock": False, "limit": 10})
    assert out["ok"] is True
    codes = [part["lcsc"] for part in out["data"]["parts"]]
    assert "C20002" in codes
    assert "C20003" not in codes


def test_gate_sign_requires_exact_human_and_nonempty_name(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)

    assert call(server, "gate_sign", {"actor": "agent", "name": "Alice"})["error"]["code"] == "forbidden"
    assert call(server, "gate_sign", {"actor": "human", "name": " "})["error"]["code"] == "invalid_arguments"

    report = evaluate_gate(GateReport(project=str(mcp_project_dir), stock_ok=True))
    assert report.status == GateStatus.ready_for_signoff
    write_gate_report(report, mcp_project_dir / "build" / "pcbai" / "gate" / "gate-report.json")
    signed = call(server, "gate_sign", {"actor": "human", "name": "Alice Example"})
    assert signed["ok"] is True, signed
    assert signed["data"]["report"]["status"] == "signed_off"
    status = call(server, "gate_status")
    assert status["ok"] is True
    assert status["data"]["report"]["status"] == "signed_off"


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_schematic_render_returns_current_export_not_older_svg(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)
    out = mcp_project_dir / "build" / "pcbai" / "renders" / "schematic"
    out.mkdir(parents=True)
    (out / "aaa-old.svg").write_text("<svg>old</svg>", encoding="utf-8")

    result = call(server, "render", {"target": "sch"})
    assert result["ok"] is True, result
    assert Path(result["data"]["svg_path"]).name == "demo.svg"


def test_fab_review_filter_matches_secondary_references(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)
    result = call(
        server,
        "fab_review",
        {"message": "U1 and R2 spacing is too close for assembly.", "refs": ["R2"]},
    )
    assert result["ok"] is True, result
    assert len(result["data"]["findings"]) == 1
    assert result["data"]["findings"][0]["refs"] == ["U1", "R2"]


def test_generation_tools_validate_expand_and_generate_real_project(mcp_project_dir: Path, tmp_path: Path) -> None:
    import yaml

    server = create_server()
    open_project(server, mcp_project_dir)
    spec_text = (Path(__file__).parents[2] / "examples" / "fast-test" / "spec.yaml").read_text(encoding="utf-8")
    spec = yaml.safe_load(spec_text)

    validated = call(server, "spec_validate", {"spec": spec})
    assert validated["ok"] is True
    assert validated["data"]["ok"] is True

    expanded = call(server, "spec_expand", {"spec": spec})
    assert expanded["ok"] is True
    assert expanded["data"]["components"]
    assert expanded["data"]["nets"]

    inline_db = tmp_path / "inline-parts.sqlite"
    initialize_fixture_db(inline_db, [_fixture_row("C19702", "0603", 100)])
    inline_spec = dict(spec)
    inline_spec["parts"] = {"provider": "fixture", "database": str(inline_db)}
    inline_expanded = call(server, "spec_expand", {"spec": inline_spec})
    assert inline_expanded["ok"] is True
    resistor_fit = next(row for row in inline_expanded["data"]["parts_fit"] if row["lcsc"] == "C19702")
    assert resistor_fit["fit"]["status"] == "fitted"

    out = tmp_path / "generated"
    generated = call(server, "generate", {"spec": spec, "out_dir": str(out), "route": False})
    assert generated["ok"] is True, generated
    assert (out / "fast-test.kicad_sch").exists()
    assert (out / "fast-test.kicad_pcb").exists()
    assert generated["data"]["unrouted_nets"]


def test_routing_and_library_tools_report_real_errors(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)

    routed = call(server, "route_run")
    assert routed["ok"] is False
    assert routed["error"]["code"] == "invalid_state"
    assert "no stored generation spec" in routed["error"]["message"]

    imported = call(server, "library_import_lcsc", {"lcsc": "not-a-part"})
    assert imported["ok"] is False
    assert imported["error"]["code"] == "invalid_state"
    assert "invalid LCSC part number" in imported["error"]["message"]


def test_fab_review_is_deterministic(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)
    result = call(server, "fab_review", {"text": "The annular ring near R1 is too small."})
    assert result["ok"] is True
    assert result["data"]["findings"][0]["ref"] == "R1"
    assert "human" in result["data"]["draft_reply_md"]
    assert call(server, "fab_review")["error"]["code"] == "invalid_arguments"


def test_bom_groups_do_not_mix_dnp_and_fitted(monkeypatch, mcp_project_dir: Path) -> None:
    import pcbai_mcp.server as server_module
    from pcbai_core.models import Component, DesignGraph

    graph = DesignGraph(
        project="demo",
        components={
            "R1": Component(ref="R1", value="10k", footprint="0603", fields={"LCSC": "C25804"}, sch_uuid="a"),
            "R2": Component(ref="R2", value="10k", footprint="0603", fields={"LCSC": "C25804"}, sch_uuid="b", dnp=True),
        },
    )
    monkeypatch.setattr(server_module, "cached_design_graph", lambda project: graph)

    def no_provider(project, auto_download_snapshot=False):
        raise server_module.ToolFailure("backend_unavailable", "test has no parts provider")

    monkeypatch.setattr(server_module, "provider_for_project", no_provider)
    lines, _ = server_module.bom_lines_for_project(server_module.open_project(mcp_project_dir))
    assert sorted(line.fit.status.value for line in lines) == ["dnp", "unfitted"]
    assert sorted(len(line.designators) for line in lines) == [1, 1]


def test_cpl_export_excludes_dnp_and_not_in_position_parts(mcp_project_dir: Path, tmp_path: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)
    import pcbai_mcp.server as server_module
    from pcbai_core.models import Placement

    graph = server_module.cached_design_graph(server_module.open_project(mcp_project_dir))
    graph.placements["R1"] = Placement(ref="R1", x_mm=1, y_mm=2, rotation_deg=0, side="Top")
    graph.components["R1"] = graph.components["R1"].model_copy(update={"dnp": True})
    assert [p.ref for p in server_module.assembly_placements(graph)] == ["C1"]
    output = tmp_path / "cpl.csv"
    server_module.write_jlc_cpl(server_module.assembly_placements(graph), output)
    text = output.read_text(encoding="utf-8")
    assert "R1" not in text
    assert "C1" in text


def test_bom_group_stock_must_cover_all_references(monkeypatch, mcp_project_dir: Path) -> None:
    from datetime import datetime, timezone

    import pcbai_mcp.server as server_module
    from pcbai_core.models import Component, DesignGraph, LibraryType, Part, PartSource

    class OneLeft:
        name = "fixture-test"
        def get_part(self, lcsc):
            return Part(lcsc="C25804", stock=1, library_type=LibraryType.basic, source=PartSource(provider="fixture-test", fetched_at=datetime.now(timezone.utc), fixture=True))
        def search(self, query, limit=10):
            return []

    graph = DesignGraph(
        project="demo",
        components={
            "R1": Component(ref="R1", value="10k", footprint="0603", fields={"LCSC": "C25804"}, sch_uuid="a"),
            "R2": Component(ref="R2", value="10k", footprint="0603", fields={"LCSC": "C25804"}, sch_uuid="b"),
        },
    )
    monkeypatch.setattr(server_module, "cached_design_graph", lambda project: graph)
    monkeypatch.setattr(server_module, "provider_for_project", lambda project, auto_download_snapshot=False: OneLeft())
    lines, _ = server_module.bom_lines_for_project(server_module.open_project(mcp_project_dir))
    assert lines[0].qty == 2
    assert lines[0].fit.status.value == "out_of_stock"
    assert "below required 2" in lines[0].fit.notes[-1]


def test_mcp_explicit_environment_parts_provider_wins_without_snapshot_download(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    from pcbai_mcp.server import provider_for_project

    fixture_db = tmp_path / "fixture.sqlite"
    fixture_db.write_bytes(b"sqlite")
    monkeypatch.setenv("PCBAI_PARTS_FIXTURE", str(fixture_db))
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(tmp_path / "empty-cache"))
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)

    def fail_download(*args, **kwargs):
        raise AssertionError("explicit environment provider must not trigger snapshot download")

    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fail_download)
    provider = provider_for_project(SimpleNamespace(path=tmp_path, pcbai_yaml={}), auto_download_snapshot=True)

    assert provider.name == "fixture-sqlite"


def test_refill_zones_tool_journals_one_command(tmp_path: Path, monkeypatch) -> None:
    import pcbai_core.gen.pipeline as pipeline

    project = tmp_path / "fast-test"
    project.mkdir()
    source = Path("examples/fast-test")
    for path in source.glob("fast-test.kicad*"):
        shutil.copyfile(path, project / path.name)
    monkeypatch.setattr(pipeline, "refill_zones", lambda _path: (True, "fake refill"))
    server = create_server()
    open_project(server, project)

    result = call(server, "refill_zones", {"actor": "agent:test"})

    assert result["ok"] is True, result
    assert result["data"]["entry"]["command"]["type"] == "refill_zones"


def test_journal_read_returns_project_journal_without_mutating(mcp_project_dir: Path) -> None:
    server = create_server()
    open_project(server, mcp_project_dir)
    applied = call(server, "commands_apply", {"commands": [{"type": "set_field", "params": {"ref": "R1", "key": "Test", "value": "x"}}], "actor": "agent:test"})
    assert applied["ok"] is True, applied

    result = call(server, "journal_read", {"limit": 5, "actor": "agent:test"})

    assert result["ok"] is True
    assert result["data"]["count"] == 1
    entry_command = result["data"]["entries"][0]["command"]
    assert entry_command["type"] == "set_field"
    assert "inverse" not in entry_command
    assert entry_command["inverse_summary"]["present"] is True
    full = call(server, "journal_read", {"limit": 1, "include_inverse": True})
    assert "inverse" in full["data"]["entries"][0]["command"]

    invalid = call(server, "journal_read", {"limit": 0})
    assert invalid["ok"] is False
    assert invalid["error"]["code"] == "invalid_arguments"


def test_pcb_sync_tool_journals_sync_command(mcp_project_dir: Path, monkeypatch) -> None:
    import pcbai_core.pcb_sync as pcb_sync

    monkeypatch.setattr(pcb_sync, "schematic_netlist_pinsets", lambda _path: {"GND": {("R1", "1"), ("C1", "1")}})
    server = create_server()
    open_project(server, mcp_project_dir)

    result = call(server, "pcb_sync", {"route": False, "actor": "agent:test"})

    assert result["ok"] is True, result
    assert result["data"]["journal_entry"]["command"]["type"] == "sync_pcb"
    entries = call(server, "journal_read", {"limit": 1})["data"]["entries"]
    assert entries[0]["command"]["type"] == "sync_pcb"
