"""Readable-schematic acceptance tests for generated projects."""

from __future__ import annotations

import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml
from pcbai_core.gen import expand_spec, generate, validate_spec
from pcbai_core.gen.schematic_quality import analyze_schematic
from pcbai_core.kicad.sexpr import first_child, parse_file

KICAD_CLI = shutil.which("kicad-cli")
integration = pytest.mark.skipif(KICAD_CLI is None, reason="kicad-cli not installed")
REPO = Path(__file__).parents[2]


def _generate(tmp_path: Path, example: str) -> Path:
    result = generate((REPO / "examples" / example / "spec.yaml").read_text(encoding="utf-8"), tmp_path / "out", route=False)
    assert result.ok, result.errors
    return next(Path(result.project_dir).glob("*.kicad_sch"))


def test_fast_test_schematic_quality(tmp_path: Path) -> None:
    report = analyze_schematic(_generate(tmp_path, "fast-test"))
    assert report.errors == []
    assert report.wires > 0
    assert report.global_labels == 0
    assert set(report.block_wire_counts) == {"usb", "reg", "led"}
    assert all(count > 0 for count in report.block_wire_counts.values())


def test_esp32_schematic_quality(tmp_path: Path) -> None:
    report = analyze_schematic(_generate(tmp_path, "esp32s3-usbc-breakout"))
    assert report.errors == []
    assert report.wires > 0
    assert report.labels > 0
    assert report.global_labels == 0
    expected = {"usb", "reg", "mcu", "hdr1", "hdr2", "pwrled", "userled", "boot", "reset", "i2c", "uart"}
    assert expected <= set(report.block_wire_counts)
    assert all(report.block_wire_counts[block] > 0 for block in expected)


def test_title_block_is_filled(tmp_path: Path) -> None:
    sch = _generate(tmp_path, "fast-test")
    root = parse_file(sch)[0]
    title_block = first_child(root, "title_block")
    assert title_block is not None
    values = {str(child[0]): str(child[1]) for child in title_block if isinstance(child, list) and len(child) > 1 and isinstance(child[0], str)}
    assert values["title"] == "fast-test"
    assert values["rev"] == "A"
    assert values["date"]
    comments = [str(child[2]) for child in title_block if isinstance(child, list) and len(child) > 2 and child[0] == "comment"]
    assert any("PCBai" in comment for comment in comments)


@integration
def test_generated_netlist_matches_expanded_design(tmp_path: Path) -> None:
    for example in ("fast-test", "esp32s3-usbc-breakout"):
        sch = _generate(tmp_path / example, example)
        xml_path = tmp_path / example / "netlist.xml"
        subprocess.run(
            [KICAD_CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(xml_path), str(sch)],
            check=True,
            capture_output=True,
            text=True,
        )
        spec, errors = validate_spec(yaml.safe_load((REPO / "examples" / example / "spec.yaml").read_text(encoding="utf-8")))
        assert errors == []
        assert spec is not None
        design = expand_spec(spec)
        root = ET.parse(xml_path).getroot()
        pin_to_net: dict[tuple[str, str], str] = {}
        for net in root.findall(".//net"):
            for node in net.findall("node"):
                pin_to_net[(node.get("ref"), node.get("pin"))] = net.get("name", "").lstrip("/")

        mismatches: list[str] = []
        exported_to_design: dict[str, set[str]] = {}
        for net, pins in design.nets.items():
            actual = []
            for pin in pins:
                if pin not in pin_to_net:
                    mismatches.append(f"{example} {net}: {pin[0]}.{pin[1]} missing from exported netlist")
                else:
                    exported = pin_to_net[pin]
                    actual.append(exported)
                    exported_to_design.setdefault(exported, set()).add(net)
            if len(set(actual)) > 1:
                mismatches.append(f"{example} {net}: split across exported nets {sorted(set(actual))}")
        for exported, design_nets in sorted(exported_to_design.items()):
            if len(design_nets) > 1:
                mismatches.append(f"{example} exported net {exported} merges design nets {sorted(design_nets)}")
        assert mismatches == []


def test_committed_examples_meet_schematic_quality() -> None:
    for example in ("fast-test", "esp32s3-usbc-breakout"):
        sch = next((REPO / "examples" / example).glob("*.kicad_sch"))
        report = analyze_schematic(sch)
        assert report.errors == [], f"{example}: {report.errors[:8]}"
        assert report.global_labels == 0
        assert report.wires > 0

@integration
def test_adjacent_header_power_pins_do_not_short(tmp_path: Path) -> None:
    spec_text = """spec_version: 1
board:
  name: hdrshort
  size_mm: [30, 20]
  layers: 2
  shape: rect
power:
  input: usbc_5v
  rails: [{name: 3V3, v: 3.3, i_max_a: 0.1, source: ldo}]
blocks:
- type: header_gpio
  id: h
  params:
    pins: [GND, IO1, 3V3]
connections: []
constraints: {fab: jlcpcb}
parts: {provider: fixture, database: fixture-parts.sqlite}
"""
    result = generate(spec_text, tmp_path / "hdrshort", route=False)
    assert result.ok, result.errors
    sch = next(Path(result.project_dir).glob("*.kicad_sch"))
    xml_path = tmp_path / "hdrshort-netlist.xml"
    subprocess.run(
        [KICAD_CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(xml_path), str(sch)],
        check=True,
        capture_output=True,
        text=True,
    )
    root = ET.parse(xml_path).getroot()
    pin_to_net = {
        (node.get("ref"), node.get("pin")): net.get("name", "").lstrip("/")
        for net in root.findall(".//net")
        for node in net.findall("node")
    }
    assert pin_to_net[("J1", "1")] == "GND"
    assert pin_to_net[("J1", "3")] == "+3V3"
