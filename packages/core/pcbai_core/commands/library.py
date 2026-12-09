"""Undoable external library import command."""

from __future__ import annotations

import base64
import io
import shutil
import zipfile
from pathlib import Path
from typing import Any

from .base import BaseCommand, CommandError


def _snapshot_dir(path: Path) -> str | None:
    if not path.exists():
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(p for p in path.rglob("*") if p.is_file()):
            zf.write(file, file.relative_to(path).as_posix())
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _restore_dir(path: Path, snapshot: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(snapshot))) as zf:
        zf.extractall(path)


class ImportLcscLibraryCommand(BaseCommand):
    """Import one LCSC part into a part-specific directory."""

    type = "import_lcsc_library"

    def __init__(self, lcsc: str, output_dir: str | Path, overwrite: bool = False) -> None:
        super().__init__()
        self.lcsc = lcsc.strip().upper()
        self.output_dir = Path(output_dir)
        self.overwrite = overwrite
        self.result: dict[str, Any] | None = None

    @property
    def target_dir(self) -> Path:
        return self.output_dir / self.lcsc

    def params(self) -> dict[str, Any]:
        return {"lcsc": self.lcsc, "output_dir": str(self.output_dir), "overwrite": self.overwrite}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        target = self.target_dir if self.target_dir.is_absolute() else root / self.target_dir
        return {
            "existed": target.exists(),
            "snapshot": _snapshot_dir(target),
            "target_dir": str(target),
        }

    def _target(self, root: Path) -> Path:
        return self.target_dir if self.target_dir.is_absolute() else root / self.target_dir

    def apply(self, root: Path) -> None:
        target = self._target(root)
        if target.exists() and not self.overwrite:
            raise CommandError(f"library import target already exists: {target}; pass overwrite to replace it")
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        from ..library import import_lcsc

        self.result = import_lcsc(self.lcsc, target, overwrite=True)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("library import command has no recorded inverse")
        target = Path(str(self.inverse.get("target_dir") or self._target(root)))
        shutil.rmtree(target, ignore_errors=True)
        snapshot = self.inverse.get("snapshot")
        if self.inverse.get("existed") and snapshot:
            _restore_dir(target, str(snapshot))

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> ImportLcscLibraryCommand:
        cmd = cls(
            lcsc=str(params["lcsc"]),
            output_dir=params.get("output_dir", "."),
            overwrite=bool(params.get("overwrite", False)),
        )
        cmd.inverse = inverse
        return cmd
