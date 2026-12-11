import re
import shutil
import subprocess
from pathlib import Path

import pytest
from pcbai_core.diff import _netlist_component_links, diff_project, schematic_netlist_data
from pcbai_core.kicad.cli import KiCadCli, KiCadError
from pcbai_core.kicad.sexpr import parse


def _kicad_available() -> bool:
    try:
        KiCadCli.discover()
    except KiCadError:
        return False
    return True


pytestmark = pytest.mark.skipif(not _kicad_available(), reason="diff netlist export requires kicad-cli")

REPO = Path(__file__).parents[2]


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


def test_netlist_links_use_last_tstamp_as_package_owner() -> None:
    root = parse('''(export
  (components
    (comp
      (ref "U1")
      (property (name "Sheetfile") (value "power.kicad_sch"))
      (sheetpath (names "/power/") (tstamps "/sheet-uuid/"))
      (tstamps "unit-a-uuid" "unit-b-uuid"))))''')[0]

    reference_links, symbol_links = _netlist_component_links(root, Path("root.kicad_sch"))

    expected = ("/sheet-uuid/unit-b-uuid", "power.kicad_sch", "/power/")
    assert reference_links["U1"] == expected
    assert symbol_links["unit-b-uuid"] == [expected]
    assert "unit-a-uuid" not in symbol_links


def test_netlist_links_include_sheet_metadata() -> None:
    data = schematic_netlist_data(REPO / "examples" / "fast-test" / "fast-test.kicad_sch")

    r1_path, r1_sheetfile, r1_sheetname = data.reference_links["R1"]
    assert r1_path.startswith("/")
    assert r1_path.count("/") == 1
    assert r1_sheetfile == "fast-test.kicad_sch"
    assert r1_sheetname == "/"
    assert data.symbol_links[r1_path.removeprefix("/")] == [(r1_path, r1_sheetfile, r1_sheetname)]


def test_diff_reports_netlist_and_placement_changes(tmp_path):
    source = REPO / "examples" / "fast-test"
    project = tmp_path / "project"
    project.mkdir()
    for pattern in ("*.kicad_sch", "*.kicad_pcb", "*.kicad_pro"):
        for file in source.glob(pattern):
            shutil.copy2(file, project / file.name)
    git(project, "init")
    git(project, "add", ".")
    git(project, "-c", "user.name=PCBai Test", "-c", "user.email=test@example.invalid", "commit", "-m", "baseline")

    pcb = next(project.glob("*.kicad_pcb"))
    text = pcb.read_text()
    assert "(at 19.99 17.44)" in text
    pcb.write_text(text.replace("(at 19.99 17.44)", "(at 20.99 17.44)", 1))

    result = diff_project(project, "HEAD")
    assert result["summary"]["placements_moved"] == 1
    moved = result["placements"]["moved"][0]
    assert moved["dx_mm"] == 1.0
    assert result["summary"]["nets_added"] == 0
    assert result["summary"]["nets_removed"] == 0
    assert result["summary"]["nets_changed"] == 0


def test_diff_reports_net_pin_change(tmp_path):
    source = REPO / "examples" / "fast-test"
    project = tmp_path / "project"
    project.mkdir()
    for pattern in ("*.kicad_sch", "*.kicad_pcb", "*.kicad_pro"):
        for file in source.glob(pattern):
            shutil.copy2(file, project / file.name)
    git(project, "init")
    git(project, "add", ".")
    git(project, "-c", "user.name=PCBai Test", "-c", "user.email=test@example.invalid", "commit", "-m", "baseline")

    pcb = next(project.glob("*.kicad_pcb"))
    text = pcb.read_text()
    assert '(net "led_led_a")' in text
    pcb.write_text(text.replace('(net "led_led_a")', '(net "usb_CC1")', 1))

    result = diff_project(project, "HEAD")
    assert result["summary"]["nets_changed"] == 0
    assert result["summary"]["pcb_nets_changed"] == 2
    by_net = {item["net"]: item for item in result["pcb_nets"]["changed"]}
    assert by_net["led_led_a"]["pins_removed"]
    assert by_net["usb_CC1"]["pins_added"]


