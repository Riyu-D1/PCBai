"""Parts provider protocol and common helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from pcbai_core.models import Part


class PartsProvider(Protocol):
    """Lookup interface implemented by fixture, snapshot, and API providers."""

    name: str

    def get_part(self, lcsc: str) -> Part | None:
        """Return one part by LCSC code, or None when unknown."""

    def search(self, query: str, limit: int = 10) -> list[Part]:
        """Return provider results for a free-text query."""


def normalize_lcsc(value: str) -> str:
    value = value.strip().upper()
    if value and not value.startswith("C") and value.isdigit():
        return "C" + value
    return value


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
