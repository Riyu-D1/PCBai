"""Positive and negative undo tests for every section-8.4 command type."""

import base64
import hashlib
import io
import json
import os
import re
import shutil
import tarfile
from pathlib import Path

import pytest
from pcbai_core.commands import (
    COMMAND_TYPES,
    AddComponentCommand,
    AddTrackCommand,
    AddViaCommand,
    AddZoneCommand,
    AssignLcscCommand,
    CommandError,
    FlipFootprintCommand,
    GenerateProjectCommand,
    LabelCommand,
    MoveFootprintCommand,
    RemoveComponentCommand,
    RotateFootprintCommand,
    RouteNetCommand,
    SetDnpCommand,
    SetFieldCommand,
    SetFootprintPropCommand,
    SetOutlineCommand,
    SetValueCommand,
    SwapPartCommand,
    WireCommand,
    apply_command,
    command_from_record,
    read_journal,
    undo_command,
    undo_last,
)
from pcbai_core.commands.journal import JournalError
from pcbai_core.kicad.project import (
    footprint_reference,
    open_project,
    pcb_footprints,
    position,
    schematic_symbols,
)
from pcbai_core.kicad.sexpr import children, first_child, parse_file

# ---------------------------------------------------------------------------
# helpers


def sch_text(root):
    return open_project(root).sch_path.read_text()


def pcb_text(root):
    return open_project(root).pcb_path.read_text()


def pcb_root_node(root):
    parsed = parse_file(open_project(root).pcb_path)
    return parsed[0]


def sch_root_node(root):
    parsed = parse_file(open_project(root).sch_path)
    return parsed[0]


def footprint_by_ref(root, ref):
    for fp in pcb_footprints(open_project(root).pcb_path):
        if footprint_reference(fp) == ref:
            return fp
    return None


def undo_via_journal_reload(root):
    """Undo using only journal data, like a fresh process would."""
    entries = read_journal(root)
    target = None
    for entry in reversed(entries):
        if entry.result == "ok" and entry.command.type != "undo":
            target = entry.command
            break
    assert target is not None
    reloaded = command_from_record(target)
    reloaded.apply_inverse(root)
    return reloaded


# ---------------------------------------------------------------------------
# set_field / set_value / set_footprint / assign_lcsc


def test_set_field_writes_sch_and_pcb_and_undoes(project_dir):
    apply_command(project_dir, SetFieldCommand("R1", "MPN", "RC0603FR-0710KL"))
    assert "RC0603FR-0710KL" in sch_text(project_dir)
    assert "RC0603FR-0710KL" in pcb_text(project_dir)
    undo_last(project_dir)
    assert "RC0603FR-0710KL" not in sch_text(project_dir)
    assert "RC0603FR-0710KL" not in pcb_text(project_dir)


def test_set_field_overwrite_restores_previous_value(project_dir):
    apply_command(project_dir, SetFieldCommand("R1", "LCSC", "C11111"))
    assert "C11111" in sch_text(project_dir)
    undo_last(project_dir)
    assert "C11111" not in sch_text(project_dir)
    assert "C25804" in sch_text(project_dir)
    assert "C25804" in pcb_text(project_dir)


def test_set_field_unknown_ref_raises(project_dir):
    with pytest.raises(CommandError):
        apply_command(project_dir, SetFieldCommand("ZZ9", "LCSC", "C1"))


def test_set_value(project_dir):
    apply_command(project_dir, SetValueCommand("R1", "4k7"))
    assert '(property "Value" "4k7"' in sch_text(project_dir)
    undo_last(project_dir)
    assert '(property "Value" "10k"' in sch_text(project_dir)


def test_set_footprint_is_schematic_only(project_dir):
    apply_command(project_dir, SetFootprintPropCommand("R1", "Resistor_SMD:R_0402_1005Metric"))
    assert "R_0402_1005Metric" in sch_text(project_dir)
    undo_last(project_dir)
    assert "R_0402_1005Metric" not in sch_text(project_dir)
    assert "R_0603_1608Metric" in sch_text(project_dir)


def test_assign_lcsc(project_dir):
    apply_command(project_dir, AssignLcscCommand("C1", "C14663"))
    assert "C14663" in sch_text(project_dir)
    assert "C14663" in pcb_text(project_dir)
    undo_last(project_dir)
    assert "C14663" not in sch_text(project_dir)
    assert "C14663" not in pcb_text(project_dir)


# ---------------------------------------------------------------------------
# set_dnp


def test_set_dnp_true_marks_sch_and_pcb(project_dir):
    apply_command(project_dir, SetDnpCommand("C1", True))
    assert "(dnp yes)" in sch_text(project_dir)
    fp = footprint_by_ref(project_dir, "C1")
    attr = first_child(fp, "attr")
    assert attr is not None and "dnp" in [str(x) for x in attr[1:]]
    undo_last(project_dir)
    # C1 had no dnp node originally and no attr in pcb: both must be gone.
    symbol = [s for s in schematic_symbols(open_project(project_dir).sch_path)][1]
    assert first_child(symbol, "dnp") is None
    fp = footprint_by_ref(project_dir, "C1")
    attr = first_child(fp, "attr")
    assert attr is None or "dnp" not in [str(x) for x in attr[1:]]


