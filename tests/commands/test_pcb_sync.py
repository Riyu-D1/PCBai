"""Schematic-to-PCB synchronization and generalized rerouting tests."""

import copy
import shutil
from pathlib import Path

import pytest
import yaml
from pcbai_core.commands import (
    AddComponentCommand,
    MoveFootprintCommand,
    SyncPcbCommand,
    apply_command,
    undo_last,
)
from pcbai_core.diff import schematic_netlist_pinsets
from pcbai_core.gen import generate
from pcbai_core.graph.build import load_graph
from pcbai_core.kicad.project import footprint_reference, open_project, pcb_footprints, position
from pcbai_core.kicad.sexpr import SAtom, child_value, children, first_child, parse_file, write_file
from pcbai_core.models import DesignGraph, Net, Pin
from pcbai_core.pcb_sync import (
    PcbSyncResult,
    _apply_net_number_renames,
    _sheet_link_for_footprint,
    _update_existing_footprint_links,
    compute_safe_net_renames,
    pin_net_assignments,
    resolve_pcb_assignments,
    sync_project_pcb,
)


def copy_fast_test(tmp_path: Path) -> Path:
    target = tmp_path / "fast-test"
    shutil.copytree(Path("examples/fast-test"), target, ignore=shutil.ignore_patterns("build", "order"))
    return target


def footprint_by_ref(project: Path, ref: str):
    for fp in pcb_footprints(open_project(project).pcb_path):
        if footprint_reference(fp) == ref:
            return fp
    return None


def pad_net(fp, number: str) -> str | None:
    for pad in children(fp, "pad"):
        if len(pad) > 1 and str(pad[1]) == number:
            net = first_child(pad, "net")
            if net is None:
                return None
            return str(net[2] if len(net) >= 3 else net[1]) if len(net) >= 2 else None
    raise AssertionError("pad missing")


def test_pin_assignment_preserves_kicad_netlist_spelling() -> None:
    assert pin_net_assignments({"/Sheet/mcu_PA0": {("U1", "1")}}) == {("U1", "1"): "/Sheet/mcu_PA0"}


def test_compute_net_renames_translates_reannotated_references() -> None:
    graph = DesignGraph(nets={"usb_cc1_old": Net(name="usb_cc1_old", pins=[Pin(component_ref="R1", number="1"), Pin(component_ref="C1", number="1")])})
    assignments = {("R2", "1"): "usb_CC1", ("C1", "1"): "usb_CC1"}

    renames = compute_safe_net_renames(graph, assignments, {"R1": "R2"})

    assert renames == {"usb_cc1_old": "usb_CC1"}


def test_compute_net_renames_supports_simultaneous_anonymous_swap() -> None:
    graph = DesignGraph(
        nets={
            "Net-(R1-1)": Net(name="Net-(R1-1)", pins=[Pin(component_ref="R1", number="1"), Pin(component_ref="C1", number="1")]),
            "Net-(R2-1)": Net(name="Net-(R2-1)", pins=[Pin(component_ref="R2", number="1"), Pin(component_ref="C2", number="1")]),
        }
    )
    assignments = {
        ("R1", "1"): "Net-(R1-1)",
        ("C2", "1"): "Net-(R1-1)",
        ("R2", "1"): "Net-(R2-1)",
        ("C1", "1"): "Net-(R2-1)",
    }

    renames = compute_safe_net_renames(graph, assignments, {"R1": "R2", "R2": "R1"})

    assert renames == {"Net-(R1-1)": "Net-(R2-1)", "Net-(R2-1)": "Net-(R1-1)"}


def test_compute_net_renames_rejects_copper_only_target_collision() -> None:
    graph = DesignGraph(nets={"old_net": Net(name="old_net", pins=[Pin(component_ref="R1", number="1")])})
    assignments = {("R1", "1"): "COPPER_ONLY"}

    renames = compute_safe_net_renames(graph, assignments, board_net_names={"COPPER_ONLY"})

    assert renames == {}


def test_net_number_renames_preserve_ids_during_simultaneous_swap() -> None:
    numbers = {"Net-(R1-1)": 5, "Net-(R2-1)": 6, "GND": 1}

    _apply_net_number_renames(numbers, {"Net-(R1-1)": "Net-(R2-1)", "Net-(R2-1)": "Net-(R1-1)"})

    assert numbers == {"Net-(R1-1)": 6, "Net-(R2-1)": 5, "GND": 1}


def test_resolve_assignments_preserves_meaningful_generated_net_names() -> None:
    graph = load_graph("examples/fast-test")
    schematic = {
        "Net-(J1-CC1)": {("J1", "A5"), ("R1", "1")},
        "Net-(J1-CC2)": {("J1", "B5"), ("R2", "1")},
    }
    resolved = resolve_pcb_assignments(schematic, graph)
    assert resolved[("J1", "A5")] == "usb_CC1"
    assert resolved[("R2", "1")] == "usb_CC2"


