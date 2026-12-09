"""Command apply/invert, journal, and undo tests."""

import json

import pytest
from pcbai_core.commands import (
    CommandError,
    MoveFootprintCommand,
    SetSymbolPropertyCommand,
    apply_command,
    read_journal,
    undo_last,
)
from pcbai_core.commands.journal import JournalError, journal_path
from pcbai_core.kicad.project import open_project, pcb_footprints, position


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
