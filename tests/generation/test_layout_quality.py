"""Run-2 layout quality regressions for netlist-derived placement."""

import json
import math
from pathlib import Path

import pytest
import yaml
from pcbai_core.fab.gate import routing_metrics_for_board
from pcbai_core.gen.expand import expand_spec
from pcbai_core.gen.pcb import (
    apply_traces,
    auto_board_size,
    fit_auto_board_size,
    gnd_stitching_positions,
    plan_placement,
    plan_reference_labels,
)
from pcbai_core.gen.pipeline import generate
from pcbai_core.gen.router_bridge import build_route_input
from pcbai_core.gen.spec import validate_spec_text
from pcbai_core.gen.symbols import load_footprint, rotate_kicad_point
from pcbai_core.kicad.sexpr import parse_file, write_file

REPO = Path(__file__).parents[2]


def pad_board_point(design, placements, ref, pin_number):
    comp = next(comp for comp in design.components if comp.ref == ref)
    fp = load_footprint(comp.footprint.split(":")[-1])
    pad = next(pad for pad in fp.pads if pad.number == pin_number)
    placement = placements[ref]
    rx, ry = rotate_kicad_point(pad.x - fp.center_x, pad.y - fp.center_y, placement.rotation)
    if placement.side != "Top":
        rx = -rx
    return placement.x + rx, placement.y + ry


def test_esp32_high_frequency_decoupler_rail_terminal_is_within_two_mm_of_power_pin():
    spec, errors = validate_spec_text((REPO / "examples" / "esp32s3-usbc-breakout" / "spec.yaml").read_text())
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)
    placements = plan_placement(design, 90, 70)

    cap_power_pad = pad_board_point(design, placements, "C3", "1")
    module_power_pad = pad_board_point(design, placements, "U3", "2")
    distance = math.hypot(cap_power_pad[0] - module_power_pad[0], cap_power_pad[1] - module_power_pad[1])

    assert placements["C3"].rotation == pytest.approx(180.0)
    assert distance < 2.0


def test_auto_board_size_shrinks_after_trial_placement():
    spec, errors = validate_spec_text((REPO / "examples" / "esp32s3-usbc-breakout" / "spec.yaml").read_text())
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)

    rough = auto_board_size(design)
    fitted = fit_auto_board_size(design)

    assert fitted < rough
    assert fitted == (81.0, 63.0)


def test_generated_project_assigns_power_netclass(tmp_path):
    spec_data = yaml.safe_load((REPO / "examples" / "fast-test" / "spec.yaml").read_text())
    spec_data["board"]["stackup_preset"] = "jlcpcb_2layer"
    result = generate(yaml.safe_dump(spec_data), tmp_path / "out", route=False)
    assert result.ok, result.errors
    project = json.loads((Path(result.project_dir) / "fast-test.kicad_pro").read_text(encoding="utf-8"))
    classes = {item["name"]: item for item in project["net_settings"]["classes"]}
    assert classes["Power"]["clearance"] == pytest.approx(0.1)
    assert classes["Power"]["track_width"] == pytest.approx(0.3)
    assert classes["Power"]["via_diameter"] == pytest.approx(0.6)
    assert classes["Power"]["via_drill"] == pytest.approx(0.3)
    assert project["net_settings"]["netclass_assignments"]["+3V3"] == ["Power"]
    assert project["net_settings"]["netclass_assignments"]["GND"] == ["Power"]
    rules = (Path(result.project_dir) / "fast-test.kicad_dru").read_text(encoding="utf-8")
    assert "jlcpcb_plated_round_hole_size" in rules
    assert "jlcpcb_pad_hole_to_hole" in rules


def test_gate_routing_metrics_count_real_board_copper(tmp_path):
    result = generate(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "metrics", "size_mm": [25, 20], "layers": 2, "shape": "rect"},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "ldo"}]},
        "blocks": [{"type": "usbc_sink_5v", "id": "usb"}],
        "connections": [],
    }), tmp_path / "out", route=False)
    assert result.ok, result.errors
    pcb_path = Path(result.project_dir) / "metrics.kicad_pcb"
    parsed = parse_file(pcb_path)
    added = apply_traces(parsed[0], [
        {"net": "+5V", "points": [[1.0, 1.0], [4.0, 1.0]], "width_mm": 0.3, "layer": "F.Cu"},
    ], [{"net": "+5V", "x": 5.0, "y": 5.0, "size": 0.6, "drill": 0.3}])
    assert added == 2
    write_file(pcb_path, parsed)

    metrics = routing_metrics_for_board(pcb_path, tmp_path / "missing-drc.json")

    # Small boards can legitimately have no free stitching-grid point, so the
    # only universal via assertion here is the one net via added above.
    assert metrics.vias >= 1
    assert metrics.segments == 1
    assert metrics.track_length_mm == pytest.approx(3.0)
    assert metrics.longest_net == "+5V"
    assert metrics.longest_net_length_mm == pytest.approx(3.0)
    assert metrics.nets_on_both_layers == 0
    assert metrics.unrouted_items == 0