def test_sync_inserts_missing_footprint_and_applies_pin_connectivity(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    apply_command(
        project,
        AddComponentCommand("R99", "pcbai:R", "1k", x=150, y=100, footprint="pcbai:R_0603_1608Metric", lcsc="C23186"),
    )
    nets = schematic_netlist_pinsets(open_project(project).sch_path)
    nets["GND"].add(("R99", "1"))
    led_net = next(name for name, pins in nets.items() if ("D1", "2") in pins)
    nets[led_net].add(("R99", "2"))

    result = sync_project_pcb(open_project(project), nets)

    assert result.inserted == ["R99"]
    fp = footprint_by_ref(project, "R99")
    assert fp is not None
    x, y, rotation = position(fp)
    assert x > 0 and y > 0 and rotation == 0
    assert pad_net(fp, "1") == "GND"
    assert pad_net(fp, "2") == "led_led_a"
    graph = load_graph(project)
    assert "R99" in graph.placements


def test_copper_obstacles_include_tracks_and_vias(project_dir: Path) -> None:
    from pcbai_core.pcb_sync import _copper_obstacles

    parsed = parse_file(open_project(project_dir).pcb_path)
    root_node = parsed[0]
    root_node.extend([
        ["segment", ["start", "10", "10"], ["end", "20", "10"], ["width", "0.5"]],
        ["via", ["at", "30", "30"], ["size", "0.8"]],
    ])

    segments, vias = _copper_obstacles(root_node)

    assert any(item[:4] == (10.0, 10.0, 20.0, 10.0) and item[4] == pytest.approx(0.45) for item in segments)
    assert any(item[:2] == (30.0, 30.0) and item[2] == pytest.approx(0.6) for item in vias)


def _outline_root_with_copper(copper: list) -> list:
    return [
        "kicad_pcb",
        ["gr_line", ["start", "0", "0"], ["end", "50", "0"], ["layer", "Edge.Cuts"]],
        ["gr_line", ["start", "50", "0"], ["end", "50", "50"], ["layer", "Edge.Cuts"]],
        ["gr_line", ["start", "50", "50"], ["end", "0", "50"], ["layer", "Edge.Cuts"]],
        ["gr_line", ["start", "0", "50"], ["end", "0", "0"], ["layer", "Edge.Cuts"]],
        *copper,
    ]


def test_diagonal_track_does_not_block_clear_placement_corners() -> None:
    from pcbai_core.gen.symbols import load_footprint
    from pcbai_core.pcb_sync import choose_free_placement

    root = _outline_root_with_copper([
        ["segment", ["start", "0", "0"], ["end", "50", "50"], ["width", "0.2"]],
    ])

    placement = choose_free_placement(root, load_footprint("R_0603_1608Metric"))

    assert abs(placement.x - placement.y) > 10


def test_routed_sync_may_place_over_copper_it_will_replace() -> None:
    from pcbai_core.gen.symbols import load_footprint
    from pcbai_core.pcb_sync import choose_free_placement

    root = _outline_root_with_copper([
        ["segment", ["start", "0", "0"], ["end", "50", "50"], ["width", "20"]],
        ["segment", ["start", "0", "50"], ["end", "50", "0"], ["width", "20"]],
    ])

    placement = choose_free_placement(root, load_footprint("R_0603_1608Metric"), allow_copper_overlap=True)

    assert placement.x > 0 and placement.y > 0


def test_sync_places_multiple_missing_footprints_at_different_positions(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    for ref in ("R98", "R99"):
        apply_command(
            project,
            AddComponentCommand(ref, "pcbai:R", "1k", x=150, y=100, footprint="pcbai:R_0603_1608Metric", lcsc="C23186"),
        )
    result = sync_project_pcb(open_project(project), schematic_netlist_pinsets(open_project(project).sch_path))
    assert result.inserted == ["R98", "R99"]
    assert position(footprint_by_ref(project, "R98"))[:2] != position(footprint_by_ref(project, "R99"))[:2]


def test_legacy_board_net_numbers_are_preserved(project_dir: Path) -> None:
    sync_project_pcb(open_project(project_dir), {"GND": {("R1", "1"), ("R1", "2"), ("C1", "1")}})
    fp = footprint_by_ref(project_dir, "R1")
    assert pad_net(fp, "1") == "GND"
    assert pad_net(fp, "2") == "GND"
    text = open_project(project_dir).pcb_path.read_text(encoding="utf-8")
    assert '(net 1 "GND")' in text
    assert '(net "+3V3")' not in text


def test_sync_pcb_command_restores_byte_exact_board_on_undo(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    before = open_project(project).pcb_path.read_bytes()
    apply_command(
        project,
        AddComponentCommand("R99", "pcbai:R", "1k", x=150, y=100, footprint="pcbai:R_0603_1608Metric", lcsc="C23186"),
    )
    before_sync = open_project(project).pcb_path.read_bytes()
    apply_command(project, SyncPcbCommand(route=False))
    assert footprint_by_ref(project, "R99") is not None
    undo_last(project)
    assert open_project(project).pcb_path.read_bytes() == before_sync
    assert footprint_by_ref(project, "R99") is None
    undo_last(project)
    assert open_project(project).pcb_path.read_bytes() == before


def test_sync_undo_accepts_semantically_same_zero_rotation_after_move_undo(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    apply_command(project, SyncPcbCommand(route=False))
    x, y, _rotation = position(footprint_by_ref(project, "C1"))
    apply_command(project, MoveFootprintCommand("C1", x + 1, y, rotation=0))
    undo_last(project)

    undo_last(project)

    assert position(footprint_by_ref(project, "C1"))[:2] == pytest.approx((x, y))


def test_refill_undo_accepts_pre_normalization_semantic_hash(tmp_path: Path) -> None:
    import base64
    import hashlib

    from pcbai_core.commands import RefillZonesCommand
    from pcbai_core.kicad.sexpr import dumps

    project = copy_fast_test(tmp_path)
    pcb_path = open_project(project).pcb_path
    legacy_hash = hashlib.sha256(dumps(parse_file(pcb_path)).encode("utf-8")).hexdigest()
    command = RefillZonesCommand()
    command.inverse = {
        "pcb_bytes_b64": base64.b64encode(pcb_path.read_bytes()).decode("ascii"),
        "post_pcb_semantic_sha256": legacy_hash,
    }

    command.apply_inverse(project)

    assert pcb_path.read_bytes() == base64.b64decode(command.inverse["pcb_bytes_b64"])


def test_sync_undo_refuses_to_erase_later_unjournaled_pcb_edit(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    command = SyncPcbCommand(route=False)
    apply_command(project, command)
    pcb_path = open_project(project).pcb_path
    changed = pcb_path.read_text(encoding="utf-8").replace("(at 6.928 17.346", "(at 7.928 17.346", 1)
    pcb_path.write_text(changed, encoding="utf-8")

    with pytest.raises(Exception, match="refusing undo"):
        command.apply_inverse(project)
    assert pcb_path.read_text(encoding="utf-8") == changed


@pytest.mark.integration
def test_sync_pcb_command_reroutes_connected_added_component_cleanly(tmp_path: Path, monkeypatch) -> None:
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.kicad.cli import KiCadCli
    from pcbai_core.validators.kicad_reports import run_drc

    project = copy_fast_test(tmp_path)
    apply_command(
        project,
        AddComponentCommand("R99", "pcbai:R", "1k", x=150, y=100, footprint="pcbai:R_0603_1608Metric", lcsc="C23186"),
    )
    nets = schematic_netlist_pinsets(open_project(project).sch_path)
    nets["GND"].add(("R99", "1"))
    led_net = next(name for name, pins in nets.items() if ("D1", "2") in pins)
    nets[led_net].add(("R99", "2"))

    def fake_netlist(_path):
        return nets

    # The synthesized connectivity stands in for wires a user draws in KiCad;
    # the command still consumes exactly the same authoritative netlist shape.
    monkeypatch.setattr(pcb_sync, "schematic_netlist_pinsets", fake_netlist)
    apply_command(project, SyncPcbCommand(route=True, router="tscircuit"))

    fp = footprint_by_ref(project, "R99")
    assert fp is not None
    assert pad_net(fp, "1") == "GND"
    assert pad_net(fp, "2") == "led_led_a"
    findings = run_drc(KiCadCli.discover(), open_project(project).pcb_path, tmp_path / "reports", schematic_parity=False)
    assert not [finding for finding in findings if finding.severity == "error"]
    parsed = parse_file(open_project(project).pcb_path)
    assert any(isinstance(node, list) and node and node[0] == "segment" for node in parsed[0])


def test_sync_replaces_footprint_when_schematic_footprint_changes(project_dir: Path) -> None:
    sch = open_project(project_dir).sch_path
    sch.write_text(sch.read_text(encoding="utf-8").replace("Resistor_SMD:R_0603_1608Metric", "Resistor_SMD:R_0402_1005Metric"), encoding="utf-8")

    result = sync_project_pcb(open_project(project_dir), {"GND": {("R1", "1"), ("C1", "1")}})

    assert result.replaced == ["R1"]
    fp = footprint_by_ref(project_dir, "R1")
    assert fp is not None
    assert str(fp[1]) == "Resistor_SMD:R_0402_1005Metric"
    assert position(fp) == (10.0, 10.0, 90.0)
    assert pad_net(fp, "1") == "GND"


def test_sync_replaces_bottom_footprint_with_bottom_copper(project_dir: Path) -> None:
    sch = open_project(project_dir).sch_path
    sch.write_text(
        sch.read_text(encoding="utf-8").replace("Capacitor_SMD:C_0603_1608Metric", "Resistor_SMD:R_0603_1608Metric"),
        encoding="utf-8",
    )

    result = sync_project_pcb(open_project(project_dir), {})

    assert result.replaced == ["C1"]
    fp = footprint_by_ref(project_dir, "C1")
    assert fp is not None
    assert str(first_child(fp, "layer")[1]) == "B.Cu"
    pad = next(pad for pad in children(fp, "pad") if str(pad[1]) == "2")
    layers = first_child(pad, "layers")
    assert layers is not None and "B.Cu" in [str(item) for item in layers[1:]]


def test_sync_bottom_replacement_preserves_center_and_mirrors_geometry(project_dir: Path) -> None:
    from pcbai_core.pcb_sync import _existing_footprint_center

    pcb_path = open_project(project_dir).pcb_path
    pcb_path.write_text(pcb_path.read_text(encoding="utf-8").replace("(at 20 20 0)", "(at 20 20 90)", 1), encoding="utf-8")
    old_fp = footprint_by_ref(project_dir, "C1")
    assert old_fp is not None
    old_center = _existing_footprint_center(old_fp)[:2]
    sch = open_project(project_dir).sch_path
    sch.write_text(
        sch.read_text(encoding="utf-8").replace("Capacitor_SMD:C_0603_1608Metric", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical"),
        encoding="utf-8",
    )

    sync_project_pcb(open_project(project_dir), {})

    fp = footprint_by_ref(project_dir, "C1")
    assert fp is not None
    new_center = _existing_footprint_center(fp)[:2]
    assert new_center == pytest.approx(old_center, abs=0.001)
    assert position(fp)[2] == 90
    pad = next(pad for pad in children(fp, "pad") if str(pad[1]) == "2")
    at = first_child(pad, "at")
    assert at is not None and float(str(at[2])) < 0


def test_sync_updates_existing_footprint_value_and_fields(project_dir: Path) -> None:
    sch = open_project(project_dir).sch_path
    text = sch.read_text(encoding="utf-8")
    text = text.replace('(property "Value" "10k"', '(property "Value" "4k7"', 1)
    text = text.replace('(property "LCSC" "C25804"', '(property "LCSC" "C99999"', 1)
    sch.write_text(text, encoding="utf-8")

    result = sync_project_pcb(open_project(project_dir), {})

    assert result.updated_properties >= 2
    fp_text = open_project(project_dir).pcb_path.read_text(encoding="utf-8")
    assert '(property "Value" "4k7"' in fp_text
    assert '(property "LCSC" "C99999"' in fp_text


def test_sync_preserves_pcb_only_footprint_pad_nets(project_dir: Path) -> None:
    pcb_path = open_project(project_dir).pcb_path
    text = pcb_path.read_text(encoding="utf-8")
    mechanical = '  (footprint "MountingHole:MountingHole_3.2mm_M3_ISO14580"\n    (layer "F.Cu")\n    (uuid "cccccccc-cccc-cccc-cccc-cccccccccccc")\n    (at 40 40 0)\n    (property "Reference" "H1")\n    (property "Value" "MountingHole")\n    (pad "" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers "*.Cu" "*.Mask") (net 1 "GND"))\n  )\n'
    pcb_path.write_text(text.replace("\n)\n", "\n" + mechanical + ")\n"), encoding="utf-8")

    sync_project_pcb(open_project(project_dir), {})

    fp = footprint_by_ref(project_dir, "H1")
    assert fp is not None
    assert pad_net(fp, "") == "GND"


def test_sync_inserts_new_custom_field_before_geometry(project_dir: Path) -> None:
    sch = open_project(project_dir).sch_path
    text = sch.read_text(encoding="utf-8").replace('(property "LCSC" "C25804" (at 100 106 0))', '(property "LCSC" "C25804" (at 100 106 0))\n    (property "MPN" "RC0603FR-0710KL" (at 100 108 0))', 1)
    sch.write_text(text, encoding="utf-8")

    result = sync_project_pcb(open_project(project_dir), {})

    assert result.updated_properties >= 1
    fp_text = open_project(project_dir).pcb_path.read_text(encoding="utf-8")
    assert '(property "MPN" "RC0603FR-0710KL"' in fp_text
    assert fp_text.index('(property "MPN"') < fp_text.index('(pad "1"')


def test_sync_updates_existing_footprint_dnp(project_dir: Path) -> None:
    sch = open_project(project_dir).sch_path
    sch.write_text(sch.read_text(encoding="utf-8").replace("(dnp no)", "(dnp yes)", 1), encoding="utf-8")

    sync_project_pcb(open_project(project_dir), {})

    fp = footprint_by_ref(project_dir, "R1")
    attr = first_child(fp, "attr")
    assert attr is not None and "dnp" in [str(item) for item in attr[1:]]


def test_board_route_input_uses_board_frame_pad_rotation(project_dir: Path) -> None:
    from pcbai_core.pcb_sync import build_board_route_input

    parsed = parse_file(open_project(project_dir).pcb_path)
    root_node = parsed[0]
    for fp in children(root_node, "footprint"):
        if footprint_reference(fp) == "R1":
            pad = children(fp, "pad")[0]
            for child in children(pad, "size"):
                child[1], child[2] = "0.4", "1.2"
            at = first_child(pad, "at")
            assert at is not None
            while len(at) > 3:
                at.pop()
            at.append("90")
    payload, _nets, _x0, _y0 = build_board_route_input(root_node, {("R1", "1"): "GND", ("C1", "1"): "GND"})
    pad_payload = next(pad for pad in payload["pads"] if pad["id"] == "R1.1")
    assert pad_payload["width"] == 1.2
    assert pad_payload["height"] == 0.4


def test_sync_cleared_schematic_dnp_removes_board_dnp(project_dir: Path) -> None:
    pcb_path = open_project(project_dir).pcb_path
    text = pcb_path.read_text(encoding="utf-8")
    text = text.replace('(property "LCSC" "C25804")', '(property "LCSC" "C25804")\n    (attr smd dnp)', 1)
    pcb_path.write_text(text, encoding="utf-8")

    sync_project_pcb(open_project(project_dir), {})

    fp = footprint_by_ref(project_dir, "R1")
    attr = first_child(fp, "attr")
    assert attr is None or "dnp" not in [str(item) for item in attr[1:]]


def test_router_write_refuses_when_kicad_save_changes_board(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.gen.router_bridge as router_bridge
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.gen.router_bridge import BridgeOutcome
    from pcbai_core.models import RouterResult

    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))

    def fake_invoke(_payload: dict[str, object], net_names: list[str], timeout_s: int = 120) -> BridgeOutcome:
        pcb_path = open_project(project_dir).pcb_path
        pcb_path.write_text(pcb_path.read_text(encoding="utf-8").replace("(at 10 10", "(at 12 10", 1), encoding="utf-8")
        return BridgeOutcome(
            RouterResult(ok=True, router="tscircuit", routed_nets=net_names),
            traces=[{"net": "GND", "points": [[0, 0], [1, 0]], "width": 0.25, "layer": "F.Cu"}],
            vias=[],
        )

    monkeypatch.setattr(router_bridge, "invoke_router", fake_invoke)

    with pytest.raises(Exception, match="changed outside PCBai"):
        pcb_sync.route_synchronized_project(open_project(project_dir), router="tscircuit")

    assert "(at 12 10" in open_project(project_dir).pcb_path.read_text(encoding="utf-8")


def test_external_change_sync_does_not_block_older_journal_undo(tmp_path: Path, monkeypatch) -> None:
    import pcbai_core.gen.router_bridge as router_bridge
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.gen.router_bridge import BridgeOutcome
    from pcbai_core.models import RouterResult

    project = copy_fast_test(tmp_path)
    apply_command(
        project,
        AddComponentCommand("R99", "pcbai:R", "1k", x=150, y=100, footprint="pcbai:R_0603_1608Metric", lcsc="C23186"),
    )

    def fake_invoke(payload, net_names: list[str], timeout_s: int = 120) -> BridgeOutcome:
        pcb_path = open_project(project).pcb_path
        pcb_path.write_bytes(pcb_path.read_bytes() + b"\n")
        return BridgeOutcome(
            RouterResult(ok=True, router="tscircuit", routed_nets=net_names),
            traces=[{"net": "GND", "points": [[0, 0], [1, 0]], "width": 0.25, "layer": "F.Cu"}],
            vias=[],
        )

    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))
    monkeypatch.setattr(router_bridge, "invoke_router", fake_invoke)
    with pytest.raises(Exception, match="changed outside PCBai"):
        apply_command(project, SyncPcbCommand(route=True, router="tscircuit"))

    entry = undo_last(project)

    assert entry.command.params["undone_type"] == "add_component"


def test_sync_result_tracks_exact_output_bytes(project_dir: Path) -> None:
    result = sync_project_pcb(open_project(project_dir), {})

    assert result.output_bytes == open_project(project_dir).pcb_path.read_bytes()


def test_sync_output_bytes_match_file_when_text_writes_expand_newlines(project_dir: Path, monkeypatch) -> None:
    original_write_text = Path.write_text

    def crlf_write_text(self: Path, data: str, *args, **kwargs):
        return original_write_text(self, data.replace("\n", "\r\n"), *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", crlf_write_text)
    result = sync_project_pcb(open_project(project_dir), {})

    assert result.output_bytes == open_project(project_dir).pcb_path.read_bytes()


def test_cancel_after_sync_write_rolls_back(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.pcb_sync as pcb_sync

    before = open_project(project_dir).pcb_path.read_bytes()

    def cancelled_parse(_path):
        raise KeyboardInterrupt()

    monkeypatch.setattr(pcb_sync, "parse_file", cancelled_parse)
    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))

    with pytest.raises(KeyboardInterrupt):
        apply_command(project_dir, SyncPcbCommand(route=True, router="tscircuit"))

    assert open_project(project_dir).pcb_path.read_bytes() == before


def test_failed_route_rolls_back_synced_board(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.gen.router_bridge as router_bridge
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.gen.router_bridge import BridgeOutcome
    from pcbai_core.models import RouterResult

    def fake_invoke(_payload, net_names: list[str], timeout_s: int = 120) -> BridgeOutcome:
        return BridgeOutcome(RouterResult(ok=False, router="tscircuit", unrouted_nets=["PWR"], message="router failed"), [], [])

    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))
    monkeypatch.setattr(router_bridge, "invoke_router", fake_invoke)

    x, y, rotation = position(footprint_by_ref(project_dir, "C1"))
    apply_command(project_dir, MoveFootprintCommand("C1", x + 1, y, rotation=rotation))
    before_sync = open_project(project_dir).pcb_path.read_bytes()
    with pytest.raises(Exception, match="synchronization was rolled back") as excinfo:
        apply_command(project_dir, SyncPcbCommand(route=True, router="tscircuit"))

    assert "router failed" in str(excinfo.value)
    assert "unrouted nets:" in str(excinfo.value)
    assert open_project(project_dir).pcb_path.read_bytes() == before_sync
    entry = undo_last(project_dir)
    assert entry.command.params["undone_type"] == "move_footprint"
    assert position(footprint_by_ref(project_dir, "C1"))[:2] == pytest.approx((x, y))


def test_failed_route_rollback_preserves_save_included_in_sync_input(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.gen.router_bridge as router_bridge
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.gen.router_bridge import BridgeOutcome
    from pcbai_core.models import RouterResult

    pcb_path = open_project(project_dir).pcb_path
    before = pcb_path.read_bytes()
    externally_saved = before + b"\n"

    def fake_component_map(_project):
        pcb_path.write_bytes(externally_saved)
        return {}

    def fake_invoke(_payload, net_names: list[str], timeout_s: int = 120) -> BridgeOutcome:
        return BridgeOutcome(RouterResult(ok=False, router="tscircuit", unrouted_nets=net_names, message="router failed"), [], [])

    monkeypatch.setattr(pcb_sync, "schematic_component_map", fake_component_map)
    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))
    monkeypatch.setattr(router_bridge, "invoke_router", fake_invoke)

    with pytest.raises(Exception, match="synchronization was rolled back"):
        apply_command(project_dir, SyncPcbCommand(route=True, router="tscircuit"))

    assert pcb_path.read_bytes() == externally_saved


def test_router_crash_rollback_preserves_save_included_in_sync_input(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.gen.router_bridge as router_bridge
    import pcbai_core.pcb_sync as pcb_sync

    pcb_path = open_project(project_dir).pcb_path
    externally_saved = pcb_path.read_bytes() + b"\n"

    def fake_component_map(_project):
        pcb_path.write_bytes(externally_saved)
        return {}

    def fake_invoke(_payload, _net_names: list[str], timeout_s: int = 120):
        raise RuntimeError("router bridge crashed")

    monkeypatch.setattr(pcb_sync, "schematic_component_map", fake_component_map)
    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))
    monkeypatch.setattr(router_bridge, "invoke_router", fake_invoke)

    with pytest.raises(RuntimeError, match="router bridge crashed"):
        apply_command(project_dir, SyncPcbCommand(route=True, router="tscircuit"))

    assert pcb_path.read_bytes() == externally_saved


