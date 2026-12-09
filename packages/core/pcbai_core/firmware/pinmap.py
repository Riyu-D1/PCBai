"""Firmware pinmap, pins.h, and BOARD.md generation."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pcbai_core.models import DesignGraph


def build_pinmap(graph: DesignGraph, mcu_ref: str = "U1") -> list[dict[str, str]]:
    rows = []
    for net_name in sorted(graph.nets):
        for pin in sorted(
            graph.nets[net_name].pins, key=lambda p: (p.component_ref, _pin_sort(p.number))
        ):
            if pin.component_ref == mcu_ref:
                rows.append(
                    {
                        "net": net_name,
                        "mcu_ref": pin.component_ref,
                        "pin": pin.number,
                        "pin_name": pin.name,
                    }
                )
    return rows


def write_pinmap_json(rows: list[dict[str, str]], output: str | Path) -> Path:
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2, sort_keys=True), encoding="utf-8")
    return out


def generate_pins_h(
    rows: list[dict[str, str]], output: str | Path, guard: str = "PCBAI_PINS_H"
) -> Path:
    lines = [
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "// Generated from PCBai pinmap. Verify against the schematic before use.",
    ]
    used: set[str] = set()
    for row in rows:
        name = _macro_name(row["net"])
        if name in used:
            continue
        used.add(name)
        pin = re.sub(r"\W+", "_", row["pin"].strip()).strip("_")
        lines.append(f"#define {name} {pin}")
    lines.extend(["", f"#endif /* {guard} */", ""])
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def generate_board_md(
    rows: list[dict[str, str]], output: str | Path, title: str = "Board pin map"
) -> Path:
    lines = [
        f"# {title}",
        "",
        "Generated draft. Verify every pin against the schematic before firmware or fabrication release.",
        "",
        "| Net | MCU pin | Pin name |",
        "|---|---:|---|",
    ]
    for row in rows:
        lines.append(f"| {row['net']} | {row['pin']} | {row.get('pin_name', '')} |")
    lines.append("")
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def write_firmware_docs(
    graph: DesignGraph, output_dir: str | Path, mcu_ref: str = "U1"
) -> dict[str, Path]:
    rows = build_pinmap(graph, mcu_ref)
    out = Path(output_dir)
    return {
        "pinmap": write_pinmap_json(rows, out / "pinmap.json"),
        "pins_h": generate_pins_h(rows, out / "pins.h"),
        "board_md": generate_board_md(rows, out / "BOARD.md"),
    }


def _macro_name(net: str) -> str:
    cleaned = re.sub(r"\W+", "_", net.upper()).strip("_") or "NET"
    if cleaned[0].isdigit():
        cleaned = "NET_" + cleaned
    return "PIN_" + cleaned


def _pin_sort(value: str) -> tuple[bool, int | str]:
    return (not value.isdigit(), int(value) if value.isdigit() else value)