def test_gnd_stitching_positions_are_deterministic_and_not_routing_endpoints():
    spec, errors = validate_spec_text((REPO / "examples" / "esp32s3-usbc-breakout" / "spec.yaml").read_text())
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)
    width, height = fit_auto_board_size(design)
    placements = plan_placement(design, width, height)

    positions = gnd_stitching_positions(design, placements, width, height)
    route_input = build_route_input(design, placements, width, height)
    stitch_pads = [pad for pad in route_input["pads"] if str(pad["id"]).startswith("GND.stitch")]

    assert len(positions) >= 4
    assert positions == sorted(positions, key=lambda point: (point[1], point[0]))
    # Stitching vias are plane copper inserted after routing. They must not
    # become autorouter endpoints, otherwise they distort the signal route.
    assert stitch_pads == []


def test_usb_connector_is_flush_with_bottom_edge_and_esd_sits_between_it_and_mcu():
    spec, errors = validate_spec_text((REPO / "examples" / "esp32s3-usbc-breakout" / "spec.yaml").read_text())
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)
    width, height = fit_auto_board_size(design)
    placements = plan_placement(design, width, height)
    usb = next(comp for comp in design.components if comp.ref == "J1")
    usb_fp = load_footprint(usb.footprint.split(":")[-1])

    usb_bottom = placements["J1"].y + usb_fp.height_mm / 2

    assert usb_bottom == pytest.approx(height, abs=0.05)
    assert min(placements["J1"].y, placements["U3"].y) < placements["U1"].y < max(placements["J1"].y, placements["U3"].y)
    assert abs(placements["U1"].x - placements["J1"].x) < 5.0


def test_generated_pcb_carries_schematic_block_metadata(tmp_path):
    spec_data = yaml.safe_load((REPO / "examples" / "fast-test" / "spec.yaml").read_text())
    result = generate(yaml.safe_dump(spec_data), tmp_path / "out", route=False)
    assert result.ok, result.errors

    pcb_text = next((tmp_path / "out").glob("*.kicad_pcb")).read_text(encoding="utf-8")

    assert '(property "PCBAI_BLOCK" "usb"' in pcb_text
    assert '(property "PCBAI_BLOCK" "reg"' in pcb_text


def test_reference_labels_stay_visible_and_inside_board_on_generated_examples():
    for example, width, height in (("fast-test", 40, 30), ("esp32s3-usbc-breakout", 90, 70)):
        spec, errors = validate_spec_text((REPO / "examples" / example / "spec.yaml").read_text())
        assert errors == []
        assert spec is not None
        design = expand_spec(spec)
        placements = plan_placement(design, width, height)

        labels = plan_reference_labels(design, placements, width, height)

        assert len(labels) == len(design.components)
        assert all(not label.hidden for label in labels.values())
        for label in labels.values():
            assert 0.3 <= label.x <= width - 0.3
            assert 0.3 <= label.y <= height - 0.3


def test_dense_reference_labels_may_hide_instead_of_colliding():
    spec, errors = validate_spec_text(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "dense-labels", "size_mm": [25, 20], "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "input"}]},
        "blocks": [{"type": "usbc_sink_5v", "id": "usb"}],
        "connections": [],
    }))
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)
    placements = plan_placement(design, 25, 20)

    labels = plan_reference_labels(design, placements, 25, 20)

    assert len(labels) == len(design.components)
    assert all(label.hidden or (0.3 <= label.x <= 24.7 and 0.3 <= label.y <= 19.7) for label in labels.values())


def test_committed_esp32_layout_metrics_stay_under_regression_threshold():
    pcb_path = REPO / "examples" / "esp32s3-usbc-breakout" / "esp32s3-usbc-breakout.kicad_pcb"

    metrics = routing_metrics_for_board(pcb_path)

    # Threshold chosen in run 2: the original generated board needed 235 vias;
    # a Freerouting-routed board with credible placement plus stitching should
    # stay below 60. The current committed board is well under that ceiling.
    assert metrics.vias < 60
    assert metrics.segments > 0
    assert metrics.track_length_mm > 0
    assert metrics.longest_net
    assert metrics.longest_net_length_mm > 0
    assert metrics.nets_on_both_layers > 0