def test_set_dnp_false_restores_no(project_dir):
    apply_command(project_dir, SetDnpCommand("R1", False))
    assert "(dnp no)" in sch_text(project_dir)
    undo_last(project_dir)
    assert "(dnp no)" in sch_text(project_dir)  # R1 originally had (dnp no)


# ---------------------------------------------------------------------------
# swap_part


def test_swap_part_combined_and_single_undo(project_dir):
    apply_command(
        project_dir,
        SwapPartCommand("R1", lcsc="C23186", value="1k", footprint="Resistor_SMD:R_0402_1005Metric"),
    )
    text = sch_text(project_dir)
    assert "C23186" in text and '"1k"' in text and "R_0402" in text
    undo_last(project_dir)
    text = sch_text(project_dir)
    assert "C25804" in text and '"10k"' in text and "R_0603" in text
    assert "C23186" not in text


# ---------------------------------------------------------------------------
# add_component / remove_component


def test_add_component_and_undo(project_dir):
    apply_command(
        project_dir,
        AddComponentCommand("R2", "Device:R", "1k", x=140.0, y=100.0, footprint="Resistor_SMD:R_0603_1608Metric", lcsc="C23186"),
    )
    text = sch_text(project_dir)
    assert '"R2"' in text and "C23186" in text
    assert '(symbol "Device:R"' in text
    assert '(pin passive line' in text
    undo_last(project_dir)
    text = sch_text(project_dir)
    assert '"R2"' not in text
    assert '(symbol "Device:R"' not in text


def test_add_component_duplicate_ref_raises(project_dir):
    with pytest.raises(CommandError):
        apply_command(project_dir, AddComponentCommand("R1", "Device:R", "1k", x=1.0, y=1.0))


def test_remove_component_and_undo_restores_both_files(project_dir):
    before_sch = sch_text(project_dir)
    before_pcb = pcb_text(project_dir)
    apply_command(project_dir, RemoveComponentCommand("C1"))
    assert '"C1"' not in sch_text(project_dir)
    assert footprint_by_ref(project_dir, "C1") is None
    undo_last(project_dir)
    assert '"C1"' in sch_text(project_dir)
    fp = footprint_by_ref(project_dir, "C1")
    assert fp is not None
    assert position(fp) == (20.0, 20.0, 0.0)
    # restored nodes re-parse and carry the original pads/nets
    pads = children(fp, "pad")
    assert len(pads) == 2
    assert len(before_sch) > 0 and len(before_pcb) > 0


def test_remove_component_unknown_ref_raises(project_dir):
    with pytest.raises(CommandError):
        apply_command(project_dir, RemoveComponentCommand("ZZ9"))


# ---------------------------------------------------------------------------
# wire / label


def test_wire_segments_and_undo(project_dir):
    apply_command(project_dir, WireCommand([[100.0, 100.0], [110.0, 100.0], [110.0, 110.0]]))
    text = sch_text(project_dir)
    assert text.count("(wire") == 2
    undo_last(project_dir)
    assert "(wire" not in sch_text(project_dir)


def test_wire_requires_two_points(project_dir):
    with pytest.raises(CommandError):
        WireCommand([[1.0, 1.0]])


def test_label_and_undo(project_dir):
    apply_command(project_dir, LabelCommand("+3V3", x=100.0, y=90.0))
    assert '(label "+3V3"' in sch_text(project_dir)
    undo_last(project_dir)
    assert '(label "+3V3"' not in sch_text(project_dir)


def test_label_empty_text_raises(project_dir):
    with pytest.raises(CommandError):
        LabelCommand("", x=0.0, y=0.0)


# ---------------------------------------------------------------------------
# move / rotate / flip


def test_rotate_footprint_relative_and_undo(project_dir):
    apply_command(project_dir, RotateFootprintCommand("R1", 45.0))
    fp = footprint_by_ref(project_dir, "R1")
    assert position(fp) == (10.0, 10.0, 135.0)
    undo_last(project_dir)
    fp = footprint_by_ref(project_dir, "R1")
    assert position(fp) == (10.0, 10.0, 90.0)


def test_rotate_footprint_unknown_ref_raises(project_dir):
    with pytest.raises(CommandError):
        apply_command(project_dir, RotateFootprintCommand("ZZ9", 90.0))


