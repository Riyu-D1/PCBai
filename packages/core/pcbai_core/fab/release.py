"""Release package assembly and SHA-256 manifest."""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(files: Sequence[str | Path], output: str | Path) -> Path:
    entries = []
    for item in sorted((Path(x) for x in files), key=lambda p: str(p)):
        entries.append(
            {"path": item.name, "sha256": sha256_file(item), "bytes": item.stat().st_size}
        )
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"files": entries}, indent=2, sort_keys=True), encoding="utf-8")
    return out


class ReleasePackage(TypedDict):
    package_dir: Path
    manifest: Path
    zip: Path
    files: list[Path]


def build_release_package(
    artifacts: list[str | Path], output_dir: str | Path, name: str = "release"
) -> ReleasePackage:
    out = Path(output_dir)
    package = out / name
    package.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for src_raw in artifacts:
        src = Path(src_raw)
        dest = package / src.name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        copied.append(dest)
    manifest = write_manifest(copied, out / f"{name}-manifest.json")
    zip_path = out / f"{name}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file in copied:
            zf.write(file, file.relative_to(package))
        zf.write(manifest, manifest.name)
    return {"package_dir": package, "manifest": manifest, "zip": zip_path, "files": copied}
