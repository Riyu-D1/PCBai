"""Validate committed gallery examples with KiCad and structural quality checks."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "core"))

from pcbai_core.fab.gate import routing_metrics_for_board  # noqa: E402
from pcbai_core.gen import expand_spec, validate_spec  # noqa: E402
from pcbai_core.gen.schematic_quality import analyze_schematic  # noqa: E402
from pcbai_core.kicad.cli import KiCadCli  # noqa: E402

KICAD_CLI = str(KiCadCli.discover().executable)  # noqa: E402

GALLERY = [
    "esp32s3-usbc-breakout",
    "rp2040-usbc-breakout",
    "stm32g0-sensor-node",
    "lipo-3v3-power",
    "rs485-can-interface",
    "audio-opamp-preamp",
    "hbridge-motor-driver",
    "relay-io-board",
]


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def netlist_mismatches(example: Path, xml_path: Path) -> list[str]:
    spec_data = yaml.safe_load((example / "spec.yaml").read_text(encoding="utf-8"))
    spec, errors = validate_spec(spec_data)
    if errors or spec is None:
        return [f"spec invalid: {errors}"]
    design = expand_spec(spec)
    root = ET.parse(xml_path).getroot()
    pin_to_net: dict[tuple[str, str], str] = {}
    for net in root.findall(".//net"):
        for node in net.findall("node"):
            pin_to_net[(node.get("ref"), node.get("pin"))] = net.get("name", "").lstrip("/")
    mismatches: list[str] = []
    exported_to_design: dict[str, set[str]] = {}
    for net, pins in design.nets.items():
        actual: list[str] = []
        for pin in pins:
            if pin not in pin_to_net:
                mismatches.append(f"{net}: {pin[0]}.{pin[1]} missing")
                continue
            exported = pin_to_net[pin]
            actual.append(exported)
            exported_to_design.setdefault(exported, set()).add(net)
        if len(set(actual)) > 1:
            mismatches.append(f"{net}: split across exported nets {sorted(set(actual))}")
    for exported, design_nets in sorted(exported_to_design.items()):
        if len(design_nets) > 1:
            mismatches.append(f"exported net {exported} merges design nets {sorted(design_nets)}")
    return mismatches


def validate_one(name: str, work: Path) -> dict[str, object]:
    example = ROOT / "examples" / name
    sch = example / f"{name}.kicad_sch"
    pcb = example / f"{name}.kicad_pcb"
    errors: list[str] = []
    for path in (sch, pcb, example / "GENERATION_REPORT.md", example / "renders" / "top.png", example / "renders" / "bottom.png"):
        if not path.exists() or path.stat().st_size == 0:
            errors.append(f"missing {path.relative_to(example)}")
    if errors:
        return {"id": name, "ok": False, "errors": errors}

    reports = work / name
    reports.mkdir(parents=True, exist_ok=True)
    erc = reports / "erc.rpt"
    drc = reports / "drc.json"
    xml = reports / "netlist.xml"
    proc = run([KICAD_CLI, "sch", "erc", "--severity-all", "--exit-code-violations", "--output", str(erc), str(sch)], example)
    if proc.returncode != 0:
        errors.append(f"ERC failed: {(proc.stdout + proc.stderr).strip()}")
    proc = run([KICAD_CLI, "pcb", "drc", "--format", "json", "--severity-all", "--exit-code-violations", "--output", str(drc), str(pcb)], example)
    if proc.returncode != 0:
        errors.append(f"DRC failed: {(proc.stdout + proc.stderr).strip()}")
    proc = run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(xml), str(sch)], example)
    if proc.returncode != 0:
        errors.append(f"netlist export failed: {(proc.stdout + proc.stderr).strip()}")
    else:
        errors.extend(netlist_mismatches(example, xml))

    quality = analyze_schematic(sch)
    if quality.global_labels:
        errors.append(f"schematic uses {quality.global_labels} global labels")
    if quality.wires <= 0:
        errors.append("schematic contains no wires")
    overlap_errors = [error for error in quality.errors if error.startswith("symbols overlap:") and "#PWR" not in error and "#FLG" not in error]
    if overlap_errors:
        errors.extend(overlap_errors[:8])

    metrics = routing_metrics_for_board(pcb, drc if drc.exists() else None)
    if metrics.unrouted_items:
        errors.append(f"unrouted items reported: {metrics.unrouted_items}")
    if metrics.segments <= 0:
        errors.append("board has no routed copper segments")
    report_text = (example / "GENERATION_REPORT.md").read_text(encoding="utf-8")
    for required in ("## Quality metrics", "## Placement", "## Parts chosen", "## Human review required"):
        if required not in report_text:
            errors.append(f"generation report missing {required}")
    return {
        "id": name,
        "ok": not errors,
        "errors": errors,
        "metrics": {
            "segments": metrics.segments,
            "vias": metrics.vias,
            "track_length_mm": metrics.track_length_mm,
            "unrouted": metrics.unrouted_items,
        },
        "schematic": {"wires": quality.wires, "labels": quality.labels, "global_labels": quality.global_labels},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=Path("build/gallery-report.json"))
    parser.add_argument("--work", type=Path, default=Path("/tmp/pcbai-gallery-validation"))
    args = parser.parse_args()
    results = [validate_one(name, args.work) for name in GALLERY]
    payload = {"ok": all(bool(row["ok"]) for row in results), "validated": len(results), "results": results}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "validated": len(results)}))
    for row in results:
        print(row["id"], "ok" if row["ok"] else "FAIL", *row.get("errors", [])[:3])
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
