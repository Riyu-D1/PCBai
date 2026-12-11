from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pcbai_core.fab import (
    apply_signoff,
    evaluate_gate,
    invalidate_signoff,
    parse_kicad_pos_csv,
    sha256_file,
    signoff_gate,
    validate_signoff,
    write_gate_report,
    write_jlc_bom,
    write_jlc_cpl,
    write_manifest,
)
from pcbai_core.firmware import build_pinmap, generate_board_md, generate_pins_h
from pcbai_core.models import (
    BomLine,
    Component,
    FitResult,
    FitStatus,
    GateReport,
    GateStatus,
    Net,
    Pin,
    Placement,
)
from pcbai_core.parts import (
    FixturePartsProvider,
    JlcOpenApiBusinessError,
    JlcOpenApiClient,
    initialize_fixture_db,
    normalize_package,
    packages_match,
    score_fit,
    sign_request,
)
from pcbai_core.review import generate_draft_reply, parse_fab_review


def fixture_row(lcsc="C1", package="0603", stock=10, pin_count=None):
    return {
        "lcsc": lcsc,
        "mpn": "TESTMPN",
        "manufacturer": "FixtureCo",
        "description": "fixture test resistor",
        "package": package,
        "category": "Resistors",
        "library_type": "Basic",
        "stock": stock,
        "price_tiers_json": json.dumps([{"qty": 1, "usd": 0.01}]),
        "datasheet_url": "https://example.invalid/datasheet.pdf",
        "pin_count": pin_count,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "https://example.invalid/provenance",
    }


def make_db(tmp_path):
    db = tmp_path / "parts.sqlite"
    initialize_fixture_db(db, [fixture_row()])
    return db


def test_fixture_provider_has_provenance_and_no_fabricated_live_status(tmp_path):
    part = FixturePartsProvider(make_db(tmp_path)).get_part("c1")
    assert part is not None
    assert part.lcsc == "C1"
    assert part.stock == 10
    assert part.source.fixture is True
    assert part.source.url == "https://example.invalid/provenance"


def test_canonical_seed_sql_builds_fixture_database(tmp_path):
    import sqlite3

    seed = Path(__file__).parents[1] / "fixtures/parts/seed.sql"
    db = tmp_path / "seed.sqlite"
    conn = sqlite3.connect(db)
    try:
        conn.executescript(seed.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
    part = FixturePartsProvider(db).get_part("C25804")
    assert part is not None
    assert part.source.fixture is True
    assert part.source.url == "https://example.invalid/provenance"


def test_snapshot_checksum_rejects_mismatch(tmp_path):
    from pcbai_core.parts.snapshot import SnapshotCache

    path = tmp_path / "snapshot.bin"
    path.write_bytes(b"fixture bytes")
    assert SnapshotCache.verify(
        path, "06ef5892a96037b4eaac8d9b3dd5ee8765933a1f199b36cea53d2a163e091ae0"
    )
    with pytest.raises(ValueError):
        SnapshotCache.verify(path, "0" * 64)


def test_hmac_signing_matches_documented_recorded_fixture():
    body = '{"goodsId":100,"quantity":52,"createdTime":"2024-03-21 10:03:20"}'
    signature = sign_request(
        "POST",
        "/order/v1/createOrder",
        "z0BWlikshimuyiwBsH1i2qwnzMb3j3kA",
        1625208260,
        "IZHEJYNIHYZIE8S0LLC0VWTPJVRRTO50",
        body,
    )
    assert signature == "sygwKhKBkLwHVv0c7D+a/A7JTEJjGH/kLugFKh16918="
    assert sign_request("GET", "/x?a=1", "secret", 1, "n", b"") != sign_request(
        "GET", "/x?a=2", "secret", 1, "n", b""
    )


def test_normalizes_kicad_and_supplier_packages():
    assert normalize_package("Resistor_SMD:R_0603_1608Metric") == "0603"
    assert packages_match("R_0603_1608Metric", "0603")


def test_package_aliases_yaml_list_shape(tmp_path):
    from pcbai_core.parts import load_aliases

    path = tmp_path / "aliases.yaml"
    path.write_text("aliases:\n  SOT-23:\n    - SOT23\n    - SOT-23-3\n", encoding="utf-8")
    aliases = load_aliases(path)
    assert normalize_package("sot23", aliases) == "SOT-23"
    assert normalize_package("SOT-23-3", aliases) == "SOT-23"


def test_score_fit_flags_stock_and_package():
    comp = Component(ref="R1", footprint="Resistor_SMD:R_0603_1608Metric", fields={"LCSC": "C1"})
    provider_part = (
        FixturePartsProvider  # keep type usage local; direct row conversion covered elsewhere
    )
    assert provider_part
    # Package mismatch uses the model directly without depending on live data.
    from pcbai_core.models import LibraryType, Part, PartSource

    part = Part(
        lcsc="C1",
        package="0805",
        stock=0,
        library_type=LibraryType.basic,
        source=PartSource(provider="fixture", fetched_at=datetime.now(timezone.utc), fixture=True),
    )
    fit = score_fit(comp, part)
    assert fit.status == FitStatus.out_of_stock
    assert fit.package_match is False


def test_bom_headers_and_200_ref_split(tmp_path):
    refs = [f"R{i}" for i in range(1, 202)]
    fit = FitResult(status=FitStatus.fitted)
    out = tmp_path / "bom.csv"
    write_jlc_bom(
        [BomLine(designators=refs, value="10k", footprint="0603", lcsc="C1", qty=201, fit=fit)], out
    )
    rows = list(csv.reader(out.open()))
    assert rows[0] == ["Comment", "Designator", "Footprint", "LCSC Part #"]
    assert len(rows) == 3
    assert len(rows[1][1].split(",")) == 200
    assert len(rows[2][1].split(",")) == 1


def test_cpl_centroid_and_rotation_correction(tmp_path):
    out = tmp_path / "cpl.csv"
    write_jlc_cpl(
        [
            Placement(
                ref="U1",
                x_mm=10,
                y_mm=11,
                rotation_deg=350,
                side="Top",
                pads_centroid=(10.5, 11.25),
            )
        ],
        out,
        {"U1": 20},
    )
    rows = list(csv.reader(out.open()))
    assert rows[0] == ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]
    assert rows[1] == ["U1", "10.500", "11.250", "Top", "10"]


def test_parse_pos_csv_accepts_kicad_headers(tmp_path):
    path = tmp_path / "pos.csv"
    path.write_text("Ref,PosX,PosY,Rot,Side\nU1,1.5,2.5,90,top\n", encoding="utf-8")
    rows = parse_kicad_pos_csv(path)
    assert rows[0].ref == "U1"
    assert rows[0].side == "Top"


