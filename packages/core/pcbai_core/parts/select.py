"""Provider selection for CLI, MCP, API, and tests."""

from __future__ import annotations

import os
from pathlib import Path

from .fixture import FixturePartsProvider
from .provider import PartsProvider
from .snapshot import SnapshotPartsProvider


class PartsProviderError(RuntimeError):
    pass


def provider_from_environment() -> PartsProvider:
    """Select a real configured provider without hiding its provenance.

    ``PCBAI_PARTS_FIXTURE`` is accepted for tests/demos and every result remains
    labelled fixture data. ``PCBAI_PARTS_SNAPSHOT`` selects a downloaded sqlite
    snapshot. No remote lookup is attempted implicitly.
    """
    fixture = os.environ.get("PCBAI_PARTS_FIXTURE")
    if fixture:
        return FixturePartsProvider(Path(fixture).expanduser())
    snapshot = os.environ.get("PCBAI_PARTS_SNAPSHOT")
    if snapshot:
        return SnapshotPartsProvider(Path(snapshot).expanduser())
    raise PartsProviderError(
        "no parts provider configured; set PCBAI_PARTS_SNAPSHOT to a downloaded sqlite snapshot "
        "or PCBAI_PARTS_FIXTURE for labelled fixture data"
    )