def test_post_write_failure_rollback_preserves_save_included_in_sync_input(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.gen.pipeline as pipeline
    import pcbai_core.gen.router_bridge as router_bridge
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.gen.router_bridge import BridgeOutcome
    from pcbai_core.models import RouterResult

    pcb_path = open_project(project_dir).pcb_path
    externally_saved = pcb_path.read_bytes() + b"\n"

    def fake_component_map(_project):
        pcb_path.write_bytes(externally_saved)
        return {}

    def fake_invoke(_payload, net_names: list[str], timeout_s: int = 120) -> BridgeOutcome:
        return BridgeOutcome(
            RouterResult(ok=True, router="tscircuit", routed_nets=net_names),
            traces=[{"net": "GND", "points": [[0, 0], [1, 0]], "width": 0.25, "layer": "F.Cu"}],
            vias=[],
        )

    def failed_refill(_path):
        raise RuntimeError("zone refill crashed")

    monkeypatch.setattr(pcb_sync, "schematic_component_map", fake_component_map)
    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))
    monkeypatch.setattr(router_bridge, "invoke_router", fake_invoke)
    monkeypatch.setattr(pipeline, "refill_zones", failed_refill)

    with pytest.raises(RuntimeError, match="zone refill crashed"):
        apply_command(project_dir, SyncPcbCommand(route=True, router="tscircuit"))

    assert pcb_path.read_bytes() == externally_saved


