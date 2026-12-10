import os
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
    with pytest.raises(IntegrationError, match="failed to start|No such file|system cannot find"):
        export_kikit_panel(project(tmp_path), tmp_path / "panel.kicad_pcb", executable=tmp_path / "missing-kikit")


def test_interactive_bom_missing_executable_is_an_honest_error(tmp_path):
    with pytest.raises(IntegrationError, match="failed to start|No such file|system cannot find"):
        export_interactive_bom(project(tmp_path), tmp_path / "ibom", executable=tmp_path / "missing-ibom")


def ibom_stub(tmp_path: Path) -> Path:
    script = tmp_path / "ibom-stub"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        "out = Path(sys.argv[sys.argv.index('--dest-dir') + 1])\n"
        "out.mkdir(parents=True, exist_ok=True)\n"
        "import re\n"
        "name = re.sub(r'[?%*:|\"<>]', '_', Path(sys.argv[1]).stem)\n"
        "(out / (name + '.html')).write_text('<html></html>')\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


@pytest.mark.skipif(os.name == "nt", reason="shell-script InteractiveHtmlBom stubs require POSIX")
def test_interactive_bom_relative_output_resolves_against_caller_cwd(tmp_path, monkeypatch):
    caller_cwd = tmp_path / "caller"
    caller_cwd.mkdir()
    monkeypatch.chdir(caller_cwd)
    result = export_interactive_bom(project(tmp_path), "relative-ibom", executable=ibom_stub(tmp_path))
    assert result["html"] == (caller_cwd / "relative-ibom" / "demo.html").resolve()
    assert result["html"].exists()


@pytest.mark.skipif(os.name == "nt", reason="shell-script InteractiveHtmlBom stubs require POSIX")
def test_interactive_bom_returns_requested_board_when_other_html_exists(tmp_path):
    output_dir = tmp_path / "ibom-out"
    output_dir.mkdir()
    (output_dir / "aaa.html").write_text("<html>other board</html>", encoding="utf-8")
    result = export_interactive_bom(project(tmp_path), output_dir, executable=ibom_stub(tmp_path))
    assert result["html"] == output_dir / "demo.html"


@pytest.mark.skipif(os.name == "nt", reason="shell-script InteractiveHtmlBom stubs require POSIX")
def test_interactive_bom_matches_tools_sanitized_filename(tmp_path):
    board_project = project(tmp_path).model_copy(
        update={"pcb_path": tmp_path / "Sensor 100%.kicad_pcb"}
    )
    output_dir = tmp_path / "percent-ibom"
    result = export_interactive_bom(board_project, output_dir, executable=ibom_stub(tmp_path))
    assert result["html"] == output_dir / "Sensor 100_.html"


@pytest.mark.skipif(os.name == "nt", reason="shell-script InteractiveHtmlBom stubs require POSIX")
def test_interactive_bom_overwrites_stale_percent_revision_output(tmp_path):
    board_project = project(tmp_path).model_copy(
        update={"pcb_path": tmp_path / "Sensor 100%r.kicad_pcb"}
    )
    output_dir = tmp_path / "revision-ibom"
    output_dir.mkdir()
    stale = output_dir / "Sensor 100_r.html"
    stale.write_text("<html>stale</html>", encoding="utf-8")
    result = export_interactive_bom(board_project, output_dir, executable=ibom_stub(tmp_path))
    assert result["html"] == output_dir / "Sensor 100_r.html"
    assert "stale" not in result["html"].read_text(encoding="utf-8")