def test_gate_signoff_requires_ready_state_and_invalidation(tmp_path):
    report = evaluate_gate(GateReport(project="x", stock_ok=True))
    assert report.status == GateStatus.ready_for_signoff
    path = write_gate_report(report, tmp_path / "gate.json")
    signed = signoff_gate(path, "human:test")
    assert signed.exists()

    applied = apply_signoff(path, "human:test")
    assert applied.status == GateStatus.signed_off
    assert validate_signoff(path)

    # Mutating the canonical report invalidates the human signoff.
    data = json.loads(path.read_text())
    data["project"] = "changed"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert not validate_signoff(path)
    invalidated = invalidate_signoff(path)
    assert invalidated.status in {GateStatus.ready_for_signoff, GateStatus.blocked}

    bad = evaluate_gate(
        GateReport(
            project="x",
            bom=[
                BomLine(
                    designators=["R1"],
                    value="x",
                    footprint="0603",
                    qty=1,
                    fit=FitResult(status=FitStatus.unfitted),
                )
            ],
        )
    )
    assert bad.status == GateStatus.blocked


def test_jlc_client_repr_redacts_credentials():
    client = JlcOpenApiClient("secret-app", "secret-access", "secret-signing-key")
    text = repr(client)
    assert "secret-app" not in text
    assert "secret-access" not in text
    assert "secret-signing-key" not in text


def test_jlc_client_recorded_fixture_transport_only():
    calls = []

    def transport(url, method, params, headers, body):
        calls.append((url, method, params, headers, body))
        return {
            "data": [
                {
                    "componentCode": "C25804",
                    "componentModel": "RC0603FR-0710KL",
                    "brandName": "YAGEO",
                    "description": "10k resistor fixture",
                    "componentSpecification": "0603",
                    "libraryType": "Basic",
                    "stockCount": 123,
                    "priceRanges": [{"startQuantity": 1, "price": 0.001}],
                }
            ]
        }

    client = JlcOpenApiClient(
        "app", "key", "secret", base_url="https://example.invalid", transport=transport
    )
    part = client.get_part("C25804")
    assert part is not None
    assert part.lcsc == "C25804"
    assert part.stock == 123
    assert part.price_tiers[0].usd == 0.001
    assert calls[0][1] == "POST"
    assert json.loads(calls[0][4].decode()) == {"componentCodes": ["C25804"]}
    assert calls[0][3]["Authorization"].startswith('JOP appid="app",accesskey="key"')
    assert "signature=" in calls[0][3]["Authorization"]


def test_jlc_client_parses_live_probed_component_shape():
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures/jlc-open-api/component-detail-live-shape.json").read_text(encoding="utf-8")
    )

    def transport(url, method, params, headers, body):
        return fixture["response"]

    client = JlcOpenApiClient(
        "app", "key", "secret", base_url="https://example.invalid", transport=transport
    )
    part = client.get_part("C25804")
    assert part is not None
    assert part.lcsc == "C25804"
    assert part.mpn == "0603WAF1002T5E"
    assert part.category == "Resistors / Chip Resistor - Surface Mount"
    assert part.library_type.value == "Basic"
    assert part.pin_count == 2
    assert part.stock == 12345
    assert [(tier.qty, tier.usd) for tier in part.price_tiers] == [(1, 0.002), (100, 0.0015)]
    assert part.source.provider == "jlc-open-api"
    assert part.source.fixture is False


def test_jlc_empty_wrapped_detail_list_is_not_a_part():
    def transport(url, method, params, headers, body):
        return {"code": 200, "data": {"componentDetailResponseVOList": []}}

    client = JlcOpenApiClient("app", "key", "secret", base_url="https://example.invalid", transport=transport)
    assert client.get_part("C25804") is None


def test_jlc_detail_row_without_code_uses_requested_code():
    def transport(url, method, params, headers, body):
        return {"code": 200, "data": [{"componentModel": "MPN", "stockCount": 1}]}

    client = JlcOpenApiClient("app", "key", "secret", base_url="https://example.invalid", transport=transport)
    part = client.get_part("C25804")
    assert part is not None
    assert part.lcsc == "C25804"


def test_jlc_price_tier_upper_bound_is_preserved_and_respected():
    from pcbai_core.fab.gate import _price_for_qty
    from pcbai_core.models import Part
    from pcbai_core.parts.jlc_api import part_from_api

    part = part_from_api(
        {
            "componentCode": "C1",
            "priceRanges": [{"startQuantity": 1, "endQuantity": 99, "unitPrice": 0.01}],
        }
    )
    assert part.price_tiers[0].end_qty == 99
    assert _price_for_qty(part, 99) == 0.99
    assert _price_for_qty(part, 100) is None

    open_ended = part_from_api(
        {
            "componentCode": "C1",
            "priceRanges": [{"startQuantity": 100, "endQuantity": -1, "unitPrice": 0.005}],
        }
    )
    assert open_ended.price_tiers[0].end_qty is None
    assert isinstance(open_ended, Part)


def test_jlc_client_raises_recorded_permission_denied_response():
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures/jlc-open-api/permission-denied-403-recorded.json").read_text(encoding="utf-8")
    )

    def transport(url, method, params, headers, body):
        return fixture["response"]

    client = JlcOpenApiClient(
        "app", "key", "secret", base_url="https://example.invalid", transport=transport
    )
    with pytest.raises(JlcOpenApiBusinessError, match="403.*insufficient permissions"):
        client.get_part("C25804")


def test_jlc_client_parses_json_error_body_from_http_error(monkeypatch):
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures/jlc-open-api/permission-denied-403-recorded.json").read_text(encoding="utf-8")
    )
    body = json.dumps(fixture["response"]).encode()

    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(body))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = JlcOpenApiClient("app", "key", "secret")
    with pytest.raises(JlcOpenApiBusinessError, match="403.*insufficient permissions"):
        client.get_part("C25804")


def test_jlc_detail_batch_limit():
    client = JlcOpenApiClient("app", "key", "secret", base_url="https://example.invalid")
    with pytest.raises(ValueError, match="1000"):
        client.get_parts([f"C{index}" for index in range(1001)])


