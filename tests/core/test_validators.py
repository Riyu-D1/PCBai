"""Validator tests: report adapters, parity, BOM/CPL, DFM, review heuristics."""

import json

import pytest
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.project import open_project
from pcbai_core.models import Severity
from pcbai_core.validators import (
    adapt_drc,
    adapt_erc,
    check_bom_cpl,
    check_dfm,
    check_parity,
    check_review,
)
from pcbai_core.validators.kicad_reports import drc_metadata_path, run_drc

ERC_SAMPLE = {
    "violations": [
        {
            "severity": "error",
            "type": "pin_not_connected",
            "description": "Pin not connected",
            "items": [
                {"description": "Pin 1 of U1", "pos": {"x": 10.0, "y": 20.0}, "reference": "U1"}
            ],
        },
        {
            "severity": "warning",
            "type": "power_pin_not_driven",
            "description": "Power pin not driven",
            "items": [],
        },
    ]
}

DRC_SAMPLE = {
    "violations": [
        {
            "severity": "error",
            "type": "clearance",
            "description": "Clearance violation",
            "items": [
                {"description": "track", "pos": {"x": 1.0, "y": 2.0}, "layer": "F.Cu", "net": "GND"},
                {"description": "pad", "pos": {"x": 1.1, "y": 2.0}, "layer": "F.Cu"},
            ],
        }
    ]
}


def test_adapt_erc():
    findings = adapt_erc(ERC_SAMPLE)
    assert len(findings) == 2  # one item-level + one violation-level
    err = [f for f in findings if f.severity == Severity.error]
    assert len(err) == 1
    assert err[0].rule == "pin_not_connected"
    assert err[0].location.x == 10.0
    warn = [f for f in findings if f.severity == Severity.warning]
    assert warn[0].rule == "power_pin_not_driven"
    assert all(f.source.value == "kicad_erc" for f in findings)


def test_adapt_drc():
    findings = adapt_drc(DRC_SAMPLE)
    assert len(findings) == 2
    assert all(f.rule == "clearance" for f in findings)
    assert findings[0].location.net == "GND"
    assert findings[0].location.layer == "F.Cu"
    assert all(f.source.value == "kicad_drc" for f in findings)


def test_adapters_include_kicad10_nested_sections():
    erc = adapt_erc({"sheets": [{"path": "/", "violations": [{"severity": "error", "type": "pin_not_connected", "description": "Pin not connected", "items": []}]}]})
    assert len(erc) == 1
    assert erc[0].rule == "pin_not_connected"
    drc = adapt_drc({"unconnected_items": [{"severity": "error", "type": "unconnected_items", "description": "Missing connection", "items": []}], "schematic_parity": [{"severity": "error", "type": "footprint_mismatch", "description": "Mismatch", "items": []}]})
    assert {f.rule for f in drc} == {"unconnected_items", "footprint_mismatch"}




def test_run_drc_records_schematic_parity_metadata(tmp_path):
    class Result:
        returncode = 0
        stdout = ""
        stderr = ""

    class FakeCli:
        def drc(self, pcb, output, schematic_parity=False):
            output.write_text(json.dumps({"violations": [], "unconnected_items": [], "schematic_parity": []}), encoding="utf-8")
            return Result()

    findings = run_drc(FakeCli(), tmp_path / "demo.kicad_pcb", tmp_path, schematic_parity=False)

    assert findings == []
    assert json.loads(drc_metadata_path(tmp_path / "drc.json").read_text(encoding="utf-8")) == {"schematic_parity": False}




