"""Tests for the generation slice: spec validation, expansion, schematic/PCB
generation, and the router bridge contract. kicad-cli tests are marked
integration and skipped when kicad-cli is unavailable.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from pcbai_core.commands import SetFieldCommand, SetSymbolPropertyCommand, apply_command
from pcbai_core.gen import (
    block_ports,
    expand_block,
    expand_spec,
    generate,
    validate_spec,
    validate_spec_text,
)
from pcbai_core.gen.pcb import Placement, embed_footprint, plan_placement
from pcbai_core.gen.pipeline import require_spec_board_connectivity
from pcbai_core.gen.symbols import load_footprint
from pcbai_core.models import DesignGraph, Net, Pin

KICAD_CLI = shutil.which("kicad-cli")
integration = pytest.mark.skipif(KICAD_CLI is None, reason="kicad-cli not installed")

REPO = Path(__file__).parents[2]


def base_spec(**overrides):
    spec = {
        "spec_version": 1,
        "board": {"name": "t", "size_mm": [40, 30], "layers": 2, "shape": "rect"},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.6, "source": "ldo"}]},
        "blocks": [
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "ldo_3v3", "id": "reg"},
            {"type": "led_indicator", "id": "led"},
        ],
        "connections": [
            {"from": "usb.VBUS", "to": "reg.VIN"},
            {"from": "led.a", "to": "reg.VOUT"},
            {"from": "led.k", "to": "usb.GND"},
        ],
    }
    spec.update(overrides)
    return spec


# ---------------------------------------------------------------------------
# spec validation


def test_route_project_rejects_spec_connectivity_mismatch(tmp_path: Path) -> None:
    from pcbai_core.gen.pipeline import route_project

    source = REPO / "examples" / "fast-test"
    target = tmp_path / "board"
    target.mkdir()
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        shutil.copyfile(source / f"fast-test.{suffix}", target / f"fast-test.{suffix}")
    shutil.copyfile(source / "pcbai.yaml", target / "pcbai.yaml")
    shutil.copyfile(source / "fp-lib-table", target / "fp-lib-table")
    sch = target / "fast-test.kicad_sch"
    sch.write_text(sch.read_text(encoding="utf-8").replace("usb_D+", "usb_WRONG"), encoding="utf-8")
    pcb = target / "fast-test.kicad_pcb"
    pcb.write_text(pcb.read_text(encoding="utf-8").replace("usb_D+", "usb_WRONG"), encoding="utf-8")
    pcb_before = pcb.read_bytes()

    with pytest.raises(ValueError, match="does not match the selected board connectivity"):
        route_project(target, router="freerouting")
    assert pcb.read_bytes() == pcb_before


class TestSpecValidation:
    def test_valid_spec_passes(self):
        spec, errors = validate_spec(base_spec())
        assert spec is not None
        assert errors == []

    def test_wrong_version_helpful_error(self):
        spec, errors = validate_spec(base_spec(spec_version=99))
        assert spec is None
        assert any("spec_version" in e and "99" in e for e in errors)

    def test_missing_board_name(self):
        bad = base_spec()
        del bad["board"]["name"]
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("board.name" in e for e in errors)

    def test_unknown_block_type_lists_valid(self):
        bad = base_spec(blocks=[{"type": "flux_capacitor", "id": "f"}])
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("flux_capacitor" in e and "usbc_sink_5v" in e for e in errors)

    def test_duplicate_block_ids_rejected(self):
        bad = base_spec(
            blocks=[
                {"type": "button", "id": "b"},
                {"type": "button", "id": "b"},
            ]
        )
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("duplicate" in e for e in errors)

    def test_non_mapping_block_params_return_field_diagnostic(self):
        bad = base_spec()
        bad["blocks"].append({"type": "mounting_holes", "id": "mh", "params": [1]})
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("blocks[3].params" in e and "mapping" in e for e in errors)

    def test_mounting_hole_invalid_diameter_fails_validation(self):
        bad = base_spec()
        bad["blocks"].append({"type": "mounting_holes", "id": "mh", "params": {"count": 4, "diameter_mm": 2.0}})
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("mounting_holes" in e and "3.2" in e for e in errors)

    def test_connection_to_unknown_block(self):
        bad = base_spec(
            connections=[{"from": "usb.VBUS", "to": "ghost.VIN"}]
        )
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("ghost" in e for e in errors)

    def test_connection_to_invalid_port_lists_valid_ports(self):
        bad = base_spec(
            connections=[{"from": "usb.NOPE", "to": "reg.VIN"}]
        )
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("NOPE" in e and "VBUS" in e for e in errors)

    def test_bad_rail_voltage(self):
        bad = base_spec()
        bad["power"]["rails"][0]["v"] = -3
        spec, errors = validate_spec(bad)
        assert spec is None
        assert any("power.rails[0].v" in e for e in errors)

    def test_invalid_yaml(self):
        spec, errors = validate_spec_text("{{{not yaml")
        assert spec is None
        assert errors

    def test_not_a_mapping(self):
        spec, errors = validate_spec([1, 2, 3])
        assert spec is None
        assert errors

    def test_example_specs_valid(self):
        for path in (REPO / "examples").glob("*/spec.yaml"):
            spec, errors = validate_spec(yaml.safe_load(path.read_text()))
            assert errors == [], f"{path}: {errors}"


# ---------------------------------------------------------------------------
# block expansion


class TestBlocks:
    @pytest.mark.parametrize(
        "btype",
        [
            "usbc_sink_5v",
            "ldo_3v3",
            "esp32s3_wroom1",
            "header_gpio",
            "led_indicator",
            "button",
            "i2c_pullups",
            "swd_uart_header",
            "mounting_holes",
            "buck_3v3",
            "lipo_charger_protect",
            "rp2040_core",
            "stm32g0_core",
            "rs485_transceiver",
            "can_transceiver",
            "opamp_audio_stage",
            "hbridge_driver",
            "relay_channel",
            "i2c_sensor_header",
            "qwiic_connector",
            "tvs_input_protection",
            "screw_terminal",
        ],
    )
    def test_every_block_expands(self, btype):
        params = {"pins": ["A", "B", "C", "D"]} if btype in ("header_gpio", "swd_uart_header") else {}
        exp = expand_block(btype, "x", params)
        assert exp.components, btype
        assert all(c.lib_id and c.footprint for c in exp.components)
        assert exp.ports or btype in {"mounting_holes", "screw_terminal"}, btype

    def test_block_ports_exposed(self):
        ports = block_ports("esp32s3_wroom1", {})
        assert {"3V3", "GND", "EN", "USB_D+", "IO0", "IO48"} <= ports

    def test_usbc_cc_pulldowns_present(self):
        exp = expand_block("usbc_sink_5v", "usb", {})
        values = [c.value for c in exp.components if c.prefix == "R"]
        assert values.count("5.1k") == 2

    def test_usbc_esd_pinout_uses_noncrossing_usblc6_channels(self):
        exp = expand_block("usbc_sink_5v", "usb", {})
        esd_conns = [c for c in exp.conns if c.component == 3]
        by_pin = {c.pin: c.endpoint for c in esd_conns}
        assert by_pin["1"] == ("net", "dm")
        assert by_pin["2"] == ("power", "GND")
        assert by_pin["3"] == ("net", "dp")
        assert by_pin["5"] == ("power", "+5V")

    def test_buck_uses_low_voltage_synchronous_regulator(self):
        exp = expand_block("buck_3v3", "buck", {})
        regulator = exp.components[0]
        assert regulator.value == "SY8088AAC"
        assert regulator.fields["LCSC"] == "C79313"
        assert [c.value for c in exp.components if c.prefix == "L"] == ["2.2uH"]
        assert not any(c.value == "SS34" for c in exp.components)
        conns = {(c.component, c.pin): c.endpoint for c in exp.conns}
        assert conns[(0, "4")] == ("port", "VIN")
        assert conns[(0, "2")] == ("power", "GND")
        assert conns[(0, "3")] == ("net", "sw")
        assert conns[(0, "5")] == ("net", "fb")
        assert "EN" not in exp.ports

    def test_lipo_protection_cell_and_output_negative_are_on_opposite_fet_sides(self):
        exp = expand_block("lipo_charger_protect", "chg", {})
        assert exp.ports["B-"] == [(2, "3")]
        assert exp.ports["OUT-"] == [(2, "6")]
        assert exp.ports["B-"] != exp.ports["OUT-"]
        conns = {(c.component, c.pin): c.endpoint for c in exp.conns}
        assert conns[(1, "6")] == ("net", "pack_minus")
        assert conns[(4, "2")] == ("net", "charger_gnd")
        assert conns[(5, "1")] == ("net", "bat_plus")
        assert conns[(5, "2")] == ("net", "vcc_sense")
        assert conns[(7, "2")] == ("net", "pack_minus")
        assert "cell-side pack negative" in exp.warnings[0]

    def test_audio_feedback_dc_reference_is_vref_not_ground(self):
        exp = expand_block("opamp_audio_stage", "audio", {})
        feedback_lower = next(c for c in exp.conns if c.component == 7 and c.pin == "2")
        assert feedback_lower.endpoint == ("net", "vref")

    def test_esp32_gpio_count(self):
        exp = expand_block("esp32s3_wroom1", "mcu", {})
        # module + 2 decoupling caps + EN pullup + EN cap
        assert len(exp.components) == 5

    def test_header_power_pins_tie_to_power_nets(self):
        exp = expand_block("header_gpio", "h", {"pins": ["GND", "IO1"]})
        power_conns = [c for c in exp.conns if c.endpoint[0] == "power"]
        assert any(c.endpoint == ("power", "GND") for c in power_conns)
        assert "IO1" in exp.ports

    def test_legacy_esd_channel_order_remains_reroutable(self):
        spec, errors = validate_spec(base_spec())
        assert errors == []
        assert spec is not None
        design = expand_spec(spec)
        esd = next(comp for comp in design.components if comp.lib_id == "pcbai:ESD_Array_4CH")
        pin1 = (esd.ref, "1")
        pin3 = (esd.ref, "3")
        nets: dict[str, Net] = {}
        for (ref, number), net_name in design.pin_net.items():
            actual_name = net_name
            if (ref, number) == pin1:
                actual_name = design.pin_net[pin3]
            elif (ref, number) == pin3:
                actual_name = design.pin_net[pin1]
            net = nets.setdefault(actual_name, Net(name=actual_name))
            net.pins.append(Pin(component_ref=ref, number=number, net=actual_name))

        require_spec_board_connectivity(design, DesignGraph(nets=nets))

        nets[design.pin_net[pin1]].pins = [pin for pin in nets[design.pin_net[pin1]].pins if pin.component_ref != "J1"]
        with pytest.raises(ValueError, match="does not match the selected board connectivity"):
            require_spec_board_connectivity(design, DesignGraph(nets=nets))


# ---------------------------------------------------------------------------
# expansion / net resolution


class TestExpansion:
    def test_power_merging(self):
        spec, _ = validate_spec(base_spec())
        design = expand_spec(spec)
        assert "GND" in design.power_nets
        assert "+5V" in design.power_nets
        assert "+3V3" in design.power_nets
        # LED cathode tied to GND through the spec connection
        gnd_refs = {r for r, _ in design.nets["GND"]}
        assert any(r.startswith("D") for r in gnd_refs)

    def test_vbus_merges_into_plus5v(self):
        spec, _ = validate_spec(base_spec())
        design = expand_spec(spec)
        refs = {r for r, _ in design.nets["+5V"]}
        assert any(r.startswith("J") for r in refs)  # usb connector
        assert any(r.startswith("U") for r in refs)  # ldo vin

    def test_deterministic(self):
        spec, _ = validate_spec(base_spec())
        a = expand_spec(spec)
        b = expand_spec(spec)
        assert {k: sorted(v) for k, v in a.nets.items()} == {k: sorted(v) for k, v in b.nets.items()}
        assert [c.ref for c in a.components] == [c.ref for c in b.components]

    def test_refs_unique(self):
        spec, _ = validate_spec(base_spec())
        design = expand_spec(spec)
        refs = [c.ref for c in design.components]
        assert len(refs) == len(set(refs))


# ---------------------------------------------------------------------------
# generation pipeline


class TestEsp32Block:
    def test_n8r8_psram_pins_are_not_exposed_as_gpio(self):
        expansion = expand_block("esp32s3_wroom1", "mcu", {})
        for pin in ("IO35", "IO36", "IO37"):
            assert pin not in expansion.ports


def test_mounting_holes_reject_unsupported_diameter():
    with pytest.raises(ValueError, match="3.2"):
        expand_block("mounting_holes", "mh", {"diameter_mm": 2.0})
    expansion = expand_block("mounting_holes", "mh", {"diameter_mm": 3.2})
    assert len(expansion.components) == 4


class TestPipeline:
    def test_generate_fast_test(self, tmp_path):
        spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
        result = generate(spec_text, tmp_path / "out", route=True)
        assert result.ok, result.errors
        for f in result.files:
            assert Path(f).exists()
        # router unavailable in most environments: honest report either way
        if result.router and not result.router.ok:
            assert result.unrouted_nets
            assert "ratsnest" in result.router.message or "unrouted" in result.router.message


    def test_generate_writes_effective_spec_yaml(self, tmp_path):
        spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
        result = generate(spec_text, tmp_path / "out", route=False)
        assert result.ok, result.errors
        written = tmp_path / "out" / "spec.yaml"
        assert str(written) in result.files
        assert written.read_text() == spec_text

    def test_generate_refuses_to_replace_different_spec_without_overwrite(self, tmp_path):
        spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
        out = tmp_path / "out"
        out.mkdir()
        existing = out / "spec.yaml"
        existing.write_text("spec_version: 1\n# user-edited source\n")
        result = generate(spec_text, out, route=False, overwrite=False)
        assert not result.ok
        assert "spec.yaml" in result.errors[0]
        assert existing.read_text() == "spec_version: 1\n# user-edited source\n"

    def test_generate_never_writes_through_spec_symlink(self, tmp_path):
        spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
        shared = tmp_path / "shared-spec.yaml"
        shared.write_text("shared outside data\n")
        out = tmp_path / "out"
        out.mkdir()
        link = out / "spec.yaml"
        link.symlink_to(shared)
        result = generate(spec_text, out, route=False, overwrite=True)
        assert result.ok, result.errors
        assert shared.read_text() == "shared outside data\n"
        assert not link.is_symlink()
        assert link.read_text() == spec_text

    def test_spec_board_name_cannot_escape_output_directory(self, tmp_path):
        spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
        spec_text = spec_text.replace("name: fast-test", "name: ../escape")
        result = generate(spec_text, tmp_path / "out", route=False)
        assert not result.ok
        assert "plain file-name stem" in result.errors[0]
        assert not (tmp_path / "escape.kicad_sch").exists()
        assert not (tmp_path / "out").exists()

    def test_generate_invalid_spec_reports_errors(self, tmp_path):
        result = generate("spec_version: 99\n", tmp_path / "out")
        assert not result.ok
        assert result.errors

    def test_embedded_footprint_zone_uses_absolute_board_coordinates(self):
        fp = load_footprint("ESP32-S3-WROOM-1")
        assert len(fp.keepouts) == 1
        node = embed_footprint(
            "U1",
            "ESP32-S3-WROOM-1",
            "pcbai:ESP32-S3-WROOM-1",
            Placement("U1", 50, 40, 0),
            {},
            "",
            "",
        )
        zone = next(c for c in node if isinstance(c, list) and c and c[0] == "zone")
        points = []

        def walk(item):
            for child in item:
                if isinstance(child, list):
                    if child and child[0] == "xy":
                        points.append((child[1], child[2]))
                    else:
                        walk(child)

        walk(zone)
        # KiCad-written boards store footprint-embedded zones in absolute board
        # coordinates. The footprint bbox centre is (0, -7.15), so placing the
        # bbox centre at (50, 40) puts the footprint origin at (50, 47.15).
        assert points == [("26", "40.4"), ("74", "40.4"), ("74", "19.4"), ("26", "19.4")]

    def test_generated_pcb_net_names_in_pads(self, tmp_path):
        from pcbai_core.kicad.sexpr import children, first_child, parse_file

        spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
        result = generate(spec_text, tmp_path / "out", route=False)
        pcb_file = list(Path(result.project_dir).glob("*.kicad_pcb"))[0]
        root = parse_file(pcb_file)[0]
        nets = set()
        for fp in children(root, "footprint"):
            for pad in children(fp, "pad"):
                net = first_child(pad, "net")
                if net is not None and len(net) > 1:
                    nets.add(str(net[1]))
        assert "GND" in nets

    def test_generated_flat_pcb_paths_use_symbol_uuids_without_root_sheet(self, tmp_path):
        from pcbai_core.kicad.project import footprint_reference, property_value
        from pcbai_core.kicad.sexpr import children, first_child, parse_file

        spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
        result = generate(spec_text, tmp_path / "out", route=False)
        project_dir = Path(result.project_dir)
        schematic_root = parse_file(next(project_dir.glob("*.kicad_sch")))[0]
        symbol_uuids = {}
        for symbol in children(schematic_root, "symbol"):
            ref = property_value(symbol, "Reference")
            uuid_node = first_child(symbol, "uuid")
            if ref and uuid_node is not None and len(uuid_node) > 1:
                symbol_uuids[ref] = str(uuid_node[1])

        pcb_root = parse_file(next(project_dir.glob("*.kicad_pcb")))[0]
        checked = 0
        for footprint in children(pcb_root, "footprint"):
            ref = footprint_reference(footprint)
            if ref not in symbol_uuids:
                continue
            path_node = first_child(footprint, "path")
            assert path_node is not None and str(path_node[1]) == "/" + symbol_uuids[ref]
            checked += 1
        assert checked > 0


# ---------------------------------------------------------------------------
# kicad-cli integration


@integration
class TestKiCadAcceptance:
    def _generate(self, tmp_path, spec_file="fast-test"):
        spec_text = (REPO / "examples" / spec_file / "spec.yaml").read_text()
        return generate(spec_text, tmp_path / "out", route=False)

    def test_fast_test_erc_zero_errors(self, tmp_path):
        result = self._generate(tmp_path)
        sch = next(Path(result.project_dir).glob("*.kicad_sch"))
        erc_out = tmp_path / "erc.json"
        proc = subprocess.run(
            [KICAD_CLI, "sch", "erc", "--severity-error", "--format", "json",
             "--exit-code-violations", "--output", str(erc_out), str(sch)],
            capture_output=True, text=True,
        )
        assert erc_out.exists(), f"schematic failed to load: {proc.stdout} {proc.stderr}"
        report = json.loads(erc_out.read_text())
        violations = [
            v for sheet in report.get("sheets", []) for v in sheet.get("violations", [])
            if v.get("severity") == "error"
        ]
        assert violations == [], f"ERC errors: {[v['description'] for v in violations][:5]}"

    def test_esp32_example_erc_zero_errors(self, tmp_path):
        result = self._generate(tmp_path, "esp32s3-usbc-breakout")
        sch = next(Path(result.project_dir).glob("*.kicad_sch"))
        erc_out = tmp_path / "erc.json"
        subprocess.run(
            [KICAD_CLI, "sch", "erc", "--severity-error", "--format", "json",
             "--output", str(erc_out), str(sch)],
            capture_output=True, text=True,
        )
        report = json.loads(erc_out.read_text())
        violations = [
            v for sheet in report.get("sheets", []) for v in sheet.get("violations", [])
            if v.get("severity") == "error"
        ]
        assert violations == [], f"ERC errors: {[v['description'] for v in violations][:5]}"

    def test_pcb_loads_and_drc_runs(self, tmp_path):
        result = self._generate(tmp_path)
        pcb = next(Path(result.project_dir).glob("*.kicad_pcb"))
        drc_out = tmp_path / "drc.json"
        proc = subprocess.run(
            [KICAD_CLI, "pcb", "drc", "--format", "json", "--output", str(drc_out), str(pcb)],
            capture_output=True, text=True,
        )
        assert drc_out.exists(), f"board failed to load: {proc.stdout} {proc.stderr}"
        report = json.loads(drc_out.read_text())
        # unrouted generation honestly reports unconnected pads; zero here
        # would mean fake routing, which is worse.
        assert len(report.get("unconnected_items", [])) > 0

    def test_committed_examples_erc_clean(self):
        """The committed example projects pass ERC with zero errors."""
        for ex in ("fast-test", "esp32s3-usbc-breakout"):
            sch = next((REPO / "examples" / ex).glob("*.kicad_sch"))
            erc_out = Path(f"/tmp/erc-test-{ex}.json")
            erc_out.unlink(missing_ok=True)
            subprocess.run(
                [KICAD_CLI, "sch", "erc", "--severity-error", "--format", "json",
                 "--output", str(erc_out), str(sch)],
                capture_output=True, text=True,
            )
            assert erc_out.exists(), f"{ex} schematic failed to load"
            report = json.loads(erc_out.read_text())
            violations = [
                v for sheet in report.get("sheets", []) for v in sheet.get("violations", [])
                if v.get("severity") == "error"
            ]
            assert violations == [], f"{ex} ERC errors: {[v['description'] for v in violations][:5]}"


# ---------------------------------------------------------------------------
# router bridge contract


class TestRouterBridge:
    def test_bridge_degrades_gracefully_without_node(self):
        from pcbai_core.gen.router_bridge import run_router

        spec, _ = validate_spec(base_spec())
        design = expand_spec(spec)
        placements = {}
        result = run_router(design, placements, 40, 30).result
        # either node exists and something routed, or honest degradation
        if not result.ok:
            assert result.unrouted_nets
            assert result.message

    def test_bridge_never_reports_fake_success(self):
        from pcbai_core.gen.router_bridge import bridge_available, run_router

        spec, _ = validate_spec(base_spec())
        design = expand_spec(spec)
        outcome = run_router(design, {}, 40, 30)
        available, _ = bridge_available()
        if not available:
            assert not outcome.result.ok
            assert sorted(design.nets.keys()) == outcome.result.unrouted_nets


@integration
class TestBlocksStandalone:
    """Each block type generates ERC-clean in isolation (plus power blocks
    where needed to drive the rails)."""

    @pytest.mark.parametrize(
        "btype,params,extra",
        [
            ("usbc_sink_5v", {}, []),
            ("ldo_3v3", {}, []),
            ("esp32s3_wroom1", {}, []),
            ("header_gpio", {"pins": ["IO1", "IO2", "IO3", "IO4"]}, []),
            ("led_indicator", {}, []),
            ("button", {}, []),
            ("i2c_pullups", {}, []),
            ("swd_uart_header", {}, []),
            ("mounting_holes", {"count": 4}, []),
        ],
    )
    def test_block_erc_standalone(self, tmp_path, btype, params, extra):
        blocks = [
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "ldo_3v3", "id": "reg"},
        ]
        if btype not in ("usbc_sink_5v", "ldo_3v3"):
            blocks.append({"type": btype, "id": "dut", "params": params})
        else:
            blocks = [{"type": btype, "id": "dut", "params": params}] if btype == "usbc_sink_5v" else [
                {"type": "usbc_sink_5v", "id": "usb"},
                {"type": btype, "id": "reg" if btype == "ldo_3v3" else "dut", "params": params},
            ]
        spec = {
            "spec_version": 1,
            "board": {"name": "t", "size_mm": "auto", "layers": 2},
            "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.5, "source": "ldo"}]},
            "blocks": blocks,
            # VIN of the LDO must be driven or ERC (correctly) complains
            "connections": [{"from": "usb.VBUS", "to": "reg.VIN"}]
            if any(b["type"] == "ldo_3v3" for b in blocks) and any(b["type"] == "usbc_sink_5v" for b in blocks)
            else [],
        }
        import yaml as _yaml

        result = generate(_yaml.safe_dump(spec), tmp_path / "out", route=False)
        assert result.ok, result.errors
        sch = next(Path(result.project_dir).glob("*.kicad_sch"))
        erc_out = tmp_path / "erc.json"
        subprocess.run(
            [KICAD_CLI, "sch", "erc", "--severity-error", "--format", "json",
             "--output", str(erc_out), str(sch)],
            capture_output=True, text=True,
        )
        report = json.loads(erc_out.read_text())
        violations = [
            v for sheet in report.get("sheets", []) for v in sheet.get("violations", [])
            if v.get("severity") == "error"
        ]
        assert violations == [], f"{btype} ERC errors: {[v['description'] for v in violations][:4]}"


def test_bottom_edge_group_centres_when_it_exactly_fits_a_small_board():
    spec = base_spec(
        board={"name": "bottom-row", "size_mm": [30, 20], "layers": 2, "shape": "rect"},
        blocks=[
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "button", "id": "boot", "params": {"function": "boot"}},
            {"type": "button", "id": "reset", "params": {"function": "reset"}},
        ],
        connections=[],
    )
    validated, errors = validate_spec(spec)
    assert errors == []
    design = expand_spec(validated)
    placements = plan_placement(design, 30, 20)
    for comp in design.components:
        if comp.placement != "edge_bottom":
            continue
        fp = load_footprint(comp.footprint)
        placement = placements[comp.ref]
        width = fp.height_mm if int(placement.rotation) % 180 else fp.width_mm
        assert placement.x - width / 2 >= 0
        assert placement.x + width / 2 <= 30


def test_rotated_pads_use_rotated_bbox_dimensions():
    fp = load_footprint("ESP32-S3-WROOM-1")
    pad16 = next(p for p in fp.pads if p.number == "16")
    assert pad16.rotation == pytest.approx(270.0)
    # The local pad is 1.5 × 0.9 mm; rotated 270 degrees it is 0.9 mm wide
    # horizontally and 1.5 mm tall. This matters for autorouter obstacles.
    assert pad16.width == pytest.approx(1.5)
    assert pad16.height == pytest.approx(0.9)


def test_mounting_hole_courtyard_is_centered_on_the_drill():
    fp = load_footprint("MountingHole_3.2mm_M3")
    assert fp.center_x == pytest.approx(0.0)
    assert fp.center_y == pytest.approx(0.0)
    assert fp.width_mm == pytest.approx(6.9)
    assert fp.height_mm == pytest.approx(6.9)


def test_bottom_edge_row_shifts_to_avoid_corner_mounting_holes():
    spec = base_spec(
        board={
            "name": "bottom-row-holes",
            "size_mm": [33, 25],
            "layers": 2,
            "shape": "rect",
            "mounting_holes": {"count": 4, "diameter_mm": 3.2},
        },
        blocks=[
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "button", "id": "boot", "params": {"function": "boot"}},
            {"type": "button", "id": "reset", "params": {"function": "reset"}},
            {"type": "mounting_holes", "id": "mh", "params": {"count": 4, "diameter_mm": 3.2}},
        ],
        connections=[],
    )
    validated, errors = validate_spec(spec)
    assert errors == []
    design = expand_spec(validated)
    placements = plan_placement(design, 33, 25)

    def comp_box(ref):
        comp = next(c for c in design.components if c.ref == ref)
        fp = load_footprint(comp.footprint)
        placement = placements[ref]
        w = fp.height_mm if int(placement.rotation) % 180 else fp.width_mm
        h = fp.width_mm if int(placement.rotation) % 180 else fp.height_mm
        return (placement.x - w / 2, placement.y - h / 2, placement.x + w / 2, placement.y + h / 2)

    def overlap(a, b):
        return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]

    holes = [c.ref for c in design.components if c.prefix == "H"]
    edges = [c.ref for c in design.components if c.placement == "edge_bottom"]
    assert holes and edges
    for hole in holes:
        for edge in edges:
            assert not overlap(comp_box(hole), comp_box(edge)), (hole, edge, comp_box(hole), comp_box(edge))


def test_kicad_rotation_moves_positive_x_toward_negative_y():
    from pcbai_core.gen.symbols import rotate_kicad_point

    x, y = rotate_kicad_point(1.0, 0.0, 90.0)
    assert x == pytest.approx(0.0, abs=1e-9)
    assert y == pytest.approx(-1.0, abs=1e-9)


def test_router_bridge_path_is_the_workspace_package():
    from pcbai_core.gen.router_bridge import bridge_dir

    root = bridge_dir()
    assert root.name == "router-bridge"
    assert (root / "package.json").exists()
    assert (root / "index.js").exists()


def test_generate_refuses_to_overwrite_existing_project_without_explicit_opt_in(tmp_path):
    spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text()
    out = tmp_path / "out"
    first = generate(spec_text, out, route=False)
    assert first.ok
    marker = out / "fast-test.kicad_pcb"
    marker.write_text("manual edit that must not be lost", encoding="utf-8")

    second = generate(spec_text, out, route=False)
    assert not second.ok
    assert "refusing to overwrite" in second.errors[0]
    assert marker.read_text(encoding="utf-8") == "manual edit that must not be lost"

    third = generate(spec_text, out, route=False, overwrite=True)
    assert third.ok
    assert "manual edit" not in marker.read_text(encoding="utf-8")


class TestTraceWriteback:
    def test_apply_traces_segments_load_in_pcbnew(self, tmp_path):
        from pcbai_core.gen.pcb import apply_traces
        from pcbai_core.kicad.sexpr import parse_file, write_file

        result = generate(yaml.safe_dump(base_spec()), tmp_path / "out", route=False)
        assert result.ok
        pcb_path = next(Path(result.project_dir).glob("*.kicad_pcb"))
        nodes = parse_file(pcb_path)
        pcb = nodes[0]
        added = apply_traces(pcb, [
            {"net": "+5V", "points": [[1.0, 1.0], [5.0, 1.0], [5.0, 4.0]], "width_mm": 0.3, "layer": "F.Cu"},
            {"net": "", "points": [[0, 0], [1, 1]]},  # malformed: dropped
            {"net": "+3V3", "points": [[2.0, 2.0]]},  # single point: dropped
        ])
        assert added == 2
        write_file(pcb_path, nodes)
        text = pcb_path.read_text()
        assert "(segment" in text and '(net "+5V")' in text
        try:
            import pcbnew
        except ImportError:
            return
        board = pcbnew.LoadBoard(str(pcb_path))
        segs = [t for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"]
        assert len(segs) >= 2


def test_route_input_models_unconnected_and_rotated_pads_as_obstacles(tmp_path):
    from pcbai_core.gen.pcb import plan_placement
    from pcbai_core.gen.router_bridge import build_route_input

    spec, errors = validate_spec(base_spec())
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)
    placements = plan_placement(design, 40, 30)
    route_input = build_route_input(design, placements, 40, 30)
    pads = route_input["pads"]
    assert any(str(pad["net"]).startswith("__unconnected_") for pad in pads)
    assert route_input["clearance_mm"] == pytest.approx(0.2)
    assert route_input["hole_clearance_mm"] == pytest.approx(0.2)


def test_route_input_includes_footprint_keepout_obstacles(tmp_path):
    from pcbai_core.gen.router_bridge import build_route_input

    spec_data = base_spec()
    spec_data["blocks"].append({"type": "esp32s3_wroom1", "id": "mcu"})
    spec, errors = validate_spec(spec_data)
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)
    placements = plan_placement(design, 90, 70)
    route_input = build_route_input(design, placements, 90, 70)
    keepouts = route_input["keepouts"]
    assert len(keepouts) == 1
    assert keepouts[0]["width"] == pytest.approx(48.0)
    assert keepouts[0]["height"] == pytest.approx(21.0)
    assert keepouts[0]["rotation"] == pytest.approx(0.0)
    assert keepouts[0]["layers"] == ("F.Cu", "B.Cu")

    rotated = {ref: Placement(p.ref, p.x, p.y, 45.0 if ref == "U3" else p.rotation, p.side) for ref, p in placements.items()}
    rotated_keepout = build_route_input(design, rotated, 90, 70)["keepouts"][0]
    assert rotated_keepout["width"] == pytest.approx(48.0)
    assert rotated_keepout["height"] == pytest.approx(21.0)
    assert rotated_keepout["rotation"] == pytest.approx(-45.0)


def test_bottom_side_keepout_matches_kicad_flip_oracle() -> None:
    from pcbai_core.gen.router_bridge import build_route_input

    spec_data = base_spec()
    spec_data["blocks"] = [{"type": "esp32s3_wroom1", "id": "mcu"}]
    spec_data["connections"] = []
    spec, errors = validate_spec(spec_data)
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)
    # Direct KiCad 10.0.8 oracle: flipping U3 at origin (45, 42.15) and
    # rotation 180 keeps its bbox centre at (45, 35.0) and its antenna
    # keepout centre at (45, 24.9).
    placement = {"U1": Placement("U1", 45.0, 35.0, 180.0, "Bottom")}
    keepout = build_route_input(design, placement, 90, 70)["keepouts"][0]
    assert keepout["x"] == pytest.approx(45.0)
    assert keepout["y"] == pytest.approx(24.9)
    assert abs(float(keepout["rotation"])) == pytest.approx(180.0)

    angled = {"U1": Placement("U1", 45.0, 35.0, 45.0, "Bottom")}
    angled_keepout = build_route_input(design, angled, 90, 70)["keepouts"][0]
    assert angled_keepout["rotation"] == pytest.approx(-45.0)


def test_generated_project_contains_self_contained_libraries(tmp_path):
    result = generate(yaml.safe_dump(base_spec()), tmp_path / "out", route=False)
    assert result.ok
    out = Path(result.project_dir)
    assert (out / "pcbai.kicad_sym").exists()
    assert (out / "sym-lib-table").exists()
    assert (out / "fp-lib-table").exists()
    assert (out / "pcbai.pretty" / "R_0603_1608Metric.kicad_mod").exists()
    pcb_text = next(out.glob("*.kicad_pcb")).read_text(encoding="utf-8")
    assert '(footprint "pcbai:R_0603_1608Metric"' in pcb_text
    assert '(island_removal_mode 0)' in pcb_text
    assert '(connect_pads yes' in pcb_text


def test_generated_example_pinmap_uses_real_mcu_ref_and_pin_names():
    from pcbai_core.firmware.pinmap import build_pinmap, infer_mcu_ref
    from pcbai_core.graph.build import build_design_graph
    from pcbai_core.kicad.project import open_project

    project = open_project(Path("examples/esp32s3-usbc-breakout"))
    graph = build_design_graph(project)
    rows = build_pinmap(graph)
    assert infer_mcu_ref(graph) == "U3"
    by_net = {row["net"]: row for row in rows}
    assert by_net["hdr2_IO8"]["pin"] == "12"
    assert by_net["hdr2_IO8"]["pin_name"] == "IO8"
    assert by_net["hdr2_IO9"]["pin_name"] == "IO9"
    assert by_net["mcu_USB_D+"]["pin_name"] == "USB_D+"
    psram_rows = [row for row in rows if row["pin_name"] in {"IO35", "IO36", "IO37"}]
    assert psram_rows
    assert all(row["net"].startswith("unconnected-") for row in psram_rows)


def test_expanded_parts_fit_excludes_mounting_holes(tmp_path) -> None:
    from pcbai_core.gen.expand import expand_spec
    from pcbai_core.gen.parts_fit import parts_fit_for_expanded_design
    from pcbai_core.gen.spec import validate_spec
    from pcbai_core.parts import FixturePartsProvider, initialize_fixture_db

    spec, errors = validate_spec({
        "spec_version": 1,
        "board": {"name": "holes", "size_mm": [20, 20], "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "ldo"}]},
        "blocks": [{"type": "usbc_sink_5v", "id": "usb"}, {"type": "ldo_3v3", "id": "reg"}, {"type": "mounting_holes", "id": "holes"}],
        "connections": [{"from": "usb.VBUS", "to": "reg.VIN"}],
    })
    assert not errors and spec is not None
    db = tmp_path / "empty.sqlite"
    initialize_fixture_db(db, [])
    rows = parts_fit_for_expanded_design(expand_spec(spec), FixturePartsProvider(db))
    assert rows
    assert all(not ref.startswith("H") for row in rows for ref in row["refs"])


def test_too_dense_board_fails_instead_of_placing_parts_in_keepout(tmp_path):
    from pcbai_core.gen.pipeline import generate

    spec_text = (REPO / "examples" / "esp32s3-usbc-breakout" / "spec.yaml").read_text(encoding="utf-8")
    spec_text = spec_text.replace("  - 90\n  - 70", "  - 90\n  - 58")
    result = generate(spec_text, tmp_path / "out", route=False)
    assert not result.ok
    assert any("without overlapping another footprint or keepout" in error for error in result.errors)
    assert not list((tmp_path / "out").glob("*.kicad_pcb"))


def test_hierarchical_child_sheets_are_not_overwritten(tmp_path: Path):
    count = 41
    spec = {
        "spec_version": 1,
        "board": {"name": "hiergpio", "size_mm": [100, 200], "layers": 2, "shape": "rect"},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "ldo"}]},
        "blocks": [
            {"type": "header_gpio", "id": f"h{i}", "params": {"pins": ["IO1", "IO2"]}}
            for i in range(count)
        ],
        "connections": [],
        "constraints": {"fab": "jlcpcb"},
        "parts": {"provider": "fixture", "database": "fixture-parts.sqlite"},
    }
    out = tmp_path / "hiergpio"
    out.mkdir()
    child = out / "hiergpio-h0.kicad_sch"
    child.write_text("sentinel\n", encoding="utf-8")
    result = generate(yaml.safe_dump(spec, sort_keys=False), out, route=False)
    assert not result.ok
    assert "hiergpio-h0.kicad_sch" in ";".join(result.errors)
    assert child.read_text(encoding="utf-8") == "sentinel\n"



def test_component_property_commands_write_generated_child_sheets(tmp_path: Path):
    count = 41
    spec = {
        "spec_version": 1,
        "board": {"name": "hiergpio", "size_mm": [100, 200], "layers": 2, "shape": "rect"},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "ldo"}]},
        "blocks": [
            {"type": "header_gpio", "id": f"h{i}", "params": {"pins": ["IO1", "IO2"]}}
            for i in range(count)
        ],
        "connections": [],
        "constraints": {"fab": "jlcpcb"},
        "parts": {"provider": "fixture", "database": "fixture-parts.sqlite"},
    }
    out = tmp_path / "hiergpio"
    result = generate(yaml.safe_dump(spec, sort_keys=False), out, route=False)
    assert result.ok
    child = out / "hiergpio-h0.kicad_sch"

    apply_command(out, SetSymbolPropertyCommand("J1", "MPN", "child-part"))
    assert "child-part" in child.read_text(encoding="utf-8")
    assert "child-part" not in (out / "hiergpio.kicad_sch").read_text(encoding="utf-8")

    apply_command(out, SetFieldCommand("J1", "LCSC", "C000000"))
    assert "C000000" in child.read_text(encoding="utf-8")


def test_route_project_offsets_stitching_vias_for_shifted_board_origin(tmp_path, monkeypatch):
    import types

    import pcbai_core.gen.pipeline as pipeline
    from pcbai_core.kicad.sexpr import child_value, children, first_child, parse_file, write_file
    from pcbai_core.models import RouterResult

    spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text(encoding="utf-8")
    generated = generate(spec_text, tmp_path / "out", route=False)
    assert generated.ok, generated.errors
    pcb_path = tmp_path / "out" / "fast-test.kicad_pcb"
    parsed = parse_file(pcb_path)
    for node in children(parsed[0], "gr_rect") + children(parsed[0], "gr_line"):
        if child_value(node, "layer") != "Edge.Cuts":
            continue
        for endpoint_name in ("start", "end"):
            endpoint = first_child(node, endpoint_name)
            if endpoint and len(endpoint) >= 3:
                endpoint[1] = str(float(str(endpoint[1])) + 10.0)
                endpoint[2] = str(float(str(endpoint[2])) + 20.0)
    write_file(pcb_path, parsed)

    outcome = types.SimpleNamespace(result=RouterResult(ok=True, router="tscircuit"), traces=[], vias=[])
    monkeypatch.setattr(pipeline, "run_router", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(pipeline, "refill_zones", lambda path: (True, "copper zones refilled"))

    result = pipeline.route_project(tmp_path / "out", router="tscircuit")
    assert result["ok"] is True
    routed = parse_file(pcb_path)
    vias = []
    for via in children(routed[0], "via"):
        at = first_child(via, "at")
        if at and len(at) >= 3:
            vias.append((float(str(at[1])), float(str(at[2]))))
    assert vias
    assert all(x >= 10.0 and y >= 20.0 for x, y in vias)

# ---------------------------------------------------------------------------
# run-2 expanded block library and project-local blocks


def test_four_layer_spec_generates_four_copper_layer_board(tmp_path: Path) -> None:
    from pcbai_core.kicad.sexpr import child_value, children, first_child, parse_file

    spec = base_spec()
    spec["board"]["layers"] = 4
    spec["board"]["stackup_preset"] = "jlcpcb_4layer"
    result = generate(yaml.safe_dump(spec, sort_keys=False), tmp_path / "four-layer", route=False)
    assert result.ok, result.errors

    parsed = parse_file(tmp_path / "four-layer" / "t.kicad_pcb")
    layers = first_child(parsed[0], "layers")
    copper = [(str(node[0]), str(node[1])) for node in layers[1:] if str(node[1]).endswith(".Cu")]
    assert copper == [("0", "F.Cu"), ("4", "In1.Cu"), ("6", "In2.Cu"), ("2", "B.Cu")]
    zone_layers = {child_value(zone, "layer") for zone in children(parsed[0], "zone")}
    assert {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"} <= zone_layers
    try:
        import pcbnew
    except ImportError:
        return
    board = pcbnew.LoadBoard(str(tmp_path / "four-layer" / "t.kicad_pcb"))
    assert board.GetCopperLayerCount() == 4


def test_four_layer_rf_keepout_covers_inner_copper(tmp_path: Path) -> None:
    from pcbai_core.kicad.sexpr import children, first_child, parse_file

    spec = base_spec()
    spec["board"]["size_mm"] = [90, 70]
    spec["board"]["layers"] = 4
    spec["blocks"].append({"type": "esp32s3_wroom1", "id": "mcu"})
    result = generate(yaml.safe_dump(spec, sort_keys=False), tmp_path / "four-layer-rf", route=False)
    assert result.ok, result.errors

    parsed = parse_file(tmp_path / "four-layer-rf" / "t.kicad_pcb")
    rf_zones = []
    for footprint in children(parsed[0], "footprint"):
        if "ESP32-S3-WROOM-1" not in str(footprint[1]):
            continue
        for zone in children(footprint, "zone"):
            keepout = first_child(zone, "keepout")
            if keepout and any(isinstance(item, list) and item[:2] == ["copperpour", "not_allowed"] for item in keepout[1:]):
                rf_zones.append(zone)
    assert rf_zones
    for zone in rf_zones:
        layers_node = first_child(zone, "layers")
        assert layers_node is not None
        assert {str(layer) for layer in layers_node[1:]} == {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}

    library = parse_file(tmp_path / "four-layer-rf" / "pcbai.pretty" / "ESP32-S3-WROOM-1.kicad_mod")
    library_zones = [
        zone
        for zone in children(library[0], "zone")
        if first_child(zone, "keepout") is not None
    ]
    assert library_zones
    for zone in library_zones:
        layers_node = first_child(zone, "layers")
        assert layers_node is not None
        assert {str(layer) for layer in layers_node[1:]} == {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}

    if KICAD_CLI:
        report_path = tmp_path / "four-layer-rf" / "drc.json"
        subprocess.run(
            [KICAD_CLI, "pcb", "drc", "--format", "json", "--output", str(report_path), "t.kicad_pcb"],
            cwd=tmp_path / "four-layer-rf",
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert not any(violation.get("type") == "lib_footprint_mismatch" for violation in report.get("violations", []))
    try:
        import pcbnew
    except ImportError:
        return
    board = pcbnew.LoadBoard(str(tmp_path / "four-layer-rf" / "t.kicad_pcb"))
    assert board.GetCopperLayerCount() == 4


def test_project_local_custom_block_expands_and_validates(tmp_path: Path) -> None:
    block_dir = tmp_path / "blocks" / "led_resistor"
    block_dir.mkdir(parents=True)
    (block_dir / "block.yaml").write_text(
        """block: led_resistor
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
    data = base_spec()
    data["blocks"] = [{"type": "led_resistor", "id": "x"}]
    data["connections"] = []
    spec, errors = validate_spec(data, search_paths=[str(tmp_path / "blocks")])
    assert errors == []
    assert spec is not None
    exp = expand_block("led_resistor", "x", {}, search_paths=[tmp_path / "blocks"])
    assert len(exp.components) == 1
    assert exp.ports == {"a": [(0, "1")]}
    assert exp.warnings


def test_project_local_block_does_not_override_builtin(tmp_path: Path) -> None:
    block_dir = tmp_path / "blocks" / "led_indicator"
    block_dir.mkdir(parents=True)
    (block_dir / "block.yaml").write_text("block: led_indicator\ncomponents: []\nconnections: []\n", encoding="utf-8")
    exp = expand_block("led_indicator", "x", {}, search_paths=[tmp_path / "blocks"])
    assert len(exp.components) == 2


def test_generation_writes_report_with_metrics_and_warnings(tmp_path: Path) -> None:
    result = generate(yaml.safe_dump(base_spec()), tmp_path / "out", route=False)
    assert result.ok, result.errors
    report = (tmp_path / "out" / "GENERATION_REPORT.md").read_text(encoding="utf-8")
    assert "## Quality metrics" in report
    assert "## Placement" in report
    assert "## Parts chosen" in report
    assert "Human review required" in report
    assert "not proof that the board works" in report