def test_oversized_edge_header_fails_explicit_small_board_and_auto_grows():
    spec, errors = validate_spec_text(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "h8", "size_mm": [40, 30], "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "input"}]},
        "blocks": [{"type": "header_gpio", "id": "gpio", "params": {"count": 12}}],
        "connections": [],
    }))
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)

    from pcbai_core.gen.pcb import PlacementError

    with pytest.raises(PlacementError, match="inside a 40 × 30 mm board outline"):
        plan_placement(design, 40, 30)
    assert fit_auto_board_size(design)[1] >= 35.0


def test_edge_header_scan_accounts_for_planned_bottom_connector():
    spec, errors = validate_spec_text(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "edgebottom", "size_mm": [24, 24], "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "input"}]},
        "blocks": [
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "header_gpio", "id": "gpio", "params": {"count": 2}},
        ],
        "connections": [],
    }))
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)

    placements = plan_placement(design, 24, 24)

    assert "J1" in placements
    assert "J2" in placements


def test_fabrication_presets_are_allowlisted_and_rules_copy_preserves_existing(tmp_path):
    spec, errors = validate_spec_text(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "bad-rules", "stackup_preset": "../outside", "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "input"}]},
        "blocks": [{"type": "led_indicator", "id": "led"}],
        "connections": [],
    }))
    assert spec is None
    assert any("board.stackup_preset" in error for error in errors)

    from pcbai_core.gen.pipeline import write_design_rules

    target = write_design_rules(tmp_path, "bad-rules", "jlcpcb_2layer")
    assert target is not None
    target.write_text("custom project rules", encoding="utf-8")
    write_design_rules(tmp_path, "bad-rules", "jlcpcb_2layer", overwrite=False)
    assert target.read_text(encoding="utf-8") == "custom project rules"
    write_design_rules(tmp_path, "bad-rules", "jlcpcb_2layer", overwrite=True)
    assert "jlcpcb_via_hole_to_copper" in target.read_text(encoding="utf-8")


def test_generate_overwrite_guard_includes_rules_sidecar(tmp_path):
    spec_data = yaml.safe_load((REPO / "examples" / "fast-test" / "spec.yaml").read_text())
    out = tmp_path / "out"
    out.mkdir()
    (out / "fast-test.kicad_dru").write_text("custom project rules", encoding="utf-8")

    result = generate(yaml.safe_dump(spec_data), out, route=False)

    assert not result.ok
    assert "fast-test.kicad_dru" in result.errors[0]
    assert (out / "fast-test.kicad_dru").read_text(encoding="utf-8") == "custom project rules"


def test_edge_header_slides_clear_of_corner_mounting_hole():
    spec, errors = validate_spec_text(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "holehdr", "size_mm": [40, 26], "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "input"}]},
        "blocks": [
            {"type": "mounting_holes", "id": "mh", "params": {"count": 2}},
            {"type": "header_gpio", "id": "gpio", "params": {"count": 5}},
        ],
        "connections": [],
    }))
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)

    placements = plan_placement(design, 40, 26)

    header_fp = load_footprint("PinHeader_1x05_P2.54mm_Vertical")
    header_top = placements["J1"].y - header_fp.height_mm / 2
    assert header_top > 8.45  # bottom of the top-right mounting-hole courtyard


def test_edge_scan_uses_exact_bottom_geometry_for_narrow_clearance():
    spec, errors = validate_spec_text(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "narrowedge", "size_mm": [41.1, 26], "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "input"}]},
        "blocks": [
            {"type": "mounting_holes", "id": "mh", "params": {"count": 2}},
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "button", "id": "btn"},
            {"type": "header_gpio", "id": "gpio", "params": {"count": 5}},
        ],
        "connections": [],
    }))
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)

    placements = plan_placement(design, 41.1, 26)

    assert placements["J2"].y - load_footprint("PinHeader_1x05_P2.54mm_Vertical").height_mm / 2 > 8.45


def test_flush_usb_rounding_never_moves_connector_outside_board():
    height = 39.6875
    spec, errors = validate_spec_text(yaml.safe_dump({
        "spec_version": 1,
        "board": {"name": "usbround", "size_mm": [40, height], "layers": 2},
        "power": {"input": "usbc_5v", "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.1, "source": "input"}]},
        "blocks": [{"type": "usbc_sink_5v", "id": "usb"}],
        "connections": [],
    }))
    assert errors == []
    assert spec is not None
    design = expand_spec(spec)

    placements = plan_placement(design, 40, height)

    usb_fp = load_footprint("USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal")
    assert placements["J1"].y + usb_fp.height_mm / 2 <= height + 1e-9