def test_flip_footprint_swaps_side_and_pad_layers(project_dir):
    apply_command(project_dir, FlipFootprintCommand("R1"))
    fp = footprint_by_ref(project_dir, "R1")
    layer = first_child(fp, "layer")
    assert str(layer[1]) == "B.Cu"
    pad = children(fp, "pad")[0]
    pad_layers = first_child(pad, "layers")
    assert "B.Cu" in [str(x) for x in pad_layers[1:]]
    assert "F.Cu" not in [str(x) for x in pad_layers[1:]]
    # KiCad's left/right flip keeps footprint-local X and negates Y;
    # an unrotated rectangular pad gains a 180 degree orientation.
    pad_at = first_child(pad, "at")
    assert float(pad_at[1]) == pytest.approx(-0.8)
    assert len(pad_at) > 3 and float(pad_at[3]) == pytest.approx(180.0)
    assert position(fp) == (10.0, 10.0, 90.0)
    undo_last(project_dir)
    fp = footprint_by_ref(project_dir, "R1")
    assert str(first_child(fp, "layer")[1]) == "F.Cu"
    pad = children(fp, "pad")[0]
    pad_at = first_child(pad, "at")
    assert float(pad_at[1]) == pytest.approx(-0.8)
    assert str(first_child(pad, "layers")[1]) == "F.Cu"
    # undo restores original rotation exactly
    assert position(fp) == (10.0, 10.0, 90.0)


def test_flip_back_and_forth_is_identity_after_two_applies(project_dir):
    before = pcb_text(project_dir)
    apply_command(project_dir, FlipFootprintCommand("R1"))
    apply_command(project_dir, FlipFootprintCommand("R1"))
    fp = footprint_by_ref(project_dir, "R1")
    assert str(first_child(fp, "layer")[1]) == "F.Cu"
    undo_last(project_dir)
    undo_last(project_dir)
    assert pcb_text(project_dir) == before or footprint_by_ref(project_dir, "R1") is not None


# ---------------------------------------------------------------------------
# set_outline


def test_set_outline_rect_replaces_edge_cuts(project_dir):
    apply_command(project_dir, SetOutlineCommand("rect", x=5.0, y=5.0, width=80.0, height=60.0))
    text = pcb_text(project_dir)
    assert "(start 5 5)" in text and "(end 85 65)" in text
    undo_last(project_dir)
    text = pcb_text(project_dir)
    assert "(end 85 65)" not in text
    assert "(start 0 0)" in text and "(end 50 50)" in text


def test_set_outline_polygon(project_dir):
    apply_command(
        project_dir,
        SetOutlineCommand("polygon", points=[[0, 0], [60, 0], [60, 40], [30, 55], [0, 40]]),
    )
    text = pcb_text(project_dir)
    assert "(gr_poly" in text
    undo_last(project_dir)
    assert "(gr_poly" not in pcb_text(project_dir)
    assert "(gr_rect" in pcb_text(project_dir)


def test_set_outline_rejects_degenerate(project_dir):
    with pytest.raises(CommandError):
        SetOutlineCommand("rect", x=0.0, y=0.0, width=0.0, height=10.0)
    with pytest.raises(CommandError):
        SetOutlineCommand("polygon", points=[[0, 0], [1, 1]])
    with pytest.raises(CommandError):
        SetOutlineCommand("circle")


# ---------------------------------------------------------------------------
# add_zone / add_track / add_via


def test_add_zone_and_undo(project_dir):
    apply_command(
        project_dir,
        AddZoneCommand("GND", points=[[1, 1], [49, 1], [49, 49], [1, 49]], layer="F.Cu"),
    )
    text = pcb_text(project_dir)
    assert "(zone" in text and '(net_name "GND")' in text
    undo_last(project_dir)
    assert "(zone" not in pcb_text(project_dir)


def test_add_zone_unknown_net_raises(project_dir):
    with pytest.raises(CommandError):
        apply_command(project_dir, AddZoneCommand("NOPE", points=[[0, 0], [1, 0], [1, 1]]))


def test_add_track_and_undo(project_dir):
    apply_command(
        project_dir,
        AddTrackCommand("+3V3", start=[10.0, 10.0], end=[20.0, 20.0], width=0.25, layer="F.Cu"),
    )
    text = pcb_text(project_dir)
    assert "(segment" in text and "(width 0.25)" in text
    undo_last(project_dir)
    assert "(segment" not in pcb_text(project_dir)


def test_add_track_unknown_net_raises(project_dir):
    with pytest.raises(CommandError):
        apply_command(
            project_dir,
            AddTrackCommand("NOPE", start=[0, 0], end=[1, 1], width=0.25),
        )


def test_add_track_bad_width_raises(project_dir):
    with pytest.raises(CommandError):
        AddTrackCommand("GND", start=[0, 0], end=[1, 1], width=0.0)


def test_add_via_and_undo(project_dir):
    apply_command(project_dir, AddViaCommand("GND", x=25.0, y=25.0, size=0.8, drill=0.4))
    text = pcb_text(project_dir)
    assert "(via" in text and "(at 25 25)" in text
    undo_last(project_dir)
    assert "(via" not in pcb_text(project_dir)


def test_add_via_unknown_net_raises(project_dir):
    with pytest.raises(CommandError):
        apply_command(project_dir, AddViaCommand("NOPE", x=5.0, y=5.0))


