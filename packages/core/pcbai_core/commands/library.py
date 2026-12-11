"""Undoable external library import command."""

from __future__ import annotations

import base64
import io
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from ..kicad.project import open_project
from ..kicad.sexpr import child_value, children, parse_file, write_file
from .base import BaseCommand, CommandError, q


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




def _snapshot_file(path: Path) -> str | None:
    if not path.exists():
        return None
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _restore_file(path: Path, snapshot: str | None) -> None:
    if snapshot is None:
        path.unlink(missing_ok=True)
        return
    path.write_bytes(base64.b64decode(snapshot))


def _ensure_table_entry(path: Path, root_name: str, name: str, uri: str, descr: str) -> None:
    if path.exists():
        parsed = parse_file(path)
        if not parsed or not isinstance(parsed[0], list):
            raise CommandError(f"cannot parse KiCad library table {path}")
        root = parsed[0]
    else:
        root = [root_name, ["version", "7"]]
    for lib in list(children(root, "lib")):
        if child_value(lib, "name") == name:
            root.remove(lib)
    root.append([
        "lib",
        ["name", q(name)],
        ["type", q("KiCad")],
        ["uri", q(uri)],
        ["options", q("")],
        ["descr", q(descr)],
    ])
    write_file(path, [root])


class ImportLcscLibraryCommand(BaseCommand):
    """Import one LCSC part into a part-specific directory."""

    type = "import_lcsc_library"

    def __init__(self, lcsc: str, output_dir: str | Path, overwrite: bool = False) -> None:
        super().__init__()
        self.lcsc = lcsc.strip().upper()
        if not re.fullmatch(r"C\d+", self.lcsc):
            raise ValueError(f"invalid LCSC part number {lcsc!r}; expected e.g. C25804")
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
        project_root = open_project(root).path
        fp_table = project_root / "fp-lib-table"
        sym_table = project_root / "sym-lib-table"
        return {
            "existed": target.exists(),
            "snapshot": _snapshot_dir(target),
            "target_dir": str(target),
            "fp_table": str(fp_table),
            "fp_table_snapshot": _snapshot_file(fp_table),
            "sym_table": str(sym_table),
            "sym_table_snapshot": _snapshot_file(sym_table),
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
        project_root = open_project(root).path
        try:
            relative_target = target.relative_to(project_root)
            uri_base = "${KIPRJMOD}/" + relative_target.as_posix()
        except ValueError:
            uri_base = target.resolve().as_posix()
        _ensure_table_entry(
            project_root / "fp-lib-table",
            "fp_lib_table",
            self.lcsc,
            uri_base + "/" + self.lcsc + ".pretty",
            "PCBai imported LCSC footprints",
        )
        _ensure_table_entry(
            project_root / "sym-lib-table",
            "sym_lib_table",
            self.lcsc,
            uri_base + "/" + self.lcsc + ".kicad_sym",
            "PCBai imported LCSC symbols",
        )

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("library import command has no recorded inverse")
        target = Path(str(self.inverse.get("target_dir") or self._target(root)))
        shutil.rmtree(target, ignore_errors=True)
        snapshot = self.inverse.get("snapshot")
        if self.inverse.get("existed") and snapshot:
            _restore_dir(target, str(snapshot))
        fp_table = self.inverse.get("fp_table")
        sym_table = self.inverse.get("sym_table")
        if fp_table:
            _restore_file(Path(str(fp_table)), self.inverse.get("fp_table_snapshot") if isinstance(self.inverse.get("fp_table_snapshot"), str) else None)
        if sym_table:
            _restore_file(Path(str(sym_table)), self.inverse.get("sym_table_snapshot") if isinstance(self.inverse.get("sym_table_snapshot"), str) else None)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> ImportLcscLibraryCommand:
        cmd = cls(
            lcsc=str(params["lcsc"]),
            output_dir=params.get("output_dir", "."),
            overwrite=bool(params.get("overwrite", False)),
        )
        cmd.inverse = inverse
        return cmd
