"""Provider selection for CLI, MCP, API, and tests."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .fixture import FixturePartsProvider
from .jlc_api import JlcOpenApiClient
from .provider import PartsProvider
from .snapshot import SnapshotPartsProvider, default_snapshot_provider


class PartsProviderError(RuntimeError):
    pass


def _provider_path(project_path: Path, raw_path: Any) -> Path:
    path = Path(str(raw_path)).expanduser()
    if not path.is_absolute():
        path = project_path / path
    return path


def provider_from_project(project: Any, auto_download_snapshot: bool = False) -> PartsProvider:
    """Select the parts provider configured by a project's pcbai.yaml.

    Supported local-first providers are fixture/snapshot SQLite databases. The
    JLC Open API provider is selected only when its credentials are explicitly
    present in the environment; PCBai never scrapes supplier HTML.
    """
    config = project.pcbai_yaml.get("parts") or {}
    if not isinstance(config, dict):
        raise PartsProviderError("project pcbai.yaml parts section must be an object")
    provider_name = str(config.get("provider") or "snapshot")
    raw_path = (
        config.get("database")
        or config.get("db_path")
        or config.get("fixture_db")
        or config.get("snapshot_db")
    )

    if provider_name in {"fixture", "fixture-sqlite"}:
        if not raw_path:
            raise PartsProviderError(
                "the fixture parts provider requires parts.database (or db_path) in pcbai.yaml"
            )
        return FixturePartsProvider(_provider_path(project.path, raw_path))

    if provider_name in {"snapshot", "snapshot-sqlite"}:
        if not raw_path:
            try:
                return default_snapshot_provider(auto_download=auto_download_snapshot)
            except ValueError as exc:
                raise PartsProviderError(str(exc)) from exc
        return SnapshotPartsProvider(
            _provider_path(project.path, raw_path), config.get("snapshot_date")
        )

    if provider_name in {"jlc_api", "jlc-open-api"}:
        app_id = os.environ.get("JLC_OPEN_APP_ID") or os.environ.get("JLCPCB_APP_ID")
        access_key = os.environ.get("JLC_OPEN_ACCESS_KEY") or os.environ.get("JLCPCB_ACCESS_KEY")
        secret_key = os.environ.get("JLC_OPEN_SECRET_KEY") or os.environ.get("JLCPCB_SECRET_KEY")
        if not (app_id and access_key and secret_key):
            raise PartsProviderError(
                "JLC Open API credentials are not configured in the environment"
            )
        return JlcOpenApiClient(app_id=app_id, access_key=access_key, secret_key=secret_key)

    raise PartsProviderError(f"unsupported parts provider {provider_name!r}")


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
        "no explicit environment parts provider configured; project configuration or the default "
        "snapshot cache may still provide one"
    )
