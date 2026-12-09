from pathlib import Path

import pytest
from pcbai_core.fab.integrations import IntegrationError, export_interactive_bom, export_kikit_panel
from pcbai_core.models import Project


def project(tmp_path: Path) -> Project:
    return Project(
        path=tmp_path,
        name="demo",
        sch_path=tmp_path / "demo.kicad_sch",
        pcb_path=tmp_path / "demo.kicad_pcb",
        pro_path=tmp_path / "demo.kicad_pro",
    )


def test_kikit_missing_executable_is_an_honest_error(tmp_path):
    with pytest.raises(IntegrationError, match="kikit failed|No such file"):
        export_kikit_panel(project(tmp_path), tmp_path / "panel.kicad_pcb", executable=tmp_path / "missing-kikit")


def test_interactive_bom_missing_executable_is_an_honest_error(tmp_path):
    with pytest.raises(IntegrationError, match="generate_interactive_bom failed|No such file"):
        export_interactive_bom(project(tmp_path), tmp_path / "ibom", executable=tmp_path / "missing-ibom")
