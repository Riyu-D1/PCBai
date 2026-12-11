"""Locate a Python interpreter that can import KiCad's external pcbnew module."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def pcbnew_python_executable() -> str:
    """Return the Python command used for GPL KiCad scripting subprocesses.

    A PyInstaller sidecar cannot reuse ``sys.executable`` for ``python -c``:
    that path is the API server executable, not a general Python interpreter.
    Desktop users can override detection with ``PCBAI_KICAD_PYTHON`` when
    their KiCad installation lays Python out differently.
    """
    configured = os.environ.get("PCBAI_KICAD_PYTHON")
    if configured:
        return configured
    if not getattr(sys, "frozen", False):
        return sys.executable

    candidates: list[str] = []
    if sys.platform == "darwin":
        candidates.extend([
            "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
            "python3",
        ])
    elif sys.platform == "win32":
        program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        kicad_root = Path(program_files) / "KiCad"
        if kicad_root.exists():
            candidates.extend(str(path) for path in sorted(kicad_root.glob("*/bin/python.exe"), reverse=True))
        candidates.append("python")
    else:
        candidates.extend(["python3", "python"])

    for candidate in candidates:
        if os.sep in candidate or (os.altsep and os.altsep in candidate):
            if Path(candidate).exists():
                return candidate
        elif shutil.which(candidate):
            resolved = shutil.which(candidate)
            if resolved:
                return resolved
    return candidates[-1] if candidates else "python3"
