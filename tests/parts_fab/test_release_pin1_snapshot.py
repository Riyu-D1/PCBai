"""Tests for the snapshot update flow, pin-1 artifacts, and order release package."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pcbai_core.fab import (
    apply_signoff,
    evaluate_gate,
    generate_pin1_artifacts,
    validate_signoff,
    write_gate_report,
)
from pcbai_core.fab.pin1 import render_pin1_svg
from pcbai_core.fab.release import build_order_release, render_gate_report_md, sha256_file
from pcbai_core.models import (
    BomLine,
    DesignGraph,
    FitResult,
    FitStatus,
    GateReport,
    GateStatus,
    Part,
    PartSource,
    Placement,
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
    assert "pad/pin 1" in svg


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
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    names = {entry["path"] for entry in manifest["files"]}
    assert {"gerbers.zip", "BOM.csv", "CPL.csv", "gate-report.json", "gate-report.md"} <= names
    for entry in manifest["files"]:
        assert len(entry["sha256"]) == 64
    # previews/glb absent because no kicad-cli/pcb given — recorded, not faked
    assert any("not requested" in note for note in result["notes"])
    assert not (out / "board.glb").exists()


def test_render_gate_report_md_contains_fit_table():
    report = evaluate_gate(
        GateReport(
            project="demo",
            bom=[
                BomLine(
                    designators=["R1"],
                    value="10k",
                    footprint="0603",
                    lcsc="C25804",
                    qty=1,
                    part=Part(
                        lcsc="C25804",
                        stock=100,
                        source=PartSource(
                            provider="fixture-test",
                            fetched_at=datetime.now(timezone.utc),
                            fixture=True,
                        ),
                    ),
                    fit=FitResult(status=FitStatus.fitted),
                )
            ],
            stock_ok=True,
        )
    )
    md = render_gate_report_md(report)
    assert "| line | designators |" in md
    assert "C25804" in md
    assert "ready_for_signoff" in md
    assert "draft" in md.lower()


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