def test_write_drc_metadata_replaces_symlink_without_touching_target(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep me", encoding="utf-8")
    report = tmp_path / "drc.json"
    report.write_text("{}", encoding="utf-8")
    drc_metadata_path(report).symlink_to(outside)
    from pcbai_core.validators.kicad_reports import write_drc_metadata

    write_drc_metadata(report, schematic_parity=True)

    assert outside.read_text(encoding="utf-8") == "keep me"
    assert json.loads(drc_metadata_path(report).read_text(encoding="utf-8")) == {"schematic_parity": True}


def test_adapt_empty():
    assert adapt_erc({}) == []
    assert adapt_drc({"violations": "not-a-list"}) == []


def test_parity_clean(project_dir):
    graph = build_design_graph(open_project(project_dir))
    findings = check_parity(graph)
    assert findings == []


def test_parity_missing_footprint(project_dir):
    graph = build_design_graph(open_project(project_dir))
    del graph.placements["C1"]
    c1 = graph.components["C1"]
    graph.components["C1"] = c1.model_copy(update={"pcb_uuid": None})
    findings = check_parity(graph)
    assert any(f.rule == "parity_missing_footprint" and "C1" in f.message for f in findings)


BOM = """Comment,Designator,Footprint,LCSC
"100nF","C1","C_0603","C14663"
"10k","R1","R_0603","C25804"
"""

CPL = """Designator,Val,Package,Mid X,Mid Y,Rotation,Layer
"C1","100nF","C_0603",20.0,20.0,0,bottom
"""


def test_bom_cpl_missing_placement():
    findings = check_bom_cpl(BOM, CPL)
    rules = {f.rule for f in findings}
    assert "bom_cpl_missing_placement" in rules
    msgs = " ".join(f.message for f in findings)
    assert "R1" in msgs


def test_bom_cpl_consistent():
    cpl_full = CPL + '"R1","10k","R_0603",10.0,10.0,90,top\n'
    findings = check_bom_cpl(BOM, cpl_full)
    assert findings == []


def test_bom_empty():
    findings = check_bom_cpl("", CPL)
    assert any(f.rule == "bom_empty" for f in findings)


def test_dfm_fixture_project(project_dir):
    findings = check_dfm(project_dir / "demo.kicad_pcb")
    # fixture has an Edge.Cuts rect and no tiny drills: no errors expected
    assert not [f for f in findings if f.severity == Severity.error]


def test_dfm_no_edge_cuts(tmp_path):
    pcb = tmp_path / "x.kicad_pcb"
    pcb.write_text(
        '(kicad_pcb (version 20260206) (generator "pcbnew") (general) (paper "A4") (layers) (setup))\n'
    )
    findings = check_dfm(pcb)
    assert any(f.rule == "dfm_no_board_outline" for f in findings)


def test_dfm_small_drill(tmp_path):
    pcb = tmp_path / "x.kicad_pcb"
    pcb.write_text(
        """(kicad_pcb (version 20260206) (generator "pcbnew") (general) (paper "A4") (layers) (setup)
  (gr_rect (start 0 0) (end 10 10) (layer "Edge.Cuts"))
  (footprint "X" (layer "F.Cu") (at 0 0)
    (property "Reference" "H1")
    (pad "1" thru_hole circle (at 0 0) (size 0.4 0.4) (drill 0.15) (layers "*.Cu" "*.Mask"))
  )
)
"""
    )
    findings = check_dfm(pcb)
    rules = {f.rule for f in findings}
    assert "dfm_small_drill" in rules


def test_dfm_unnumbered_pad_has_readable_label(tmp_path):
    pcb = tmp_path / "x.kicad_pcb"
    pcb.write_text(
        """(kicad_pcb (version 20260206) (generator "pcbnew") (general) (paper "A4") (layers) (setup)
  (gr_rect (start 0 0) (end 10 10) (layer "Edge.Cuts"))
  (footprint "X" (layer "F.Cu") (at 0 0)
    (property "Reference" "H1")
    (pad "" thru_hole circle (at 0 0) (size 1.0 1.0) (drill 0.95) (layers "*.Cu" "*.Mask"))
  )
)
"""
    )
    findings = check_dfm(pcb)
    annular = next(f for f in findings if f.rule == "dfm_small_annular_ring")
    assert "(unnumbered)" in annular.message
    assert "pad  annular" not in annular.message

    pcb.write_text(pcb.read_text(encoding="utf-8").replace("thru_hole", "np_thru_hole", 1))
    findings = check_dfm(pcb)
    assert not any(f.rule == "dfm_small_annular_ring" for f in findings)


def test_review_missing_lcsc(project_dir):
    graph = build_design_graph(open_project(project_dir))
    findings = check_review(graph)
    # C1 has no LCSC field in fixture
    assert any(f.rule == "review_missing_lcsc" and "C1" in f.message for f in findings)
    assert not any(f.rule == "review_missing_lcsc" and "R1" in f.message for f in findings)


def test_review_no_crash_on_empty(blank_project_dir):
    graph = build_design_graph(open_project(blank_project_dir))
    assert check_review(graph) == []


@pytest.mark.integration
def test_kicad_cli_erc_real(project_dir):
    """Real kicad-cli ERC on the fixture project (skipped without kicad-cli)."""
    from pcbai_core.kicad.cli import KiCadCli, KiCadError
    from pcbai_core.validators import run_erc

    try:
        cli = KiCadCli.discover()
    except KiCadError:
        pytest.skip("kicad-cli not installed")
    findings = run_erc(cli, project_dir / "demo.kicad_sch", project_dir / ".pcbai" / "reports")
    assert isinstance(findings, list)  # real run; contents depend on fixture wiring


def test_parity_ignores_schematic_only_symbols() -> None:
    from pcbai_core.models import Component, DesignGraph
    from pcbai_core.validators.parity import check_parity

    graph = DesignGraph(
        project="demo",
        components={"R1": Component(ref="R1", sch_uuid="sch-only", in_pos=False)},
    )
    assert check_parity(graph) == []
