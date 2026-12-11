from pathlib import Path

ROOT = Path(__file__).parents[2]


def rule_text(name: str) -> str:
    return (ROOT / "rules" / name).read_text(encoding="utf-8")


def test_jlcpcb_rule_files_encode_refetched_capabilities() -> None:
    two = rule_text("jlcpcb_2layer.kicad_dru")
    four = rule_text("jlcpcb_4layer.kicad_dru")

    for text in (two, four):
        assert "https://jlcpcb.com/capabilities/pcb-capabilities" in text
        assert "re-fetched 2026-12-10" in text
        assert "(constraint hole_size (min 0.15mm))" in text
        assert "(constraint hole_size (min 0.5mm))" in text
        assert "(constraint hole_size (min 1.0mm))" in text
        assert "A.Pad_Type == 'NPTH, mechanical'" in text
        assert '(condition "true")' not in text
        assert "(constraint via_diameter (min 0.25mm))" in text
        assert "(constraint hole_to_hole (min 0.2mm))" in text
        assert "(constraint hole_to_hole (min 0.45mm))" in text
        assert "A.Type == 'Pad' || B.Type == 'Pad'" in text
        assert "A.Type == 'Via' && B.Type == 'Via'" in text
        assert "(constraint edge_clearance (min 0.2mm))" in text
        assert "(constraint silk_clearance (min 0.15mm))" in text
        assert "solder-mask openings" in text
        assert "A.existsOnLayer('*.Silkscreen')" in text
        assert "B.existsOnLayer('*.Mask')" in text
        assert "(constraint text_height (min 1.0mm))" in text
        assert "(constraint text_thickness (min 0.15mm))" in text

    assert "(constraint hole_size (min 0.5mm))\n  (condition \"A.Type == 'Pad' && A.Pad_Type == 'Through-hole'" in two
    assert "(constraint hole_size (min 0.35mm))" in four
    assert "(constraint clearance (min 0.10mm))" in two
    assert "(constraint track_width (min 0.10mm))" in two
    assert "(constraint annular_width (min 0.18mm))" in two
    assert "(constraint hole_clearance (min 0.2mm))" in two
    assert "(condition \"A.Type == 'Via'\")" in two
    assert "A.Type == 'Pad' && A.Parent != B.Parent" in two

    assert "(constraint clearance (min 0.09mm))" in four
    assert "(constraint track_width (min 0.09mm))" in four
    assert "(constraint annular_width (min 0.15mm))" in four
    assert "(constraint hole_clearance (min 0.3mm))" in four


def test_kicad_library_license_and_provenance_are_recorded() -> None:
    license_text = (ROOT / "packages/core/pcbai_core/gen/data/KICAD_LIBRARIES_LICENSE.md").read_text(
        encoding="utf-8"
    )
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    licenses = (ROOT / "docs/licenses.md").read_text(encoding="utf-8")

    assert "Creative Commons CC-BY-SA 4.0 License" in license_text
    assert "generated files which use data" in license_text
    for text in (notices, licenses):
        assert "eccfd9e53926f0d28096f0b80a9e49ecb21f19f5" in text
        assert "63659d9742145fe38f5a04081971d3ca3944c313" in text
        assert "https://gitlab.com/kicad/libraries/kicad-footprints" in text
        assert "https://gitlab.com/kicad/libraries/kicad-symbols" in text
        assert "KICAD_LIBRARIES_LICENSE.md" in text
