from __future__ import annotations

import sqlite3
from pathlib import Path

import yaml
from pcbai_core.gen.blocks import expand_block
from pcbai_core.gen.pipeline import generate
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.project import open_project
from pcbai_core.models import FitStatus, LibraryType
from pcbai_core.parts import fit_bom
from pcbai_core.parts.fixture import FixturePartsProvider

ROOT = Path(__file__).parents[2]


def test_block_catalog_records_lcsc_library_type_and_evidence():
    missing: list[str] = []
    for path in sorted((ROOT / "blocks").glob("*/block.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for part in data.get("parts", []):
            if "MountingHole" in str(part.get("footprint", "")):
                continue
            label = f"{path.parent.name}:{part.get('role')}"
            if not part.get("lcsc"):
                missing.append(f"{label} lcsc")
            if not part.get("mpn"):
                missing.append(f"{label} mpn")
            if part.get("library_type") not in {"Basic", "Preferred", "Extended"}:
                missing.append(f"{label} library_type")
            evidence = part.get("evidence") or {}
            for key in ("provider", "fetched_at", "source_url"):
                if not evidence.get(key):
                    missing.append(f"{label} evidence.{key}")
    assert missing == []


def test_basic_first_default_led_and_hand_soldered_headers():
    led = expand_block("led_indicator", "led1", {})
    assert led.components[1].fields["LCSC"] == "C2286"
    assert led.components[1].value == "LED_red"

    header = expand_block("header_gpio", "hdr1", {"count": 6})
    assert header.components[0].dnp is True
    assert header.components[0].fields["LCSC"] == "C37208"

    assembled = expand_block("header_gpio", "hdr2", {"count": 6, "assemble": True})
    assert assembled.components[0].dnp is False


def test_dnp_header_is_marked_dnp_on_generated_pcb(tmp_path):
    spec_data = yaml.safe_load((ROOT / "examples" / "esp32s3-usbc-breakout" / "spec.yaml").read_text())
    result = generate(yaml.safe_dump(spec_data), tmp_path / "out", route=False)
    assert result.ok, result.errors

    pcb_text = next((tmp_path / "out").glob("*.kicad_pcb")).read_text(encoding="utf-8")
    assert "(attr through_hole dnp)" in pcb_text


def test_generated_esp32_example_has_at_most_three_extended_bom_lines(tmp_path):
    project_dir = ROOT / "examples" / "esp32s3-usbc-breakout"
    project = open_project(project_dir)
    fixture_db = tmp_path / "fixture-parts.sqlite"
    conn = sqlite3.connect(fixture_db)
    conn.executescript((ROOT / "tests" / "fixtures" / "parts" / "esp32s3-fixture-parts.sql").read_text(encoding="utf-8"))
    conn.close()
    provider = FixturePartsProvider(fixture_db)
    graph = build_design_graph(project)
    bom = fit_bom(graph, provider, boards=1, margin=0)
    assert bom
    assert all(line.fit.status in {FitStatus.fitted, FitStatus.dnp} for line in bom)
    extended = [line for line in bom if line.part and line.part.library_type == LibraryType.extended]
    assert len(extended) <= 3
    assert {line.part.lcsc for line in extended if line.part} == {"C2913201", "C5184243", "C99271"}


def test_esd_default_uses_preferred_srv05_4():
    block = expand_block("usbc_sink_5v", "usb1", {})
    esd = block.components[3]
    assert esd.fields["LCSC"] == "C7420376"
    assert esd.fields["MPN"] == "SRV05-4"