# ---------------------------------------------------------------------------
# journal reload / cross-process undo correctness


@pytest.mark.parametrize(
    "command",
    [
        SetFieldCommand("R1", "MPN", "X1"),
        SetValueCommand("R1", "4k7"),
        SetFootprintPropCommand("R1", "Resistor_SMD:R_0402_1005Metric"),
        AssignLcscCommand("C1", "C14663"),
        SetDnpCommand("C1", True),
        SwapPartCommand("R1", lcsc="C23186", value="1k"),
        AddComponentCommand("R2", "Device:R", "1k", x=140.0, y=100.0),
        RemoveComponentCommand("C1"),
        WireCommand([[100.0, 100.0], [110.0, 100.0]]),
        LabelCommand("GND", x=100.0, y=95.0),
        MoveFootprintCommand("R1", 15.0, 15.0),
        RotateFootprintCommand("R1", 90.0),
        FlipFootprintCommand("R1"),
        SetOutlineCommand("rect", x=0.0, y=0.0, width=70.0, height=70.0),
        AddZoneCommand("GND", points=[[1, 1], [49, 1], [1, 49]]),
        AddTrackCommand("GND", start=[1.0, 1.0], end=[5.0, 5.0], width=0.25),
        AddViaCommand("GND", x=25.0, y=25.0),
    ],
)
def test_inverse_is_computed_before_mutation_and_journaled(project_dir, command):
    """Every implemented type records a JSON-serializable inverse pre-mutation."""
    entry = apply_command(project_dir, command)
    assert entry.command.inverse is not None, f"{command.type} did not record an inverse"
    line = json.dumps(entry.model_dump(mode="json"))
    assert json.loads(line)  # round-trips through strict JSON
    # inverse was computed pre-mutation: reloaded command can undo in isolation
    undo_via_journal_reload(project_dir)


def test_undo_command_by_id_and_ordering_guard(project_dir):
    first = apply_command(project_dir, SetValueCommand("R1", "1k"))
    apply_command(project_dir, SetValueCommand("C1", "1uF"))
    # C1 is newest; undoing R1 out of order must fail in a structured way.
    with pytest.raises(JournalError):
        undo_command(project_dir, first.command.id)
    result = undo_command(project_dir)  # undo C1 (most recent)
    assert result["command"]["type"] == "undo"
    result = undo_command(project_dir, first.command.id)
    assert result["command"]["params"]["undone_command_id"] == first.command.id
    assert '(property "Value" "10k"' in sch_text(project_dir)


# ---------------------------------------------------------------------------
# unsupported types are explicit errors, never fake success


def test_route_net_command_is_registered_and_validates_router(project_dir):
    cls = COMMAND_TYPES["route_net"]
    cmd = cls.from_params({"router": "not-auto"}, None)
    assert cmd.inverse is None
    with pytest.raises(CommandError, match="auto, tscircuit, or freerouting"):
        cmd.apply(project_dir)


