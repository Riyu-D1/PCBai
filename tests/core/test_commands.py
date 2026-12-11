"""Command apply/invert, journal, and undo tests."""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from pcbai_core.commands import (
    AddComponentCommand,
    CommandError,
    FlipFootprintCommand,
    MoveFootprintCommand,
    SetDnpCommand,
    SetFieldCommand,
    SetSymbolPropertyCommand,
    SwapPartCommand,
    apply_command,
    read_journal,
    undo_last,
)
from pcbai_core.commands.journal import JournalError, journal_path
from pcbai_core.kicad.project import open_project, pcb_footprints, position


def _use_fake_home(monkeypatch: pytest.MonkeyPatch, fake_home: Path) -> None:
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(fake_home))
        monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    else:
        monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.delenv("KICAD_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)


def _default_kicad_config_root(fake_home: Path) -> Path:
    if os.name == "nt":
        return fake_home / "AppData" / "Roaming" / "kicad"
    if sys.platform == "darwin":
        return fake_home / "Library" / "Preferences" / "kicad"
    return fake_home / ".config" / "kicad"


def test_apply_through_standalone_link_journals_in_target_project(tmp_path: Path) -> None:
    source = Path("examples/fast-test")
    real = tmp_path / "real"
    links = tmp_path / "links"
    real.mkdir()
    links.mkdir()
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        shutil.copyfile(source / f"fast-test.{suffix}", real / f"alpha.{suffix}")
    link = links / "standalone.kicad_sch"
    link.symlink_to(real / "alpha.kicad_sch")

    apply_command(link, SetSymbolPropertyCommand("R1", "Value", "4.7k"))
    assert (real / ".pcbai" / "journal.jsonl").exists()
    assert not (links / ".pcbai" / "journal.jsonl").exists()
    undo_last(link)
    assert '"Value" "5.1k' in (real / "alpha.kicad_sch").read_text(encoding="utf-8")


def test_standalone_schematic_symlink_opens_complete_target_project(tmp_path: Path) -> None:
    source = Path("examples/fast-test")
    real = tmp_path / "real"
    links = tmp_path / "links"
    real.mkdir()
    links.mkdir()
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        shutil.copyfile(source / f"fast-test.{suffix}", real / f"alpha.{suffix}")
    link = links / "standalone.kicad_sch"
    link.symlink_to(real / "alpha.kicad_sch")

    project = open_project(link)
    assert project.name == "alpha"
    assert project.path == real
    assert project.pcb_path == real / "alpha.kicad_pcb"


def test_project_refresh_preserves_symlinked_schematic_identity(tmp_path: Path) -> None:
    source = Path("examples/fast-test")
    target = tmp_path / "shared"
    target.mkdir()
    for stem in ("alpha", "zeta"):
        for suffix in ("kicad_pcb", "kicad_pro"):
            shutil.copyfile(source / f"fast-test.{suffix}", target / f"{stem}.{suffix}")
    shutil.copyfile(source / "fast-test.kicad_sch", target / "alpha.kicad_sch")
    (target / "zeta.kicad_sch").symlink_to("alpha.kicad_sch")

    project = open_project(target / "zeta.kicad_pcb")
    assert project.name == "zeta"
    assert project.sch_path.name == "zeta.kicad_sch"
    refreshed = open_project(project.sch_path)
    assert refreshed.name == "zeta"
    assert refreshed.pcb_path.name == "zeta.kicad_pcb"


def test_set_symbol_property_apply_and_inverse(project_dir):
    cmd = SetSymbolPropertyCommand(ref="R1", key="LCSC", value="C99999")
    apply_command(project_dir, cmd, actor="agent:test")

    sch_text = open_project(project_dir).sch_path.read_text()
    assert "C99999" in sch_text
    assert cmd.inverse is not None
    assert cmd.inverse["value"] == "C25804"

    undo_last(project_dir)
    sch_text = open_project(project_dir).sch_path.read_text()
    assert "C25804" in sch_text
    assert "C99999" not in sch_text


def test_set_new_property_and_undo_removes_it(project_dir):
    cmd = SetSymbolPropertyCommand(ref="C1", key="MPN", value="ABC123")
    apply_command(project_dir, cmd)
    sch_text = open_project(project_dir).sch_path.read_text()
    assert "ABC123" in sch_text
    undo_last(project_dir)
    sch_text = open_project(project_dir).sch_path.read_text()
    assert "ABC123" not in sch_text


def test_move_footprint_apply_undo(project_dir):
    cmd = MoveFootprintCommand(ref="R1", x=30.0, y=40.0, rotation=45.0)
    apply_command(project_dir, cmd)
    project = open_project(project_dir)
    fp = pcb_footprints(project.pcb_path)[0]
    assert position(fp) == (30.0, 40.0, 45.0)
    undo_last(project_dir)
    project = open_project(project_dir)
    fp = pcb_footprints(project.pcb_path)[0]
    assert position(fp) == (10.0, 10.0, 90.0)


def test_numeric_property_value_is_written_as_string(project_dir):
    apply_command(project_dir, SetSymbolPropertyCommand("R1", "Value", "100"))
    sch_text = open_project(project_dir).sch_path.read_text()
    assert '(property "Value" "100"' in sch_text


def test_rotate_footprint_updates_pad_angles(project_dir):
    apply_command(project_dir, MoveFootprintCommand("R1", 10.0, 10.0, rotation=45.0))
    pcb_text = open_project(project_dir).pcb_path.read_text()
    assert "(at -0.8 0 315)" in pcb_text
    undo_last(project_dir)
    pcb_text = open_project(project_dir).pcb_path.read_text()
    assert "(at -0.8 0)" in pcb_text or "(at -0.8 0 0)" in pcb_text


def test_journal_records_entries(project_dir):
    apply_command(project_dir, SetSymbolPropertyCommand("R1", "Value", "4k7"), actor="agent:test")
    entries = read_journal(project_dir)
    assert len(entries) == 1
    assert entries[0].command.type == "set_symbol_property"
    assert entries[0].command.actor == "agent:test"
    assert entries[0].result == "ok"
    # journal is valid JSONL
    lines = journal_path(project_dir).read_text().splitlines()
    for line in lines:
        json.loads(line)


def test_undo_appends_entry_not_rewrite(project_dir):
    apply_command(project_dir, MoveFootprintCommand("R1", 1.0, 1.0))
    undo_last(project_dir)
    entries = read_journal(project_dir)
    assert len(entries) == 2
    assert entries[-1].command.type == "undo"


def test_repeated_undo_walks_back_distinct_commands(project_dir):
    apply_command(project_dir, SetSymbolPropertyCommand("R1", "Value", "100"))
    apply_command(project_dir, SetSymbolPropertyCommand("R1", "LCSC", "C11111"))
    undo_last(project_dir)
    undo_last(project_dir)
    sch_text = open_project(project_dir).sch_path.read_text()
    assert "C11111" not in sch_text
    assert '(property "Value" "10k"' in sch_text
    with pytest.raises(JournalError):
        undo_last(project_dir)


def test_undo_empty_journal_raises(project_dir):
    with pytest.raises(JournalError):
        undo_last(project_dir)


def test_failed_apply_is_logged(project_dir):
    cmd = SetSymbolPropertyCommand(ref="ZZ9", key="Value", value="x")
    with pytest.raises(CommandError):
        apply_command(project_dir, cmd)
    entries = read_journal(project_dir)
    assert len(entries) == 1
    assert entries[0].result == "error"


def test_git_commit_integration(project_dir):
    import subprocess

    subprocess.run(["git", "init"], cwd=project_dir, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.t"], cwd=project_dir, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=project_dir, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=project_dir, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=project_dir, capture_output=True)

    entry = apply_command(
        project_dir, MoveFootprintCommand("R1", 5.0, 5.0), git_commit=True
    )
    assert entry.message is not None and entry.message.startswith("git:")
    log = subprocess.run(
        ["git", "log", "--oneline"], cwd=project_dir, capture_output=True, text=True
    )
    assert "pcbai: move_footprint" in log.stdout


def test_git_commit_integration_skips_projects_nested_in_parent_repo(project_dir):
    import subprocess

    parent = project_dir.parent
    subprocess.run(["git", "init"], cwd=parent, capture_output=True)
    entry = apply_command(
        project_dir, MoveFootprintCommand("R1", 5.0, 5.0), git_commit=True
    )
    assert entry.message is None


def test_move_footprint_moves_embedded_zone_and_undo_restores_it(tmp_path):
    from pcbai_core.gen import generate
    from pcbai_core.kicad.sexpr import children, parse_file

    spec_text = Path("examples/esp32s3-usbc-breakout/spec.yaml").read_text(encoding="utf-8")
    result = generate(spec_text, tmp_path / "out", route=False)
    assert result.ok, result.errors
    pcb_path = next((tmp_path / "out").glob("*.kicad_pcb"))

    def zone_points():
        root = parse_file(pcb_path)[0]
        fp = next(node for node in children(root, "footprint") if "ESP32-S3-WROOM-1" in str(node[1]))
        points = []

        def walk(item):
            for child in item:
                if isinstance(child, list):
                    if child and child[0] == "xy":
                        points.append((str(child[1]), str(child[2])))
                    else:
                        walk(child)

        for zone in children(fp, "zone"):
            walk(zone)
        return points

    before = zone_points()
    apply_command(tmp_path / "out", MoveFootprintCommand("U3", 55.0, 47.15, 0.0))
    moved = zone_points()
    assert moved[0] == ("31", "40.4")
    undo_last(tmp_path / "out")
    assert zone_points() == before


def test_legacy_move_inverse_without_zone_snapshot_leaves_zone_untouched(tmp_path):
    from pcbai_core.gen import generate
    from pcbai_core.kicad.sexpr import children, parse_file

    spec_text = Path("examples/esp32s3-usbc-breakout/spec.yaml").read_text(encoding="utf-8")
    result = generate(spec_text, tmp_path / "out", route=False)
    assert result.ok, result.errors
    pcb_path = next((tmp_path / "out").glob("*.kicad_pcb"))

    def serialized_zones():
        root = parse_file(pcb_path)[0]
        fp = next(node for node in children(root, "footprint") if "ESP32-S3-WROOM-1" in str(node[1]))
        return [str(zone) for zone in children(fp, "zone")]

    before = serialized_zones()
    cmd = MoveFootprintCommand("U3", 55.0, 47.15, 0.0)
    # Simulate an inverse recorded before zone snapshots and zone-following
    # movement existed. Applying it must restore only the footprint position.
    cmd.inverse = {"ref": "U3", "x": 45.0, "y": 42.15, "rotation": 0.0}
    cmd.apply_inverse(tmp_path / "out")
    assert serialized_zones() == before


def test_move_and_flip_transform_embedded_zone_arcs_and_filled_copper(tmp_path):
    from pcbai_core.gen import generate
    from pcbai_core.kicad.sexpr import children, first_child, parse_file, write_file

    spec_text = Path("examples/esp32s3-usbc-breakout/spec.yaml").read_text(encoding="utf-8")
    result = generate(spec_text, tmp_path / "out", route=False)
    assert result.ok, result.errors
    project_root = tmp_path / "out"
    pcb_path = next(project_root.glob("*.kicad_pcb"))
    parsed = parse_file(pcb_path)
    fp = next(node for node in children(parsed[0], "footprint") if "ESP32-S3-WROOM-1" in str(node[1]))
    zone = children(fp, "zone")[0]
    polygon = first_child(zone, "polygon")
    assert polygon is not None
    pts = first_child(polygon, "pts")
    assert pts is not None
    # KiCad polygonal geometry can carry arcs through start/mid/end points;
    # filled polygons save the poured copper separately from the outline.
    pts.append(["arc", ["start", "21", "14.4"], ["mid", "22", "15.4"], ["end", "23", "14.4"]])
    zone.append(["filled_polygon", ["layer", "F.Cu"], ["pts", ["xy", "21", "14.4"]]])
    write_file(pcb_path, parsed)

    apply_command(project_root, MoveFootprintCommand("U3", 55.0, 47.15, 0.0))
    parsed = parse_file(pcb_path)
    fp = next(node for node in children(parsed[0], "footprint") if "ESP32-S3-WROOM-1" in str(node[1]))
    zone = children(fp, "zone")[0]
    polygon = first_child(zone, "polygon")
    assert polygon is not None
    arc = next(node for node in polygon if isinstance(node, list) and node and node[0] == "pts" for node in node if isinstance(node, list) and node and node[0] == "arc")
    # The transformation is what matters, not the generator's current initial
    # placement. Derive expected arc coordinates from the pre-move footprint origin.
    assert [[float(str(v)) for v in point[1:3]] for point in arc[1:4]] == [[31.0, 32.8], [32.0, 33.8], [33.0, 32.8]]
    filled = first_child(zone, "filled_polygon")
    assert filled is not None
    filled_xy = next(node for node in filled if isinstance(node, list) and node and node[0] == "pts" for node in node if isinstance(node, list) and node and node[0] == "xy")
    assert [str(filled_xy[1]), str(filled_xy[2])] == ["31", "32.8"]

    apply_command(project_root, FlipFootprintCommand("U3"))
    parsed = parse_file(pcb_path)
    fp = next(node for node in children(parsed[0], "footprint") if "ESP32-S3-WROOM-1" in str(node[1]))
    zone = children(fp, "zone")[0]
    polygon = first_child(zone, "polygon")
    assert polygon is not None
    arc = next(node for node in polygon if isinstance(node, list) and node and node[0] == "pts" for node in node if isinstance(node, list) and node and node[0] == "arc")
    assert [str(point[1]) for point in arc[1:4]] == ["79", "78", "77"]


def test_flip_footprint_matches_kicad_embedded_zone_semantics(tmp_path):
    from pcbai_core.gen import generate
    from pcbai_core.kicad.sexpr import children, first_child, parse_file

    spec_text = Path("examples/esp32s3-usbc-breakout/spec.yaml").read_text(encoding="utf-8")
    result = generate(spec_text, tmp_path / "out", route=False)
    assert result.ok, result.errors
    apply_command(tmp_path / "out", FlipFootprintCommand("U3"))
    pcb_path = next((tmp_path / "out").glob("*.kicad_pcb"))
    root = parse_file(pcb_path)[0]
    fp = next(node for node in children(root, "footprint") if "ESP32-S3-WROOM-1" in str(node[1]))
    at = first_child(fp, "at")
    assert at is not None
    # pcbnew-normalized saves write integral floats as "45" while the raw
    # generated file may write "45.0"; both are the same KiCad coordinate.
    assert [float(str(v)) for v in at[1:4]] == [45.0, 28.75, 180.0]
    assert str(first_child(fp, "layer")[1]) == "B.Cu"
    points = []

    def walk(item):
        for child in item:
            if isinstance(child, list):
                if child and child[0] == "xy":
                    points.append((str(child[1]), str(child[2])))
                else:
                    walk(child)

    for zone in children(fp, "zone"):
        walk(zone)
    assert points[:4] == [("69", "22"), ("21", "22"), ("21", "1"), ("69", "1")]
    undo_last(tmp_path / "out")
    root = parse_file(pcb_path)[0]
    fp = next(node for node in children(root, "footprint") if "ESP32-S3-WROOM-1" in str(node[1]))
    assert str(first_child(fp, "layer")[1]) == "F.Cu"



def test_set_field_updates_split_units_across_hierarchy_and_restores_each(project_dir):
    root = project_dir
    root_path = root / "demo.kicad_sch"
    root_text = root_path.read_text(encoding="utf-8")
    sheet = '  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)\n    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))\n    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))\n'
    root_path.write_text(root_text.rstrip()[:-1] + "\n" + sheet + ")\n", encoding="utf-8")
    child_text = '(kicad_sch (version 20260206) (generator pcbai-test) (uuid 33333333-3333-3333-3333-333333333333)\n  (symbol (lib_id "Device:R") (at 20 20 0) (unit 1)\n    (property "Reference" "R1" (at 20 20 0))\n    (property "Value" "5.1k" (at 20 21 0))\n    (uuid 44444444-4444-4444-4444-444444444444))\n)\n'
    (root / "demo-child.kicad_sch").write_text(child_text, encoding="utf-8")

    apply_command(root, SetFieldCommand("R1", "Value", "4.7k"))
    assert '(property "Value" "4.7k"' in root_path.read_text(encoding="utf-8")
    assert '(property "Value" "4.7k"' in (root / "demo-child.kicad_sch").read_text(encoding="utf-8")
    assert '(property "Value" "4.7k"' in (root / "demo.kicad_pcb").read_text(encoding="utf-8")

    undo_last(root)
    assert '(property "Value" "10k"' in root_path.read_text(encoding="utf-8")
    assert '(property "Value" "5.1k"' in (root / "demo-child.kicad_sch").read_text(encoding="utf-8")


def test_undo_in_copied_project_does_not_write_original_schematic(project_dir, tmp_path: Path):
    apply_command(project_dir, SetSymbolPropertyCommand("R1", "Value", "4.7k"))
    copied = tmp_path / "copied"
    shutil.copytree(project_dir, copied)
    original_text = (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")

    undo_last(copied)

    assert '(property "Value" "10k"' in (copied / "demo.kicad_sch").read_text(encoding="utf-8")
    assert (project_dir / "demo.kicad_sch").read_text(encoding="utf-8") == original_text


def test_unannotated_placeholder_reference_is_rejected(project_dir):
    with pytest.raises(CommandError, match="unannotated reference"):
        apply_command(project_dir, SetSymbolPropertyCommand("R?", "Value", "10k"))


def test_legacy_inverse_without_units_restores_only_first_symbol(project_dir):
    root_path = project_dir / "demo.kicad_sch"
    root_text = root_path.read_text(encoding="utf-8")
    sheet = '  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)\n    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))\n    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))\n'
    root_path.write_text(root_text.rstrip()[:-1] + "\n" + sheet + ")\n", encoding="utf-8")
    child_path = project_dir / "demo-child.kicad_sch"
    child_path.write_text('(kicad_sch (version 20260206) (generator pcbai-test) (uuid 33333333-3333-3333-3333-333333333333)\n  (symbol (lib_id "Device:R") (at 20 20 0) (unit 1)\n    (property "Reference" "R1" (at 20 20 0))\n    (property "Value" "5.1k" (at 20 21 0))\n    (uuid 44444444-4444-4444-4444-444444444444))\n)\n', encoding="utf-8")
    cmd = SetSymbolPropertyCommand("R1", "Value", "4.7k")
    cmd.inverse = {"ref": "R1", "key": "Value", "value": "10k", "had_property": True}

    cmd.apply_inverse(project_dir)

    assert '(property "Value" "10k"' in root_path.read_text(encoding="utf-8")
    assert '(property "Value" "5.1k"' in child_path.read_text(encoding="utf-8")


def test_split_unit_edit_does_not_partially_write_when_a_sheet_is_readonly(project_dir):
    root_path = project_dir / "demo.kicad_sch"
    root_text = root_path.read_text(encoding="utf-8")
    sheet = '  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)\n    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))\n    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))\n'
    root_path.write_text(root_text.rstrip()[:-1] + "\n" + sheet + ")\n", encoding="utf-8")
    child_path = project_dir / "demo-child.kicad_sch"
    child_path.write_text('(kicad_sch (version 20260206) (generator pcbai-test) (uuid 33333333-3333-3333-3333-333333333333)\n  (symbol (lib_id "Device:R") (at 20 20 0) (unit 1)\n    (property "Reference" "R1" (at 20 20 0))\n    (property "Value" "5.1k" (at 20 21 0))\n    (uuid 44444444-4444-4444-4444-444444444444))\n)\n', encoding="utf-8")
    child_path.chmod(0o444)
    before_root = root_path.read_text(encoding="utf-8")
    before_child = child_path.read_text(encoding="utf-8")
    try:
        with pytest.raises(CommandError, match="cannot write schematic sheet"):
            apply_command(project_dir, SetSymbolPropertyCommand("R1", "Value", "4.7k"))
    finally:
        child_path.chmod(0o644)

    assert root_path.read_text(encoding="utf-8") == before_root
    assert child_path.read_text(encoding="utf-8") == before_child


def test_reference_edit_undo_uses_symbol_uuid_after_reference_changes(project_dir):
    root_path = project_dir / "demo.kicad_sch"
    root_text = root_path.read_text(encoding="utf-8")
    sheet = '  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)\n    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))\n    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))\n'
    root_path.write_text(root_text.rstrip()[:-1] + "\n" + sheet + ")\n", encoding="utf-8")
    child_path = project_dir / "demo-child.kicad_sch"
    child_path.write_text('(kicad_sch (version 20260206) (generator pcbai-test) (uuid 33333333-3333-3333-3333-333333333333)\n  (symbol (lib_id "Device:R") (at 20 20 0) (unit 1)\n    (property "Reference" "R1" (at 20 20 0))\n    (property "Value" "5.1k" (at 20 21 0))\n    (uuid 44444444-4444-4444-4444-444444444444))\n)\n', encoding="utf-8")

    apply_command(project_dir, SetFieldCommand("R1", "Reference", "R10"))
    assert '(property "Reference" "R10"' in child_path.read_text(encoding="utf-8")

    undo_last(project_dir)
    assert '(property "Reference" "R1"' in root_path.read_text(encoding="utf-8")
    assert '(property "Reference" "R1"' in child_path.read_text(encoding="utf-8")
    assert '(property "Reference" "R10"' not in child_path.read_text(encoding="utf-8")


def test_schematic_property_undo_does_not_require_board_file(project_dir):
    apply_command(project_dir, SetSymbolPropertyCommand("R1", "Value", "4.7k"))
    board = project_dir / "demo.kicad_pcb"
    board.unlink()

    undo_last(project_dir)

    assert '(property "Value" "10k"' in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")


def _add_child_sheet_with_r1(root: Path, ref: str = "R1") -> Path:
    root_path = root / "demo.kicad_sch"
    root_text = root_path.read_text(encoding="utf-8")
    sheet = '  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)\n    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))\n    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))\n'
    root_path.write_text(root_text.rstrip()[:-1] + "\n" + sheet + ")\n", encoding="utf-8")
    child_path = root / "demo-child.kicad_sch"
    child_path.write_text(f'(kicad_sch (version 20260206) (generator pcbai-test) (uuid 33333333-3333-3333-3333-333333333333)\n  (symbol (lib_id "Device:R") (at 20 20 0) (unit 1)\n    (property "Reference" "{ref}" (at 20 20 0))\n    (property "Value" "5.1k" (at 20 21 0))\n    (property "LCSC" "C23186" (at 20 22 0))\n    (uuid 44444444-4444-4444-4444-444444444444))\n)\n', encoding="utf-8")
    return child_path


def test_set_dnp_updates_reference_in_hierarchical_child_sheet(project_dir):
    child_path = _add_child_sheet_with_r1(project_dir)

    apply_command(project_dir, SetDnpCommand("R1", True))
    assert "(dnp yes)" in child_path.read_text(encoding="utf-8")
    assert "(dnp yes)" in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")

    undo_last(project_dir)
    assert "(dnp yes)" not in child_path.read_text(encoding="utf-8")
    assert "(dnp yes)" not in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")


def test_swap_part_updates_reference_in_hierarchical_child_sheet(project_dir):
    child_path = _add_child_sheet_with_r1(project_dir)

    apply_command(project_dir, SwapPartCommand("R1", "C999999", value="4.7k"))
    child_text = child_path.read_text(encoding="utf-8")
    assert '(property "Value" "4.7k"' in child_text
    assert '(property "LCSC" "C999999"' in child_text

    undo_last(project_dir)
    child_text = child_path.read_text(encoding="utf-8")
    assert '(property "Value" "5.1k"' in child_text
    assert '(property "LCSC" "C23186"' in child_text


def test_add_component_rejects_duplicate_reference_in_child_sheet(project_dir):
    _add_child_sheet_with_r1(project_dir, ref="R99")

    with pytest.raises(CommandError, match="already exists in the schematic hierarchy"):
        apply_command(project_dir, AddComponentCommand("R99", "Device:R", "10k", 100, 100))


def test_add_component_uses_instance_reference_in_shared_sheet(project_dir):
    root_path = project_dir / "demo.kicad_sch"
    root_text = root_path.read_text(encoding="utf-8")
    sheet = '  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)\n    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))\n    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))\n'
    root_path.write_text(root_text.rstrip()[:-1] + "\n" + sheet + ")\n", encoding="utf-8")
    child_path = project_dir / "demo-child.kicad_sch"
    child_path.write_text(
        '(kicad_sch (version 20260206) (generator pcbai-test) (uuid 33333333-3333-3333-3333-333333333333)\n'
        '  (symbol (lib_id "Device:R") (at 20 20 0) (unit 1)\n'
        '    (property "Reference" "R2" (at 20 20 0))\n'
        '    (property "Value" "5.1k" (at 20 21 0))\n'
        '    (uuid 44444444-4444-4444-4444-444444444444)\n'
        '    (instances\n'
        '      (project "demo"\n'
        '        (path "/00000000-0000-0000-0000-0000000000aa/22222222-2222-2222-2222-222222222222"\n'
        '          (reference "R99")\n'
        '          (unit 1)))))\n'
        ')\n',
        encoding="utf-8",
    )

    apply_command(project_dir, AddComponentCommand("R2", "Device:R", "10k", 100, 100))
    apply_command(project_dir, SetSymbolPropertyCommand("R2", "Value", "4.7k"))
    assert '(property "Value" "5.1k"' in child_path.read_text(encoding="utf-8")
    undo_last(project_dir)
    undo_last(project_dir)
    with pytest.raises(CommandError, match="already exists in the schematic hierarchy"):
        apply_command(project_dir, AddComponentCommand("R99", "Device:R", "10k", 100, 100))


def test_add_component_ignores_reference_on_removed_sheet_instance(project_dir):
    root_path = project_dir / "demo.kicad_sch"
    root_text = root_path.read_text(encoding="utf-8")
    sheet = '  (sheet (at 10 10) (size 20 20) (uuid 22222222-2222-2222-2222-222222222222)\n    (property "Sheetname" "child" (at 10 10 0) (effects (font (size 1.27 1.27))))\n    (property "Sheetfile" "demo-child.kicad_sch" (at 10 10 0) (effects (font (size 1.27 1.27)))))\n'
    root_path.write_text(root_text.rstrip()[:-1] + "\n" + sheet + ")\n", encoding="utf-8")
    child_path = project_dir / "demo-child.kicad_sch"
    child_path.write_text(
        '(kicad_sch (version 20260206) (generator pcbai-test) (uuid 33333333-3333-3333-3333-333333333333)\n'
        '  (symbol (lib_id "Device:R") (at 20 20 0) (unit 1)\n'
        '    (property "Reference" "R98" (at 20 20 0))\n'
        '    (property "Value" "5.1k" (at 20 21 0))\n'
        '    (uuid 44444444-4444-4444-4444-444444444444)\n'
        '    (instances\n'
        '      (project "demo"\n'
        '        (path "/00000000-0000-0000-0000-0000000000aa/22222222-2222-2222-2222-222222222222"\n'
        '          (reference "R99")\n'
        '          (unit 1))\n'
        '        (path "/00000000-0000-0000-0000-0000000000aa/55555555-5555-5555-5555-555555555555"\n'
        '          (reference "R97")\n'
        '          (unit 1)))))\n'
        ')\n',
        encoding="utf-8",
    )

    apply_command(project_dir, AddComponentCommand("R97", "Device:R", "10k", 100, 100))
    assert '(property "Reference" "R97"' in root_path.read_text(encoding="utf-8")


def test_add_component_rejects_duplicate_reference_on_pcb(project_dir):
    pcb_path = project_dir / "demo.kicad_pcb"
    text = pcb_path.read_text(encoding="utf-8")
    extra = """  (footprint "Resistor_SMD:R_0603_1608Metric"
    (layer "F.Cu")
    (uuid "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
    (at 20 20)
    (property "Reference" "R98")
    (property "Value" "1k")
  )
"""
    pcb_path.write_text(text.rstrip()[:-1] + "\n" + extra + ")\n", encoding="utf-8")

    with pytest.raises(CommandError, match="already exists on the PCB"):
        apply_command(project_dir, AddComponentCommand("R98", "Device:R", "10k", 100, 100))


def test_clear_lcsc_is_one_undoable_command_across_supplier_aliases(project_dir) -> None:
    from pcbai_core.commands import ClearLcscCommand
    from pcbai_core.graph.build import build_design_graph

    sch_path = project_dir / "demo.kicad_sch"
    sch_path.write_text(
        sch_path.read_text(encoding="utf-8").replace(
            '(property "LCSC" "C25804" (at 100 106 0))',
            '(property "LCSC" "C25804" (at 100 106 0))\n    (property "LCSC Part #" "COLD" (at 100 108 0))',
            1,
        ),
        encoding="utf-8",
    )

    entry = apply_command(project_dir, ClearLcscCommand("R1"))

    assert entry.command.type == "clear_lcsc"
    graph = build_design_graph(open_project(project_dir))
    assert graph.components["R1"].lcsc is None
    undo_last(project_dir)
    graph = build_design_graph(open_project(project_dir))
    assert graph.components["R1"].fields["LCSC"] == "C25804"
    assert graph.components["R1"].fields["LCSC Part #"] == "COLD"


def test_add_component_undo_refuses_changed_copied_footprint_before_symbol_delete(project_dir):
    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    footprint = project_dir / "pcbai.pretty" / "R_0603_1608Metric.kicad_mod"
    footprint.write_text("user edited footprint", encoding="utf-8")

    with pytest.raises(CommandError, match="footprint file changed"):
        undo_last(project_dir)
    assert '"Reference" "R91"' in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")
    assert footprint.exists()


def test_add_component_undo_preserves_later_library_table_entries(project_dir):
    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    table = project_dir / "fp-lib-table"
    text = table.read_text(encoding="utf-8")
    table.write_text(
        text.rstrip()[:-1]
        + '\n  (lib (name "other") (type "KiCad") (uri "${KIPRJMOD}/other.pretty") (options "") (descr "User library"))\n)\n',
        encoding="utf-8",
    )

    undo_last(project_dir)
    after = table.read_text(encoding="utf-8")
    assert '(name "other")' in after
    assert '(name "pcbai")' not in after


def test_add_component_undo_in_project_copy_does_not_touch_original(project_dir, tmp_path):
    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    original_footprint = project_dir / "pcbai.pretty" / "R_0603_1608Metric.kicad_mod"
    copied = tmp_path / "copied"
    shutil.copytree(project_dir, copied)

    undo_last(copied)
    assert original_footprint.exists()
    assert (project_dir / "fp-lib-table").exists()
    assert not (copied / "pcbai.pretty" / "R_0603_1608Metric.kicad_mod").exists()
    assert '"Reference" "R91"' in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")
    assert '"Reference" "R91"' not in (copied / "demo.kicad_sch").read_text(encoding="utf-8")


def test_add_component_uses_existing_project_local_pcbai_library(project_dir):
    custom = project_dir / "custom.pretty"
    custom.mkdir()
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${KIPRJMOD}/custom.pretty") (options "") (descr "Custom pcbai library")))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert (custom / "R_0603_1608Metric.kicad_mod").exists()
    assert not (project_dir / "pcbai.pretty").exists()
    assert (project_dir / "fp-lib-table").read_text(encoding="utf-8") == table_text

    undo_last(project_dir)
    assert not (custom / "R_0603_1608Metric.kicad_mod").exists()
    assert (project_dir / "fp-lib-table").read_text(encoding="utf-8") == table_text


def test_add_component_refuses_disabled_pcbai_library_before_mutating(project_dir):
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${KIPRJMOD}/custom.pretty") (options "") (descr "Disabled") (disabled)))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    with pytest.raises(CommandError, match="disabled"):
        apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert '"Reference" "R91"' not in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")
    assert not (project_dir / "custom.pretty" / "R_0603_1608Metric.kicad_mod").exists()


def test_add_component_refuses_file_backed_pcbai_library_before_mutating(project_dir):
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${KIPRJMOD}/R_0603_1608Metric.kicad_mod") (options "") (descr "File backed")))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    with pytest.raises(CommandError, match="not a .pretty directory"):
        apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert '"Reference" "R91"' not in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")


def test_add_component_resolves_environment_path_variable_for_pcbai_library(project_dir, monkeypatch):
    monkeypatch.setenv("PCBAI_TEST_FP_ROOT", str(project_dir))
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${PCBAI_TEST_FP_ROOT}/custom.pretty") (options "") (descr "Custom variable")))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert (project_dir / "custom.pretty" / "R_0603_1608Metric.kicad_mod").exists()


def test_add_component_refuses_undefined_path_variable_before_mutating(project_dir, monkeypatch):
    monkeypatch.delenv("PCBAI_MISSING_FP_ROOT", raising=False)
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${PCBAI_MISSING_FP_ROOT}/custom.pretty") (options "") (descr "Missing variable")))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    with pytest.raises(CommandError, match="undefined KiCad path variable"):
        apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert '"Reference" "R91"' not in (project_dir / "demo.kicad_sch").read_text(encoding="utf-8")


def test_add_component_resolves_kicad_configured_path_variable(project_dir, monkeypatch, tmp_path):
    fake_home = tmp_path / "home"
    config = _default_kicad_config_root(fake_home) / "10.0" / "kicad_common.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"environment": {"vars": {"PCBAI_CONFIG_FP_ROOT": str(project_dir)}}}), encoding="utf-8")
    _use_fake_home(monkeypatch, fake_home)
    monkeypatch.delenv("PCBAI_CONFIG_FP_ROOT", raising=False)
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${PCBAI_CONFIG_FP_ROOT}/custom.pretty") (options "") (descr "Configured variable")))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert (project_dir / "custom.pretty" / "R_0603_1608Metric.kicad_mod").exists()


def test_add_component_prefers_newest_kicad_configured_path_variable(project_dir, monkeypatch, tmp_path):
    fake_home = tmp_path / "home"
    for version, value in [("9.0", str(tmp_path / "wrong")), ("10.0", str(project_dir))]:
        config = _default_kicad_config_root(fake_home) / version / "kicad_common.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"environment": {"vars": {"PCBAI_CONFIG_FP_ROOT": value}}}), encoding="utf-8")
    _use_fake_home(monkeypatch, fake_home)
    monkeypatch.delenv("PCBAI_CONFIG_FP_ROOT", raising=False)
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${PCBAI_CONFIG_FP_ROOT}/custom.pretty") (options "") (descr "Configured variable")))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert (project_dir / "custom.pretty" / "R_0603_1608Metric.kicad_mod").exists()


def test_add_component_honors_kicad_config_home(project_dir, monkeypatch, tmp_path):
    config_home = tmp_path / "kicad-config"
    config = config_home / "10.0" / "kicad_common.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"environment": {"vars": {"PCBAI_CONFIG_HOME_FP_ROOT": str(project_dir)}}}), encoding="utf-8")
    monkeypatch.setenv("KICAD_CONFIG_HOME", str(config_home))
    monkeypatch.delenv("PCBAI_CONFIG_HOME_FP_ROOT", raising=False)
    table_text = '(fp_lib_table (version 7) (lib (name "pcbai") (type "KiCad") (uri "${PCBAI_CONFIG_HOME_FP_ROOT}/custom.pretty") (options "") (descr "Configured variable")))\n'
    (project_dir / "fp-lib-table").write_text(table_text, encoding="utf-8")

    apply_command(project_dir, AddComponentCommand("R91", "Device:R", "10k", 100, 100, footprint="pcbai:R_0603_1608Metric"))
    assert (project_dir / "custom.pretty" / "R_0603_1608Metric.kicad_mod").exists()