@pytest.mark.skipif(
    not all(os.environ.get(name) for name in ("JLCPCB_APP_ID", "JLCPCB_ACCESS_KEY", "JLCPCB_SECRET_KEY")),
    reason="optional live JLC Open API test requires JLCPCB_APP_ID/JLCPCB_ACCESS_KEY/JLCPCB_SECRET_KEY",
)
def test_jlc_live_detail_when_credentials_are_present():
    client = JlcOpenApiClient(
        os.environ["JLCPCB_APP_ID"],
        os.environ["JLCPCB_ACCESS_KEY"],
        os.environ["JLCPCB_SECRET_KEY"],
    )
    part = client.get_part("C25804")
    assert part is not None
    assert part.lcsc == "C25804"
    assert part.source.provider == "jlc-open-api"
    assert part.source.fixture is False


def test_snapshot_download_cache_file_url(tmp_path):
    from pcbai_core.parts.snapshot import SnapshotCache, SnapshotSpec

    source = tmp_path / "source.sqlite"
    source.write_bytes(b"fixture bytes")
    digest = "06ef5892a96037b4eaac8d9b3dd5ee8765933a1f199b36cea53d2a163e091ae0"
    cache = SnapshotCache(tmp_path / "cache")
    spec = SnapshotSpec(url=source.as_uri(), sha256=digest, filename="parts.sqlite")
    first = cache.get(spec)
    assert first.read_bytes() == b"fixture bytes"
    source.write_bytes(b"changed")
    assert cache.get(spec).read_bytes() == b"fixture bytes"


def test_manifest_sha256(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("abc", encoding="utf-8")
    assert sha256_file(f) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    manifest = write_manifest([f], tmp_path / "manifest.json")
    assert json.loads(manifest.read_text())["files"][0]["sha256"] == sha256_file(f)


def test_snapshot_provider_marks_snapshot_not_live_or_fixture(tmp_path):
    from pcbai_core.parts.snapshot import SnapshotPartsProvider

    db = make_db(tmp_path)
    part = SnapshotPartsProvider(db, snapshot_date="2026-01-01").get_part("C1")
    assert part is not None
    assert part.source.provider == "snapshot-sqlite"
    assert part.source.fixture is False
    assert part.source.snapshot_date == "2026-01-01"


def test_find_alternatives_uses_fixture_search(tmp_path):
    from pcbai_core.parts import find_alternatives

    provider = FixturePartsProvider(make_db(tmp_path))
    component = Component(ref="R1", value="test resistor", footprint="R_0603_1608Metric")
    alternatives = find_alternatives(component, provider)
    assert alternatives
    assert alternatives[0][0].lcsc == "C1"
    assert alternatives[0][1].status == FitStatus.fitted


def test_export_orchestration_with_fake_external_cli(tmp_path):
    from pcbai_core.fab.export import export_fabrication_files

    class FakeCli:
        def export_gerbers(self, pcb, output_dir):
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "board-F_Cu.gtl").write_text("gerber fixture", encoding="utf-8")
            (output_dir / "board-job.gbrjob").write_text("stray fixture", encoding="utf-8")

        def export_drill(self, pcb, output_dir):
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "board.drl").write_text("drill fixture", encoding="utf-8")

    result = export_fabrication_files(tmp_path / "board.kicad_pcb", tmp_path / "fab", cli=FakeCli())
    import zipfile

    with zipfile.ZipFile(result["zip"]) as zf:
        names = set(zf.namelist())
    assert "board-F_Cu.gtl" in names
    assert "board.drl" in names
    assert "gerbers/board-F_Cu.gtl" not in names
    assert "board-job.gbrjob" not in names


def test_release_package_zip_and_manifest(tmp_path):
    from pcbai_core.fab.release import build_release_package

    artifact = tmp_path / "bom.csv"
    artifact.write_text("x", encoding="utf-8")
    result = build_release_package([artifact], tmp_path / "out")
    assert result["zip"].exists()
    assert result["manifest"].exists()
    import zipfile

    with zipfile.ZipFile(result["zip"]) as zf:
        assert "bom.csv" in zf.namelist()
        assert "release-manifest.json" in zf.namelist()


def test_firmware_generation():
    from pcbai_core.models import DesignGraph

    net = Net(name="I2C_SDA", pins=[Pin(component_ref="U1", number="12", name="PA10")])
    graph = DesignGraph(nets={"I2C_SDA": net})
    rows = build_pinmap(graph, mcu_ref="U1")
    assert rows == [{"net": "I2C_SDA", "mcu_ref": "U1", "pin": "12", "pin_name": "PA10"}]


def test_firmware_docs_refuse_unknown_or_inferred_missing_mcu(tmp_path):
    from pcbai_core.firmware.pinmap import write_firmware_docs
    from pcbai_core.models import DesignGraph

    graph = DesignGraph()
    with pytest.raises(ValueError, match="no MCU could be inferred"):
        write_firmware_docs(graph, tmp_path / "firmware")
    assert not (tmp_path / "firmware" / "pins.h").exists()


def test_pins_h_and_board_md(tmp_path):
    rows = [{"net": "I2C SDA", "mcu_ref": "U1", "pin": "12", "pin_name": "PA10"}]
    pins = generate_pins_h(rows, tmp_path / "pins.h")
    board = generate_board_md(rows, tmp_path / "BOARD.md")
    assert "#define PIN_I2C_SDA 12" in pins.read_text()
    assert "| I2C SDA | 12 | PA10 |" in board.read_text()


def test_fab_review_parser_and_reply_are_deterministic():
    text = "The annular ring at U1 is too small. Please check solder mask dam."
    findings = parse_fab_review(text)
    assert findings[0].ref == "U1"
    assert findings[0].severity.value == "error"
    reply = generate_draft_reply(findings)
    assert "annular ring" in reply
    assert "reviewed by a human" in reply


def test_dfm_does_not_require_annular_ring_on_npth():
    from pcbai_core.validators.dfm import check_dfm

    pcb = Path(__file__).parents[2] / "examples/fast-test/fast-test.kicad_pcb"
    findings = check_dfm(pcb)
    assert not any(finding.rule == "dfm_small_annular_ring" for finding in findings)


def test_fab_review_board_evidence_is_limited_to_cited_refs(tmp_path):
    source = Path(__file__).parents[2] / "examples/fast-test/fast-test.kicad_pcb"
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text(source.read_text(encoding="utf-8").replace("np_thru_hole", "thru_hole", 1), encoding="utf-8")
    findings = parse_fab_review("The annular ring at U1 is too small.", pcb_path=pcb)
    assert findings[0].refs == ["U1"]
    assert not any(evidence.kind == "board-dfm" for evidence in findings[0].evidence)