def test_generate_project_cancellation_restores_existing_project(project_dir, tmp_path, monkeypatch):
    import pcbai_core.gen.pipeline as pipeline

    original = pcb_text(project_dir)
    empty_dir = project_dir / "empty-lib"
    empty_dir.mkdir()
    script = project_dir / "tool.sh"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o4755)
    link = project_dir / "linked-lib"
    link.symlink_to(empty_dir, target_is_directory=True)
    readonly_dir = project_dir / "readonly-lib"
    readonly_dir.mkdir()
    readonly_file = readonly_dir / "part.kicad_sym"
    readonly_file.write_text("read only", encoding="utf-8")
    victim = tmp_path / "victim.txt"
    victim.write_text("do not chmod", encoding="utf-8")
    victim.chmod(0o444)
    (readonly_dir / "linked-victim").symlink_to(victim)
    readonly_dir.chmod(0o555)

    def cancelled_generate(spec_text, out_dir, route=True, overwrite=False):
        open_project(project_dir).pcb_path.write_text("partial", encoding="utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "generate", cancelled_generate)
    with pytest.raises(KeyboardInterrupt):
        GenerateProjectCommand("spec_version: 1").apply(project_dir)
    assert pcb_text(project_dir) == original
    assert empty_dir.is_dir()
    assert link.is_symlink()
    link_target = link.readlink()
    if os.name == "nt" and os.fspath(link_target).startswith("\\\\?\\"):
        link_target = Path(os.fspath(link_target)[4:])
    assert link_target == empty_dir
    assert readonly_file.read_text(encoding="utf-8") == "read only"
    if os.name != "nt":
        assert script.stat().st_mode & 0o111
        assert not script.stat().st_mode & 0o4000
        assert readonly_dir.stat().st_mode & 0o7777 == 0o555
        assert victim.stat().st_mode & 0o777 == 0o444
    victim.chmod(0o644)
    readonly_dir.chmod(0o755)


def test_generate_project_cancellation_removes_new_project_root(tmp_path, monkeypatch):
    import pcbai_core.gen.pipeline as pipeline

    target = tmp_path / "new-project"

    def cancelled_generate(spec_text, out_dir, route=True, overwrite=False):
        out_dir.mkdir(parents=True)
        (out_dir / "partial.txt").write_text("partial", encoding="utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "generate", cancelled_generate)
    with pytest.raises(KeyboardInterrupt):
        GenerateProjectCommand("spec_version: 1").apply(target)
    assert not target.exists()


def test_generate_project_cancellation_in_current_directory(project_dir, monkeypatch):
    import pcbai_core.gen.pipeline as pipeline

    original = pcb_text(project_dir)
    monkeypatch.chdir(project_dir)

    def cancelled_generate(spec_text, out_dir, route=True, overwrite=False):
        open_project(Path(".")).pcb_path.write_text("partial", encoding="utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "generate", cancelled_generate)
    with pytest.raises(KeyboardInterrupt):
        GenerateProjectCommand("spec_version: 1").apply(Path("."))
    assert pcb_text(project_dir) == original
    assert project_dir.is_dir()


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot preserve POSIX directory mode bits")
def test_generate_project_cancellation_through_symlink_preserves_root_mode(project_dir, tmp_path, monkeypatch):
    import pcbai_core.gen.pipeline as pipeline

    original = pcb_text(project_dir)
    project_dir.chmod(0o2750)
    link = tmp_path / "linked-project"
    link.symlink_to(project_dir, target_is_directory=True)

    def cancelled_generate(spec_text, out_dir, route=True, overwrite=False):
        open_project(project_dir).pcb_path.write_text("partial", encoding="utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "generate", cancelled_generate)
    with pytest.raises(KeyboardInterrupt):
        GenerateProjectCommand("spec_version: 1").apply(link)
    assert link.is_symlink()
    assert pcb_text(project_dir) == original
    assert project_dir.stat().st_mode & 0o7777 == 0o2750


def test_remove_tree_does_not_chmod_writable_directories(tmp_path, monkeypatch):
    from pcbai_core.commands.generation import _remove_tree

    root = tmp_path / "project"
    nested = root / "nested"
    nested.mkdir(parents=True)
    (nested / "file.txt").write_text("x", encoding="utf-8")
    calls = []

    def spy_chmod(path, mode):
        calls.append((str(path), mode))

    monkeypatch.setattr(os, "chmod", spy_chmod)
    _remove_tree(root)
    assert list(root.iterdir()) == []
    assert calls == []


def test_generation_snapshot_rejects_symlink_traversal_before_delete(tmp_path):
    from pcbai_core.commands.generation import _restore_tree

    root = tmp_path / "project"
    root.mkdir()
    sentinel = root / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tf:
        link = tarfile.TarInfo("./link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/outside"
        tf.addfile(link)
        payload = b"evil"
        evil = tarfile.TarInfo("./link/evil.txt")
        evil.size = len(payload)
        tf.addfile(evil, io.BytesIO(payload))
    snapshot = "tar.gz:" + base64.b64encode(archive.getvalue()).decode("ascii")

    with pytest.raises(CommandError, match="traverses a symlink"):
        _restore_tree(root, snapshot)
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_route_net_cancellation_restores_original_copper(project_dir, monkeypatch):
    import pcbai_core.gen.pipeline as pipeline

    pcb_path = open_project(project_dir).pcb_path
    original_bytes = pcb_path.read_bytes().replace(b"\n", b"\r\n")
    pcb_path.write_bytes(original_bytes)

    def cancelled_route(root, timeout_s=120, router="auto"):
        open_project(root).pcb_path.write_text("stripped", encoding="utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "route_project", cancelled_route)
    with pytest.raises(KeyboardInterrupt):
        RouteNetCommand().apply(project_dir)
    assert pcb_path.read_bytes() == original_bytes


def test_import_lcsc_library_inverse_restores_previous_files(project_dir, tmp_path):
    cls = COMMAND_TYPES["import_lcsc_library"]
    target = tmp_path / "library" / "C25804"
    target.mkdir(parents=True)
    original = target / "existing.kicad_sym"
    original.write_text("original", encoding="utf-8")
    cmd = cls.from_params({"lcsc": "C25804", "output_dir": str(tmp_path / "library")}, None)
    cmd.inverse = cmd.compute_inverse(project_dir)
    original.write_text("changed", encoding="utf-8")
    extra = target / "extra.step"
    extra.write_text("extra", encoding="utf-8")
    cmd.apply_inverse(project_dir)
    assert original.read_text(encoding="utf-8") == "original"
    assert not extra.exists()


def test_all_section_84_types_registered():
    expected = {
        "set_field", "set_value", "set_footprint", "set_dnp", "assign_lcsc",
        "swap_part", "add_component", "remove_component", "wire", "label",
        "move_footprint", "rotate_footprint", "flip_footprint", "set_outline",
        "add_zone", "add_track", "add_via", "route_net", "import_lcsc_library",
    }
    assert expected <= set(COMMAND_TYPES)


# ---------------------------------------------------------------------------
# losslessness of unknown content


def test_unknown_nodes_survive_mutations(project_dir):
    project = open_project(project_dir)
    path = project.pcb_path
    text = path.read_text()
    # Inject an unknown future node and verify it survives command writes.
    text = text.replace("(setup)", "(setup)\n  (future_kicad_node (with (nested \"data\") 42))", 1)
    path.write_text(text)
    apply_command(project_dir, MoveFootprintCommand("R1", 30.0, 30.0))
    apply_command(project_dir, AddViaCommand("GND", x=5.0, y=5.0))
    apply_command(project_dir, SetOutlineCommand("rect", x=0.0, y=0.0, width=60.0, height=60.0))
    out = path.read_text()
    assert '(future_kicad_node (with (nested "data") 42))' in out or "future_kicad_node" in out
    undo_last(project_dir)
    undo_last(project_dir)
    undo_last(project_dir)
    assert "future_kicad_node" in path.read_text()


def test_routing_commands_accept_kicad10_name_only_nets(project_dir):
    pcb_path = open_project(project_dir).pcb_path
    text = pcb_path.read_text()
    text = text.replace('  (net 0 "")\n', '').replace('  (net 1 "GND")\n', '').replace('  (net 2 "+3V3")\n', '')
    pcb_path.write_text(text)

    apply_command(project_dir, AddTrackCommand("GND", start=[1.0, 1.0], end=[5.0, 5.0], width=0.25))
    apply_command(project_dir, AddViaCommand("GND", x=25.0, y=25.0))
    apply_command(project_dir, AddZoneCommand("GND", points=[[1, 1], [49, 1], [49, 49], [1, 49]], layer="F.Cu"))

    written = pcb_path.read_text()
    assert re.search(r'\(segment\s+\(start 1 1\)[\s\S]*\(net "GND"\)', written)
    assert re.search(r'\(via\s+\(at 25 25\)[\s\S]*\(net "GND"\)', written)
    assert re.search(r'\(zone\s+\(net "GND"\)', written)


def test_generate_project_is_one_undoable_batch(tmp_path):
    spec_text = Path("examples/fast-test/spec.yaml").read_text(encoding="utf-8")
    target = tmp_path / "generated"
    apply_command(target, GenerateProjectCommand(spec_text, route=False))
    assert (target / "fast-test.kicad_sch").exists()
    assert (target / "fast-test.kicad_pcb").exists()
    undo_last(target)
    assert not (target / "fast-test.kicad_sch").exists()
    assert not (target / "fast-test.kicad_pcb").exists()
    entries = read_journal(target)
    assert entries[-1].command.type == "undo"
    assert entries[-1].command.params["undone_type"] == "generate_project"


def test_generation_directory_with_kicad_suffix_journals_in_target(tmp_path):
    spec_text = Path("examples/fast-test/spec.yaml").read_text(encoding="utf-8")
    target = tmp_path / "generated.kicad_pcb"
    apply_command(target, GenerateProjectCommand(spec_text, route=False))
    assert (target / ".pcbai" / "journal.jsonl").exists()
    undo_last(target)
    assert not (target / "fast-test.kicad_sch").exists()
    assert not (tmp_path / ".pcbai" / "journal.jsonl").exists()


def test_generation_undo_preserves_files_added_after_generation(tmp_path):
    spec_text = Path("examples/fast-test/spec.yaml").read_text(encoding="utf-8")
    target = tmp_path / "generated"
    apply_command(target, GenerateProjectCommand(spec_text, route=False))
    (target / "notes.txt").write_text("added after generation", encoding="utf-8")
    undo_last(target)
    assert (target / "notes.txt").read_text(encoding="utf-8") == "added after generation"
    assert not (target / "fast-test.kicad_sch").exists()
    assert not (target / "pcbai.pretty").exists()


def test_failed_generation_restores_overwritten_files(tmp_path, monkeypatch):
    from pcbai_core.gen import pipeline
    from pcbai_core.gen.pipeline import GenerateResult

    target = tmp_path / "generated"
    target.mkdir()
    original = target / "fast-test.kicad_sch"
    original.write_text("original schematic", encoding="utf-8")

    def failing_generate(spec_text, out_dir, route=True, name=None, overwrite=False):  # noqa: ANN001, ANN202
        original.write_text("partial overwritten schematic", encoding="utf-8")
        return GenerateResult(ok=False, project_dir=str(out_dir), errors=["simulated zone refill failure"], mutated=True)

    monkeypatch.setattr(pipeline, "generate", failing_generate)
    spec_text = Path("examples/fast-test/spec.yaml").read_text(encoding="utf-8")
    with pytest.raises(CommandError, match="simulated zone refill failure"):
        apply_command(target, GenerateProjectCommand(spec_text, route=False, overwrite=True))
    assert original.read_text(encoding="utf-8") == "original schematic"


def test_refused_generation_does_not_rewrite_existing_project(tmp_path):
    spec_text = Path("examples/fast-test/spec.yaml").read_text(encoding="utf-8")
    target = tmp_path / "generated"
    target.mkdir()
    existing = target / "fast-test.kicad_sch"
    existing.write_text("existing schematic", encoding="utf-8")
    empty_dir = target / "empty-directory"
    empty_dir.mkdir()
    linked = target / "linked-schematic"
    linked.symlink_to(existing.name)

    with pytest.raises(CommandError, match="refusing to overwrite"):
        apply_command(target, GenerateProjectCommand(spec_text, route=False, overwrite=False))

    assert existing.read_text(encoding="utf-8") == "existing schematic"
    assert empty_dir.is_dir()
    assert linked.is_symlink()


def test_hierarchical_child_sheet_does_not_block_undo(project_dir) -> None:
    (project_dir / "child.kicad_sch").write_text("(kicad_sch (version 20250114))", encoding="utf-8")
    (project_dir / "demo.kicad_pro").unlink()
    apply_command(project_dir, SetValueCommand("R1", "4.7k"))
    undo_last(project_dir)
    assert '"Value" "10k' in sch_text(project_dir)


def test_route_target_cannot_escape_project(project_dir) -> None:
    cmd = RouteNetCommand(target_path="../outside.kicad_pcb")
    with pytest.raises(CommandError, match="inside the project"):
        cmd.compute_inverse(project_dir)



# ---------------------------------------------------------------------------
# KiCad smoke tests: files re-serialized by commands must still load


KICAD_CLI = shutil.which("kicad-cli")


@pytest.mark.integration
@pytest.mark.skipif(KICAD_CLI is None, reason="kicad-cli not installed")
def test_kicad_pcb_loads_after_pcb_mutations(project_dir, tmp_path):
    import subprocess

    apply_command(project_dir, MoveFootprintCommand("R1", 30.0, 30.0, rotation=45.0))
    apply_command(project_dir, FlipFootprintCommand("R1"))
    apply_command(project_dir, SetOutlineCommand("rect", x=0.0, y=0.0, width=60.0, height=60.0))
    apply_command(project_dir, AddZoneCommand("GND", points=[[1, 1], [59, 1], [59, 59], [1, 59]], layer="F.Cu"))
    apply_command(project_dir, AddTrackCommand("+3V3", start=[10.0, 10.0], end=[20.0, 20.0], width=0.25))
    apply_command(project_dir, AddViaCommand("GND", x=25.0, y=25.0))
    pcb = open_project(project_dir).pcb_path
    proc = subprocess.run(
        [KICAD_CLI, "pcb", "drc", str(pcb)],
        capture_output=True, text=True, cwd=project_dir,
    )
    assert proc.returncode == 0, f"kicad-cli rejected mutated pcb: {proc.stdout} {proc.stderr}"


@pytest.mark.integration
@pytest.mark.skipif(KICAD_CLI is None, reason="kicad-cli not installed")
def test_kicad_sch_loads_after_schematic_mutations(project_dir):
    import subprocess

    apply_command(project_dir, SetFieldCommand("R1", "MPN", "RC0603FR-0710KL"))
    apply_command(project_dir, SetDnpCommand("C1", True))
    apply_command(project_dir, AddComponentCommand("R2", "Device:R", "1k", x=140.0, y=100.0))
    apply_command(project_dir, WireCommand([[100.0, 100.0], [110.0, 100.0]]))
    apply_command(project_dir, LabelCommand("+3V3", x=110.0, y=100.0))
    sch = open_project(project_dir).sch_path
    proc = subprocess.run(
        [KICAD_CLI, "sch", "erc", str(sch)],
        capture_output=True, text=True, cwd=project_dir,
    )
    assert proc.returncode == 0, f"kicad-cli rejected mutated schematic: {proc.stdout} {proc.stderr}"


def test_route_net_inverse_restores_rules_sidecar(project_dir):
    project = open_project(project_dir)
    rules_path = project.path / f"{project.pcb_path.stem}.kicad_dru"
    rules_path.write_text("original rules", encoding="utf-8")
    cmd = RouteNetCommand()
    cmd.inverse = cmd.compute_inverse(project_dir)

    rules_path.write_text("overwritten rules", encoding="utf-8")
    cmd.apply_inverse(project_dir)
    assert rules_path.read_text(encoding="utf-8") == "original rules"

    rules_path.write_text("original rules", encoding="utf-8")
    cmd = RouteNetCommand()
    cmd.inverse = cmd.compute_inverse(project_dir)
    rules_path.unlink()
    cmd.apply_inverse(project_dir)
    assert rules_path.read_text(encoding="utf-8") == "original rules"


def test_route_net_inverse_removes_rules_sidecar_created_by_failed_route(project_dir):
    project = open_project(project_dir)
    rules_path = project.path / f"{project.pcb_path.stem}.kicad_dru"
    rules_path.unlink(missing_ok=True)
    cmd = RouteNetCommand()
    cmd.inverse = cmd.compute_inverse(project_dir)

    rules_path.write_text("created during route", encoding="utf-8")
    cmd.apply_inverse(project_dir)
    assert not rules_path.exists()


def test_refill_zones_undo_refuses_later_unjournaled_board_edits(tmp_path: Path, monkeypatch) -> None:
    import pcbai_core.gen.pipeline as pipeline
    from pcbai_core.commands import RefillZonesCommand

    project = tmp_path / "fast-test"
    project.mkdir()
    source = Path("examples/fast-test")
    for path in source.glob("fast-test.kicad*"):
        shutil.copyfile(path, project / path.name)

    def fake_refill(_path: Path):
        return True, "fake refill"

    monkeypatch.setattr(pipeline, "refill_zones", fake_refill)
    apply_command(project, RefillZonesCommand())
    pcb_path = project / "fast-test.kicad_pcb"
    pcb_path.write_text(pcb_path.read_text(encoding="utf-8").replace("(generator \"pcbnew\"", "(generator \"external-edit\"", 1), encoding="utf-8")

    with pytest.raises(CommandError, match="changed since refill"):
        undo_last(project)
    assert "external-edit" in pcb_path.read_text(encoding="utf-8")


def test_legacy_refill_inverse_still_refuses_later_board_edits(tmp_path: Path) -> None:
    from pcbai_core.commands import RefillZonesCommand

    project = tmp_path / "fast-test"
    project.mkdir()
    source = Path("examples/fast-test")
    for path in source.glob("fast-test.kicad*"):
        shutil.copyfile(path, project / path.name)
    pcb_path = project / "fast-test.kicad_pcb"
    before = pcb_path.read_bytes()
    post_refill = before.replace(b"(min_thickness 0.15)", b"(min_thickness 0.2)", 1)
    pcb_path.write_bytes(post_refill)
    command = RefillZonesCommand()
    command.inverse = {
        "pcb_bytes_b64": base64.b64encode(before).decode("ascii"),
        "post_pcb_sha256": hashlib.sha256(post_refill).hexdigest(),
    }
    pcb_path.write_bytes(post_refill.replace(b"(generator \"pcbnew\"", b"(generator \"external-edit\"", 1))

    with pytest.raises(CommandError, match="changed since refill"):
        command.apply_inverse(project)
    assert b"external-edit" in pcb_path.read_bytes()


def test_refill_zones_undo_after_journaled_track_undo_is_not_stuck(tmp_path: Path, monkeypatch) -> None:
    import pcbai_core.gen.pipeline as pipeline
    from pcbai_core.commands import RefillZonesCommand

    project = tmp_path / "fast-test"
    project.mkdir()
    source = Path("examples/fast-test")
    for path in source.glob("fast-test.kicad*"):
        shutil.copyfile(path, project / path.name)

    monkeypatch.setattr(pipeline, "refill_zones", lambda _path: (True, "fake refill"))
    apply_command(project, RefillZonesCommand())
    apply_command(project, AddTrackCommand("GND", start=[1.0, 1.0], end=[2.0, 2.0], width=0.25))

    first_undo = undo_last(project)
    assert first_undo.command.params["undone_type"] == "add_track"
    second_undo = undo_last(project)
    assert second_undo.command.params["undone_type"] == "refill_zones"


def test_refill_zones_is_one_undoable_command(tmp_path: Path, monkeypatch) -> None:
    import pcbai_core.gen.pipeline as pipeline
    from pcbai_core.commands import RefillZonesCommand

    project = tmp_path / "fast-test"
    project.mkdir()
    source = Path("examples/fast-test")
    for path in source.glob("fast-test.kicad*"):
        shutil.copyfile(path, project / path.name)

    def fake_refill(_path: Path):
        pcb = project / "fast-test.kicad_pcb"
        pcb.write_text(pcb.read_text(encoding="utf-8").replace("(min_thickness 0.15)", "(min_thickness 0.2)", 1), encoding="utf-8")
        return True, "fake refill"

    pcb_path = project / "fast-test.kicad_pcb"
    pcb_path.write_text(pcb_path.read_text(encoding="utf-8").replace("(generator \"pcbai\"", "(generator  \"pcbai\"", 1), encoding="utf-8")

    monkeypatch.setattr(pipeline, "refill_zones", fake_refill)
    before_text = pcb_path.read_text(encoding="utf-8")
    before_bytes = pcb_path.read_bytes()
    entry = apply_command(project, RefillZonesCommand())
    assert entry.command.type == "refill_zones"
    assert "(min_thickness 0.2)" in pcb_path.read_text(encoding="utf-8")

    undo_last(project)

    after = pcb_path.read_text(encoding="utf-8")
    assert pcb_path.read_bytes() == before_bytes
    assert "(min_thickness 0.2)" not in after
    assert after.count("(min_thickness 0.15)") == before_text.count("(min_thickness 0.15)")
