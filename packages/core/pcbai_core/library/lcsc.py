"""Import LCSC symbols/footprints through the external easyeda2kicad CLI.

The converter is MIT-licensed upstream but is intentionally not vendored or
imported as Python code. PCBai invokes the executable as a separate process and
records only the generated file paths.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from ..kicad.sexpr import parse_file


def _symbol_names(path: Path) -> list[str]:
    try:
        parsed = parse_file(path)
    except Exception:
        return []
    root = parsed[0] if len(parsed) == 1 and isinstance(parsed[0], list) else parsed
    if not isinstance(root, list):
        return []
    names = []
    for node in root:
        if isinstance(node, list) and len(node) > 1 and node[0] == "symbol":
            names.append(str(node[1]))
    return names


def import_lcsc(lcsc: str, output_dir: str | Path, overwrite: bool = False, timeout_s: int = 120) -> dict[str, object]:
    """Import one LCSC part into a part-specific output directory.

    Returns real generated artifact paths. Network/converter failures raise an
    exception; callers must not pretend that an unavailable import succeeded.
    """
    code = lcsc.strip().upper()
    if not re.fullmatch(r"C\d+", code):
        raise ValueError(f"invalid LCSC part number {lcsc!r}; expected e.g. C25804")
    executable = shutil.which("easyeda2kicad")
    if executable is None:
        raise FileNotFoundError(
            "easyeda2kicad executable not found; install it separately with `python3 -m pip install --user easyeda2kicad`"
        )
    out = Path(output_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    output_base = code
    cmd = [
        executable,
        "--lcsc_id",
        code,
        "--full",
        "--output",
        f"{output_base}.kicad_sym",
    ]
    if overwrite:
        cmd.append("--overwrite")
    proc = subprocess.run(cmd, cwd=out, capture_output=True, text=True, timeout=timeout_s, check=False)
    log = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        raise RuntimeError(f"easyeda2kicad failed for {code}: {log[-800:]}")
    symbol_file = out / f"{output_base}.kicad_sym"
    footprint_dir = out / f"{output_base}.pretty"
    model_dir = out / f"{output_base}.3dshapes"
    footprints = sorted(footprint_dir.glob("*.kicad_mod")) if footprint_dir.exists() else []
    models = sorted(model_dir.glob("*")) if model_dir.exists() else []
    if not symbol_file.exists() or not footprints:
        raise RuntimeError(f"easyeda2kicad exited successfully but did not produce both symbol and footprint for {code}: {log[-800:]}")
    return {
        "lcsc": code,
        "output_dir": out,
        "symbol_file": symbol_file,
        "symbols": _symbol_names(symbol_file),
        "footprint_dir": footprint_dir,
        "footprints": footprints,
        "model_dir": model_dir if model_dir.exists() else None,
        "models": models,
        "converter": "easyeda2kicad",
        "log_tail": log[-1000:],
    }
