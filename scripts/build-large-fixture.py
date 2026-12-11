#!/usr/bin/env python3
"""Build a deterministic synthetic 4-layer, 500+ component KiCad fixture.

This is a responsiveness benchmark fixture only. It is not a hardware design,
not a meaningful routed circuit, and not evidence of manufacturability.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

FOOTPRINTS = [
    ("R", "10k", "Resistor_SMD.pretty", "R_0603_1608Metric"),
    ("C", "100nF", "Capacitor_SMD.pretty", "C_0603_1608Metric"),
    ("D", "LED", "LED_SMD.pretty", "LED_0603_1608Metric"),
    ("U", "SOIC-8", "Package_SO.pretty", "SOIC-8_3.9x4.9mm_P1.27mm"),
]


def footprint_root() -> Path:
    candidates = [
        *(
            Path(value)
            for key in ("KICAD10_FOOTPRINT_DIR", "KICAD9_FOOTPRINT_DIR", "KICAD8_FOOTPRINT_DIR")
            if (value := os.environ.get(key))
        ),
        Path("/usr/share/kicad/footprints"),
        Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"),
        Path("C:/Program Files/KiCad/10.0/share/kicad/footprints"),
        Path("C:/Program Files/KiCad/9.0/share/kicad/footprints"),
        Path("C:/Program Files/KiCad/8.0/share/kicad/footprints"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise SystemExit(
        "KiCad footprint libraries were not found; install KiCad 8-10 or set KICAD10_FOOTPRINT_DIR"
    )


def create_scaffold(out: Path) -> tuple[Path, str]:
    """Create project files with the quickstart Python, then locate KiCad Python."""
    sys.path.insert(0, str(REPO_ROOT / "packages" / "core"))
    from pcbai_core.gen.kicad_python import pcbnew_python_executable
    from pcbai_core.kicad.project import init_project, write_pcbai_yaml

    out.mkdir(parents=True, exist_ok=True)
    project = init_project(out, name="perf500", overwrite=True)
    metadata = dict(project.pcbai_yaml)
    metadata["intent"] = "synthetic desktop responsiveness benchmark fixture; not a hardware design"
    metadata["fab"] = {**dict(metadata.get("fab") or {}), "layers": 4}
    write_pcbai_yaml(project.path, metadata)

    pcb_text = project.pcb_path.read_text(encoding="utf-8")
    needle = '\t\t(2 "B.Cu" signal)\n'
    inner = '\t\t(4 "In1.Cu" power)\n\t\t(6 "In2.Cu" power)\n'
    if needle not in pcb_text:
        raise SystemExit("blank PCB layer template did not contain the expected B.Cu declaration")
    pcb_text = pcb_text.replace(needle, inner + needle, 1).replace(
        "(end 50 50)", "(end 230 190)", 1
    )
    project.pcb_path.write_text(pcb_text, encoding="utf-8")
    return project.pcb_path, pcbnew_python_executable()


def populate_fixture(out: Path, count: int) -> dict[str, object]:
    """Populate the scaffold using only stdlib plus KiCad's pcbnew module."""
    try:
        import pcbnew
    except ImportError as exc:
        raise SystemExit(
            "KiCad pcbnew Python bindings are required to build the large fixture"
        ) from exc

    pcb_path = out / "perf500.kicad_pcb"
    footprint_libraries = footprint_root()
    board = pcbnew.LoadBoard(str(pcb_path))
    for existing in list(board.GetFootprints()):
        board.Remove(existing)
    for existing in list(board.GetTracks()):
        board.Remove(existing)
    columns = 25
    for index in range(count):
        prefix, value, library, footprint_name = FOOTPRINTS[index % len(FOOTPRINTS)]
        fp = pcbnew.FootprintLoad(str(footprint_libraries / library), footprint_name)
        number = index // len(FOOTPRINTS) + 1
        fp.SetReference(f"{prefix}{number}")
        fp.SetValue(value)
        x = 10.0 + (index % columns) * 8.5
        y = 10.0 + (index // columns) * 8.0
        fp.SetPosition(pcbnew.VECTOR2I_MM(round(x, 3), round(y, 3)))
        board.Add(fp)

    copper_layer_ids = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
    for index in range(count * 2):
        component_index = index // 2
        x = 10.0 + (component_index % columns) * 8.5
        y = 10.0 + (component_index // columns) * 8.0
        track = pcbnew.PCB_TRACK(board)
        if index % 2 == 0:
            start = pcbnew.VECTOR2I_MM(round(x - 2.5, 3), round(y + 2.8, 3))
            end = pcbnew.VECTOR2I_MM(round(x + 2.5, 3), round(y + 2.8, 3))
        else:
            start = pcbnew.VECTOR2I_MM(round(x + 3.5, 3), round(y - 2.5, 3))
            end = pcbnew.VECTOR2I_MM(round(x + 3.5, 3), round(y + 2.5, 3))
        track.SetStart(start)
        track.SetEnd(end)
        track.SetWidth(pcbnew.FromMM(0.15))
        track.SetLayer(copper_layer_ids[index % len(copper_layer_ids)])
        board.Add(track)
    if not pcbnew.SaveBoard(str(pcb_path), board):
        raise SystemExit(f"pcbnew failed to save {pcb_path}")

    check = pcbnew.LoadBoard(str(pcb_path))
    footprints = len(list(check.GetFootprints()))
    tracks = len(list(check.GetTracks()))
    copper_layers = int(check.GetCopperLayerCount())
    if footprints != count or tracks != count * 2 or copper_layers != 4:
        raise SystemExit(
            f"fixture verification failed: {footprints} footprints, {tracks} tracks, {copper_layers} copper layers"
        )
    return {
        "components": footprints,
        "copper_layers": copper_layers,
        "tracks": tracks,
        "board_bytes": pcb_path.stat().st_size,
    }


def build_fixture(out: Path, count: int) -> dict[str, object]:
    started = time.perf_counter()
    pcb_path, kicad_python = create_scaffold(out)
    command = [
        kicad_python,
        str(Path(__file__).resolve()),
        "--populate",
        str(out),
        str(count),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=300, check=False)
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"pcbnew fixture population timed out using {kicad_python}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        message = detail[-1] if detail else "no output"
        raise SystemExit(f"pcbnew fixture population failed using {kicad_python}: {message}")
    payload = None
    for line in reversed(result.stdout.strip().splitlines()):
        try:
            payload = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    if not isinstance(payload, dict):
        raise SystemExit(f"pcbnew fixture population returned no JSON summary using {kicad_python}")
    return {
        "project": str(out),
        "board": str(pcb_path),
        **payload,
        "fixture_build_ms": round((time.perf_counter() - started) * 1000),
    }


def main() -> None:
    if len(sys.argv) >= 4 and sys.argv[1] == "--populate":
        print(json.dumps(populate_fixture(Path(sys.argv[2]).resolve(), int(sys.argv[3]))))
        return

    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--components", type=int, default=520)
    args = parser.parse_args()
    print(json.dumps(build_fixture(args.out.resolve(), args.components), indent=2))


if __name__ == "__main__":
    main()
