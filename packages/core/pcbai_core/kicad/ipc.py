"""Detection for KiCad's IPC API adapter prerequisites.

PCBai v1 reads and writes KiCad files directly and uses ``kicad-cli`` as an
external process. The IPC API is detected so users know whether a future
adapter can run on their machine; it is not required for current workflows.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path
from typing import Any


def detect_ipc_adapter(kicad_cli: str | Path | None = None) -> dict[str, Any]:
    """Report KiCad IPC API server and official Python binding availability."""
    cli = str(kicad_cli) if kicad_cli else None
    api_server = False
    api_server_message = "kicad-cli not found"
    if cli:
        try:
            proc = subprocess.run(
                [cli, "--help"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            help_text = f"{proc.stdout}\n{proc.stderr}"
            api_server = "api-server" in help_text
            if not api_server:
                api_server_message = "kicad-cli does not advertise the api-server subcommand"
        except (OSError, subprocess.TimeoutExpired) as exc:
            api_server_message = str(exc)

    binding = importlib.util.find_spec("kipy") is not None
    socket = os.environ.get("KICAD_API_SOCKET")
    return {
        "available": bool(api_server and binding),
        "api_server": api_server,
        "api_server_message": None if api_server else api_server_message,
        "python_binding": binding,
        "python_binding_package": "kicad-python",
        "python_binding_module": "kipy",
        "socket_configured": bool(socket),
        "socket": socket,
        "used_by_pcbai": False,
    }
