"""Optional Freerouting integration.

Freerouting is never vendored or required by the test suite. Set
PCBAI_FREEROUTING to a local freerouting-cli executable to enable the real
integration test.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from pcbai_core.gen import generate
from pcbai_core.gen.freerouting import _final_unrouted_count
from pcbai_core.gen.pipeline import route_project

KICAD_CLI = shutil.which("kicad-cli")
REPO = Path(__file__).parents[2]


def test_freerouting_log_parser_reads_final_unrouted_count() -> None:
    assert _final_unrouted_count("final score: 1000.00 (0 unrouted and 5 violations)") == 0
    assert _final_unrouted_count("final score: 12.5 (7 unrouted and 1 violations)") == 7
    assert _final_unrouted_count("no score here") is None


@pytest.mark.skipif(not os.environ.get("PCBAI_FREEROUTING"), reason="PCBAI_FREEROUTING not set")
@pytest.mark.skipif(KICAD_CLI is None, reason="kicad-cli not installed")
def test_freerouting_routes_generated_fast_test_and_kicad_drc_accepts_it(tmp_path) -> None:
    spec_text = (REPO / "examples" / "fast-test" / "spec.yaml").read_text(encoding="utf-8")
    generated = generate(spec_text, tmp_path / "out", route=False)
    assert generated.ok, generated.errors

    result = route_project(tmp_path / "out", timeout_s=90, router="freerouting")
    assert result["ok"] is True, result
    assert result["router"] == "freerouting"
    assert result["unrouted_nets"] == []
    assert result["segments_and_vias"] > 0

    pcb = next((tmp_path / "out").glob("*.kicad_pcb"))
    report = tmp_path / "drc.json"
    proc = subprocess.run(
        [
            KICAD_CLI or "kicad-cli",
            "pcb",
            "drc",
            "--schematic-parity",
            "--severity-error",
            "--exit-code-violations",
            "--output",
            str(report),
            "--format",
            "json",
            str(pcb),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr + report.read_text(errors="replace")
    body = json.loads(report.read_text())
    assert body.get("violations", []) == []
    assert body.get("unconnected_items", []) == []
    assert body.get("schematic_parity", []) == []
