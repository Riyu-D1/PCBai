"""Firmware pinmap, pins.h, and BOARD.md generation."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pcbai_core.models import DesignGraph


def infer_mcu_ref(graph: DesignGraph) -> str | None:
    """Infer a microcontroller reference only from explicit MCU part identity.

    A random U-reference is not evidence enough: ESD arrays, regulators, and
    other support ICs also use U prefixes. Returning ``None`` is safer than
    fabricating firmware pin assignments for the wrong component.
    """
    mcu_words = ("esp32", "esp8266", "stm32", "rp2040", "rp2350", "nrf52", "atmega", "samd", "mcu", "microcontroller")
    explicit = [
        ref
        for ref, comp in graph.components.items()
        if ref.upper().startswith("U")
        and any(word in f"{comp.value} {comp.lib_id}".lower() for word in mcu_words)
    ]
    if len(explicit) == 1:
        return explicit[0]
    if not explicit:
        return None
    counts: dict[str, int] = {}
    for net in graph.nets.values():
        for pin in net.pins:
            if pin.component_ref in explicit:
                counts[pin.component_ref] = counts.get(pin.component_ref, 0) + 1
    if counts:
        best = max(counts.values())
        winners = sorted(ref for ref, count in counts.items() if count == best)
        if len(winners) == 1:
            return winners[0]
    return None


def build_pinmap(graph: DesignGraph, mcu_ref: str | None = None) -> list[dict[str, str]]:
    mcu_ref = mcu_ref or infer_mcu_ref(graph)
    if mcu_ref is None:
        return []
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
    graph: DesignGraph, output_dir: str | Path, mcu_ref: str | None = None
) -> dict[str, Path]:
    resolved_ref = mcu_ref or infer_mcu_ref(graph)
    if resolved_ref is None:
        raise ValueError("no MCU could be inferred; pass an explicit mcu_ref instead of overwriting firmware files")
    if resolved_ref not in graph.components:
        raise ValueError(f"MCU reference {resolved_ref!r} is not present in the schematic")
    rows = build_pinmap(graph, resolved_ref)
    if not rows:
        raise ValueError(f"MCU reference {resolved_ref!r} has no connected pins in the design graph")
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
