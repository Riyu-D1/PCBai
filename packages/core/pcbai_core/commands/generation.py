"""Undoable whole-project generation command."""

from __future__ import annotations

import base64
import contextlib
import io
import shutil
import tarfile
import zipfile
from pathlib import Path
from typing import Any

from .base import BaseCommand, CommandError

TAR_SNAPSHOT_PREFIX = "tar.gz:"


def _snapshot_tree(path: Path) -> str | None:
    if not path.exists():
        return None
    buf = io.BytesIO()
    # Tar preserves the metadata undo needs: empty directories, symlinks, and
    # executable permission bits. Zip snapshots remain readable for journals
    # written before this format existed.
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(path, arcname=".", recursive=True)
    return TAR_SNAPSHOT_PREFIX + base64.b64encode(buf.getvalue()).decode("ascii")


def _snapshot_bytes(snapshot: str) -> tuple[str, bytes]:
    if snapshot.startswith(TAR_SNAPSHOT_PREFIX):
        return "tar", base64.b64decode(snapshot[len(TAR_SNAPSHOT_PREFIX):])
    return "zip", base64.b64decode(snapshot)


def _restore_tree(path: Path, snapshot: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    kind, data = _snapshot_bytes(snapshot)
    if kind == "tar":
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            tf.extractall(path)
        return
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(path)


def _snapshot_names(snapshot: str | None) -> set[str]:
    if not snapshot:
        return set()
    kind, data = _snapshot_bytes(snapshot)
    if kind == "tar":
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            names = set()
            for member in tf.getmembers():
                normalized = member.name[2:] if member.name.startswith("./") else member.name
                if normalized and (member.isfile() or member.issym()):
                    names.add(normalized)
            return names
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return set(zf.namelist())


def _restore_snapshot_file(path: Path, snapshot: str, relative: str) -> bool:
    kind, data = _snapshot_bytes(snapshot)
    target = path / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if kind == "tar":
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            try:
                member = tf.getmember("./" + relative)
            except KeyError:
                try:
                    member = tf.getmember(relative)
                except KeyError:
                    return False
            if member.issym():
                if target.exists() or target.is_symlink():
                    target.unlink()
                target.symlink_to(member.linkname)
                return True
            if not member.isfile():
                return False
            source = tf.extractfile(member)
            if source is None:
                return False
            target.write_bytes(source.read())
            target.chmod(member.mode & 0o777)
            return True
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        try:
            payload = zf.read(relative)
        except KeyError:
            return False
    target.write_bytes(payload)
    return True


def _relative_generated_file(root: Path, filename: str) -> str:
    return Path(filename).resolve().relative_to(root.resolve()).as_posix()


def _rollback_failed_apply(root: Path, inverse: dict[str, Any]) -> None:
    if inverse.get("existed"):
        snapshot = inverse.get("snapshot")
        if snapshot:
            shutil.rmtree(root, ignore_errors=True)
            _restore_tree(root, str(snapshot))
    else:
        shutil.rmtree(root, ignore_errors=True)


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
        return {
            "existed": root.exists(),
            "snapshot": _snapshot_tree(root),
            "directories": sorted(
                p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir()
            )
            if root.exists()
            else [],
        }

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        from ..gen.pipeline import generate

        try:
            result = generate(self.spec_text, root, route=self.route, overwrite=self.overwrite)
        except BaseException:
            if self.inverse is not None:
                _rollback_failed_apply(root, self.inverse)
            raise
        if not result.ok:
            if result.mutated and self.inverse is not None:
                _rollback_failed_apply(root, self.inverse)
            raise CommandError("generation failed: " + "; ".join(result.errors))
        generated_files = []
        for filename in result.files:
            try:
                generated_files.append(_relative_generated_file(root, filename))
            except ValueError as exc:
                if self.inverse is not None:
                    _rollback_failed_apply(root, self.inverse)
                raise CommandError(f"generation wrote outside the selected project directory: {filename}") from exc
        if self.inverse is not None:
            self.inverse["generated_files"] = sorted(set(generated_files))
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
        generated_files = self.inverse.get("generated_files")
        if not isinstance(generated_files, list):
            raise CommandError(
                "legacy generate_project inverse does not record generated files; "
                "refusing to delete unrelated files"
            )
        snapshot = str(self.inverse.get("snapshot") or "")
        original_files = _snapshot_names(snapshot)
        for relative in sorted(set(str(item) for item in generated_files)):
            target = root / relative
            if relative in original_files and snapshot:
                _restore_snapshot_file(root, snapshot, relative)
            elif target.exists() and target.is_file():
                target.unlink()
        original_dirs = set(str(item) for item in self.inverse.get("directories") or [])
        generated_dirs = {
            str(Path(item).parent).replace("\\", "/")
            for item in generated_files
            if str(Path(item).parent) != "."
        }
        for relative in sorted(generated_dirs - original_dirs, key=lambda item: item.count("/"), reverse=True):
            directory = root / relative
            if directory.exists() and directory.is_dir():
                with contextlib.suppress(OSError):
                    directory.rmdir()

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> GenerateProjectCommand:
        cmd = cls(
            spec_text=str(params["spec_text"]),
            route=bool(params.get("route", True)),
            overwrite=bool(params.get("overwrite", False)),
        )
        cmd.inverse = inverse
        return cmd