def test_sync_inverse_uses_actual_input_after_concurrent_save(project_dir: Path, monkeypatch) -> None:
    import base64

    import pcbai_core.gen.pipeline as pipeline
    import pcbai_core.gen.router_bridge as router_bridge
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.gen.router_bridge import BridgeOutcome
    from pcbai_core.models import RouterResult

    pcb_path = open_project(project_dir).pcb_path
    externally_saved = pcb_path.read_bytes() + b"\n"

    def fake_component_map(_project):
        pcb_path.write_bytes(externally_saved)
        return {}

    def fake_invoke(_payload, net_names: list[str], timeout_s: int = 120) -> BridgeOutcome:
        return BridgeOutcome(RouterResult(ok=True, router="tscircuit", routed_nets=net_names), [], [])

    monkeypatch.setattr(pcb_sync, "schematic_component_map", fake_component_map)
    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (True, "ok"))
    monkeypatch.setattr(router_bridge, "invoke_router", fake_invoke)
    monkeypatch.setattr(pipeline, "refill_zones", lambda _path: (0, "not tested"))

    entry = apply_command(project_dir, SyncPcbCommand(route=True, router="tscircuit"))

    inverse_bytes = base64.b64decode(entry.command.inverse["pcb_bytes_b64"])
    assert inverse_bytes == externally_saved


