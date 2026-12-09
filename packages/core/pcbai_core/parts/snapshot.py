"""Download and cache provider data snapshots."""

from __future__ import annotations

import hashlib
import json
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from pcbai_core.models import Part

# Documented real snapshot sources. Neither is scraped HTML: both are published
# release artifacts of open-source projects that build filtered sqlite databases
# from JLCPCB/LCSC data. Sizes are large (hundreds of MB); the files are never
# committed to this repository — `pcbai parts update` downloads them into the
# user cache and records provenance. Because upstream publish hashes are not
# stable across releases, integrity is enforced by recording the sha256 of what
# was actually downloaded; a spec may optionally pin a sha256 to reproduce an
# exact snapshot.
#
# Sources (last reviewed 2026-12-09):
#   - Bouni/kicad-jlcpcb-tools publishes a filtered "recently stocked" sqlite in
#     its GitHub releases, built by the db_build workflow:
#     https://github.com/Bouni/kicad-jlcpcb-tools/releases
#   - yaqwsx/jlcparts publishes a split cache.zip sqlite:
#     https://yaqwsx.github.io/jlcparts/ (note: upstream CI incidents have wiped
#     rows before; validate row counts after download).
JLCPCB_TOOLS_RELEASE_API = (
    "https://api.github.com/repos/Bouni/kicad-jlcpcb-tools/releases/latest"
)

# Minimum plausible row count for a usable snapshot. The Sept 2026 jlcparts CI
# incident wiped most rows; this guards against treating a broken snapshot as
# real supplier data.
MIN_SNAPSHOT_ROWS = 10_000


@dataclass(frozen=True)
class SnapshotSpec:
    url: str
    sha256: str | None = None
    filename: str = "parts_snapshot.sqlite"
    description: str = ""


class SnapshotCache:
    """Content-addressed-enough local cache for provider snapshots.

    Downloads are cached under ``cache_dir/<sha256-or-url-hash>/<filename>``.
    A checksum mismatch is never silently accepted.
    """

    def __init__(self, cache_dir: str | Path):
        self.cache_dir = Path(cache_dir)

    def _digest_url(self, url: str) -> str:
        return hashlib.sha256(url.encode()).hexdigest()[:16]

    def path_for(self, spec: SnapshotSpec) -> Path:
        key = spec.sha256 or self._digest_url(spec.url)
        return self.cache_dir / key / spec.filename

    def get(self, spec: SnapshotSpec, force: bool = False) -> Path:
        dest = self.path_for(spec)
        if dest.exists() and not force:
            self.verify(dest, spec.sha256)
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        with urllib.request.urlopen(spec.url, timeout=60) as response, tmp.open("wb") as out:
            shutil.copyfileobj(response, out)
        try:
            self.verify(tmp, spec.sha256)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        tmp.replace(dest)
        return dest

    @staticmethod
    def verify(path: Path, expected_sha256: str | None) -> str:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if expected_sha256 and digest.lower() != expected_sha256.lower():
            raise ValueError(
                f"snapshot checksum mismatch for {path}: got {digest}, expected {expected_sha256}"
            )
        return digest

    def write_manifest(self, specs: list[SnapshotSpec], output: str | Path) -> Path:
        rows = []
        for spec in specs:
            path = self.path_for(spec)
            rows.append(
                {
                    "url": spec.url,
                    "path": str(path),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
        out = Path(output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rows, indent=2, sort_keys=True), encoding="utf-8")
        return out


class SnapshotPartsProvider:
    """Parts provider backed by a downloaded SQLite snapshot.

    Snapshot results are not fixture rows: they are supplier data as captured
    at the snapshot date. They are still not live stock or pricing.
    """

    name = "snapshot-sqlite"

    def __init__(self, db_path: str | Path, snapshot_date: str | None = None):
        from .fixture import FixturePartsProvider

        self.db_path = Path(db_path)
        self.snapshot_date = snapshot_date
        self._fixture = FixturePartsProvider(self.db_path)

    def _convert(self, part: Part | None) -> Part | None:
        if part is None:
            return None
        part.source.provider = self.name
        part.source.fixture = False
        part.source.snapshot_date = self.snapshot_date
        return part

    def count_rows(self) -> int:
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        try:
            tables = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            ]
            if "parts" in tables:
                return int(conn.execute("SELECT count(*) FROM parts").fetchone()[0])
            # jlcparts/kicad-jlcpcb-tools schema uses a `components` table.
            if "components" in tables:
                return int(conn.execute("SELECT count(*) FROM components").fetchone()[0])
            return 0
        finally:
            conn.close()

    def validate_usable(self) -> None:
        rows = self.count_rows()
        if rows < MIN_SNAPSHOT_ROWS:
            raise ValueError(
                f"snapshot at {self.db_path} has only {rows} rows; upstream snapshots "
                "have been wiped by CI incidents before, so a small database is treated "
                "as broken rather than as real supplier data. Re-download the snapshot."
            )

    def get_part(self, lcsc: str) -> Part | None:
        return self._convert(self._fixture.get_part(lcsc))

    def search(
        self,
        query: str,
        limit: int = 10,
        package: str | None = None,
        part_class: str | None = None,
        in_stock: bool | None = None,
    ) -> list[Part]:
        converted = []
        for part in self._fixture.search(
            query, limit, package=package, part_class=part_class, in_stock=in_stock
        ):
            item = self._convert(part)
            if item is not None:
                converted.append(item)
        return converted


