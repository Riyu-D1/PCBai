"""SQLite-backed fixture parts provider.

Fixture databases are intentionally small, reviewable provenance-bearing inputs.
Expected schema::

    CREATE TABLE parts (
      lcsc TEXT PRIMARY KEY, mpn TEXT, manufacturer TEXT, description TEXT,
      package TEXT, category TEXT, library_type TEXT, stock INTEGER,
      price_tiers_json TEXT, datasheet_url TEXT, pin_count INTEGER,
      fetched_at TEXT, source_url TEXT
    );

Builder note: create rows only from data whose provenance is recorded in
``source_url`` and ``fetched_at``. The provider marks every result as fixture
data so downstream reports cannot mistake it for live stock or pricing.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pcbai_core.models import LibraryType, Part, PartSource, PriceTier

from .provider import normalize_lcsc

_SCHEMA = """
CREATE TABLE IF NOT EXISTS parts (
  lcsc TEXT PRIMARY KEY,
  mpn TEXT NOT NULL DEFAULT '',
  manufacturer TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  package TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  library_type TEXT NOT NULL DEFAULT 'Unknown',
  stock INTEGER,
  price_tiers_json TEXT NOT NULL DEFAULT '[]',
  datasheet_url TEXT,
  pin_count INTEGER,
  fetched_at TEXT NOT NULL,
  source_url TEXT
)
"""


class FixturePartsProvider:
    name = "fixture-sqlite"

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"fixture parts database not found: {self.db_path}")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def get_part(self, lcsc: str) -> Part | None:
        code = normalize_lcsc(lcsc)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM parts WHERE upper(lcsc)=?", (code,)).fetchone()
        return row_to_part(row) if row else None

    def search(
        self,
        query: str,
        limit: int = 10,
        package: str | None = None,
        part_class: str | None = None,
        in_stock: bool | None = None,
    ) -> list[Part]:
        terms = [term.lower() for term in query.split() if term.strip()]
        haystack = "lower(coalesce(lcsc,'') || ' ' || coalesce(mpn,'') || ' ' || coalesce(manufacturer,'') || ' ' || coalesce(description,'') || ' ' || coalesce(package,'') || ' ' || coalesce(category,''))"
        clauses = [f"{haystack} LIKE ?" for _ in terms] or ["1=1"]
        params: list[Any] = [f"%{term}%" for term in terms]
        if package:
            clauses.append("lower(coalesce(package, '')) = lower(?)")
            params.append(package)
        if part_class:
            clauses.append("lower(coalesce(library_type, '')) = lower(?)")
            params.append(part_class)
        if in_stock is not None:
            clauses.append("stock IS NOT NULL AND stock > 0" if in_stock else "stock IS NOT NULL AND stock <= 0")
        where = " AND ".join(clauses)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM parts WHERE {where} ORDER BY lcsc LIMIT ?", (*params, limit)
            ).fetchall()
        return [row_to_part(row) for row in rows]


def initialize_fixture_db(path: str | Path, rows: list[dict[str, Any]]) -> None:
    """Create a fixture database; intended for tests and hand-audited fixtures."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(_SCHEMA)
        conn.executemany(
            """
            INSERT OR REPLACE INTO parts VALUES
            (:lcsc,:mpn,:manufacturer,:description,:package,:category,:library_type,:stock,
             :price_tiers_json,:datasheet_url,:pin_count,:fetched_at,:source_url)
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def row_to_part(row: sqlite3.Row) -> Part:
    fetched_raw = row["fetched_at"]
    try:
        fetched = datetime.fromisoformat(fetched_raw.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        fetched = datetime.now(timezone.utc)
    tiers = [PriceTier.model_validate(x) for x in json.loads(row["price_tiers_json"] or "[]")]
    try:
        libtype = LibraryType(row["library_type"] or "Unknown")
    except ValueError:
        libtype = LibraryType.unknown
    return Part(
        lcsc=row["lcsc"],
        mpn=row["mpn"] or "",
        manufacturer=row["manufacturer"] or "",
        description=row["description"] or "",
        package=row["package"] or "",
        category=row["category"] or "",
        library_type=libtype,
        stock=row["stock"],
        price_tiers=tiers,
        datasheet_url=row["datasheet_url"],
        pin_count=row["pin_count"],
        source=PartSource(
            provider="fixture-sqlite", fetched_at=fetched, url=row["source_url"], fixture=True
        ),
    )
