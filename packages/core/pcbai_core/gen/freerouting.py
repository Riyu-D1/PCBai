"""Optional Freerouting autorouter integration.

Freerouting is GPL-licensed and is used only as an external executable. KiCad's
GPL-licensed pcbnew module is likewise invoked in separate Python processes to
export Specctra DSN and import the routed SES session file.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..models import RouterResult
from .kicad_python import pcbnew_python_executable


def find_freerouting() -> tuple[str | None, str]:
    configured = os.environ.get("PCBAI_FREEROUTING")
    candidates = []
    if configured:
        candidates.append(configured)
    for name in ("freerouting-cli", "freerouting"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if path.exists() and os.access(path, os.X_OK):
            return str(path), "ok"
        if path.suffix.lower() == ".jar" and path.exists():
            return str(path), "ok"
    return None, "freerouting executable not found on PATH; set PCBAI_FREEROUTING"


def _run_pcbnew_script(script: str, args: list[str], timeout_s: int) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [pcbnew_python_executable(), "-c", script, *args],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        return False, detail[-1] if detail else f"exit {proc.returncode}"
    return True, proc.stdout.strip()


def export_dsn(pcb_path: Path, dsn_path: Path) -> tuple[bool, str]:
    script = (
        "import sys, pcbnew; "
        "b=pcbnew.LoadBoard(sys.argv[1]); "
        "ok=pcbnew.ExportSpecctraDSN(b, sys.argv[2]); "
        "sys.exit(0 if ok else 2)"
    )
    return _run_pcbnew_script(script, [str(pcb_path), str(dsn_path)], 30)


def import_ses(pcb_path: Path, ses_path: Path) -> tuple[bool, str]:
    script = (
        "import sys, pcbnew\n"
        "b=pcbnew.LoadBoard(sys.argv[1])\n"
        "ok=pcbnew.ImportSpecctraSES(b, sys.argv[2])\n"
        "if not ok: sys.exit(3)\n"
        "pcbnew.SaveBoard(sys.argv[1], b)"
    )
    return _run_pcbnew_script(script, [str(pcb_path), str(ses_path)], 30)


def _final_unrouted_count(log_text: str) -> int | None:
    matches = re.findall(r"final score:\s*[0-9.]+\s*\((\d+) unrouted", log_text)
    if matches:
        return int(matches[-1])
    matches = re.findall(r"completed with score\s*[0-9.]+\s*\((\d+) unrouted", log_text)
    if matches:
        return int(matches[-1])
    return None


def run_freerouting(pcb_path: Path, net_names: list[str], timeout_s: int = 120, passes: int = 50) -> RouterResult:
    """Route a board file through external Freerouting, if installed.

    The input PCB is rewritten only after a SES file exists and KiCad
    successfully imports it. Failures before import leave the input board as
    its honest ratsnest/previous copper state; an imported partial result is
    reported as incomplete rather than silently treated as success.
    """
    executable, reason = find_freerouting()
    all_nets = sorted(net_names)
    if executable is None:
        return RouterResult(ok=False, router="freerouting", unrouted_nets=all_nets, message=f"router unavailable: {reason}")

    pcb_path = pcb_path.resolve()
    pro_path = pcb_path.with_suffix(".kicad_pro")
    with tempfile.TemporaryDirectory(prefix="pcbai-freerouting-") as td:
        temp = Path(td)
        dsn = temp / "board.dsn"
        ses = temp / "board.ses"
        ok, message = export_dsn(pcb_path, dsn)
        if not ok or not dsn.exists():
            return RouterResult(ok=False, router="freerouting", unrouted_nets=all_nets, message=f"Specctra DSN export failed: {message}")

        input_arg = str(dsn)
        # Freerouting 2.x can read KiCad project/board metadata for constraints
        # missing from DSN. Copy them to simple names so the documented '+'
        # input delimiter is unambiguous even for paths containing '+'.
        if pro_path.exists():
            pro_copy = temp / "board.kicad_pro"
            shutil.copyfile(pro_path, pro_copy)
            input_arg += f"+{pro_copy}"
        pcb_copy = temp / "board.kicad_pcb"
        shutil.copyfile(pcb_path, pcb_copy)
        input_arg += f"+{pcb_copy}"

        exe_path = Path(executable)
        if exe_path.suffix.lower() == ".jar":
            java = shutil.which("java")
            if java is None:
                return RouterResult(ok=False, router="freerouting", unrouted_nets=all_nets, message="router unavailable: java is required for a Freerouting jar")
            command = [java, "-jar", str(exe_path)]
        else:
            command = [str(exe_path)]
        command += [
            "-de", input_arg,
            "-do", str(ses),
            "-mp", str(passes),
            "-is", "prioritized",
            "--feature_flags.offline_mode=true",
        ]
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout_s, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return RouterResult(ok=False, router="freerouting", unrouted_nets=all_nets, message=f"Freerouting invocation failed: {exc}")
        log_text = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0 or not ses.exists():
            detail = log_text.strip().splitlines()[-1] if log_text.strip() else f"exit {proc.returncode}"
            return RouterResult(ok=False, router="freerouting", unrouted_nets=all_nets, message=f"Freerouting failed: {detail}")

        ok, message = import_ses(pcb_path, ses)
        if not ok:
            return RouterResult(ok=False, router="freerouting", unrouted_nets=all_nets, message=f"Specctra SES import failed: {message}")

        unrouted_count = _final_unrouted_count(log_text)
        complete = unrouted_count == 0
        if unrouted_count is None:
            message = "Freerouting completed and SES imported; unrouted count was not present in the log, so KiCad DRC must verify completeness"
            return RouterResult(ok=False, router="freerouting", unrouted_nets=all_nets, message=message)
        if complete:
            return RouterResult(ok=True, router="freerouting", routed_nets=all_nets, unrouted_nets=[], message="Freerouting completed with 0 unrouted items; verify with KiCad DRC")
        return RouterResult(
            ok=False,
            router="freerouting",
            unrouted_nets=all_nets,
            message=f"Freerouting finished with {unrouted_count} unrouted items; board left with imported partial routes",
        )
