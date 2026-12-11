"""Runtime resource locations for source checkouts and desktop bundles."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_root() -> Path:
    """Return the root containing shared non-Python resources.

    Desktop shells set ``PCBAI_RESOURCE_ROOT`` to their unpacked resource
    directory. PyInstaller one-file builds can also carry immutable package
    data under ``sys._MEIPASS/resources``. A source checkout falls back to the
    repository root.
    """
    configured = os.environ.get("PCBAI_RESOURCE_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        bundled = Path(frozen) / "resources"
        if bundled.exists():
            return bundled
    return Path(__file__).resolve().parents[3]
