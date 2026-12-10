"""Wrapper around the external kicad-cli executable."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast


class KiCadError(RuntimeError):
    pass


def standard_kicad_cli_candidates(system: str) -> list[str]:
    """Return platform-native kicad-cli locations without probing the filesystem."""
    if system == "darwin":
        return ["/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"]
    if system.startswith("win"):
        return [r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"]
    return ["/usr/bin/kicad-cli"]


@dataclass(frozen=True)
class KiCadCli:
    executable: Path

    @classmethod
    def discover(cls) -> KiCadCli:
        candidates: list[Path] = []
        env = os.environ.get("PCBAI_KICAD_CLI")
        if env:
            candidates.append(Path(env))
        found = shutil.which("kicad-cli")
        if found:
            candidates.append(Path(found))
        candidates.extend(Path(path) for path in standard_kicad_cli_candidates(sys.platform))
        for candidate in candidates:
            if candidate.exists() and os.access(candidate, os.X_OK):
                return cls(candidate)
        raise KiCadError(
            "kicad-cli was not found. Install KiCad 10 or set PCBAI_KICAD_CLI."
        )

    def run(self, args: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            [str(self.executable), *args],
            cwd=str(cwd) if cwd else None,
            text=True,
            capture_output=True,
            check=False,
        )
        if check and proc.returncode != 0:
            raise KiCadError(
                f"kicad-cli {' '.join(args)} failed with exit {proc.returncode}: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        return proc

    def version(self) -> str:
        return self.run(["version"]).stdout.strip()

    def erc(self, schematic: Path, output: Path) -> subprocess.CompletedProcess[str]:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.unlink(missing_ok=True)
        return self.run(
            [
                "sch",
                "erc",
                "--format",
                "json",
                "--output",
                str(output),
                str(schematic),
            ],
            check=False,
        )

    def drc(self, pcb: Path, output: Path, schematic_parity: bool = False) -> subprocess.CompletedProcess[str]:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.unlink(missing_ok=True)
        args = [
            "pcb",
            "drc",
            "--format",
            "json",
            "--output",
            str(output),
        ]
        if schematic_parity:
            args.append("--schematic-parity")
        args.append(str(pcb))
        return self.run(args, check=False)

    def export_netlist(self, schematic: Path, output: Path) -> subprocess.CompletedProcess[str]:
        return self.run(
            ["sch", "export", "netlist", "--format", "kicadsexpr", "--output", str(output), str(schematic)],
            check=True,
        )

    def export_pos(self, pcb: Path, output: Path) -> subprocess.CompletedProcess[str]:
        return self.run(
            [
                "pcb",
                "export",
                "pos",
                "--format",
                "csv",
                "--units",
                "mm",
                "--side",
                "both",
                "--output",
                str(output),
                str(pcb),
            ],
            check=True,
        )

    def export_gerbers(self, pcb: Path, output_dir: Path) -> subprocess.CompletedProcess[str]:
        output_dir.mkdir(parents=True, exist_ok=True)
        return self.run(["pcb", "export", "gerbers", "--output", str(output_dir), str(pcb)], check=True)

    def export_drill(self, pcb: Path, output_dir: Path) -> subprocess.CompletedProcess[str]:
        output_dir.mkdir(parents=True, exist_ok=True)
        return self.run(["pcb", "export", "drill", "--output", str(output_dir), str(pcb)], check=True)

    def export_glb(self, pcb: Path, output: Path) -> subprocess.CompletedProcess[str]:
        return self.run(
            [
                "pcb",
                "export",
                "glb",
                "--subst-models",
                "--include-tracks",
                "--include-zones",
                "--output",
                str(output),
                str(pcb),
            ],
            check=True,
        )

    def render(self, pcb: Path, output: Path, side: str = "top", width: int = 1600) -> subprocess.CompletedProcess[str]:
        args = ["pcb", "render", "--width", str(width), "--output", str(output)]
        if side == "bottom":
            args.extend(["--side", "bottom"])
        args.append(str(pcb))
        return self.run(args, check=True)

    def export_svg(self, pcb: Path, output: Path, layers: list[str] | None = None) -> subprocess.CompletedProcess[str]:
        args = ["pcb", "export", "svg", "--output", str(output)]
        if layers:
            args.extend(["--layers", ",".join(layers)])
        args.append(str(pcb))
        return self.run(args, check=True)


def read_json_report(path: Path) -> dict[str, Any]:
    try:
        return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        raise KiCadError(f"kicad-cli wrote invalid JSON report {path}: {exc}") from exc
