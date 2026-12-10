"""Portable path-resolution coverage for spaces, Unicode, and platform candidates."""

import shutil

import yaml
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import standard_kicad_cli_candidates
from pcbai_core.kicad.project import open_project
from pcbai_core.models import Project
from pcbai_core.parts.fixture import initialize_fixture_db
from pcbai_core.parts.select import provider_from_project


def test_project_paths_with_spaces_and_unicode_resolve(tmp_path, project_dir):
    target = tmp_path / "board ünicode space"
    shutil.copytree(project_dir, target)
    project = open_project(target / "demo.kicad_sch")
    assert project.path == target.resolve()
    graph = build_design_graph(project)
    assert "R1" in graph.components
    assert "R1" in graph.placements


def test_project_relative_parts_database_with_spaces_resolves(tmp_path):
    root = tmp_path / "parts config space"
    root.mkdir()
    db = root / "fixture parts.sqlite"
    initialize_fixture_db(db, [])
    (root / "pcbai.yaml").write_text(
        yaml.safe_dump({"parts": {"provider": "fixture", "database": "fixture parts.sqlite"}}),
        encoding="utf-8",
    )
    project = Project(
        path=root,
        name="demo",
        sch_path=root / "demo.kicad_sch",
        pcb_path=root / "demo.kicad_pcb",
        pro_path=root / "demo.kicad_pro",
        pcbai_yaml=yaml.safe_load((root / "pcbai.yaml").read_text()),
    )
    provider = provider_from_project(project)
    assert provider.db_path == root / "fixture parts.sqlite"


def test_tilde_parts_database_expands_to_user_home(tmp_path, monkeypatch):
    home = tmp_path / "home space"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    db = home / "fixture.sqlite"
    initialize_fixture_db(db, [])
    root = tmp_path / "project"
    root.mkdir()
    project = Project(
        path=root,
        name="demo",
        sch_path=root / "demo.kicad_sch",
        pcb_path=root / "demo.kicad_pcb",
        pro_path=root / "demo.kicad_pro",
        pcbai_yaml={"parts": {"provider": "fixture", "database": "~/fixture.sqlite"}},
    )
    provider = provider_from_project(project)
    assert provider.db_path == db


def test_platform_kicad_cli_candidates_are_native_paths():
    assert standard_kicad_cli_candidates("linux") == ["/usr/bin/kicad-cli"]
    assert standard_kicad_cli_candidates("darwin") == ["/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"]
    assert standard_kicad_cli_candidates("win32") == [r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"]
