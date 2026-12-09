"""Undoable whole-project generation command."""

from __future__ import annotations

import base64
import io
import shutil
import zipfile
from pathlib import Path
from typing import Any

from .base import BaseCommand, CommandError


def _snapshot_tree(path: Path) -> str | None:
    if not path.exists():
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(p for p in path.rglob("*") if p.is_file()):
            zf.write(file, file.relative_to(path).as_posix())
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _restore_tree(path: Path, snapshot: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(snapshot))) as zf:
        zf.extractall(path)


class GenerateProjectCommand(BaseCommand):
    """Generate a complete project as one undoable command batch."""

    type = "generate_project"

    def __init__(self, spec_text: str, route: bool = True, overwrite: bool = False) -> None:
        super().__init__()
        self.spec_text = spec_text
        self.route = route
        self.overwrite = overwrite
        self.result: dict[str, Any] | None = None

    def params(self) -> dict[str, Any]:
        return {"spec_text": self.spec_text, "route": self.route, "overwrite": self.overwrite}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        return {"existed": root.exists(), "snapshot": _snapshot_tree(root)}

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        from ..gen.pipeline import generate

        result = generate(self.spec_text, root, route=self.route, overwrite=self.overwrite)
        if not result.ok:
            raise CommandError("generation failed: " + "; ".join(result.errors))
        self.result = {
            "ok": result.ok,
            "project_dir": result.project_dir,
            "errors": result.errors,
            "warnings": result.warnings,
            "unrouted_nets": result.unrouted_nets,
            "router": result.router.model_dump(mode="json") if result.router else None,
            "files": result.files,
        }

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("generate_project command has no recorded inverse")
        shutil.rmtree(root, ignore_errors=True)
        snapshot = self.inverse.get("snapshot")
        if self.inverse.get("existed") and snapshot:
            _restore_tree(root, str(snapshot))

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> GenerateProjectCommand:
        cmd = cls(
            spec_text=str(params["spec_text"]),
            route=bool(params.get("route", True)),
            overwrite=bool(params.get("overwrite", False)),
        )
        cmd.inverse = inverse
        return cmd