def test_fab_review_assigns_refs_to_nearest_independent_issue():
    findings = parse_fab_review("Annular ring at R1 is too small and drill at U1 is below minimum.")
    annular = next(finding for finding in findings if finding.rule == "annular-ring")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert annular.refs == ["R1"]
    assert drill.refs == ["U1"]


def test_fab_review_keeps_adjacent_refs_for_one_spacing_issue():
    findings = parse_fab_review("Clearance between R1 and R2 is too small.")
    spacing = next(finding for finding in findings if finding.rule == "spacing-clearance")
    assert spacing.refs == ["R1", "R2"]


def test_trace_compensation_offer_is_not_reported_as_width_violation():
    findings = parse_fab_review("If the gerber is original file, we will add +0.015mm trace width when making production file.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_explicit_trace_width_violations_are_found():
    findings = parse_fab_review("The trace width is 0.08 mm, below our 0.10 mm minimum.")
    assert "minimum-trace" in [finding.rule for finding in findings]

    findings = parse_fab_review("Trace width at U1 is below the process limit.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_clearance_between_numbered_pads_keeps_both_endpoint_refs():
    findings = parse_fab_review("Clearance between U1 pad 14 and R2 pad 1 is too small.")
    spacing = next(finding for finding in findings if finding.rule == "spacing-clearance")
    assert spacing.refs == ["U1", "R2"]


def test_repeated_defects_keep_later_component_refs():
    findings = parse_fab_review("The annular ring at R1 is too small, and the annular ring at U1 is also too small.")
    annular = [finding for finding in findings if finding.rule == "annular-ring"]
    assert [finding.refs for finding in annular] == [["R1"], ["U1"]]


def test_reference_ranges_do_not_truncate_multidigit_refs():
    findings = parse_fab_review("Annular ring at R123 is too small and clearance at U1 is too small.")
    annular = next(finding for finding in findings if finding.rule == "annular-ring")
    spacing = next(finding for finding in findings if finding.rule == "spacing-clearance")
    assert annular.refs == ["R123"]
    assert spacing.refs == ["U1"]


def test_compliant_trace_widths_are_not_violations():
    assert "minimum-trace" not in [finding.rule for finding in parse_fab_review("The trace width is above the minimum.")]
    findings = parse_fab_review("Trace width is 0.2 mm, and clearance is below the process limit.")
    assert "minimum-trace" not in [finding.rule for finding in findings]
    assert "spacing-clearance" in [finding.rule for finding in findings]


def test_repeated_same_component_defects_are_not_deduplicated():
    findings = parse_fab_review(
        "Clearance at U1 pad 14 is too small. Clearance at U1 pad 15 is too small."
    )
    spacing = [finding for finding in findings if finding.rule == "spacing-clearance"]
    assert len(spacing) == 2
    assert all(finding.refs == ["U1"] for finding in spacing)


def test_explicit_trace_width_defect_phrases_are_found():
    findings = parse_fab_review("Trace width at U1 pad 14 is too small.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]

    findings = parse_fab_review("Trace width is 0.08 mm, which is below our process limit.")
    assert "minimum-trace" in [finding.rule for finding in findings]


def test_minimum_trace_width_statement_is_a_trace_finding():
    findings = parse_fab_review("Minimum trace width at U1 is 0.08 mm.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_negated_or_navigational_below_is_not_a_trace_violation():
    assert "minimum-trace" not in [finding.rule for finding in parse_fab_review("Trace width is not below the limit.")]
    assert "minimum-trace" not in [finding.rule for finding in parse_fab_review("For trace width, see notes below.")]


def test_trace_width_limit_specification_does_not_hide_defect():
    findings = parse_fab_review("Minimum trace width is 0.10 mm. Trace width is below minimum.")
    trace = [finding for finding in findings if finding.rule == "minimum-trace"]
    assert len(trace) == 1
    assert "below minimum" in trace[0].message


def test_bare_minimum_trace_width_specification_is_not_an_error():
    findings = parse_fab_review("Minimum trace width is 0.10 mm.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_explicit_minimum_width_violation_is_found():
    findings = parse_fab_review("Minimum trace width violation: 0.08 mm.")
    assert "minimum-trace" in [finding.rule for finding in findings]


def test_requirement_not_to_fall_below_minimum_is_not_an_error():
    findings = parse_fab_review("Trace width must not fall below minimum.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_not_much_below_minimum_is_still_a_trace_violation():
    findings = parse_fab_review("Trace width is not much below the minimum.")
    assert "minimum-trace" in [finding.rule for finding in findings]


def test_unrelated_or_avoidance_violation_is_not_a_trace_error():
    assert "minimum-trace" not in [finding.rule for finding in parse_fab_review("Trace width is compliant, but clearance violation was found.")]
    assert "minimum-trace" not in [finding.rule for finding in parse_fab_review("Keep trace width above minimum to avoid violation.")]


def test_quoted_trace_width_denial_is_not_a_violation():
    findings = parse_fab_review("Trace width is not “below the minimum”.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_trace_width_copula_violation_allows_reference_location():
    findings = parse_fab_review("Trace width at U1 is a violation.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_trace_width_reference_labels_and_comma_lists_are_preserved():
    findings = parse_fab_review("U1: trace width is below the minimum.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]

    findings = parse_fab_review("Trace width at U1, U2 is below the minimum.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1", "U2"]


def test_comma_after_completed_issue_does_not_pull_in_next_reference():
    findings = parse_fab_review("Trace width at U1 is too small, U2 should be inspected.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_affected_component_list_after_comma_is_preserved():
    findings = parse_fab_review("Trace width is too small, U1 and U2 are affected.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1", "U2"]


def test_affected_by_other_defect_refs_stay_with_that_defect():
    findings = parse_fab_review("Trace width is too small, U1 is affected by excessive solder mask expansion.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    soldermask = next(finding for finding in findings if finding.rule == "soldermask")
    assert trace.refs == []
    assert soldermask.refs == ["U1"]


def test_testpoint_reference_is_not_truncated_to_p1():
    findings = parse_fab_review("TP1 is affected by an undersized drill.")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert drill.refs == ["TP1"]


def test_backward_this_issue_reference_is_preserved():
    findings = parse_fab_review("Clearance is too small, U1 and U2 are affected by this issue.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    assert clearance.refs == ["U1", "U2"]


def test_trace_width_limit_does_not_borrow_testpoint_from_later_clause():
    findings = parse_fab_review("Minimum trace width is 0.10 mm; TP1 is affected by an undersized drill.")
    assert "minimum-trace" not in [finding.rule for finding in findings]
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert drill.refs == ["TP1"]


def test_issue_with_new_defect_is_not_a_backward_reference():
    findings = parse_fab_review("Clearance is too small, U1 is affected by the issue with solder mask expansion.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    soldermask = next(finding for finding in findings if finding.rule == "soldermask")
    assert clearance.refs == []
    assert soldermask.refs == ["U1"]


def test_testpoint_does_not_cross_into_following_defect_clause():
    findings = parse_fab_review("Clearance at TP1 is too small, U1 is affected by the issue with annular ring damage.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    annular = next(finding for finding in findings if finding.rule == "annular-ring")
    assert clearance.refs == ["TP1"]
    assert annular.refs == ["U1"]


def test_decimal_width_measurement_keeps_following_reference_in_scope():
    findings = parse_fab_review("Minimum trace width is 0.08 mm at U1.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_backward_reference_survives_a_following_semicolon_clause():
    findings = parse_fab_review("Clearance is too small, U1 is affected by this issue; solder mask expansion is unacceptable.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    assert clearance.refs == ["U1"]


def test_unspaced_semicolon_separates_width_limit_from_defect():
    findings = parse_fab_review("Minimum trace width is 0.10 mm;TP1 is affected by an undersized drill.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_unspaced_semicolon_preserves_distinct_pad_defects():
    findings = parse_fab_review("Annular ring at U1 pad 1 is too small;annular ring at U1 pad 2 is too small.")
    assert len([finding for finding in findings if finding.rule == "annular-ring"]) == 2


def test_colon_introduced_defect_is_not_a_backward_reference():
    findings = parse_fab_review("Clearance is too small, U1 is affected by the issue: solder mask expansion is unacceptable.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    soldermask = next(finding for finding in findings if finding.rule == "soldermask")
    assert clearance.refs == []
    assert soldermask.refs == ["U1"]


def test_decimal_comma_width_measurement_keeps_reference_in_scope():
    findings = parse_fab_review("Minimum trace width is 0,08 mm at U1.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_decimal_comma_width_measurements_do_not_merge_distinct_references():
    findings = parse_fab_review("Trace width at U1 is only 0,08 mm; trace width at U2 is only 0,09 mm.")
    traces = [finding for finding in findings if finding.rule == "minimum-trace"]
    assert [finding.refs for finding in traces] == [["U1"], ["U2"]]


def test_oxford_comma_affected_list_is_preserved_for_forward_defect():
    findings = parse_fab_review("Clearance is too small, U1, U2, and U3 are affected by the issue: solder mask expansion is unacceptable.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    soldermask = next(finding for finding in findings if finding.rule == "soldermask")
    assert clearance.refs == []
    assert soldermask.refs == ["U1", "U2", "U3"]


def test_and_joined_drill_does_not_inherit_late_clearance_reference():
    findings = parse_fab_review("Clearance is only 0,08 mm at U1 and drill hole is undersized.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert clearance.refs == ["U1"]
    assert drill.refs == []


def test_and_joined_distinct_defects_keep_their_own_references():
    findings = parse_fab_review("Clearance is only 0,08 mm at U1 and drill hole at U2 is undersized.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert clearance.refs == ["U1"]
    assert drill.refs == ["U2"]


def test_while_joined_defects_keep_their_own_references():
    findings = parse_fab_review("Clearance at U1 is too small while drill hole at U2 is undersized.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert clearance.refs == ["U1"]
    assert drill.refs == ["U2"]


def test_while_joined_same_rule_defects_do_not_collapse():
    findings = parse_fab_review("Annular ring at U1 pad 1 is too small while annular ring at U1 pad 2 is too small.")
    assert len([finding for finding in findings if finding.rule == "annular-ring"]) == 2


def test_but_joined_measurement_remains_part_of_width_violation():
    findings = parse_fab_review("Minimum trace width is 0.10 mm but the measured width is 0.08 mm at U1.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_but_joined_defect_without_new_reference_shares_single_prior_reference():
    findings = parse_fab_review("Clearance at U1 is too small but drill hole is undersized.")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert drill.refs == ["U1"]


def test_but_joined_defect_with_new_reference_does_not_inherit_prior_reference():
    findings = parse_fab_review("Clearance at U1 is too small but drill hole at U2 is undersized.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert clearance.refs == ["U1"]
    assert drill.refs == ["U2"]


def test_location_prefixed_contrastive_defects_keep_their_own_references():
    findings = parse_fab_review("Clearance at U1 is too small while at U2 drill hole is undersized.")
    clearance = next(finding for finding in findings if finding.rule == "spacing-clearance")
    drill = next(finding for finding in findings if finding.rule == "drill-hole")
    assert clearance.refs == ["U1"]
    assert drill.refs == ["U2"]


def test_contrastive_reference_inheritance_does_not_cross_semicolon():
    findings = parse_fab_review("Clearance at U1 is too small; drill hole is undersized but drill hole is unacceptable.")
    drills = [finding for finding in findings if finding.rule == "drill-hole"]
    assert len(drills) == 2
    assert all(finding.refs == [] for finding in drills)


def test_minimum_width_compliance_is_not_reported_as_violation():
    findings = parse_fab_review("Minimum trace width is 0.10 mm but U1 meets this requirement.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_distinct_unreferenced_trace_width_sentences_are_not_merged():
    findings = parse_fab_review(
        "Trace width is below the minimum. Trace width at the inner layer is also below the minimum."
    )
    assert len([finding for finding in findings if finding.rule == "minimum-trace"]) == 2


def test_repeated_identical_width_clause_is_not_duplicated():
    findings = parse_fab_review("Trace width is below the minimum; trace width is below the minimum.")
    assert len([finding for finding in findings if finding.rule == "minimum-trace"]) == 1


def test_width_defects_at_different_pads_are_not_merged():
    findings = parse_fab_review(
        "Trace width at U1 pad 3 is too small and trace width at U1 pad 4 is too small."
    )
    traces = [finding for finding in findings if finding.rule == "minimum-trace"]
    assert len(traces) == 2
    assert all(finding.refs == ["U1"] for finding in traces)


def test_unacceptable_measured_trace_width_is_a_violation():
    findings = parse_fab_review("Trace width is not acceptable at only 0.08 mm.")
    assert "minimum-trace" in [finding.rule for finding in findings]

    findings = parse_fab_review("Trace width of 0.08 mm is not acceptable.")
    assert "minimum-trace" in [finding.rule for finding in findings]

    findings = parse_fab_review("Trace width is not accepted.")
    assert "minimum-trace" in [finding.rule for finding in findings]


def test_trace_width_instruction_is_not_reported_as_existing_violation():
    findings = parse_fab_review("Ensure trace width is not far below the target width.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_instruction_does_not_hide_later_measured_trace_defect():
    findings = parse_fab_review("Ensure the trace width is corrected: measured trace width is below the 0.10 mm minimum.")
    assert "minimum-trace" in [finding.rule for finding in findings]

    findings = parse_fab_review("Ensure the trace width is corrected: trace width at U1 is below the minimum.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]

    findings = parse_fab_review("Ensure trace width at R1 is corrected: trace width at U1 is below the minimum.")
    trace = next(finding for finding in findings if finding.rule == "minimum-trace")
    assert trace.refs == ["U1"]


def test_unrelated_acceptability_rejection_is_not_a_trace_error():
    findings = parse_fab_review("Trace width is compliant, but soldermask is not acceptable.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_width_permission_limit_is_not_reported_as_existing_defect():
    findings = parse_fab_review("Trace width is not allowed below 0.10 mm.")
    assert "minimum-trace" not in [finding.rule for finding in findings]


def test_unrelated_wide_soldermask_clause_does_not_reclassify_trace_width():
    findings = parse_fab_review("Trace width is below the minimum and solder mask opening is too wide.")
    rules = [finding.rule for finding in findings]
    assert "minimum-trace" in rules
    assert "soldermask" in rules
    assert "trace-width-requirement" not in rules


def test_oversize_reason_after_conjunction_is_not_minimum_trace_error():
    findings = parse_fab_review("Trace width is not acceptable and exceeds the maximum.")
    assert "minimum-trace" not in [finding.rule for finding in findings]
    assert "trace-width-requirement" in [finding.rule for finding in findings]


def test_oversize_or_impedance_width_rejection_is_not_minimum_trace_error():
    for text in [
        "Trace width of 0.20 mm is not acceptable because it exceeds the maximum.",
        "Trace width of 0.20 mm is not acceptable for impedance compliance.",
    ]:
        findings = parse_fab_review(text)
        assert "minimum-trace" not in [finding.rule for finding in findings]
        assert "trace-width-requirement" in [finding.rule for finding in findings]


def test_real_public_fab_review_cases_parse_expected_rules():
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures/fab-review/real-public-cases.json").read_text(encoding="utf-8")
    )
    assert len(fixture["cases"]) >= 4
    for case in fixture["cases"]:
        rules = [finding.rule for finding in parse_fab_review(case["text"])]
        for expected in case["expected_rules"]:
            assert expected in rules, (case["id"], rules)


def test_fab_review_attaches_relevant_board_dfm_evidence(tmp_path):
    source = Path(__file__).parents[2] / "examples/fast-test/fast-test.kicad_pcb"
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text(source.read_text(encoding="utf-8").replace("np_thru_hole", "thru_hole", 1), encoding="utf-8")
    findings = parse_fab_review("The annular ring is too small.", pcb_path=pcb)
    assert findings[0].rule == "annular-ring"
    assert any(evidence.kind == "board-dfm" and "dfm_small_annular_ring" in evidence.uri_or_text for evidence in findings[0].evidence)


@pytest.mark.integration
def test_export_orchestration_real_kicad_cli_blank_pcb(tmp_path):
    import shutil

    if not shutil.which("kicad-cli"):
        pytest.skip("kicad-cli not installed")
    from pcbai_core.fab.export import export_fabrication_files

    template = (
        Path(__file__).parents[2] / "packages/core/pcbai_core/kicad/templates/blank.kicad_pcb"
    )
    pcb = tmp_path / "blank.kicad_pcb"
    pcb.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
    result = export_fabrication_files(pcb, tmp_path / "fab")
    assert result["zip"].exists()
    assert any(path.suffix == ".gtl" for path in result["gerber_dir"].iterdir())
    assert any(path.suffix == ".drl" for path in result["drill_dir"].iterdir())


def test_bom_fit_uses_required_stock_and_fixture_provenance(tmp_path):
    from pcbai_core.parts import bom_lines_from_graph, fit_bom

    db = make_db(tmp_path)
    line_component = Component(ref="R1", value="10k", footprint="Resistor_SMD:R_0603_1608Metric", fields={"LCSC": "C1"})
    from pcbai_core.models import DesignGraph

    graph = DesignGraph(components={"R1": line_component}, nets={}, placements={}, source_files=[])
    lines = bom_lines_from_graph(graph)
    assert len(lines) == 1
    fitted = fit_bom(graph, FixturePartsProvider(db), boards=20, margin=0)
    assert fitted[0].fit.status == FitStatus.out_of_stock
    assert fitted[0].part is not None and fitted[0].part.source.fixture is True


def test_project_bom_and_cpl_exports_use_real_project_data(tmp_path, monkeypatch):
    from pcbai_core.fab import export_bom, export_cpl
    from pcbai_core.kicad.project import open_project

    db = tmp_path / "project-parts.sqlite"
    row = fixture_row("C25804", package="0603", stock=1000, pin_count=2)
    initialize_fixture_db(db, [row])
    monkeypatch.setenv("PCBAI_PARTS_SNAPSHOT", str(db))
    import json
    import runpy

    fixtures = runpy.run_path(Path(__file__).parents[1] / "core" / "conftest.py")
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    (project_dir / "demo.kicad_sch").write_text(fixtures["SCH_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pcb").write_text(fixtures["PCB_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pro").write_text(json.dumps(fixtures["PRO"]), encoding="utf-8")
    project = open_project(project_dir)
    bom = export_bom(project, tmp_path / "jlc-bom.csv", boards=1, margin=0)
    fitted_line = next(line for line in bom["lines"] if line.lcsc == "C25804")
    assert fitted_line.fit.status in {FitStatus.fitted, FitStatus.out_of_stock, FitStatus.mismatch}
    assert fitted_line.part is not None
    assert not fitted_line.part.source.fixture
    assert bom["bom_csv"].read_text().startswith("Comment,Designator,Footprint,LCSC Part #")

    rules = tmp_path / "rotations.csv"
    rules.write_text("pattern,rotation\nR_0603,90\n", encoding="utf-8")
    cpl = export_cpl(project, tmp_path / "jlc-cpl.csv", rules)
    text = cpl["cpl_csv"].read_text()
    assert "Designator,Mid X,Mid Y,Layer,Rotation" in text
    assert "R1" in text and "180" in text


def test_export_bom_uses_supplied_fitted_lines_without_refitting(tmp_path, monkeypatch):
    from pcbai_core.fab import export_bom
    from pcbai_core.kicad.project import init_project

    project = init_project(tmp_path / "board", name="board")
    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)
    line = BomLine(
        designators=["R1"],
        value="10k",
        footprint="Resistor_SMD:R_0603_1608Metric",
        lcsc="C25804",
        qty=1,
        fit=FitResult(status=FitStatus.fitted),
    )

    result = export_bom(project, tmp_path / "frozen-bom.csv", fitted_lines=[line])

    assert result["lines"] == [line]
    assert result["provider"] is None
    assert "C25804" in result["bom_csv"].read_text(encoding="utf-8")


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_run_gate_blank_project_writes_report_and_artifacts(tmp_path, monkeypatch):
    from pcbai_core.fab import gate_status, run_gate
    from pcbai_core.kicad.project import init_project

    db = tmp_path / "gate-parts.sqlite"
    initialize_fixture_db(db, [fixture_row()])
    monkeypatch.setenv("PCBAI_PARTS_SNAPSHOT", str(db))
    project_root = tmp_path / "blank-gate"
    report = run_gate(init_project(project_root, name="blank-gate"), boards=1, margin=0)
    assert report.status == GateStatus.ready_for_signoff
    report_path = project_root / "build" / "pcbai" / "gate" / "gate-report.json"
    assert report_path.exists()
    assert Path(report.artifacts.bom_csv).exists()
    assert Path(report.artifacts.cpl_csv).exists()
    assert Path(report.artifacts.gerbers_zip).exists()
    assert gate_status(report_path)["status"] == "ready_for_signoff"


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_gate_hashes_sources_at_run_start_not_after_validation(tmp_path, monkeypatch):
    import pcbai_core.parts
    from pcbai_core.fab import apply_signoff, run_gate
    from pcbai_core.kicad.project import init_project

    db = tmp_path / "gate-parts.sqlite"
    initialize_fixture_db(db, [fixture_row()])
    provider = FixturePartsProvider(db)
    project = init_project(tmp_path / "blank-gate", name="blank-gate")
    original_fit = pcbai_core.parts.fit_bom

    def mutating_fit(*args, **kwargs):
        result = original_fit(*args, **kwargs)
        project.sch_path.write_text(project.sch_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        return result

    monkeypatch.setattr(pcbai_core.parts, "fit_bom", mutating_fit)
    report = run_gate(project, boards=1, margin=0, provider=provider)
    assert report.source_file_sha256["blank-gate.kicad_sch"] != hashlib.sha256(project.sch_path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="rerun the gate"):
        apply_signoff(project.path / "build" / "pcbai" / "gate" / "gate-report.json", "human:test")


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_run_gate_without_supplier_still_writes_design_findings(tmp_path, monkeypatch):
    from pcbai_core.fab import run_gate
    from pcbai_core.kicad.project import open_project

    monkeypatch.delenv("PCBAI_PARTS_FIXTURE", raising=False)
    monkeypatch.delenv("PCBAI_PARTS_SNAPSHOT", raising=False)
    monkeypatch.setenv("PCBAI_CACHE_DIR", str(tmp_path / "empty-cache"))
    import runpy

    fixtures = runpy.run_path(Path(__file__).parents[1] / "core" / "conftest.py")
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    (project_dir / "demo.kicad_sch").write_text(fixtures["SCH_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pcb").write_text(fixtures["PCB_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pro").write_text(json.dumps(fixtures["PRO"]), encoding="utf-8")

    report = run_gate(open_project(project_dir), boards=1, margin=0)
    assert report.status == GateStatus.blocked
    assert (project_dir / "build" / "pcbai" / "gate" / "gate-report.json").exists()
    assert report.erc is not None
    assert report.drc is not None
    assert report.bom
    assert any("parts provider unavailable" in note for note in report.bom[0].fit.notes)


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_run_gate_detail_only_provider_still_writes_blocked_report(tmp_path):
    from pcbai_core.fab import run_gate
    from pcbai_core.kicad.project import open_project

    class DetailOnlyProvider:
        name = "detail-only-test"

        def get_part(self, lcsc: str):
            return None

        def search(self, *args, **kwargs):
            raise NotImplementedError("keyword search is not implemented")

    import runpy

    fixtures = runpy.run_path(Path(__file__).parents[1] / "core" / "conftest.py")
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    (project_dir / "demo.kicad_sch").write_text(fixtures["SCH_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pcb").write_text(fixtures["PCB_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pro").write_text(json.dumps(fixtures["PRO"]), encoding="utf-8")

    report = run_gate(open_project(project_dir), boards=1, margin=0, provider=DetailOnlyProvider())

    assert report.status == GateStatus.blocked
    assert (project_dir / "build" / "pcbai" / "gate" / "gate-report.json").exists()
    assert any("alternative search unavailable" in note for line in report.bom for note in line.fit.notes)


def test_snapshot_provider_reads_bouni_parts_database_schema(tmp_path):
    import sqlite3

    from pcbai_core.parts import SnapshotPartsProvider

    db = tmp_path / "bouni.sqlite"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE VIRTUAL TABLE parts USING fts5 ("
        "'LCSC Part', 'First Category', 'Second Category', 'MFR.Part', 'Package', "
        "'Solder Joint' unindexed, 'Manufacturer', 'Library Type', 'Description', "
        "'Datasheet' unindexed, 'Price' unindexed, 'Stock' unindexed)"
    )
    conn.execute("CREATE TABLE meta (filename, size, partcount, date, last_update)")
    conn.execute(
        "INSERT INTO parts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "C25804",
            "Resistors",
            "Chip Resistor",
            "RC0603FR-0710KL",
            "0603",
            "2",
            "YAGEO",
            "Basic",
            "10k resistor",
            "https://example.invalid/datasheet.pdf",
            "1-99:0.010,100-:0.005",
            "1234",
        ),
    )
    conn.execute("INSERT INTO meta VALUES ('cache.sqlite3', 0, 1, '2026-01-02', '2026-01-02T03:04:05')")
    conn.commit()
    conn.close()

    provider = SnapshotPartsProvider(db, snapshot_date="2026-01-02")
    part = provider.get_part("c25804")
    assert part is not None
    assert part.lcsc == "C25804"
    assert part.package == "0603"
    assert part.stock == 1234
    assert [(tier.qty, tier.usd) for tier in part.price_tiers] == [(1, 0.01), (100, 0.005)]
    assert part.source.fixture is False
    assert provider.search("10k", package="0603", part_class="basic", in_stock=True, limit=1)[0].lcsc == "C25804"
    conn = sqlite3.connect(db)
    plan = conn.execute('EXPLAIN QUERY PLAN SELECT * FROM parts WHERE "LCSC Part" MATCH ?', ("C25804",)).fetchall()
    conn.close()
    assert "INDEX" in str(plan).upper()


def test_snapshot_provider_keeps_consistent_rows_if_cache_is_replaced(tmp_path):
    if os.name == "nt":
        pytest.skip("Windows refuses to replace an open SQLite cache, so the inconsistent-file interleaving cannot occur")
    import sqlite3

    from pcbai_core.parts import SnapshotPartsProvider

    def write_db(path: Path, description: str) -> None:
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE VIRTUAL TABLE parts USING fts5 ("
            "'LCSC Part', 'First Category', 'Second Category', 'MFR.Part', 'Package', "
            "'Solder Joint' unindexed, 'Manufacturer', 'Library Type', 'Description', "
            "'Datasheet' unindexed, 'Price' unindexed, 'Stock' unindexed)"
        )
        conn.execute("CREATE TABLE meta (filename, size, partcount, date, last_update)")
        conn.execute(
            "INSERT INTO parts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("C1", "Resistors", "Chip Resistor", "MPN", "0603", "2", "FixtureCo", "Basic", description, None, "1-99:0.010", "10"),
        )
        conn.execute("INSERT INTO meta VALUES ('cache.sqlite3', 0, 1, '2026-01-02', '2026-01-02T03:04:05')")
        conn.commit()
        conn.close()

    old = tmp_path / "old.sqlite"
    new = tmp_path / "new.sqlite"
    live = tmp_path / "live.sqlite"
    write_db(old, "old snapshot row")
    write_db(new, "new snapshot row")
    live.write_bytes(old.read_bytes())
    provider = SnapshotPartsProvider(live, snapshot_date="2026-01-02")

    assert provider.get_part("C1").description == "old snapshot row"
    new.replace(live)

    assert provider.get_part("C1").description == "old snapshot row"


def test_project_provider_accepts_documented_jlcpcb_env_names(tmp_path, monkeypatch):
    from pcbai_core.kicad.project import init_project
    from pcbai_core.parts import provider_from_project

    project = init_project(tmp_path / "board", name="board")
    project.pcbai_yaml["parts"] = {"provider": "jlc_api"}
    monkeypatch.delenv("JLC_OPEN_APP_ID", raising=False)
    monkeypatch.delenv("JLC_OPEN_ACCESS_KEY", raising=False)
    monkeypatch.delenv("JLC_OPEN_SECRET_KEY", raising=False)
    monkeypatch.setenv("JLCPCB_APP_ID", "app")
    monkeypatch.setenv("JLCPCB_ACCESS_KEY", "access")
    monkeypatch.setenv("JLCPCB_SECRET_KEY", "secret")
    provider = provider_from_project(project)
    assert provider.name == "jlc-open-api"


def test_jlc_adapter_omits_unknown_prices() -> None:
    from pcbai_core.parts.jlc_api import part_from_api

    part = part_from_api(
        {
            "componentCode": "C1",
            "priceList": [{"qty": 1}, {"qty": 10, "price": "0.02"}],
        }
    )
    assert [(tier.qty, tier.usd) for tier in part.price_tiers] == [(10, 0.02)]


def test_gate_blocks_unknown_supplier_stock() -> None:
    from pcbai_core.fab.gate import evaluate_gate
    from pcbai_core.models import GateReport, GateStatus

    report = evaluate_gate(GateReport(project="demo", stock_ok=False))
    assert report.status == GateStatus.blocked


def test_kicad10_component_variants_are_applied_to_bom(tmp_path):
    import json
    import runpy

    from pcbai_core.graph.build import build_design_graph
    from pcbai_core.kicad.project import open_project
    from pcbai_core.parts import bom_lines_from_graph

    fixtures = runpy.run_path(Path(__file__).parents[1] / "core" / "conftest.py")
    sch = fixtures["SCH_WITH_PARTS"]
    needle = '    (property "LCSC" "C25804" (at 100 106 0))\n'
    replacement = needle + '''    (instances
      (project "demo"
        (path "/11111111-1111-1111-1111-111111111111"
          (reference "R1")
          (unit 1)
          (variant (name "no-r1")
            (dnp yes))
          (variant (name "4k7")
            (field (name "Value") (value "4.7k"))
            (field (name "LCSC") (value "C23162"))))))
'''
    assert needle in sch
    sch = sch.replace(needle, replacement, 1)
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    (project_dir / "demo.kicad_sch").write_text(sch, encoding="utf-8")
    (project_dir / "demo.kicad_pcb").write_text(fixtures["PCB_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pro").write_text(json.dumps(fixtures["PRO"]), encoding="utf-8")

    graph = build_design_graph(open_project(project_dir))
    assert set(graph.components["R1"].variants) == {"no-r1", "4k7"}
    default_line = next(line for line in bom_lines_from_graph(graph) if "R1" in line.designators)
    assert default_line.value == "10k"
    assert all("R1" not in line.designators for line in bom_lines_from_graph(graph, variant="no-r1"))
    variant_line = next(line for line in bom_lines_from_graph(graph, variant="4k7") if "R1" in line.designators)
    assert variant_line.value == "4.7k"
    assert variant_line.lcsc == "C23162"


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli not installed")
def test_gate_snapshot_cost_source_includes_snapshot_date(tmp_path, monkeypatch):
    from pcbai_core.fab import run_gate
    from pcbai_core.kicad.project import open_project

    db = tmp_path / "snapshot-shaped-fixture.sqlite"
    initialize_fixture_db(db, [fixture_row("C25804")])
    old_time = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
    os.utime(db, (old_time, old_time))
    monkeypatch.setenv("PCBAI_PARTS_SNAPSHOT", str(db))
    import runpy

    fixtures = runpy.run_path(Path(__file__).parents[1] / "core" / "conftest.py")
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    (project_dir / "demo.kicad_sch").write_text(fixtures["SCH_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pcb").write_text(fixtures["PCB_WITH_PARTS"], encoding="utf-8")
    (project_dir / "demo.kicad_pro").write_text(json.dumps(fixtures["PRO"]), encoding="utf-8")

    report = run_gate(open_project(project_dir), boards=1, margin=0)

    assert report.estimated_parts_cost is not None
    assert "parts cost (snapshot 2026-01-01)" in report.estimated_parts_cost.source
    assert any(f.rule == "orderability_stale_snapshot" for f in report.orderability)
