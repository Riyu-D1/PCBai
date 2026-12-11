"""Optional fabrication-helper integrations run as external executables."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pcbai_core.models import Project


class IntegrationError(RuntimeError):
    pass


def _executable(env_name: str, command: str) -> Path:
    configured = os.environ.get(env_name)
    candidates = [Path(configured)] if configured else []
    found = shutil.which(command)
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.exists() and os.access(candidate, os.X_OK):
            return candidate
    raise IntegrationError(
        f"{command} was not found. Install it separately or set {env_name}; PCBai does not bundle it."
    )


def _run(command: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise IntegrationError(f"{Path(command[0]).name} failed to start: {exc}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip()
        raise IntegrationError(f"{Path(command[0]).name} failed with exit {proc.returncode}: {detail}")
    return proc


def export_kikit_panel(
    project: Project,
    output: str | Path,
    rows: int = 2,
    cols: int = 2,
    executable: str | Path | None = None,
) -> dict[str, Any]:
    """Panelize a board with KiKit's documented grid/v-cut command."""
    if rows < 1 or cols < 1:
        raise IntegrationError("panel rows and columns must be positive")
    exe = Path(executable) if executable else _executable("PCBAI_KIKIT", "kikit")
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            str(exe),
            "panelize",
            "--layout",
            f"grid; rows: {rows}; cols: {cols};",
            "--tabs",
            "full",
            "--cuts",
            "vcuts",
            str(project.pcb_path),
            str(target),
        ]
    )
    files = sorted(path for path in target.parent.glob(target.stem + ".kicad_*") if path.is_file())
    return {"panel": target, "files": files, "rows": rows, "cols": cols, "tool": "kikit"}


def export_interactive_bom(
    project: Project,
    output_dir: str | Path,
    executable: str | Path | None = None,
) -> dict[str, Any]:
    """Generate a self-contained InteractiveHtmlBom page."""
    exe = Path(executable) if executable else _executable("PCBAI_INTERACTIVE_HTML_BOM", "generate_interactive_bom")
    target_dir = Path(output_dir).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pcbai-ibom-") as tmp:
        staging_dir = Path(tmp)
        _run(
            [
                str(exe),
                str(project.pcb_path),
                "--no-browser",
                "--dest-dir",
                str(staging_dir),
                "--name-format",
                "%f",
            ]
        )
        written = sorted(staging_dir.glob("*.html"))
        if len(written) != 1:
            raise IntegrationError(f"InteractiveHtmlBom exited successfully but wrote {len(written)} HTML files")
        sanitized_stem = re.sub(r'[?%*:|"<>]', "_", project.pcb_path.stem)
        expected = target_dir / f"{sanitized_stem}.html"
        shutil.move(str(written[0]), expected)
    return {"html": expected, "files": [expected], "tool": "InteractiveHtmlBom"}
