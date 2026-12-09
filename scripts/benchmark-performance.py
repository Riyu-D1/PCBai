#!/usr/bin/env python3
"""Generate a synthetic 500-component board and measure parse/render time.

This is a benchmark utility, not a unit test. It writes only under a temporary
output directory and prints machine-readable JSON so docs can quote exact runs.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

import yaml
from pcbai_core.gen.pipeline import generate
from pcbai_core.graph.build import build_design_graph
from pcbai_core.kicad.cli import KiCadCli
from pcbai_core.kicad.project import open_project


def perf_spec(board_name: str, led_count: int) -> dict:
    return {
        "spec_version": 1,
        "board": {"name": board_name, "size_mm": [200, 200], "layers": 2, "shape": "rect"},
        "power": {
            "input": "usbc_5v",
            "rails": [{"name": "3V3", "v": 3.3, "i_max_a": 0.2, "source": "ldo"}],
        },
        "blocks": [
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "ldo_3v3", "id": "reg"},
            *[
                {"type": "led_indicator", "id": f"led{i}", "params": {"color": "red", "r_ohms": "1k"}}
                for i in range(led_count)
            ],
        ],
        "connections": [{"from": "usb.VBUS", "to": "reg.VIN"}],
        "constraints": {"fab": "jlcpcb", "prefer_basic_parts": True},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--led-count", type=int, default=250)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="pcbai-perf-") as tmp:
        root = Path(args.out) if args.out else Path(tmp)
        board_name = "perf500"
        spec = yaml.safe_dump(perf_spec(board_name, args.led_count), sort_keys=False)
        started = time.perf_counter()
        result = generate(spec, root / board_name, route=False, overwrite=True)
        generation_s = time.perf_counter() - started
        if not result.ok:
            raise SystemExit("generation failed: " + "; ".join(result.errors))
        project = open_project(root / board_name)

        parse_times: list[float] = []
        graph = None
        for _ in range(args.runs):
            started = time.perf_counter()
            graph = build_design_graph(project)
            parse_times.append(time.perf_counter() - started)
        assert graph is not None

        png = root / "perf500.png"
        started = time.perf_counter()
        proc = subprocess.run(
            [
                str(KiCadCli.discover().executable),
                "pcb",
                "render",
                str(project.pcb_path),
                "--output",
                str(png),
                "--width",
                "1200",
                "--height",
                "800",
                "--side",
                "top",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        render_s = time.perf_counter() - started
        if proc.returncode != 0 or not png.exists():
            raise SystemExit("render failed: " + (proc.stderr.strip() or proc.stdout.strip()))

        print(
            json.dumps(
                {
                    "board": str(project.pcb_path),
                    "components": len(graph.components),
                    "nets": len(graph.nets),
                    "placements": len(graph.placements),
                    "generation_s": round(generation_s, 3),
                    "parse_times_s": [round(item, 3) for item in parse_times],
                    "parse_median_s": round(statistics.median(parse_times), 3),
                    "render_s": round(render_s, 3),
                    "render_png_bytes": png.stat().st_size,
                },
                indent=2,
                sort_keys=True,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
