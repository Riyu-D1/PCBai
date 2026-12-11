"""Download and cache provider data snapshots."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

from pcbai_core.models import LibraryType, Part, PartSource, PriceTier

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


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
        digest = sha256_file(path)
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
                    "sha256": sha256_file(path),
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
        self._conn: sqlite3.Connection | None = None
        self._conn_lock = threading.Lock()
        if self.db_path.exists():
            self._connection()

    def _convert(self, part: Part | None) -> Part | None:
        if part is None:
            return None
        part.source.provider = self.name
        part.source.fixture = False
        part.source.snapshot_date = self.snapshot_date
        return part

    def count_rows(self) -> int:
        conn = self._connection()
        with self._conn_lock:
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

    def validate_usable(self, min_rows: int = MIN_SNAPSHOT_ROWS) -> None:
        rows = self.count_rows()
        if rows < min_rows:
            raise ValueError(
                f"snapshot at {self.db_path} has only {rows} rows (minimum {min_rows}); upstream snapshots "
                "have been wiped by CI incidents before, so a small database is treated "
                "as broken rather than as real supplier data. Re-download the snapshot."
            )

    def _connection(self) -> sqlite3.Connection:
        """One provider connection pins the database inode for consistent gate reads."""
        if self._conn is None:
            with self._conn_lock:
                if self._conn is None:
                    conn = sqlite3.connect(self.db_path, check_same_thread=False)
                    conn.row_factory = sqlite3.Row
                    self._conn = conn
        return self._conn

    def close(self) -> None:
        with self._conn_lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _columns(self, table: str) -> set[str]:
        conn = self._connection()
        with self._conn_lock:
            return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}

    def _uses_bouni_schema(self) -> bool:
        try:
            columns = self._columns("parts")
        except Exception:
            return False
        return {"LCSC Part", "MFR.Part", "Library Type", "Price", "Stock"}.issubset(columns)

    def _snapshot_timestamp(self, conn: sqlite3.Connection) -> datetime:
        for query in ("SELECT last_update FROM meta ORDER BY rowid DESC LIMIT 1", "SELECT date FROM meta ORDER BY rowid DESC LIMIT 1"):
            try:
                row = conn.execute(query).fetchone()
            except Exception:
                continue
            if row and row[0]:
                try:
                    value = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
                    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
                except ValueError:
                    pass
        if self.snapshot_date:
            try:
                value = datetime.fromisoformat(str(self.snapshot_date).replace("Z", "+00:00"))
                return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        return datetime.fromtimestamp(self.db_path.stat().st_mtime, tz=timezone.utc)

    def _bouni_row_to_part(self, row: sqlite3.Row, fetched_at: datetime) -> Part:
        def val(name: str) -> Any:
            try:
                return row[name]
            except (KeyError, IndexError):
                return None

        tiers = []
        for entry in str(val("Price") or "").split(","):
            try:
                qty_range, usd = entry.split(":", 1)
                qty = int(qty_range.split("-", 1)[0])
                tiers.append(PriceTier(qty=qty, usd=float(usd)))
            except (TypeError, ValueError):
                continue
        raw_type = str(val("Library Type") or "Unknown")
        try:
            library_type = LibraryType(raw_type)
        except ValueError:
            library_type = LibraryType.unknown
        stock_raw = val("Stock")
        try:
            stock = int(stock_raw) if stock_raw not in (None, "") else None
        except (TypeError, ValueError):
            stock = None
        return Part(
            lcsc=str(val("LCSC Part") or ""),
            mpn=str(val("MFR.Part") or ""),
            manufacturer=str(val("Manufacturer") or ""),
            description=str(val("Description") or ""),
            package=str(val("Package") or ""),
            category=str(val("Second Category") or val("First Category") or ""),
            library_type=library_type,
            stock=stock,
            price_tiers=tiers,
            datasheet_url=val("Datasheet") or None,
            pin_count=None,
            source=PartSource(
                provider=self.name,
                fetched_at=fetched_at,
                snapshot_date=self.snapshot_date,
                fixture=False,
            ),
        )

    def _get_bouni_part(self, lcsc: str) -> Part | None:
        from .provider import normalize_lcsc

        conn = self._connection()
        with self._conn_lock:
            row = conn.execute(
                'SELECT * FROM parts WHERE "LCSC Part" MATCH ?', (normalize_lcsc(lcsc),)
            ).fetchone()
            fetched = self._snapshot_timestamp(conn)
        return self._bouni_row_to_part(row, fetched) if row else None

    def _search_bouni(
        self,
        query: str,
        limit: int,
        package: str | None,
        part_class: str | None,
        in_stock: bool | None,
    ) -> list[Part]:
        terms = [term.lower() for term in query.split() if term.strip()]
        haystack = (
            "lower(coalesce(\"LCSC Part\", '') || ' ' || coalesce(\"MFR.Part\", '') || ' ' || "
            "coalesce(\"Manufacturer\", '') || ' ' || coalesce(\"Description\", '') || ' ' || "
            "coalesce(\"Package\", '') || ' ' || coalesce(\"First Category\", '') || ' ' || coalesce(\"Second Category\", ''))"
        )
        clauses = [f"{haystack} LIKE ?" for _ in terms] or ["1=1"]
        params: list[object] = [f"%{term}%" for term in terms]
        if package:
            clauses.append("lower(coalesce(\"Package\", '')) = lower(?)")
            params.append(package)
        if part_class:
            clauses.append("lower(coalesce(\"Library Type\", '')) = lower(?)")
            params.append(part_class)
        if in_stock is not None:
            clauses.append('CAST(coalesce("Stock", 0) AS INTEGER) > 0' if in_stock else '"Stock" IS NOT NULL AND CAST("Stock" AS INTEGER) <= 0')
        where = " AND ".join(clauses)
        conn = self._connection()
        with self._conn_lock:
            rows = conn.execute(
                f'SELECT * FROM parts WHERE {where} ORDER BY "LCSC Part" LIMIT ?', (*params, limit)
            ).fetchall()
            fetched = self._snapshot_timestamp(conn)
        return [self._bouni_row_to_part(row, fetched) for row in rows]

    def get_part(self, lcsc: str) -> Part | None:
        if self._uses_bouni_schema():
            return self._get_bouni_part(lcsc)
        return self._convert(self._fixture.get_part(lcsc))

    def search(
        self,
        query: str,
        limit: int = 10,
        package: str | None = None,
        part_class: str | None = None,
        in_stock: bool | None = None,
    ) -> list[Part]:
        if self._uses_bouni_schema():
            return self._search_bouni(query, limit, package, part_class, in_stock)
        converted = []
        for part in self._fixture.search(
            query, limit, package=package, part_class=part_class, in_stock=in_stock
        ):
            item = self._convert(part)
            if item is not None:
                converted.append(item)
        return converted


BOUNI_SNAPSHOT_BASE_URL = "https://z2amiller.github.io/kicad-jlcpcb-tools"
BOUNI_SNAPSHOT_VARIANTS = {
    "current-parts": ("chunk_num_current_parts_fts5.txt", "current-parts-fts5.db.zip", "current-parts-fts5.db"),
    "all-parts": ("chunk_num_fts5.txt", "parts-fts5.db.zip", "parts-fts5.db"),
    "basic-preferred": ("chunk_num_basic_parts_fts5.txt", "basic-parts-fts5.db.zip", "basic-parts-fts5.db"),
    "empty": ("chunk_num_empty_parts_fts5.txt", "empty-parts-fts5.db.zip", "empty-parts-fts5.db"),
}
BOUNI_VARIANT_MIN_ROWS = {"current-parts": MIN_SNAPSHOT_ROWS, "all-parts": MIN_SNAPSHOT_ROWS, "basic-preferred": 1_000, "empty": 0}
DEFAULT_BOUNI_VARIANT = "current-parts"


def _download_to_file(url: str, dest: Path) -> str | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as out:
        shutil.copyfileobj(response, out)
        last_modified_value = response.headers.get("Last-Modified")
        last_modified = str(last_modified_value) if last_modified_value else None
    tmp.replace(dest)
    return last_modified


def combine_split_zip_chunks(chunk_paths: list[Path], output_zip: Path) -> Path:
    """Concatenate byte-split zip chunks into one seekable archive."""
    if not chunk_paths:
        raise ValueError("no split archive chunks were provided")
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_zip.with_suffix(output_zip.suffix + ".tmp")
    with tmp.open("wb") as out:
        for path in chunk_paths:
            with path.open("rb") as chunk:
                shutil.copyfileobj(chunk, out)
    tmp.replace(output_zip)
    return output_zip


def extract_single_file_zip(zip_path: Path, output: Path) -> Path:
    """Extract the single database member from a snapshot zip atomically."""
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(output.suffix + ".tmp")
    with zipfile.ZipFile(zip_path) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        if len(names) != 1:
            raise ValueError(f"snapshot archive {zip_path} contains {len(names)} files, expected exactly one")
        with archive.open(names[0]) as source, tmp.open("wb") as dest:
            shutil.copyfileobj(source, dest)
    tmp.replace(output)
    return output


def _existing_fetch_time(cache_root: Path, path: Path, sha256: str) -> str | None:
    record = read_provenance(cache_root)
    if not record:
        return None
    if record.get("path") == str(path) and record.get("sha256") == sha256:
        value = record.get("fetched_at")
        return str(value) if value else None
    return None


def download_bouni_snapshot(
    cache_dir: str | Path | None = None,
    force: bool = False,
    sha256: str | None = None,
    validate_rows: bool = True,
    base_url: str = BOUNI_SNAPSHOT_BASE_URL,
    variant: str = DEFAULT_BOUNI_VARIANT,
) -> dict[str, Any]:
    """Download and reassemble the published Bouni kicad-jlcpcb-tools snapshot.

    This fetches published static file artifacts, never supplier HTML. The
    upstream project does not publish a stable checksum for its moving daily
    snapshot, so PCBai records the hash of the exact bytes it downloaded and
    verifies a caller-supplied hash when one is pinned.
    """
    if variant not in BOUNI_SNAPSHOT_VARIANTS:
        raise ValueError(f"unknown Bouni snapshot variant {variant!r}", {"supported": sorted(BOUNI_SNAPSHOT_VARIANTS)})
    sentinel_name, archive_name, filename = BOUNI_SNAPSHOT_VARIANTS[variant]
    cache_root = Path(cache_dir) if cache_dir else default_cache_dir()
    key = hashlib.sha256(f"{base_url}:{variant}".encode()).hexdigest()[:16]
    work = cache_root / key
    output = work / filename
    row_count: int | None = None
    published_at: str | None = None

    def validate_database(path: Path) -> int | None:
        if not validate_rows:
            return None
        provider = SnapshotPartsProvider(path)
        try:
            rows = provider.count_rows()
            provider.validate_usable(BOUNI_VARIANT_MIN_ROWS[variant])
            return rows
        finally:
            provider.close()

    if output.exists() and not force:
        digest = SnapshotCache.verify(output, sha256)
        row_count = validate_database(output)
    else:
        sentinel_url = f"{base_url.rstrip('/')}/{sentinel_name}"
        with urllib.request.urlopen(sentinel_url, timeout=30) as response:
            try:
                chunk_count = int(response.read().decode("ascii").strip())
            except ValueError as exc:
                raise ValueError(f"invalid snapshot chunk count from {sentinel_url}") from exc
        if chunk_count < 1 or chunk_count > 100:
            raise ValueError(f"implausible snapshot chunk count {chunk_count} from {sentinel_url}")
        chunks = []
        for index in range(1, chunk_count + 1):
            chunk = work / f"{archive_name}.{index:03d}"
            last_modified = _download_to_file(f"{base_url.rstrip('/')}/{archive_name}.{index:03d}", chunk)
            published_at = published_at or last_modified
            chunks.append(chunk)
        combined = combine_split_zip_chunks(chunks, work / archive_name)
        candidate = work / f"{filename}.candidate"
        try:
            extract_single_file_zip(combined, candidate)
            digest = SnapshotCache.verify(candidate, sha256)
            row_count = validate_database(candidate)
            candidate.replace(output)
        except Exception:
            candidate.unlink(missing_ok=True)
            raise
        for path in [*chunks, combined]:
            path.unlink(missing_ok=True)
    provenance = write_provenance(
        cache_root,
        SnapshotSpec(url=f"{base_url} ({variant})", sha256=sha256, filename=filename),
        output,
        digest,
        row_count,
        fetched_at=_existing_fetch_time(cache_root, output, digest) if output.exists() and not force else None,
        published_at=published_at,
    )
    return {
        "path": str(output),
        "sha256": digest,
        "size_bytes": output.stat().st_size,
        "row_count": row_count,
        "provenance": str(provenance),
        "url": base_url,
        "variant": variant,
        "published_at": (read_provenance(cache_root) or {}).get("published_at"),
    }


def default_cache_dir() -> Path:
    import os

    env = os.environ.get("PCBAI_CACHE_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".cache" / "pcbai"


def provenance_path(cache_dir: str | Path) -> Path:
    return Path(cache_dir) / "snapshot-provenance.json"


def write_provenance(
    cache_dir: str | Path,
    spec: SnapshotSpec,
    path: Path,
    sha256: str,
    row_count: int | None = None,
    fetched_at: str | None = None,
    published_at: str | None = None,
) -> Path:
    """Record provenance for a downloaded snapshot next to the cache.

    The record is the integrity evidence for later sessions: source URL, fetch
    time, and the sha256 of what was actually downloaded. Nothing here invents
    upstream metadata.
    """
    from datetime import datetime, timezone

    existing = read_provenance(cache_dir)
    if (
        published_at is None
        and existing
        and str(existing.get("path")) == str(path)
        and str(existing.get("sha256")) == sha256
    ):
        published_at = existing.get("published_at")

    record = {
        "url": spec.url,
        "filename": spec.filename,
        "description": spec.description,
        "path": str(path),
        "sha256": sha256,
        "size_bytes": path.stat().st_size if path.exists() else None,
        "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(),
        "row_count": row_count,
        "published_at": published_at,
        "note": (
            "supplier data as captured by the snapshot publisher at snapshot time; "
            "not live stock or pricing"
        ),
    }
    out = provenance_path(cache_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    return out


def read_provenance(cache_dir: str | Path) -> dict[str, Any] | None:
    path = provenance_path(cache_dir)
    if not path.exists():
        return None
    try:
        return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError:
        return None


def snapshot_age_days(cache_dir: str | Path) -> float | None:
    """Age of the downloaded snapshot in days, or None when unknown."""
    from datetime import datetime, timezone

    record = read_provenance(cache_dir)
    if not record:
        return None
    date_text = snapshot_date_from_provenance(record)
    if not date_text:
        return None
    try:
        snapshot_time = datetime.fromisoformat(str(date_text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if snapshot_time.tzinfo is None:
        snapshot_time = snapshot_time.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - snapshot_time).total_seconds() / 86400.0


def snapshot_date_from_provenance(record: dict[str, Any] | None) -> str | None:
    """Best available supplier-data date in YYYY-MM-DD form."""
    if not record:
        return None
    value = record.get("published_at") or record.get("fetched_at")
    if not value:
        return None
    text = str(value)
    try:
        from email.utils import parsedate_to_datetime

        parsed = parsedate_to_datetime(text)
        return parsed.date().isoformat()
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return text[:10]


def default_snapshot_provider(
    cache_dir: str | Path | None = None,
    auto_download: bool = False,
    variant: str = DEFAULT_BOUNI_VARIANT,
) -> SnapshotPartsProvider:
    """Use the cached dated snapshot, optionally bootstrapping it on first use."""
    cache_root = Path(cache_dir) if cache_dir else default_cache_dir()
    record = read_provenance(cache_root)
    path = Path(str(record.get("path", ""))).expanduser() if record else None
    if path is not None and path.exists():
        provider = SnapshotPartsProvider(path, snapshot_date_from_provenance(record))
        try:
            provider.validate_usable()
        except ValueError as exc:
            if not auto_download:
                raise ValueError(
                    f"cached parts snapshot is not usable as the default catalog: {exc}. "
                    "Run `pcbai parts update --force`."
                ) from exc
        else:
            return provider
    if not auto_download:
        raise ValueError(
            "no dated parts snapshot is cached; run `pcbai parts update` first "
            "or allow the first-run download"
        )
    result = download_bouni_snapshot(cache_root, variant=variant)
    record = read_provenance(cache_root)
    provider = SnapshotPartsProvider(result["path"], snapshot_date_from_provenance(record))
    provider.validate_usable()
    return provider


def update_snapshot(
    spec: SnapshotSpec,
    cache_dir: str | Path | None = None,
    force: bool = False,
    validate_rows: bool = True,
) -> dict[str, Any]:
    """Download or refresh a parts snapshot and record integrity/provenance.

    This is the `pcbai parts update` flow: download into the user cache (never
    the repo), verify the pinned sha256 when one is configured, record the
    actual sha256 plus fetch time in the provenance file, and sanity-check row
    counts so a wiped upstream database is not mistaken for real supplier data.
    """
    cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
    cache = SnapshotCache(cache_dir)
    cache_hit = cache.path_for(spec).exists() and not force
    path = cache.get(spec, force=force)
    digest = SnapshotCache.verify(path, spec.sha256)
    row_count: int | None = None
    if validate_rows and path.suffix in {".sqlite", ".db", ".sqlite3"}:
        provider = SnapshotPartsProvider(path)
        row_count = provider.count_rows()
        provider.validate_usable()
    provenance = write_provenance(
        cache_dir,
        spec,
        path,
        digest,
        row_count,
        fetched_at=_existing_fetch_time(cache_dir, path, digest) if cache_hit else None,
    )
    return {
        "path": str(path),
        "sha256": digest,
        "size_bytes": path.stat().st_size,
        "row_count": row_count,
        "provenance": str(provenance),
        "published_at": (read_provenance(cache_dir) or {}).get("published_at"),
    }
