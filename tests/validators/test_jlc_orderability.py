"""Positive and negative tests for the JLC DFM, orderability, BOM/CPL
consistency, and design-review validators. Fixture data is labelled fixture;
nothing here touches live supplier APIs."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pcbai_core.models import (
    BomLine,
    Component,
    DesignGraph,
    FitResult,
    FitStatus,
    LibraryType,
    Net,
    Part,
    PartSource,
    Pin,
    Placement,
    Severity,
)
from pcbai_core.validators import check_bom_cpl, check_dfm, check_orderability, check_review

PCB_CLEAN = """(kicad_pcb
  (version 20260206)
  (generator "pcbnew")
  (general (thickness 1.6))
  (paper "A4")
  (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
  (setup (min_track_width 0.15) (min_clearance 0.15))
  (net 0 "")
  (gr_rect (start 0 0) (end 50 50) (stroke (width 0.05) (type solid)) (layer "Edge.Cuts"))
  (footprint "Resistor_SMD:R_0603_1608Metric"
    (layer "F.Cu")
    (at 10 10 0)
    (property "Reference" "R1")
    (pad "1" smd rect (at -0.8 0) (size 0.9 0.9) (layers "F.Cu" "F.Paste" "F.Mask"))
    (pad "2" smd rect (at 0.8 0) (size 0.9 0.9) (layers "F.Cu" "F.Paste" "F.Mask"))
  )
)
"""

PCB_NO_OUTLINE = PCB_CLEAN.replace(
    '  (gr_rect (start 0 0) (end 50 50) (stroke (width 0.05) (type solid)) (layer "Edge.Cuts"))\n',
    "",
)

PCB_TINY_DRILL = PCB_CLEAN.replace(
    '(pad "1" smd rect (at -0.8 0) (size 0.9 0.9)',
    '(pad "1" thru_hole circle (at -0.8 0) (size 0.24 0.24) (drill 0.15)',
)

PCB_THIN_TRACKS = PCB_CLEAN.replace("(min_track_width 0.15)", "(min_track_width 0.05)")

PCB_HUGE_OUTLINE = PCB_CLEAN.replace("(end 50 50)", "(end 600 600)")


def write_pcb(tmp_path: Path, text: str = PCB_CLEAN) -> Path:
    path = tmp_path / "board.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# JLC DFM
# ---------------------------------------------------------------------------


def test_dfm_clean_board_passes(tmp_path):
    findings = check_dfm(write_pcb(tmp_path))
    errors = [f for f in findings if f.severity == Severity.error]
    warnings = [f for f in findings if f.severity == Severity.warning]
    assert errors == []
    assert warnings == []


def test_dfm_missing_edge_cuts_is_error(tmp_path):
    findings = check_dfm(write_pcb(tmp_path, PCB_NO_OUTLINE))
    assert any(f.rule == "dfm_no_board_outline" and f.severity == Severity.error for f in findings)


def test_dfm_small_drill_and_annular_ring_flagged(tmp_path):
    findings = check_dfm(write_pcb(tmp_path, PCB_TINY_DRILL))
    rules = {f.rule for f in findings}
    assert "dfm_small_drill" in rules
    assert "dfm_small_annular_ring" in rules


def test_dfm_thin_minimum_track_flagged(tmp_path):
    findings = check_dfm(write_pcb(tmp_path, PCB_THIN_TRACKS))
    assert any(f.rule == "dfm_min_track_width" for f in findings)


def test_dfm_oversized_board_is_error(tmp_path):
    findings = check_dfm(write_pcb(tmp_path, PCB_HUGE_OUTLINE))
    assert any(f.rule == "dfm_board_too_large" and f.severity == Severity.error for f in findings)


def test_dfm_mixed_assembly_is_info_only(tmp_path):
    pcb = """(kicad_pcb
  (version 20260206)
  (generator "pcbnew")
  (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
  (setup)
  (gr_rect (start 0 0) (end 50 50) (stroke (width 0.05) (type solid)) (layer "Edge.Cuts"))
  (footprint "X"
    (layer "F.Cu")
    (at 10 10 0)
    (property "Reference" "R1")
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))
  )
  (footprint "Y"
    (layer "B.Cu")
    (at 20 20 0)
    (property "Reference" "R2")
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "B.Cu"))
  )
  (footprint "Z"
    (layer "F.Cu")
    (at 30 30 0)
    (property "Reference" "J1")
    (pad "1" thru_hole circle (at 0 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu"))
  )
)
"""
    findings = check_dfm(write_pcb(tmp_path, pcb))
    mixed = [f for f in findings if f.rule == "dfm_mixed_assembly"]
    assert mixed and mixed[0].severity == Severity.info


# ---------------------------------------------------------------------------
# Orderability
# ---------------------------------------------------------------------------


def make_part(lcsc="C25804", package="0603", stock=1000, library_type=LibraryType.basic):
    return Part(
        lcsc=lcsc,
        mpn="RC0603FR-0710KL",
        description="10k resistor fixture",
        package=package,
        category="Chip Resistor",
        library_type=library_type,
        stock=stock,
        pin_count=2,
        source=PartSource(
            provider="fixture-sqlite",
            fetched_at=datetime.now(timezone.utc),
            fixture=True,
        ),
    )


def fitted_line(part=None, refs=("R1",), footprint="Resistor_SMD:R_0603_1608Metric", lcsc="C25804"):
    part = part if part is not None else make_part()
    return BomLine(
        designators=list(refs),
        value="10k",
        footprint=footprint,
        lcsc=lcsc,
        qty=len(refs),
        part=part,
        fit=FitResult(status=FitStatus.fitted, package_match=True),
    )


def test_orderability_clean_bom_passes():
    line = fitted_line()
    findings = check_orderability(DesignGraph(), [line])
    errors = [f for f in findings if f.severity == Severity.error]
    assert errors == []


def test_orderability_no_lcsc_is_error():
    line = fitted_line(lcsc=None)
    line.part = None
    findings = check_orderability(DesignGraph(), [line])
    assert any(f.rule == "orderability_no_lcsc" and f.severity == Severity.error for f in findings)


def test_orderability_unfitted_is_error():
    line = fitted_line()
    line.fit = FitResult(status=FitStatus.unfitted, notes=["no supplier part found"])
    findings = check_orderability(DesignGraph(), [line])
    assert any(f.rule == "orderability_part_not_found" for f in findings)


def test_orderability_mismatch_is_error():
    line = fitted_line()
    line.fit = FitResult(status=FitStatus.mismatch, notes=["package mismatch"])
    findings = check_orderability(DesignGraph(), [line])
    assert any(f.rule == "orderability_package_or_pin_mismatch" for f in findings)


def test_orderability_out_of_stock_is_error():
    line = fitted_line(part=make_part(stock=0))
    line.fit = FitResult(status=FitStatus.out_of_stock, notes=["stock 0"])
    findings = check_orderability(DesignGraph(), [line])
    assert any(f.rule == "orderability_out_of_stock" for f in findings)


def test_orderability_extended_part_warns():
    line = fitted_line(part=make_part(library_type=LibraryType.extended))
    findings = check_orderability(DesignGraph(), [line])
    assert any(f.rule == "orderability_extended_part" and f.severity == Severity.warning for f in findings)


def test_orderability_polarized_ic_gets_pin1_check_flag():
    part = make_part()
    part.description = "LDO voltage regulator fixture"
    part.package = "SOT-23-5"
    line = BomLine(
        designators=["U1"],
        value="ME6211",
        footprint="Package_TO_SOT_SMD:SOT-23-5",
        lcsc="C1",
        qty=1,
        part=part,
        fit=FitResult(status=FitStatus.fitted, package_match=True),
    )
    findings = check_orderability(DesignGraph(), [line])
    pin1 = [f for f in findings if f.rule == "orderability_pin1_visual_check"]
    assert pin1 and pin1[0].severity == Severity.warning
    # With a rotation correction on file it downgrades to info.
    findings2 = check_orderability(DesignGraph(), [line], rotation_corrections={"U1": 90.0})
    pin1b = [f for f in findings2 if f.rule == "orderability_pin1_visual_check"]
    assert pin1b and pin1b[0].severity == Severity.info


def test_orderability_passives_not_flagged_for_pin1():
    line = fitted_line()
    findings = check_orderability(DesignGraph(), [line])
    assert not any(f.rule == "orderability_pin1_visual_check" for f in findings)


def test_orderability_fixture_passive_descriptions_not_flagged_for_pin1():
    part = make_part()
    part.description = "-55℃~+155℃ 100mW 10kΩ Thick Film Resistor"
    part.category = "Resistors / Chip Resistor - Surface Mount"
    line = fitted_line(part=part)
    findings = check_orderability(DesignGraph(), [line])
    assert not any(f.rule == "orderability_pin1_visual_check" for f in findings)


def test_orderability_stale_snapshot_warns():
    findings = check_orderability(DesignGraph(), [fitted_line()], snapshot_age_days=30)
    assert any(f.rule == "orderability_stale_snapshot" for f in findings)


def test_orderability_component_missing_from_bom_is_error():
    graph = DesignGraph(
        components={
            "R9": Component(ref="R9", value="10k", footprint="R_0603_1608Metric", sch_uuid="x")
        }
    )
    findings = check_orderability(graph, [fitted_line()])
    assert any(f.rule == "orderability_not_in_bom" for f in findings)


# ---------------------------------------------------------------------------
# BOM/CPL consistency
# ---------------------------------------------------------------------------

BOM_OK = "Comment,Designator,Footprint,LCSC Part #\n10k,\"R1,R2\",0603,C25804\n"
CPL_OK = (
    "Designator,Mid X,Mid Y,Layer,Rotation\n"
    "R1,10.0,10.0,Top,0\n"
    "R2,20.0,20.0,Top,90\n"
)


def test_bom_cpl_consistent_passes():
    findings = check_bom_cpl(BOM_OK, CPL_OK)
    assert [f for f in findings if f.severity == Severity.error] == []
    assert findings == [] or all(f.severity != Severity.error for f in findings)


def test_bom_cpl_missing_placement_is_error():
    cpl = CPL_OK.replace("R2,20.0,20.0,Top,90\n", "")
    findings = check_bom_cpl(BOM_OK, cpl)
    assert any(
        f.rule == "bom_cpl_missing_placement" and "R2" in f.message and f.severity == Severity.error
        for f in findings
    )


def test_bom_cpl_extra_component_warns():
    cpl = CPL_OK + "R3,5.0,5.0,Top,0\n"
    findings = check_bom_cpl(BOM_OK, cpl)
    assert any(f.rule == "cpl_extra_component" and "R3" in f.message for f in findings)


def test_bom_empty_is_error():
    findings = check_bom_cpl("Comment,Designator,Footprint,LCSC Part #\n", CPL_OK)
    assert any(f.rule == "bom_empty" for f in findings)


def test_bom_cpl_dnp_excluded():
    cpl = CPL_OK.replace("R2,20.0,20.0,Top,90\n", "")
    findings = check_bom_cpl(BOM_OK, cpl, dnp_refs=["R2"])
    assert not any(f.rule == "bom_cpl_missing_placement" for f in findings)


# ---------------------------------------------------------------------------
# Design review
# ---------------------------------------------------------------------------


def make_graph_with_ic_decoupling(decoupled: bool) -> DesignGraph:
    graph = DesignGraph()
    graph.components["U1"] = Component(ref="U1", value="ESP32-S3", footprint="QFN-56", sch_uuid="a")
    power_pins = [Pin(component_ref="U1", number="1", net="+3V3")]
    if decoupled:
        graph.components["C1"] = Component(ref="C1", value="100nF", footprint="C_0603_1608Metric")
        power_pins.append(Pin(component_ref="C1", number="1", net="+3V3"))
    graph.nets["+3V3"] = Net(name="+3V3", pins=power_pins)
    return graph


def test_review_ic_without_decoupling_warns():
    findings = check_review(make_graph_with_ic_decoupling(decoupled=False))
    assert any(f.rule == "review_missing_decoupling" for f in findings)


def test_review_ic_with_decoupling_passes():
    findings = check_review(make_graph_with_ic_decoupling(decoupled=True))
    assert not any(f.rule == "review_missing_decoupling" for f in findings)


def test_review_missing_lcsc_warns():
    graph = DesignGraph(
        components={"R1": Component(ref="R1", value="10k", footprint="R_0603_1608Metric")}
    )
    findings = check_review(graph)
    assert any(f.rule == "review_missing_lcsc" for f in findings)


def test_review_overlapping_placements_error():
    graph = DesignGraph(
        placements={
            "R1": Placement(ref="R1", x_mm=10.0, y_mm=10.0),
            "R2": Placement(ref="R2", x_mm=10.1, y_mm=10.1),
        }
    )
    findings = check_review(graph)
    assert any(
        f.rule == "review_overlapping_placements" and f.severity == Severity.error for f in findings
    )


def test_review_clean_design_passes():
    graph = make_graph_with_ic_decoupling(decoupled=True)
    graph.components["U1"].fields["LCSC"] = "C1"
    graph.components["C1"].fields["LCSC"] = "C2"
    graph.placements["U1"] = Placement(ref="U1", x_mm=10.0, y_mm=10.0)
    graph.placements["C1"] = Placement(ref="C1", x_mm=20.0, y_mm=20.0)
    findings = check_review(graph)
    assert [f for f in findings if f.severity == Severity.error] == []
