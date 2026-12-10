import json

from pcbai_core.parts.easyeda_geometry import (
    cache_path_for,
    compare_package_geometry,
    parse_easyeda_pads,
)


def component_with_shapes(shapes):
    return {"packageDetail": {"dataStr": {"shape": shapes}}}


def pad(x, y, number):
    return f"PAD~RECT~{x}~{y}~3~3~1~~{number}~0~points"


def test_parse_easyeda_pad_geometry():
    package = parse_easyeda_pads(component_with_shapes([pad(3998, 3000, "1"), pad(4002, 3000, "2")]), "C1")

    assert len(package.pads) == 2
    assert package.pads[0].number == "1"
    assert round(package.pads[1].x_mm - package.pads[0].x_mm, 3) == 1.016


def test_fetch_result_is_cached_under_pcbai_cache(tmp_path, monkeypatch):
    calls = []

    def fetcher(lcsc):
        calls.append(lcsc)
        return component_with_shapes([pad(3998, 3000, "1"), pad(4003.5, 3000, "2")])

    monkeypatch.setattr("pcbai_core.parts.easyeda_geometry.MIN_REQUEST_INTERVAL_SECONDS", 0)
    first = compare_package_geometry("C14663", "C_0603_1608Metric", cache_dir=tmp_path, fetcher=fetcher)
    second = compare_package_geometry("C14663", "C_0603_1608Metric", cache_dir=tmp_path, fetcher=fetcher)

    assert calls == ["C14663"]
    assert first.status == "match"
    assert second.cached is True
    envelope = json.loads(cache_path_for("C14663", tmp_path).read_text())
    assert envelope["provider"] == "EasyEDA public component endpoint (unofficial)"
    assert "JLCEDA/EasyEDA" in envelope["attribution"]


def test_pin_count_mismatch_is_reported_for_review(tmp_path, monkeypatch):
    monkeypatch.setattr("pcbai_core.parts.easyeda_geometry.MIN_REQUEST_INTERVAL_SECONDS", 0)

    def fetcher(lcsc):
        return component_with_shapes([pad(3998, 3000, "1")])

    result = compare_package_geometry("C14663", "C_0603_1608Metric", cache_dir=tmp_path, fetcher=fetcher)

    assert result.status == "mismatch"
    assert "pin count differs" in result.notes[0]
    assert result.kicad_unique_pin_count == 2
    assert result.easyeda_unique_pin_count == 1


def test_missing_package_geometry_is_unavailable_not_match(tmp_path, monkeypatch):
    monkeypatch.setattr("pcbai_core.parts.easyeda_geometry.MIN_REQUEST_INTERVAL_SECONDS", 0)

    result = compare_package_geometry(
        "C1",
        "C_0603_1608Metric",
        cache_dir=tmp_path,
        fetcher=lambda lcsc: {"packageDetail": {"dataStr": {"shape": []}}},
    )

    assert result.status == "unavailable"
    assert "no package PAD geometry" in result.notes[0]


def test_cache_path_rejects_lcsc_path_traversal(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="invalid LCSC"):
        cache_path_for("../outside", tmp_path)
