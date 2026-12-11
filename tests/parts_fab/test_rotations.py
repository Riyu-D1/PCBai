from __future__ import annotations

import csv
import re
from pathlib import Path

from pcbai_cli.main import app
from pcbai_core.fab.project import correction_for_footprint, load_rotation_rules
from typer.testing import CliRunner

ROOT = Path(__file__).parents[2]


def test_community_rotation_rules_carry_source_and_unverified_status():
    rules = load_rotation_rules(ROOT / "rules" / "rotations.csv")

    assert rules
    assert all(rule.source for rule in rules)
    assert all(rule.verified is False for rule in rules if rule.source.startswith("fabrication-toolkit"))
    assert any(rule.pattern.pattern.startswith("^SOT-223") and rule.rotation == 180.0 for rule in rules)


def test_exact_human_verified_rule_overrides_broader_community_rule(tmp_path: Path):
    path = tmp_path / "rotations.csv"
    path.write_text(
        "Pattern,Rotation,Offset X,Offset Y,Source,Verified,Verified By,Verified At\n"
        "^SOT-223,180,0,0,fabrication-toolkit:transformations.csv (Apache-2.0),no,,\n"
        "^SOT-223-3_TabPin2$,0,0,0,human,yes,Riyu,2026-12-10T00:00:00+00:00\n",
        encoding="utf-8",
    )

    rule = correction_for_footprint("SOT-223-3_TabPin2", path)

    assert rule is not None
    assert rule.rotation == 0.0
    assert rule.verified is True
    assert rule.verified_by == "Riyu"


def test_rotations_verify_records_exact_human_rule(tmp_path: Path):
    path = tmp_path / "rotations.csv"
    path.write_text(
        "Pattern,Rotation,Offset X,Offset Y,Source,Verified,Verified By,Verified At\n"
        "^SOT-223,180,0,0,fabrication-toolkit:transformations.csv (Apache-2.0),no,,\n",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        ["rotations", "verify", "SOT-223-3_TabPin2", "--deg", "0", "--by", "Riyu", "--rules", str(path), "--json"],
    )

    assert result.exit_code == 0, result.output
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    expected_pattern = "^" + re.escape("SOT-223-3_TabPin2") + "$"
    exact = next(row for row in rows if row["Pattern"] == expected_pattern)
    assert exact["Rotation"] == "0"
    assert exact["Source"] == "human"
    assert exact["Verified"] == "yes"
    assert exact["Verified By"] == "Riyu"
    assert exact["Verified At"]


def test_rotation_matching_uses_kicad_footprint_name_without_library_prefix(tmp_path: Path):
    path = tmp_path / "rotations.csv"
    path.write_text(
        "Pattern,Rotation,Offset X,Offset Y,Source,Verified,Verified By,Verified At\n"
        "^SOT-223,180,0,0,fabrication-toolkit:transformations.csv (Apache-2.0),no,,\n",
        encoding="utf-8",
    )

    rule = correction_for_footprint("pcbai:SOT-223-3_TabPin2", path)

    assert rule is not None
    assert rule.rotation == 180.0


