"""Download and cache provider data snapshots."""

from __future__ import annotations

import hashlib
import json
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from pcbai_core.models import Part


@dataclass(frozen=True)
class SnapshotSpec:
    url: str
    sha256: str | None = None
    filename: str = "parts_snapshot.sqlite"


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

    def get_part(self, lcsc: str) -> Part | None:
        return self._convert(self._fixture.get_part(lcsc))

    def search(self, query: str, limit: int = 10) -> list[Part]:
        converted = []
        for part in self._fixture.search(query, limit):
            item = self._convert(part)
            if item is not None:
                converted.append(item)
        return converted