def default_cache_dir() -> Path:
    import os

    env = os.environ.get("PCBAI_CACHE_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".cache" / "pcbai"


def provenance_path(cache_dir: str | Path) -> Path:
    return Path(cache_dir) / "snapshot-provenance.json"


def write_provenance(
    cache_dir: str | Path, spec: SnapshotSpec, path: Path, sha256: str, row_count: int | None = None
) -> Path:
    """Record provenance for a downloaded snapshot next to the cache.

    The record is the integrity evidence for later sessions: source URL, fetch
    time, and the sha256 of what was actually downloaded. Nothing here invents
    upstream metadata.
    """
    from datetime import datetime, timezone

    record = {
        "url": spec.url,
        "filename": spec.filename,
        "description": spec.description,
        "path": str(path),
        "sha256": sha256,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "row_count": row_count,
        "note": (
            "supplier data as captured by the snapshot publisher at snapshot time; "
            "not live stock or pricing"
        ),
    }
    out = provenance_path(cache_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    return out


def read_provenance(cache_dir: str | Path) -> dict | None:
    path = provenance_path(cache_dir)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def snapshot_age_days(cache_dir: str | Path) -> float | None:
    """Age of the downloaded snapshot in days, or None when unknown."""
    from datetime import datetime, timezone

    record = read_provenance(cache_dir)
    if not record or not record.get("fetched_at"):
        return None
    try:
        fetched = datetime.fromisoformat(str(record["fetched_at"]).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - fetched).total_seconds() / 86400.0


def update_snapshot(
    spec: SnapshotSpec,
    cache_dir: str | Path | None = None,
    force: bool = False,
    validate_rows: bool = True,
) -> dict:
    """Download or refresh a parts snapshot and record integrity/provenance.

    This is the `pcbai parts update` flow: download into the user cache (never
    the repo), verify the pinned sha256 when one is configured, record the
    actual sha256 plus fetch time in the provenance file, and sanity-check row
    counts so a wiped upstream database is not mistaken for real supplier data.
    """
    cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
    cache = SnapshotCache(cache_dir)
    path = cache.get(spec, force=force)
    digest = SnapshotCache.verify(path, spec.sha256)
    row_count: int | None = None
    if validate_rows and path.suffix in {".sqlite", ".db", ".sqlite3"}:
        provider = SnapshotPartsProvider(path)
        row_count = provider.count_rows()
        provider.validate_usable()
    provenance = write_provenance(cache_dir, spec, path, digest, row_count)
    return {
        "path": str(path),
        "sha256": digest,
        "row_count": row_count,
        "provenance": str(provenance),
    }