def test_orientation_check_statuses_require_visual_until_human_verified(tmp_path: Path):
    from pcbai_core.models import BomLine, Component, DesignGraph, FitResult, FitStatus
    from pcbai_core.validators.orderability import orientation_checks_for_bom

    path = tmp_path / "rotations.csv"
    path.write_text(
        "Pattern,Rotation,Offset X,Offset Y,Source,Verified,Verified By,Verified At\n"
        "^SOT-223,180,0,0,fabrication-toolkit:transformations.csv (Apache-2.0),no,,\n"
        "^SOIC-8$,90,0,0,human,yes,Riyu,2026-12-10T00:00:00+00:00\n",
        encoding="utf-8",
    )
    graph = DesignGraph(
        components={
            "U1": Component(ref="U1", value="AMS1117-3.3", footprint="pcbai:SOT-223-3_TabPin2"),
            "U2": Component(ref="U2", value="Flash", footprint="pcbai:SOIC-8"),
            "D1": Component(ref="D1", value="LED", footprint="pcbai:LED_0603_1608Metric"),
        }
    )

    def line(ref: str, value: str, footprint: str) -> BomLine:
        return BomLine(designators=[ref], value=value, footprint=footprint, lcsc="C1", qty=1, fit=FitResult(status=FitStatus.fitted))

    checks = orientation_checks_for_bom(
        graph,
        [
            line("U1", "AMS1117-3.3", "pcbai:SOT-223-3_TabPin2"),
            line("U2", "Flash", "pcbai:SOIC-8"),
            line("D1", "LED", "pcbai:LED_0603_1608Metric"),
        ],
        path,
    )
    by_ref = {check.designators[0]: check for check in checks}

    assert by_ref["U1"].correction_status == "community"
    assert by_ref["U1"].visual_check_required is True
    assert by_ref["U2"].correction_status == "verified"
    assert by_ref["U2"].visual_check_required is False
    assert by_ref["D1"].correction_status == "none"
    assert by_ref["D1"].visual_check_required is True


def test_orientation_check_includes_nonpolarized_connector_with_rotation_correction(tmp_path: Path):
    from pcbai_core.models import BomLine, Component, DesignGraph, FitResult, FitStatus
    from pcbai_core.validators.orderability import orientation_checks_for_bom

    path = tmp_path / "rotations.csv"
    path.write_text(
        "Pattern,Rotation,Offset X,Offset Y,Source,Verified,Verified By,Verified At\n"
        "^JST_PH_S,180,0,0,fabrication-toolkit:transformations.csv (Apache-2.0),no,,\n",
        encoding="utf-8",
    )
    graph = DesignGraph(components={"J1": Component(ref="J1", value="Conn_01x02", footprint="pcbai:JST_PH_S2B-PH-K")})
    line = BomLine(designators=["J1"], value="Conn_01x02", footprint="pcbai:JST_PH_S2B-PH-K", lcsc="C1", qty=1, fit=FitResult(status=FitStatus.fitted))

    checks = orientation_checks_for_bom(graph, [line], path)

    assert len(checks) == 1
    assert checks[0].correction_status == "community"
    assert checks[0].correction_degrees == 180.0
    assert checks[0].visual_check_required is True


def test_verified_footprint_shared_by_distinct_parts_still_requires_visual_check(tmp_path: Path):
    from pcbai_core.models import BomLine, Component, DesignGraph, FitResult, FitStatus
    from pcbai_core.validators.orderability import orientation_checks_for_bom

    path = tmp_path / "rotations.csv"
    path.write_text(
        "Pattern,Rotation,Offset X,Offset Y,Source,Verified,Verified By,Verified At\n"
        "^LED_0603_1608Metric$,0,0,0,human,yes,Riyu,2026-12-10T00:00:00+00:00\n",
        encoding="utf-8",
    )
    graph = DesignGraph(
        components={
            "D1": Component(ref="D1", value="LED_red", footprint="pcbai:LED_0603_1608Metric", lcsc="C2286"),
            "D2": Component(ref="D2", value="LED_green", footprint="pcbai:LED_0603_1608Metric", lcsc="C2289"),
        }
    )

    def line(ref: str, value: str, lcsc: str) -> BomLine:
        return BomLine(designators=[ref], value=value, footprint="pcbai:LED_0603_1608Metric", lcsc=lcsc, qty=1, fit=FitResult(status=FitStatus.fitted))

    checks = orientation_checks_for_bom(graph, [line("D1", "LED_red", "C2286"), line("D2", "LED_green", "C2289")], path)

    assert len(checks) == 2
    assert all(check.correction_status == "verified" for check in checks)
    assert all(check.visual_check_required for check in checks)
