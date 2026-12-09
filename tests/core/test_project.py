"""Project init/open tests."""

import pytest
from pcbai_core.kicad.project import ProjectError, init_project, open_project


def test_init_and_open(tmp_path):
    root = tmp_path / "demo"
    project = init_project(root, name="demo")
    assert project.name == "demo"
    assert project.sch_path.exists()
    assert project.pcb_path.exists()
    assert project.pro_path.exists()
    assert (root / "pcbai.yaml").exists()

    reopened = open_project(root)
    assert reopened.name == "demo"
    assert reopened.kicad_version is not None
    assert reopened.pcbai_yaml.get("name") == "demo"


def test_init_refuses_overwrite(tmp_path):
    root = tmp_path / "demo"
    init_project(root, name="demo")
    with pytest.raises(ProjectError):
        init_project(root, name="demo")
    # overwrite=True succeeds
    init_project(root, name="demo", overwrite=True)


def test_open_missing_project(tmp_path):
    with pytest.raises(ProjectError):
        open_project(tmp_path)


def test_open_file_hint_selects_matching_sibling_project(tmp_path):
    first = init_project(tmp_path / "boards", name="first")
    for suffix in ("kicad_sch", "kicad_pcb", "kicad_pro"):
        source = first.path / f"first.{suffix}"
        target = first.path / f"second.{suffix}"
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    hinted = open_project(first.path / "second.kicad_pcb")
    assert hinted.name == "second"
    assert hinted.pcb_path.name == "second.kicad_pcb"
