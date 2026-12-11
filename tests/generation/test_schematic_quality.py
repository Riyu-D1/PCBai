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
from pcbai_core.kicad.project import schematic_hierarchy_files, schematic_symbols
from pcbai_core.kicad.sexpr import children, first_child, parse_file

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

@integration
def test_large_design_uses_hierarchical_sheets(tmp_path: Path) -> None:
    count = 41
    spec = {
        "spec_version": 1,
        "board": {"name": "hiergpio", "size_mm": [100, 200], "layers": 2, "shape": "rect"},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "ldo"}]},
        "blocks": [
            {"type": "header_gpio", "id": f"h{i}", "params": {"pins": ["IO1", "IO2"]}}
            for i in range(count)
        ],
        "connections": [
            {"from": f"h{i}.IO1", "to": f"h{i + 1}.IO1"}
            for i in range(count - 1)
        ],
        "constraints": {"fab": "jlcpcb"},
        "parts": {"provider": "fixture", "database": "fixture-parts.sqlite"},
    }
    result = generate(yaml.safe_dump(spec, sort_keys=False), tmp_path / "hiergpio", route=False)
    assert result.ok, result.errors
    out = Path(result.project_dir)
    root_path = out / "hiergpio.kicad_sch"
    child_path = out / "hiergpio-h0.kicad_sch"
    assert root_path.exists()
    assert child_path.exists()
    assert len(list(out.glob("*.kicad_sch"))) == count + 1

    root = parse_file(root_path)[0]
    sheets = [node for node in root if isinstance(node, list) and node and node[0] == "sheet"]
    assert len(sheets) == count
    assert not [node for node in root if isinstance(node, list) and node and node[0] == "symbol"]

    child_report = analyze_schematic(child_path)
    assert child_report.errors == []
    assert child_report.labels == 1
    assert child_report.wires > 0

    hierarchy_files = schematic_hierarchy_files(root_path)
    assert len(hierarchy_files) == count + 1

    child_root = parse_file(child_path)[0]
    j1_instance_path = ""
    j1_symbol_uuid = ""
    for symbol in children(child_root, "symbol"):
        reference = next(
            (prop for prop in children(symbol, "property") if len(prop) > 2 and str(prop[1]) == "Reference" and str(prop[2]) == "J1"),
            None,
        )
        if reference is None:
            continue
        uuid_node = first_child(symbol, "uuid")
        instances = first_child(symbol, "instances")
        project = first_child(instances, "project") if instances is not None else None
        instance_path = first_child(project, "path") if project is not None else None
        if instance_path is not None and uuid_node is not None:
            j1_instance_path = str(instance_path[1])
            j1_symbol_uuid = str(uuid_node[1])
    assert j1_instance_path.count("/") == 2
    assert j1_symbol_uuid
    instance_segments = [segment for segment in j1_instance_path.split("/") if segment]
    expected_board_path = "/" + "/".join([*instance_segments[1:], j1_symbol_uuid])

    pcb_root = parse_file(out / "hiergpio.kicad_pcb")[0]
    j1_footprint = next(
        footprint
        for footprint in children(pcb_root, "footprint")
        if any(len(prop) > 2 and str(prop[1]) == "Reference" and str(prop[2]) == "J1" for prop in children(footprint, "property"))
    )
    footprint_path = first_child(j1_footprint, "path")
    footprint_sheetfile = first_child(j1_footprint, "sheetfile")
    footprint_sheetname = first_child(j1_footprint, "sheetname")
    assert footprint_path is not None and str(footprint_path[1]) == expected_board_path
    assert not str(footprint_path[1]).startswith("/" + instance_segments[0] + "/")
    assert footprint_sheetfile is not None and str(footprint_sheetfile[1]) == child_path.name
    assert footprint_sheetname is not None and str(footprint_sheetname[1]) == "/h0/"

    refs = {
        str(prop[2])
        for symbol in schematic_symbols(root_path)
        for prop in symbol
        if isinstance(prop, list) and len(prop) > 2 and prop[0] == "property" and prop[1] == "Reference"
    }
    assert {f"J{i}" for i in range(1, count + 1)} <= refs

    erc_path = tmp_path / "hiergpio-erc.json"
    subprocess.run(
        [KICAD_CLI, "sch", "erc", "--format", "json", "--severity-error", "--exit-code-violations", "--output", str(erc_path), str(root_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    xml_path = tmp_path / "hiergpio-netlist.xml"
    subprocess.run(
        [KICAD_CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(xml_path), str(root_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    xml_root = ET.parse(xml_path).getroot()
    signal = next(net for net in xml_root.findall(".//net") if net.get("name", "").lstrip("/") == "h0_IO1")
    refs = {node.get("ref") for node in signal.findall("node")}
    assert refs == {f"J{i}" for i in range(1, count + 1)}


def test_kicad_board_symbol_path_omits_root_sheet_and_includes_symbol_uuid() -> None:
    from pcbai_core.kicad.project import footprint_path_for_symbol

    assert footprint_path_for_symbol("/root-uuid", "symbol-uuid") == "/symbol-uuid"
    assert footprint_path_for_symbol("/root-uuid/sheet-uuid", "symbol-uuid") == "/sheet-uuid/symbol-uuid"
    assert footprint_path_for_symbol("/root-uuid/sheet-uuid/nested-uuid", "symbol-uuid") == "/sheet-uuid/nested-uuid/symbol-uuid"
