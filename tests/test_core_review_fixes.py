from pathlib import Path

import pytest

from pcbai_core.graph.build import _component_from_footprint, build_design_graph, pad_position
from pcbai_core.kicad.project import ProjectError, init_project, open_project
from pcbai_core.kicad.sexpr import dumps, parse


def test_quoted_atoms_keep_quotes_round_trip():
    root = parse('(kicad_pcb (group "Power" (uuid "abc")))\n')
    rendered = dumps(root)
    assert '(group "Power"' in rendered


def test_bare_atoms_stay_bare_round_trip():
    root = parse('(kicad_pcb (version 20260206) (generator "pcbnew"))\n')
    rendered = dumps(root)
    assert '(version 20260206)' in rendered
    assert '(generator "pcbnew")' in rendered


def test_init_project_preserves_existing_pcbai_yaml(tmp_path: Path):
    settings = tmp_path / "pcbai.yaml"
    settings.write_text("version: 1\ncustom: keep-me\n", encoding="utf-8")
    with pytest.raises(ProjectError, match="pcbai.yaml"):
        init_project(tmp_path)
    assert "keep-me" in settings.read_text(encoding="utf-8")


def test_pad_position_matches_kicad_clockwise_rotation():
    fp = parse('(footprint "X" (at 10 10 90))')[0]
    pad = parse('(pad "1" smd rect (at 0.825 0))')[0]
    assert pad_position(fp, pad) == (10.0, 9.175)


def test_footprint_attr_flags_control_assembly_eligibility():
    fp = parse('(footprint "X" (property "Reference" "R1" "") (attr smd exclude_from_pos_files exclude_from_bom dnp))')[0]
    comp = _component_from_footprint(fp)
    assert comp.dnp is True
    assert comp.in_bom is False
    assert comp.in_pos is False


def test_kicad10_net_name_without_id_is_read(tmp_path: Path):
    project = init_project(tmp_path / "board")
    footprint = '''\t(footprint "Resistor_SMD:R_0603_1608Metric"
\t\t(layer "F.Cu")
\t\t(uuid "11111111-1111-4111-8111-111111111112")
\t\t(at 10 10 0)
\t\t(property "Reference" "R1" (at 0 0 0) (layer "F.SilkS"))
\t\t(property "Value" "10k" (at 0 1 0) (layer "F.Fab"))
\t\t(pad "1" smd rect (at -0.8 0) (size 1 1) (layers "F.Cu") (net "GND"))
\t\t(pad "2" smd rect (at 0.8 0) (size 1 1) (layers "F.Cu") (net "GND"))
\t)
'''
    text = project.pcb_path.read_text(encoding="utf-8")
    project.pcb_path.write_text(text.replace("\t(embedded_fonts no)", footprint + "\t(embedded_fonts no)"), encoding="utf-8")
    graph = build_design_graph(open_project(project.path))
    assert sorted(graph.nets) == ["GND"]
    assert len(graph.nets["GND"].pins) == 2