def test_diff_reports_schematic_rewire_without_pcb_update(tmp_path):
    source = REPO / "examples" / "fast-test"
    project = tmp_path / "project"
    project.mkdir()
    for pattern in ("*.kicad_sch", "*.kicad_pcb", "*.kicad_pro"):
        for file in source.glob(pattern):
            shutil.copy2(file, project / file.name)
    git(project, "init")
    git(project, "add", ".")
    git(project, "-c", "user.name=PCBai Test", "-c", "user.email=test@example.invalid", "commit", "-m", "baseline")

    sch = next(project.glob("*.kicad_sch"))
    text = sch.read_text()
    match = re.search(r'\(symbol\s+\(lib_id "pcbai:LED"\)\s+\(at ([0-9.]+) ([0-9.]+) 180\)', text)
    assert match is not None
    old_at = f"(at {match.group(1)} {match.group(2)} 180)"
    new_at = f"(at {match.group(1)} {float(match.group(2)) + 2.54:.2f} 180)"
    sch.write_text(text.replace(old_at, new_at, 1))

    result = diff_project(project, "HEAD")
    assert result["summary"]["nets_changed"] >= 1
    assert result["summary"]["nets_added"] >= 1
    added = result["nets"]["added"]
    assert any(["D1", "2"] in item["pins"] for item in added)
    assert result["summary"]["pcb_nets_changed"] == 0


def test_diff_preserves_file_hint_when_directory_has_multiple_projects(tmp_path):
    source = REPO / "examples" / "fast-test"
    project = tmp_path / "project"
    project.mkdir()
    for stem in ("alpha", "beta"):
        for suffix in (".kicad_sch", ".kicad_pcb", ".kicad_pro"):
            shutil.copy2(source / f"fast-test{suffix}", project / f"{stem}{suffix}")
    git(project, "init")
    git(project, "add", ".")
    git(project, "-c", "user.name=PCBai Test", "-c", "user.email=test@example.invalid", "commit", "-m", "baseline")

    beta_pcb = project / "beta.kicad_pcb"
    text = beta_pcb.read_text()
    assert "(at 19.99 17.44)" in text
    beta_pcb.write_text(text.replace("(at 19.99 17.44)", "(at 20.99 17.44)", 1))

    result = diff_project(project / "beta.kicad_sch", "HEAD")
    assert result["summary"]["placements_moved"] == 1


def test_diff_historical_netlist_includes_hierarchical_child_sheets(tmp_path):
    source = REPO / "examples" / "fast-test"
    project = tmp_path / "project"
    project.mkdir()
    root_text = (source / "fast-test.kicad_sch").read_text()
    sheet = '''  (sheet
    (at 150 100)
    (size 30 20)
    (fields_autoplaced yes)
    (uuid "99999999-9999-9999-9999-999999999999")
    (property "Sheetname" "child" (at 150 95 0))
    (property "Sheetfile" "child.kicad_sch" (at 150 122 0))
  )
'''
    old_tail = '''  (sheet_instances
    (path "/"
      (page "1"))))'''
    new_tail = sheet + '''  (sheet_instances
    (path "/"
      (page "1"))
    (path "/99999999-9999-9999-9999-999999999999"
      (page "2"))))'''
    assert old_tail in root_text
    (project / "root.kicad_sch").write_text(root_text.replace(old_tail, new_tail, 1))
    (project / "child.kicad_sch").write_text(root_text)
    (project / "root.kicad_pcb").write_text((source / "fast-test.kicad_pcb").read_text())
    (project / "root.kicad_pro").write_text((source / "fast-test.kicad_pro").read_text())
    git(project, "init")
    git(project, "add", ".")
    git(project, "-c", "user.name=PCBai Test", "-c", "user.email=test@example.invalid", "commit", "-m", "baseline")

    result = diff_project(project / "root.kicad_sch", "HEAD")
    assert result["summary"]["nets_added"] == 0
    assert result["summary"]["nets_removed"] == 0
    assert result["summary"]["nets_changed"] == 0
