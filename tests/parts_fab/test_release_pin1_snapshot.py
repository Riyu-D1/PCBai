"""Tests for the snapshot update flow, pin-1 artifacts, and order release package."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pcbai_core.fab import (
    apply_signoff,
    evaluate_gate,
    gate_status,
    generate_pin1_artifacts,
    validate_signoff,
    write_gate_report,
)
from pcbai_core.fab.pin1 import render_pin1_svg
from pcbai_core.fab.release import (
    build_order_release,
    render_gate_report_html,
    render_gate_report_md,
    sha256_file,
    validate_jlc_gerber_zip,
    validate_jlc_release,
)
from pcbai_core.models import (
    BomLine,
    DesignGraph,
    FitResult,
    FitStatus,
    GateReport,
    GateStatus,
    LibraryType,
    OrientationCheck,
    Part,
    PartSource,
    Placement,
    PriceTier,
    RoutingMetrics,
)
from pcbai_core.parts import update_snapshot
from pcbai_core.parts.snapshot import (
    BOUNI_SNAPSHOT_VARIANTS,
    BOUNI_VARIANT_MIN_ROWS,
    MIN_SNAPSHOT_ROWS,
    SnapshotSpec,
    download_bouni_snapshot,
    read_provenance,
    snapshot_age_days,
    write_provenance,
)

PCB_WITH_POLARIZED = """(kicad_pcb
  (version 20260206)
  (generator "pcbnew")
  (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
  (setup)
  (gr_rect (start 0 0) (end 50 50) (stroke (width 0.05) (type solid)) (layer "Edge.Cuts"))
  (footprint "Package_TO_SOT_SMD:SOT-23-5"
    (layer "F.Cu")
    (at 10 10 0)
    (property "Reference" "U1")
    (property "Value" "ME6211")
    (pad "1" smd rect (at -0.95 -0.95) (size 0.6 0.6) (layers "F.Cu" "F.Paste" "F.Mask"))
    (pad "2" smd rect (at 0 -0.95) (size 0.6 0.6) (layers "F.Cu" "F.Paste" "F.Mask"))
    (pad "3" smd rect (at 0.95 -0.95) (size 0.6 0.6) (layers "F.Cu" "F.Paste" "F.Mask"))
    (pad "4" smd rect (at 0.95 0.95) (size 0.6 0.6) (layers "F.Cu" "F.Paste" "F.Mask"))
    (pad "5" smd rect (at -0.95 0.95) (size 0.6 0.6) (layers "F.Cu" "F.Paste" "F.Mask"))
  )
)
"""


def polarized_bom() -> list[BomLine]:
    return [
        BomLine(
            designators=["U1"],
            value="ME6211",
            footprint="Package_TO_SOT_SMD:SOT-23-5",
            lcsc="C82942",
            qty=1,
            fit=FitResult(status=FitStatus.fitted, package_match=True),
        )
    ]


def make_snapshot_db(path: Path, rows: int) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "CREATE TABLE parts (lcsc TEXT PRIMARY KEY, mpn TEXT, manufacturer TEXT, "
            "description TEXT, package TEXT, category TEXT, library_type TEXT, stock INTEGER, "
            "price_tiers_json TEXT, datasheet_url TEXT, pin_count INTEGER, fetched_at TEXT, source_url TEXT)"
        )
        conn.executemany(
            "INSERT INTO parts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    f"C{i}",
                    "MPN",
                    "FixtureCo",
                    "fixture row",
                    "0603",
                    "Resistors",
                    "Basic",
                    100,
                    "[]",
                    None,
                    2,
                    datetime.now(timezone.utc).isoformat(),
                    "https://example.invalid/provenance",
                )
                for i in range(rows)
            ],
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Snapshot update flow
# ---------------------------------------------------------------------------


def test_snapshot_checksum_streaming_matches_hashlib(tmp_path):
    from pcbai_core.parts.snapshot import sha256_file

    target = tmp_path / "large.bin"
    target.write_bytes(b"abc123" * 1000)
    assert sha256_file(target) == hashlib.sha256(target.read_bytes()).hexdigest()


def test_update_snapshot_records_provenance_and_hash(tmp_path):
    source = tmp_path / "upstream.sqlite"
    make_snapshot_db(source, MIN_SNAPSHOT_ROWS)
    cache = tmp_path / "cache"
    result = update_snapshot(
        SnapshotSpec(url=source.as_uri(), filename="parts.sqlite", description="test snapshot"),
        cache_dir=cache,
        validate_rows=True,
    )
    assert result["row_count"] == MIN_SNAPSHOT_ROWS
    assert result["sha256"] == sha256_file(source)
    provenance = read_provenance(cache)
    assert provenance is not None
    assert provenance["sha256"] == result["sha256"]
    assert provenance["url"] == source.as_uri()
    assert provenance["row_count"] == MIN_SNAPSHOT_ROWS
    assert "not live stock" in provenance["note"]

    second = update_snapshot(
        SnapshotSpec(url=source.as_uri(), sha256=None, filename="parts.sqlite"),
        cache_dir=cache,
        validate_rows=True,
    )
    assert second["sha256"] == result["sha256"]
    assert read_provenance(cache)["fetched_at"] == provenance["fetched_at"]
    age = snapshot_age_days(cache)
    assert age is not None and age < 1


def test_update_snapshot_rejects_wiped_database(tmp_path):
    source = tmp_path / "wiped.sqlite"
    make_snapshot_db(source, 50)  # far below MIN_SNAPSHOT_ROWS
    with pytest.raises(ValueError, match="wiped|rows"):
        update_snapshot(
            SnapshotSpec(url=source.as_uri(), filename="parts.sqlite"),
            cache_dir=tmp_path / "cache",
            validate_rows=True,
        )


def test_update_snapshot_checksum_mismatch_rejected(tmp_path):
    source = tmp_path / "upstream.sqlite"
    make_snapshot_db(source, MIN_SNAPSHOT_ROWS)
    with pytest.raises(ValueError, match="checksum"):
        update_snapshot(
            SnapshotSpec(url=source.as_uri(), sha256="0" * 64, filename="parts.sqlite"),
            cache_dir=tmp_path / "cache",
            validate_rows=True,
        )


def test_failed_forced_bouni_refresh_preserves_existing_snapshot(tmp_path, monkeypatch):
    import io
    import zipfile

    cache = tmp_path / "cache"
    base_url = "https://snapshot.invalid/base"
    variant = "basic-preferred"
    sentinel, archive_name, filename = BOUNI_SNAPSHOT_VARIANTS[variant]
    key = hashlib.sha256(f"{base_url}:{variant}".encode()).hexdigest()[:16]
    work = cache / key
    work.mkdir(parents=True)
    output = work / filename
    original = tmp_path / "original.sqlite"
    make_snapshot_db(original, BOUNI_VARIANT_MIN_ROWS[variant])
    output.write_bytes(original.read_bytes())
    original_digest = hashlib.sha256(output.read_bytes()).hexdigest()

    replacement = tmp_path / "replacement.sqlite"
    make_snapshot_db(replacement, BOUNI_VARIANT_MIN_ROWS[variant])
    replacement.write_text("not the same bytes", encoding="utf-8")
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(replacement, arcname=filename)
    payload = blob.getvalue()

    class Sentinel:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"1"

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: Sentinel())

    def fake_download(url, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload)

    monkeypatch.setattr("pcbai_core.parts.snapshot._download_to_file", fake_download)
    with pytest.raises(ValueError, match="checksum"):
        download_bouni_snapshot(cache, force=True, sha256=original_digest, base_url=base_url, variant=variant)
    assert output.read_bytes() == original.read_bytes()


def test_bouni_snapshot_reassembles_split_zip_and_validates(tmp_path):
    import io
    import zipfile

    from pcbai_core.parts.snapshot import combine_split_zip_chunks, extract_single_file_zip

    db = tmp_path / "input.sqlite"
    make_snapshot_db(db, MIN_SNAPSHOT_ROWS)
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(db, arcname="parts-fts5.db")
    data = blob.getvalue()
    midpoint = len(data) // 2
    first = tmp_path / "parts-fts5.db.zip.001"
    second = tmp_path / "parts-fts5.db.zip.002"
    first.write_bytes(data[:midpoint])
    second.write_bytes(data[midpoint:])
    combined = combine_split_zip_chunks([first, second], tmp_path / "combined.zip")
    out = extract_single_file_zip(combined, tmp_path / "out" / "parts-fts5.db")
    from pcbai_core.parts.snapshot import SnapshotPartsProvider

    provider = SnapshotPartsProvider(out)
    assert provider.count_rows() == MIN_SNAPSHOT_ROWS




def test_bouni_snapshot_download_uses_recorded_small_archive(tmp_path):
    fixture_zip = Path(__file__).parents[1] / "fixtures" / "parts" / "empty-parts-fts5-recorded.zip"
    data = fixture_zip.read_bytes()
    variant = "empty"
    sentinel_name, archive_name, filename = BOUNI_SNAPSHOT_VARIANTS[variant]
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    (upstream / sentinel_name).write_text("2", encoding="ascii")
    midpoint = len(data) // 2
    (upstream / f"{archive_name}.001").write_bytes(data[:midpoint])
    (upstream / f"{archive_name}.002").write_bytes(data[midpoint:])

    result = download_bouni_snapshot(tmp_path / "cache", base_url=upstream.as_uri(), variant=variant)

    output = Path(result["path"])
    assert output.name == filename
    assert result["row_count"] == 1
    assert result["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    record = read_provenance(tmp_path / "cache")
    assert record is not None
    assert record["row_count"] == 1
    assert record["url"].endswith("(empty)")


def test_write_provenance_roundtrip(tmp_path):
    target = tmp_path / "cache" / "x" / "parts.sqlite"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"fixture")
    out = write_provenance(
        tmp_path / "cache",
        SnapshotSpec(url="https://example.invalid/snapshot", filename="parts.sqlite"),
        target,
        "deadbeef",
        row_count=12345,
    )
    record = json.loads(out.read_text(encoding="utf-8"))
    assert record["sha256"] == "deadbeef"
    assert record["row_count"] == 12345


# ---------------------------------------------------------------------------
# Pin-1 artifacts
# ---------------------------------------------------------------------------


def test_render_pin1_svg_marks_pad_one():
    svg = render_pin1_svg(
        "U1",
        "ME6211",
        "SOT-23-5",
        [
            {"number": "1", "x": -1.0, "y": -1.0, "rotation": 0, "width": 0.6, "height": 0.6, "shape": "rect", "drill": 0},
            {"number": "2", "x": 0.0, "y": -1.0, "rotation": 0, "width": 0.6, "height": 0.6, "shape": "rect", "drill": 0},
        ],
        lcsc="C82942",
    )
    assert "#ff4444" in svg  # pad 1 highlight
    assert "U1" in svg and "C82942" in svg
    assert "pin 1 red" in svg
    assert '>2</text>' not in svg


def test_render_pin1_svg_width_contains_orientation_text():
    svg = render_pin1_svg(
        "D1",
        "LED_red",
        "pcbai:LED_0603_1608Metric",
        [{"number": "1", "x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0, "rotation": 0.0, "shape": "rect"}],
        lcsc="C2286",
    )
    width = int(svg.split('width="', 1)[1].split('"', 1)[0])
    assert width >= 280
    assert "no correction" in svg


def test_render_pin1_svg_escapes_imported_text():
    svg = render_pin1_svg(
        "U1<script>alert(1)</script>",
        "bad</text><script>alert(1)</script>",
        "SOT-23-5",
        [{"number": "1", "x": 0, "y": 0, "rotation": 0, "width": 1, "height": 1, "shape": "rect", "drill": 0}],
        lcsc="C1<script>",
    )
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg


def test_generate_pin1_artifacts_from_real_pcb(tmp_path):
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text(PCB_WITH_POLARIZED, encoding="utf-8")
    result = generate_pin1_artifacts(
        DesignGraph(placements={"U1": Placement(ref="U1", x_mm=10, y_mm=10)}),
        pcb,
        polarized_bom(),
        tmp_path / "pin1",
        rotation_corrections={"U1": 90.0},
    )
    assert result["refs"] == ["U1"]
    svg_path = tmp_path / "pin1" / "pin1-U1.svg"
    assert svg_path.exists()
    svg = svg_path.read_text(encoding="utf-8")
    assert "#ff4444" in svg
    index = json.loads((tmp_path / "pin1" / "pin1-index.json").read_text(encoding="utf-8"))
    assert index["parts"][0]["rotation_correction_deg"] == 90.0
    assert index["parts"][0]["pad_count"] == 5
    md = (tmp_path / "pin1" / "pin1-check.md").read_text(encoding="utf-8")
    assert "review aid only" in md


def test_generate_pin1_skips_components_without_pads(tmp_path):
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text(PCB_WITH_POLARIZED, encoding="utf-8")
    bom = polarized_bom()
    bom[0].designators = ["U1", "U2"]  # U2 is not on the PCB
    result = generate_pin1_artifacts(DesignGraph(), pcb, bom, tmp_path / "pin1")
    assert result["refs"] == ["U1"]
    assert result["skipped"] == ["U2"]


# ---------------------------------------------------------------------------
# Order release package
# ---------------------------------------------------------------------------


def test_build_order_release_layout_and_manifest(tmp_path):
    report = evaluate_gate(GateReport(project=str(tmp_path), stock_ok=True))
    assert report.status == GateStatus.ready_for_signoff
    gerbers = tmp_path / "in" / "gerbers.zip"
    gerbers.parent.mkdir()
    gerbers.write_bytes(b"zip-bytes")
    bom = tmp_path / "in" / "bom.csv"
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")
    cpl = tmp_path / "in" / "cpl.csv"
    cpl.write_text("Designator,Mid X,Mid Y,Layer,Rotation\n", encoding="utf-8")

    result = build_order_release(
        tmp_path / "order",
        "v1",
        gerbers_zip=gerbers,
        bom_csv=bom,
        cpl_csv=cpl,
        gate_report=report,
        pcb_path=None,
        cli=None,
    )
    out = tmp_path / "order" / "v1"
    assert (out / "gerbers.zip").exists()
    assert (out / "BOM.csv").exists()
    assert (out / "CPL.csv").exists()
    assert (out / "gate-report.json").exists()
    assert (out / "gate-report.md").exists()
    assert (out / "gate-report.html").exists()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    names = {entry["path"] for entry in manifest["files"]}
    assert {"gerbers.zip", "BOM.csv", "CPL.csv", "gate-report.json", "gate-report.md", "gate-report.html"} <= names
    for entry in manifest["files"]:
        assert len(entry["sha256"]) == 64
    # previews/glb absent because no kicad-cli/pcb given — recorded, not faked
    assert any("not requested" in note for note in result["notes"])
    assert not (out / "board.glb").exists()


def test_render_gate_report_v2_sections_and_printable_html():
    source = PartSource(
        provider="fixture-test",
        fetched_at=datetime.now(timezone.utc),
        snapshot_date="2026-12-10",
        fixture=True,
    )
    part = Part(
        lcsc="C25804",
        stock=100,
        library_type=LibraryType.basic,
        price_tiers=[PriceTier(qty=1, usd=0.01)],
        source=source,
    )
    alt = Part(lcsc="C11702", stock=250, library_type=LibraryType.preferred, mpn="RC0603FR-0710KL", source=source)
    report = evaluate_gate(
        GateReport(
            project="demo",
            boards=5,
            margin=0.2,
            bom=[
                BomLine(
                    designators=["R1"],
                    value="10k ![tracking](https://invalid.example/pixel.png)",
                    footprint="0603",
                    lcsc="C25804",
                    qty=1,
                    part=part,
                    fit=FitResult(status=FitStatus.fitted),
                    alternatives=[alt],
                )
            ],
            routing=RoutingMetrics(vias=4, segments=20, track_length_mm=88.5, longest_net="NET", longest_net_length_mm=22.5, nets_on_both_layers=2),
            orientation_checks=[
                OrientationCheck(
                    designators=["U1"],
                    footprint="SOT-23-5",
                    correction_degrees=90,
                    correction_status="verified",
                    source="human",
                    visual_check_required=True,
                )
            ],
            stock_ok=True,
        )
    )
    md = render_gate_report_md(report)
    for heading in ("Ordering readiness", "Parts", "Orientation", "Layout metrics", "DFM", "Artifacts", "Sign-off"):
        assert f"## {heading}" in md
    assert "| designators | value | footprint | LCSC | type | required | stock | status | notes |" in md
    assert "2026-12-10 snapshot" in md
    assert "1 Basic, 0 Preferred, 0 Extended" in md
    assert "5 boards with 20% stock margin" in md
    assert "C11702" in md
    assert "90°" in md and "[U1](pin1/pin1-U1.svg)" in md
    assert "track length: 88.50 mm" in md
    assert "ready_for_signoff" in md
    assert "not evidence that a board was ordered" in md

    page = render_gate_report_html(report)
    assert "@page" in page and "Save as PDF" in page and "<h2>Ordering readiness</h2>" in page
    assert '<a href="pin1/pin1-U1.svg">U1</a>' in page
    assert "<table>" in page
    assert "<img" not in page and "invalid.example" not in page
    assert "tracking" in page
    assert "kicad-cli" not in page.lower()


def _write_valid_upload_set(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    zip_path = directory / "demo-gerbers.zip"
    names = [
        "demo-F_Cu.gtl",
        "demo-B_Cu.gbl",
        "demo-F_Mask.gts",
        "demo-B_Mask.gbs",
        "demo-F_Silkscreen.gto",
        "demo-B_Silkscreen.gbo",
        "demo-Edge_Cuts.gm1",
        "demo-F_Paste.gtp",
        "demo-B_Paste.gbp",
        "demo.drl",
    ]
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name in names:
            zf.writestr(name, "G04 fixture\n")
    (directory / "BOM.csv").write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")
    (directory / "CPL.csv").write_text("Designator,Mid X,Mid Y,Layer,Rotation\n", encoding="utf-8")
    return zip_path


def test_jlc_plot_layer_uses_filename_suffix_not_project_prefix():
    from pcbai_core.fab.release import jlc_plot_layer

    assert jlc_plot_layer("my_F_Cu_clone-B_Cu.gbl") == "B_Cu"
    assert jlc_plot_layer("my_F_Cu_clone-In2_Cu.gbr") == "In2_Cu"
    assert jlc_plot_layer("demo-Edge_Cuts.gm1") == "Edge_Cuts"


def test_validate_jlc_release_accepts_exact_upload_set(tmp_path):
    zip_path = _write_valid_upload_set(tmp_path / "release")
    result = validate_jlc_release(tmp_path / "release")
    assert result["ok"] is True
    zip_check = validate_jlc_gerber_zip(zip_path)
    assert zip_check["errors"] == []
    assert set(zip_check["layers"]) == {"F_Cu", "B_Cu", "F_Mask", "B_Mask", "F_Silkscreen", "B_Silkscreen", "Edge_Cuts", "F_Paste", "B_Paste"}
    assert zip_check["drill_files"] == ["demo.drl"]


def test_validate_jlc_release_rejects_duplicate_layer_plots(tmp_path):
    zip_path = _write_valid_upload_set(tmp_path / "release")
    with zipfile.ZipFile(zip_path, "a") as zf:
        zf.writestr("older-F_Cu.gtl", "G04 stale fixture\n")

    result = validate_jlc_gerber_zip(zip_path)

    assert result["ok"] is False
    assert any(error.startswith("duplicate Gerber plots for layer F_Cu:") and "older-F_Cu.gtl" in error for error in result["errors"])


def test_validate_jlc_release_caps_inner_layer_validation(tmp_path):
    zip_path = _write_valid_upload_set(tmp_path / "release")
    with zipfile.ZipFile(zip_path, "a") as zf:
        zf.writestr("demo-In999999999_Cu.gbr", "G04 fixture\n")

    result = validate_jlc_gerber_zip(zip_path)

    assert result["ok"] is False
    assert result["errors"] == ["inner copper layer numbers must not exceed 64"]


def test_validate_jlc_release_rejects_missing_layers_drill_and_strays(tmp_path):
    directory = tmp_path / "release"
    directory.mkdir()
    zip_path = directory / "demo-gerbers.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name in ["demo-F_Cu.gtl", "demo-B_Cu.gbl", "demo-F_Mask.gts", "demo-B_Mask.gbs", "demo-F_Silkscreen.gto", "demo-B_Silkscreen.gbo"]:
            zf.writestr(name, "G04 fixture\n")
        zf.writestr("gerbers/demo-F_Cu.gtl", "G04 nested\n")
        zf.writestr("demo-job.gbrjob", "{}")
    (directory / "BOM.csv").write_text("wrong\n", encoding="utf-8")
    (directory / "CPL.csv").write_text("Designator,Mid X,Mid Y,Layer,Rotation\n", encoding="utf-8")

    result = validate_jlc_release(zip_path)
    assert result["ok"] is False
    errors = "\n".join(str(item) for item in result["errors"])
    assert "Edge_Cuts" in errors
    assert "missing Excellon drill file" in errors
    assert "demo-job.gbrjob" in errors
    assert "not at zip root" in errors
    assert "BOM.csv header" in errors


# ---------------------------------------------------------------------------
# Sign-off invalidation on source file hashes
# ---------------------------------------------------------------------------


def test_signoff_invalidated_when_source_file_changes(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    sch = project / "proj.kicad_sch"
    sch.write_text("(kicad_sch (version 1))", encoding="utf-8")
    pcb = project / "proj.kicad_pcb"
    pcb.write_text("(kicad_pcb (version 1))", encoding="utf-8")

    report = evaluate_gate(GateReport(project=str(project), stock_ok=True))
    report_path = write_gate_report(report, tmp_path / "gate.json")
    apply_signoff(report_path, "human:test")
    assert validate_signoff(report_path)

    # Editing the schematic after signing must invalidate the sign-off.
    sch.write_text("(kicad_sch (version 2))", encoding="utf-8")
    assert not validate_signoff(report_path)


def test_stale_signed_gate_can_be_signed_again_after_artifact_change(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "proj.kicad_sch").write_text("(kicad_sch (version 1))", encoding="utf-8")
    (project / "proj.kicad_pcb").write_text("(kicad_pcb (version 1))", encoding="utf-8")
    bom = tmp_path / "bom.csv"
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")

    report = evaluate_gate(GateReport(project=str(project), stock_ok=True, artifacts={"bom_csv": str(bom)}))
    report_path = write_gate_report(report, tmp_path / "gate.json")
    apply_signoff(report_path, "human:test")
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\nchanged\n", encoding="utf-8")

    assert gate_status(report_path)["status"] == "ready_for_signoff"
    renewed = apply_signoff(report_path, "human:test")

    assert renewed.status == GateStatus.signed_off
    assert validate_signoff(report_path)


def test_gate_report_write_does_not_follow_predictable_temp_symlink(tmp_path):
    report = evaluate_gate(GateReport(project=str(tmp_path), stock_ok=True))
    out = tmp_path / "gate.json"
    victim = tmp_path / "victim.txt"
    victim.write_text("do not overwrite", encoding="utf-8")
    predictable = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    predictable.symlink_to(victim)

    write_gate_report(report, out)

    assert victim.read_text(encoding="utf-8") == "do not overwrite"
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "ready_for_signoff"


def test_rejected_stale_signoff_renewal_preserves_signoff_evidence(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    sch = project / "proj.kicad_sch"
    sch.write_text("(kicad_sch (version 1))", encoding="utf-8")
    (project / "proj.kicad_pcb").write_text("(kicad_pcb (version 1))", encoding="utf-8")

    from pcbai_core.fab.gate import _source_file_hashes

    report = evaluate_gate(
        GateReport(
            project=str(project),
            stock_ok=True,
            source_file_sha256=_source_file_hashes({"project": str(project)}),
        )
    )
    report_path = write_gate_report(report, tmp_path / "gate.json")
    apply_signoff(report_path, "human:test")
    signoff_path = report_path.with_suffix(".signoff.json")
    report_before = report_path.read_bytes()
    signoff_before = signoff_path.read_bytes()
    sch.write_text("(kicad_sch (version 2))", encoding="utf-8")

    with pytest.raises(ValueError, match="stale signoff cannot be renewed"):
        apply_signoff(report_path, "human:test")

    assert report_path.read_bytes() == report_before
    assert signoff_path.read_bytes() == signoff_before


def test_signoff_rejects_missing_fabrication_artifact(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "proj.kicad_sch").write_text("(kicad_sch (version 1))", encoding="utf-8")
    bom = tmp_path / "bom.csv"
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")

    report = evaluate_gate(GateReport(project=str(project), stock_ok=True, artifacts={"bom_csv": str(bom)}))
    report_path = write_gate_report(report, tmp_path / "gate.json")
    bom.unlink()

    with pytest.raises(ValueError, match="fabrication artifact is missing"):
        apply_signoff(report_path, "human:test")


def test_signoff_renewal_does_not_write_through_signoff_symlink(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "proj.kicad_sch").write_text("(kicad_sch (version 1))", encoding="utf-8")
    (project / "proj.kicad_pcb").write_text("(kicad_pcb (version 1))", encoding="utf-8")
    bom = tmp_path / "bom.csv"
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\n", encoding="utf-8")

    report = evaluate_gate(GateReport(project=str(project), stock_ok=True, artifacts={"bom_csv": str(bom)}))
    report_path = write_gate_report(report, tmp_path / "gate.json")
    apply_signoff(report_path, "human:test")
    signoff_path = report_path.with_suffix(".signoff.json")
    victim = tmp_path / "victim-signoff.txt"
    victim.write_text("do not overwrite", encoding="utf-8")
    signoff_path.unlink()
    signoff_path.symlink_to(victim)
    bom.write_text("Comment,Designator,Footprint,LCSC Part #\nchanged\n", encoding="utf-8")

    renewed = apply_signoff(report_path, "human:test")

    assert renewed.status == GateStatus.signed_off
    assert victim.read_text(encoding="utf-8") == "do not overwrite"
    assert not signoff_path.is_symlink()
    assert validate_signoff(report_path)


def test_signoff_rejects_source_files_edited_after_gate_run(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    sch = project / "proj.kicad_sch"
    pcb = project / "proj.kicad_pcb"
    sch.write_text("(kicad_sch (version 1))", encoding="utf-8")
    pcb.write_text("(kicad_pcb (version 1))", encoding="utf-8")
    from pcbai_core.fab.gate import _source_file_hashes

    report = evaluate_gate(
        GateReport(
            project=str(project),
            stock_ok=True,
            source_file_sha256=_source_file_hashes({"project": str(project)}),
        )
    )
    report_path = write_gate_report(report, tmp_path / "gate.json")
    sch.write_text("(kicad_sch (version 2))", encoding="utf-8")
    with pytest.raises(ValueError, match="rerun the gate"):
        apply_signoff(report_path, "human:test")


def test_signoff_valid_when_sources_unchanged(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "proj.kicad_sch").write_text("(kicad_sch (version 1))", encoding="utf-8")
    report = evaluate_gate(GateReport(project=str(project), stock_ok=True))
    report_path = write_gate_report(report, tmp_path / "gate.json")
    apply_signoff(report_path, "human:test")
    assert validate_signoff(report_path)

def test_generate_pin1_removes_stale_svg_cards(tmp_path):
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text("(kicad_pcb (version 20240108) (generator pcbai))", encoding="utf-8")
    bom = []
    out = tmp_path / "pin1"
    out.mkdir()
    stale = out / "pin1-OLD.svg"
    stale.write_text("stale", encoding="utf-8")

    generate_pin1_artifacts(DesignGraph(), pcb, bom, out)

    assert not stale.exists()



def test_default_snapshot_provider_bootstraps_first_run_and_uses_publish_date(tmp_path, monkeypatch):
    from pcbai_core.parts.snapshot import default_snapshot_provider

    cache = tmp_path / "cache"
    db = tmp_path / "snapshot.sqlite"
    make_snapshot_db(db, MIN_SNAPSHOT_ROWS)

    def fake_download(cache_root, variant="current-parts", **kwargs):
        write_provenance(
            cache_root,
            SnapshotSpec(url="https://snapshot.invalid/base", filename="snapshot.sqlite"),
            db,
            sha256_file(db),
            row_count=MIN_SNAPSHOT_ROWS,
            published_at="Wed, 03 Dec 2026 04:05:06 GMT",
        )
        return {"path": str(db)}

    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fake_download)
    with pytest.raises(ValueError, match="pcbai parts update"):
        default_snapshot_provider(cache, auto_download=False)

    provider = default_snapshot_provider(cache, auto_download=True)

    assert provider.name == "snapshot-sqlite"
    assert provider.snapshot_date == "2026-12-03"
    assert provider.db_path == db


def test_default_snapshot_provider_reuses_cached_provenance_without_download(tmp_path):
    from pcbai_core.parts.snapshot import default_snapshot_provider

    cache = tmp_path / "cache"
    db = tmp_path / "snapshot.sqlite"
    make_snapshot_db(db, MIN_SNAPSHOT_ROWS)
    write_provenance(
        cache,
        SnapshotSpec(url="https://snapshot.invalid/base", filename="snapshot.sqlite"),
        db,
        sha256_file(db),
        row_count=MIN_SNAPSHOT_ROWS,
        fetched_at="2026-12-01T10:00:00+00:00",
    )

    provider = default_snapshot_provider(cache, auto_download=False)

    assert provider.db_path == db
    assert provider.snapshot_date == "2026-12-01"


def test_rewrite_provenance_preserves_publish_date_for_same_snapshot(tmp_path):
    cache = tmp_path / "cache"
    db = tmp_path / "snapshot.sqlite"
    make_snapshot_db(db, MIN_SNAPSHOT_ROWS)
    digest = sha256_file(db)
    spec = SnapshotSpec(url="https://snapshot.invalid/base", filename="snapshot.sqlite")
    write_provenance(cache, spec, db, digest, row_count=MIN_SNAPSHOT_ROWS, published_at="Wed, 03 Dec 2026 04:05:06 GMT")

    write_provenance(cache, spec, db, digest, row_count=MIN_SNAPSHOT_ROWS)

    record = read_provenance(cache)
    assert record is not None
    assert record["published_at"] == "Wed, 03 Dec 2026 04:05:06 GMT"
    assert snapshot_age_days(cache) is not None


def test_default_snapshot_provider_replaces_empty_catalog_on_first_use(tmp_path, monkeypatch):
    from pcbai_core.parts.snapshot import default_snapshot_provider

    cache = tmp_path / "cache"
    empty_db = tmp_path / "empty.sqlite"
    make_snapshot_db(empty_db, 0)
    current_db = tmp_path / "current.sqlite"
    make_snapshot_db(current_db, MIN_SNAPSHOT_ROWS)
    write_provenance(
        cache,
        SnapshotSpec(url="https://snapshot.invalid/base", filename="empty-parts-fts5.db"),
        empty_db,
        sha256_file(empty_db),
        row_count=0,
    )
    calls = []

    def fake_download(cache_root, variant="current-parts", **kwargs):
        calls.append(variant)
        write_provenance(
            cache_root,
            SnapshotSpec(url="https://snapshot.invalid/base", filename="current-parts-fts5.db"),
            current_db,
            sha256_file(current_db),
            row_count=MIN_SNAPSHOT_ROWS,
        )
        return {"path": str(current_db)}

    monkeypatch.setattr("pcbai_core.parts.snapshot.download_bouni_snapshot", fake_download)

    with pytest.raises(ValueError, match="not usable as the default catalog"):
        default_snapshot_provider(cache, auto_download=False)
    provider = default_snapshot_provider(cache, auto_download=True)

    assert calls == ["current-parts"]
    assert provider.db_path == current_db
