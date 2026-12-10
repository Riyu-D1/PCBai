"""Integration tests requiring kicad-cli: verify files we write are KiCad-readable."""

import os
from pathlib import Path

import pytest
from pcbai_core.commands import MoveFootprintCommand, SetSymbolPropertyCommand, apply_command
from pcbai_core.kicad.cli import KiCadCli, KiCadError
from pcbai_core.kicad.sexpr import parse_file, write_file

TEMPLATE_DIR = Path(__file__).parents[2] / "packages" / "core" / "pcbai_core" / "kicad" / "templates"


@pytest.fixture()
def cli() -> KiCadCli:
    try:
        return KiCadCli.discover()
    except KiCadError:
        pytest.skip("kicad-cli not installed")


@pytest.mark.integration
def test_rewritten_templates_accepted_by_kicad(cli, tmp_path):
    pcb = tmp_path / "rewritten.kicad_pcb"
    write_file(pcb, parse_file(TEMPLATE_DIR / "blank.kicad_pcb"))
    proc = cli.drc(pcb, tmp_path / "drc.json")
    assert proc.returncode == 0, proc.stderr

    sch = tmp_path / "rewritten.kicad_sch"
    write_file(sch, parse_file(TEMPLATE_DIR / "blank.kicad_sch"))
    proc = cli.erc(sch, tmp_path / "erc.json")
    assert proc.returncode == 0, proc.stderr


@pytest.mark.integration
def test_command_mutated_files_accepted_by_kicad(cli, project_dir):
    apply_command(project_dir, SetSymbolPropertyCommand("R1", "MPN", "RC0603FR-0710KL"))
    apply_command(project_dir, MoveFootprintCommand("R1", 15.0, 25.0, rotation=180.0))
    proc = cli.erc(project_dir / "demo.kicad_sch", project_dir / ".pcbai" / "erc.json")
    assert proc.returncode == 0, proc.stderr
    proc = cli.drc(project_dir / "demo.kicad_pcb", project_dir / ".pcbai" / "drc.json")
    assert proc.returncode == 0, proc.stderr


@pytest.mark.skipif(os.name == "nt", reason="shell-script kicad-cli stubs require POSIX")
def test_failed_report_run_removes_stale_output(tmp_path):
    fake = tmp_path / "kicad-cli"
    fake.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake.chmod(0o755)
    cli = KiCadCli(fake)
    out = tmp_path / "reports" / "erc.json"
    out.parent.mkdir()
    out.write_text("{\"violations\":[]}", encoding="utf-8")
    cli.erc(tmp_path / "missing.kicad_sch", out)
    assert not out.exists()


@pytest.mark.skipif(os.name == "nt", reason="shell-script kicad-cli stubs require POSIX")
def test_bottom_render_uses_kicad10_side_flag(tmp_path):
    fake = tmp_path / "kicad-cli"
    fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake.chmod(0o755)
    cli = KiCadCli(fake)
    proc = cli.render(tmp_path / "board.kicad_pcb", tmp_path / "bottom.png", side="bottom")
    args = proc.args
    assert "--side" in args
    assert "bottom" in args
    assert "--bottom" not in args
