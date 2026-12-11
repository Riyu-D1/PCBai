"""Locate a Python interpreter that can import KiCad's external pcbnew module."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path


def _candidate_commands() -> list[str]:
    candidates: list[str] = []
    if not getattr(sys, "frozen", False):
        candidates.append(sys.executable)
    if sys.platform == "darwin":
        candidates.extend([
            "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
            "/usr/bin/python3",
            "python3",
        ])
    elif sys.platform == "win32":
        program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        kicad_root = Path(program_files) / "KiCad"
        if kicad_root.exists():
            candidates.extend(str(path) for path in sorted(kicad_root.glob("*/bin/python.exe"), reverse=True))
        candidates.append("python")
    else:
        candidates.extend(["/usr/bin/python3", "python3", "python"])
    return candidates


def _resolve_command(candidate: str) -> str | None:
    if os.sep in candidate or (os.altsep and os.altsep in candidate):
        return candidate if Path(candidate).exists() else None
    return shutil.which(candidate)


def _has_pcbnew(command: str) -> bool:
    try:
        return subprocess.run(
            [command, "-c", "import pcbnew"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
            check=False,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@lru_cache(maxsize=1)
def _detect_pcbnew_python() -> str | None:
    """Return the Python command used for GPL KiCad scripting subprocesses.

    A PyInstaller sidecar cannot reuse ``sys.executable`` for ``python -c``:
    that path is the API server executable, not a general Python interpreter.
    PATH may also put an unrelated custom Python first, so candidates are
    probed for the external ``pcbnew`` bindings before selection. Desktop users
    can override detection with ``PCBAI_KICAD_PYTHON`` when their KiCad
    installation lays Python out differently.
    """
    resolved: list[str] = []
    for candidate in _candidate_commands():
        command = _resolve_command(candidate)
        if command and command not in resolved:
            resolved.append(command)
    for command in resolved:
        if _has_pcbnew(command):
            return command
    return None


def _fallback_python() -> str:
    for candidate in _candidate_commands():
        command = _resolve_command(candidate)
        if command:
            return command
    return "python3"


def pcbnew_python_executable() -> str:
    configured = os.environ.get("PCBAI_KICAD_PYTHON")
    if configured:
        return configured
    return _detect_pcbnew_python() or _fallback_python()
