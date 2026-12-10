#!/usr/bin/env python3
"""Build a small labelled fixture SQLite database from committed SQL text."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("sql", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    args.database.parent.mkdir(parents=True, exist_ok=True)
    if args.database.exists():
        args.database.unlink()
    conn = sqlite3.connect(args.database)
    try:
        conn.executescript(args.sql.read_text(encoding="utf-8"))
        conn.commit()
        rows = conn.execute("select count(*) from parts").fetchone()[0]
    finally:
        conn.close()
    print(f"built {args.database} with {rows} fixture rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