def test_freerouting_success_copies_bytes_before_tempdir_is_removed(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.gen.pipeline as pipeline
    import pcbai_core.pcb_sync as pcb_sync
    from pcbai_core.models import RouterResult

    source_bytes = open_project(project_dir).pcb_path.read_bytes()

    def fake_router(pcb_path: Path, _nets: list[str], timeout_s: int = 120, passes: int = 50) -> RouterResult:
        pcb_path.write_bytes(source_bytes + b"\n")
        return RouterResult(ok=True, router="freerouting", routed_nets=["GND"])

    monkeypatch.setattr(pcb_sync, "find_freerouting", lambda: ("/tmp/freerouting", "ok"))
    monkeypatch.setattr(pcb_sync, "run_freerouting", fake_router)
    monkeypatch.setattr(pipeline, "refill_zones", lambda _path: (0, "not tested"))

    result = pcb_sync.route_synchronized_project(open_project(project_dir), router="freerouting")

    assert result["ok"] is True
    assert open_project(project_dir).pcb_path.read_bytes() == source_bytes + b"\n"


def test_sync_route_refuses_before_mutation_when_no_router_available(project_dir: Path, monkeypatch) -> None:
    import pcbai_core.pcb_sync as pcb_sync

    before = open_project(project_dir).pcb_path.read_bytes()
    monkeypatch.setattr(pcb_sync, "bridge_available", lambda: (False, "node missing"))
    monkeypatch.setattr(pcb_sync, "find_freerouting", lambda: (None, "freerouting missing"))
    monkeypatch.setattr(pcb_sync, "schematic_netlist_pinsets", lambda _path: {})

    with pytest.raises(Exception, match="no autorouter is available"):
        apply_command(project_dir, SyncPcbCommand(route=True, router="auto"))

    assert open_project(project_dir).pcb_path.read_bytes() == before


def test_sync_preserves_custom_field_deleted_from_schematic(project_dir: Path) -> None:
    sch = open_project(project_dir).sch_path
    text = sch.read_text(encoding="utf-8")
    start = text.index('    (property "LCSC" "C25804"')
    end = text.index("\n", start) + 1
    sch.write_text(text[:start] + text[end:], encoding="utf-8")

    sync_project_pcb(open_project(project_dir), {})

    fp_text = open_project(project_dir).pcb_path.read_text(encoding="utf-8")
    assert '(property "LCSC"' in fp_text


def test_legacy_inserted_footprint_uses_numeric_pad_nets(project_dir: Path) -> None:
    pcb_path = open_project(project_dir).pcb_path
    pcb_path.write_text(pcb_path.read_text(encoding="utf-8").replace("(version 20260206)", "(version 20240108)"), encoding="utf-8")
    apply_command(
        project_dir,
        AddComponentCommand("R2", "pcbai:R", "1k", x=140, y=100, footprint="pcbai:R_0603_1608Metric"),
    )

    sync_project_pcb(open_project(project_dir), {"GND": {("R2", "1")}, "NEWNET": {("R2", "2"), ("C1", "2")}})

    fp = footprint_by_ref(project_dir, "R2")
    assert fp is not None
    pad = next(pad for pad in children(fp, "pad") if str(pad[1]) == "1")
    net = first_child(pad, "net")
    assert net is not None and len(net) == 3
    assert str(net[1]).isdigit() and str(net[2]) == "GND"
    assert '(net 3 "NEWNET")' in pcb_path.read_text(encoding="utf-8")


def test_merged_board_nets_are_not_renamed_to_duplicate_names() -> None:
    from pcbai_core.pcb_sync import compute_safe_net_renames

    graph = load_graph("examples/fast-test")
    assignments: dict[tuple[str, str], str] = {}
    for net in graph.nets.values():
        for pin in net.pins:
            assignments[(pin.component_ref, pin.number)] = "MERGED"
    renames = compute_safe_net_renames(graph, assignments)
    assert renames == {}


def test_explicit_schematic_net_rename_wins_over_stale_board_name() -> None:
    graph = load_graph(Path("examples/fast-test"))
    assignments = resolve_pcb_assignments({"USER_RENAME": {("D1", "2")}}, graph)
    assert assignments[("D1", "2")] == "USER_RENAME"


def test_safe_net_rename_updates_existing_copper(project_dir: Path) -> None:
    pcb_path = open_project(project_dir).pcb_path
    parsed = parse_file(pcb_path)
    root_node = parsed[0]
    root_node.append([
        "segment",
        ["start", "1", "1"],
        ["end", "2", "2"],
        ["width", "0.25"],
        ["layer", SAtom("F.Cu", quoted=True)],
        ["net", SAtom("+3V3", quoted=True)],
    ])
    write_file(pcb_path, parsed)

    sync_project_pcb(open_project(project_dir), {"USER_RENAME": {("R1", "2"), ("C1", "2")}})

    assert '(net "USER_RENAME")' in pcb_path.read_text(encoding="utf-8")
    reparsed = parse_file(pcb_path)[0]
    segment = next(node for node in reparsed if isinstance(node, list) and node and node[0] == "segment")
    net = first_child(segment, "net")
    assert net is not None and str(net[1]) == "USER_RENAME"


def test_copper_only_net_blocks_unsafe_copper_rename(project_dir: Path) -> None:
    pcb_path = open_project(project_dir).pcb_path
    parsed = parse_file(pcb_path)
    root_node = parsed[0]
    root_node.append([
        "segment",
        ["start", "3", "3"],
        ["end", "4", "4"],
        ["width", "0.25"],
        ["layer", SAtom("F.Cu", quoted=True)],
        ["net", SAtom("COPPER_ONLY", quoted=True)],
    ])
    write_file(pcb_path, parsed)

    sync_project_pcb(open_project(project_dir), {"COPPER_ONLY": {("R1", "2"), ("C1", "2")}})

    reparsed = parse_file(pcb_path)[0]
    segments = [node for node in reparsed if isinstance(node, list) and node and node[0] == "segment"]
    segment_names = [str(first_child(node, "net")[1]) for node in segments if first_child(node, "net") is not None and len(first_child(node, "net")) > 1]
    assert segment_names.count("COPPER_ONLY") == 1
    assert '+3V3' in pcb_path.read_text(encoding="utf-8")


def test_split_net_is_not_renamed_into_one_new_net(project_dir: Path) -> None:
    from pcbai_core.pcb_sync import compute_safe_net_renames

    graph = load_graph(project_dir)
    assignments = {
        ("R1", "2"): "FIRST_HALF",
        ("C1", "2"): "SECOND_HALF",
    }
    assert compute_safe_net_renames(graph, assignments) == {}


def test_sync_corrects_existing_flat_board_symbol_links(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    opened = open_project(project)
    before = footprint_by_ref(project, "R1")
    assert before is not None
    before_path = first_child(before, "path")
    assert before_path is not None and str(before_path[1]).count("/") == 1

    schematic_root = parse_file(opened.sch_path)[0]
    r1_symbol = next(symbol for symbol in children(schematic_root, "symbol") if any(
        len(prop) > 2 and str(prop[1]) == "Reference" and str(prop[2]) == "R1" for prop in children(symbol, "property")
    ))
    symbol_uuid = first_child(r1_symbol, "uuid")
    assert symbol_uuid is not None and str(before_path[1]) != "/" + str(symbol_uuid[1])

    result = sync_project_pcb(open_project(project), schematic_netlist_pinsets(opened.sch_path))
    assert result.updated_links >= 1

    synced = footprint_by_ref(project, "R1")
    synced_path = first_child(synced, "path") if synced is not None else None
    synced_sheetname = first_child(synced, "sheetname") if synced is not None else None
    assert synced_path is not None and str(synced_path[1]) == "/" + str(symbol_uuid[1])
    assert synced_sheetname is not None and str(synced_sheetname[1]) == "/"


def test_reused_sheet_link_selection_preserves_exact_instance_path() -> None:
    link1 = ("/sheet-one/shared-symbol", "channel.kicad_sch", "/channel-one/")
    link2 = ("/sheet-two/shared-symbol", "channel.kicad_sch", "/channel-two/")
    reference_links = {"R101": link1, "R102": link2}

    exact_fp = ["footprint", "pcbai:R", ["path", SAtom("/sheet-two/shared-symbol", quoted=True)]]
    stale_fp = [
        "footprint",
        "pcbai:R",
        ["path", SAtom("/stale/shared-symbol", quoted=True)],
        ["property", "Reference", "R102"],
    ]

    assert _sheet_link_for_footprint(exact_fp, reference_links) == link2
    assert _sheet_link_for_footprint(stale_fp, reference_links) == link2


def test_deleted_reused_sheet_instance_does_not_inherit_surviving_link() -> None:
    surviving = ("/sheet-two/shared-symbol", "channel.kicad_sch", "/channel-two/")
    reference_links = {"R102": surviving}
    deleted_fp = [
        "footprint",
        "pcbai:R",
        ["path", SAtom("/sheet-one/shared-symbol", quoted=True)],
        ["property", "Reference", "R101"],
    ]

    assert _sheet_link_for_footprint(deleted_fp, reference_links) is None


def test_reused_reference_does_not_duplicate_survivor_link() -> None:
    surviving_link = ("/sheet-two/shared-symbol", "channel.kicad_sch", "/channel-two/")
    reference_links = {"R101": surviving_link}
    survivor_fp = [
        "footprint",
        "pcbai:R",
        ["path", SAtom("/sheet-two/shared-symbol", quoted=True)],
        ["property", "Reference", "R102"],
    ]
    deleted_fp = [
        "footprint",
        "pcbai:R",
        ["path", SAtom("/sheet-one/shared-symbol", quoted=True)],
        ["property", "Reference", "R101"],
    ]
    stale = _update_existing_footprint_links([survivor_fp, deleted_fp], reference_links, PcbSyncResult())

    assert stale == {id(deleted_fp)}
    assert footprint_reference(survivor_fp) == "R101"
    assert child_value(survivor_fp, "path") == surviving_link[0]
    assert footprint_reference(deleted_fp) == "R101"
    assert child_value(deleted_fp, "path") == "/sheet-one/shared-symbol"


def test_stale_duplicate_footprint_does_not_capture_active_reference(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    opened = open_project(project)
    sync_project_pcb(opened, schematic_netlist_pinsets(opened.sch_path))
    parsed = parse_file(opened.pcb_path)
    root = parsed[0]
    footprints = [node for node in root if isinstance(node, list) and node and node[0] == "footprint"]
    original = next(fp for fp in footprints if footprint_reference(fp) == "R1")
    stale = copy.deepcopy(original)
    path_node = first_child(stale, "path")
    assert path_node is not None
    path_node[1] = SAtom("/deleted-sheet-symbol", quoted=True)
    insert_at = next(index for index, node in enumerate(root) if node is original)
    root.insert(insert_at, stale)
    write_file(opened.pcb_path, parsed)

    sync_project_pcb(open_project(project), schematic_netlist_pinsets(opened.sch_path))

    synced_root = parse_file(opened.pcb_path)[0]
    synced = [node for node in synced_root if isinstance(node, list) and node and node[0] == "footprint" and footprint_reference(node) == "R1"]
    assert len(synced) == 2
    assert sum(1 for fp in synced if child_value(fp, "path") == "/deleted-sheet-symbol") == 1
    assert sum(1 for fp in synced if child_value(fp, "path") != "/deleted-sheet-symbol") == 1


def test_link_correction_does_not_depend_on_component_map(tmp_path: Path, monkeypatch) -> None:
    import pcbai_core.pcb_sync as pcb_sync

    project = copy_fast_test(tmp_path)
    opened = open_project(project)
    monkeypatch.setattr(pcb_sync, "schematic_component_map", lambda _project: {})

    result = sync_project_pcb(opened, schematic_netlist_pinsets(opened.sch_path))

    assert result.updated_links >= 1
    fp = footprint_by_ref(project, "R1")
    path_node = first_child(fp, "path") if fp is not None else None
    assert path_node is not None and str(path_node[1]).count("/") == 1
    assert str(path_node[1]) != "/a66457e4-e4ae-45c7-830d-7598bbd25881"


def test_reannotation_preserves_symbol_identity_and_connectivity(tmp_path: Path) -> None:
    project = copy_fast_test(tmp_path)
    opened = open_project(project)
    sync_project_pcb(opened, schematic_netlist_pinsets(opened.sch_path))

    def board_path(ref: str) -> str:
        fp = footprint_by_ref(project, ref)
        path_node = first_child(fp, "path") if fp is not None else None
        assert path_node is not None
        return str(path_node[1])

    before = {ref: board_path(ref) for ref in ("R1", "R2")}
    assert before["R1"] != before["R2"]

    parsed = parse_file(opened.sch_path)
    root = parsed[0]
    symbols = {}
    for symbol in children(root, "symbol"):
        ref = next((str(prop[2]) for prop in children(symbol, "property") if len(prop) > 2 and str(prop[1]) == "Reference"), "")
        if ref in {"R1", "R2"}:
            symbols[ref] = symbol
    assert set(symbols) == {"R1", "R2"}
    for old_ref, new_ref in (("R1", "R2"), ("R2", "R1")):
        symbol = symbols[old_ref]
        for prop in children(symbol, "property"):
            if len(prop) > 2 and str(prop[1]) == "Reference":
                prop[2] = SAtom(new_ref, quoted=True)
        instances = first_child(symbol, "instances")
        for project_node in children(instances, "project") if instances is not None else []:
            for path_node in children(project_node, "path"):
                for reference_node in children(path_node, "reference"):
                    if len(reference_node) > 1:
                        reference_node[1] = SAtom(new_ref, quoted=True)
    write_file(opened.sch_path, parsed)

    sync_project_pcb(open_project(project), schematic_netlist_pinsets(opened.sch_path))

    assert board_path("R1") == before["R2"]
    assert board_path("R2") == before["R1"]
    r1_fp = footprint_by_ref(project, "R1")
    r2_fp = footprint_by_ref(project, "R2")
    assert r1_fp is not None and pad_net(r1_fp, "1") == "usb_CC2"
    assert r2_fp is not None and pad_net(r2_fp, "1") == "usb_CC1"


def test_missing_hierarchical_footprint_syncs_to_child_sheet_link(tmp_path: Path) -> None:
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
    result = generate(yaml.safe_dump(spec, sort_keys=False), tmp_path / "hiergpio", route=False)
    assert result.ok, result.errors
    project_dir = Path(result.project_dir)
    pcb_path = open_project(project_dir).pcb_path

    parsed = parse_file(pcb_path)
    root_node = parsed[0]
    assert isinstance(root_node, list)
    original = next(fp for fp in children(root_node, "footprint") if footprint_reference(fp) == "J1")
    original_path = first_child(original, "path")
    original_sheetfile = first_child(original, "sheetfile")
    assert original_path is not None and str(original_path[1]).count("/") == 2
    assert original_sheetfile is not None and str(original_sheetfile[1]) == "hiergpio-h0.kicad_sch"
    root_node.remove(original)
    write_file(pcb_path, parsed)

    sync = sync_project_pcb(open_project(project_dir), {})
    assert "J1" in sync.inserted
    synced = footprint_by_ref(project_dir, "J1")
    assert synced is not None
    synced_path = first_child(synced, "path")
    synced_sheetfile = first_child(synced, "sheetfile")
    assert synced_path is not None and str(synced_path[1]) == str(original_path[1])
    assert synced_sheetfile is not None and str(synced_sheetfile[1]) == str(original_sheetfile[1])


def test_legacy_router_copper_is_normalized_to_numeric_net_references() -> None:
    from pcbai_core.pcb_sync import normalize_legacy_copper_net_nodes

    root_node = [
        "kicad_pcb",
        ["net", "0", SAtom("", quoted=True)],
        ["segment", ["net", SAtom("GND", quoted=True)]],
        ["via", ["net", SAtom("GND", quoted=True)]],
    ]
    numbers = {"": 0}
    normalize_legacy_copper_net_nodes(root_node, numbers)
    assert numbers["GND"] == 1
    assert first_child(root_node[2], "net")[1] == "1"
    assert first_child(root_node[3], "net")[1] == "1"
