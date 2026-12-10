"""DesignGraph extraction tests."""

from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.project import open_project


def test_components_extracted(project_dir):
    graph = build_design_graph(open_project(project_dir))
    assert set(graph.components) == {"R1", "C1"}
    r1 = graph.components["R1"]
    assert r1.value == "10k"
    assert r1.lib_id == "Device:R"
    assert "0603" in r1.footprint
    assert r1.lcsc == "C25804"
    assert r1.sch_uuid == "11111111-1111-1111-1111-111111111111"
    assert r1.pcb_uuid == "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


def test_nets_extracted(project_dir):
    graph = build_design_graph(open_project(project_dir))
    assert "GND" in graph.nets
    assert "+3V3" in graph.nets
    gnd_refs = sorted(p.component_ref for p in graph.nets["GND"].pins)
    assert gnd_refs == ["C1", "R1"]
    pin_numbers = {p.component_ref: p.number for p in graph.nets["GND"].pins}
    assert pin_numbers["R1"] == "1"


def test_placements(project_dir):
    graph = build_design_graph(open_project(project_dir))
    r1 = graph.placements["R1"]
    assert (r1.x_mm, r1.y_mm, r1.rotation_deg) == (10.0, 10.0, 90.0)
    assert r1.side == "Top"
    c1 = graph.placements["C1"]
    assert c1.side == "Bottom"
    # KiCad positive rotation is clockwise in screen coordinates: pad 1 at local (-0.8, 0) -> (0, +0.8)
    pad1 = [p for p in graph.nets["GND"].pins if p.component_ref == "R1"][0]
    assert pad1.position_mm is not None
    assert abs(pad1.position_mm[0] - 10.0) < 1e-4
    assert abs(pad1.position_mm[1] - 10.8) < 1e-4


def test_blank_project_empty_graph(blank_project_dir):
    graph = build_design_graph(open_project(blank_project_dir))
    assert graph.components == {}
    assert graph.nets == {}
    assert graph.placements == {}


def test_schematic_footprint_is_kept_separate_from_pcb_footprint(project_dir):
    sch_path = project_dir / "demo.kicad_sch"
    sch_path.write_text(
        sch_path.read_text(encoding="utf-8").replace('(property "Footprint" "Resistor_SMD:R_0603_1608Metric"', '(property "Footprint" "Resistor_SMD:R_0805_2012Metric"', 1),
        encoding="utf-8",
    )

    graph = build_design_graph(open_project(project_dir))

    assert graph.components["R1"].footprint == "Resistor_SMD:R_0603_1608Metric"
    assert graph.components["R1"].schematic_footprint == "Resistor_SMD:R_0805_2012Metric"


def test_schematic_value_is_preferred_when_pcb_is_stale(project_dir):
    sch_path = project_dir / "demo.kicad_sch"
    sch_path.write_text(
        sch_path.read_text(encoding="utf-8").replace('(property "Value" "10k"', '(property "Value" "10k-live"', 1),
        encoding="utf-8",
    )

    graph = build_design_graph(open_project(project_dir))

    assert graph.components["R1"].value == "10k-live"
