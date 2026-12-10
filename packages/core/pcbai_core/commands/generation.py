"""Undoable whole-project generation command."""

from __future__ import annotations

import base64
import contextlib
import io
import os
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path
from typing import Any

from .base import BaseCommand, CommandError

TAR_SNAPSHOT_PREFIX = "tar.gz:"
DIR_MODE_MASK = 0o7777
# Ownership cannot be reconstructed by an unprivileged rollback. Never
# recreate setuid/setgid executables under the rollback user's account.
FILE_MODE_MASK = 0o777


def _snapshot_tree(path: Path) -> str | None:
    if not path.exists():
        return None
    buf = io.BytesIO()
    # Tar preserves the metadata undo needs: empty directories, symlinks, and
    # executable permission bits. Zip snapshots remain readable for journals
    # written before this format existed.
    archive_root = path.resolve() if path.is_symlink() else path
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(archive_root, arcname=".", recursive=True)
    return TAR_SNAPSHOT_PREFIX + base64.b64encode(buf.getvalue()).decode("ascii")


def _snapshot_bytes(snapshot: str) -> tuple[str, bytes]:
    if snapshot.startswith(TAR_SNAPSHOT_PREFIX):
        return "tar", base64.b64decode(snapshot[len(TAR_SNAPSHOT_PREFIX):])
    return "zip", base64.b64decode(snapshot)


def _retry_remove_after_permission_error(func: Any, name: str, exc_info: Any) -> None:
    error = exc_info[1]
    if not isinstance(error, PermissionError):
        raise error
    # Deleting a file requires write+execute on its parent directory. Only
    # adjust that parent after deletion actually fails; never chmod trees
    # pre-emptively, especially when they are writable through a group.
    target = Path(name)
    if not target.is_symlink():
        try:
            mode = stat.S_IMODE(target.stat().st_mode)
            os.chmod(target, mode | (0o300 if target.is_dir() else 0o200))
        except OSError:
            pass
    parent = target.parent
    try:
        mode = stat.S_IMODE(parent.stat().st_mode)
        os.chmod(parent, mode | 0o300)
    except OSError:
        pass
    func(name)


def _unlink_allowing_readonly_parent(path: Path) -> None:
    try:
        path.unlink()
    except PermissionError:
        if not path.is_symlink():
            try:
                mode = stat.S_IMODE(path.stat().st_mode)
                os.chmod(path, mode | 0o200)
            except OSError:
                pass
        parent = path.parent
        try:
            mode = stat.S_IMODE(parent.stat().st_mode)
            os.chmod(parent, mode | 0o300)
        except OSError:
            pass
        path.unlink()


def _remove_tree(path: Path) -> None:
    """Empty a project directory without deleting or chmodding the root."""
    root = path.resolve() if path.is_symlink() else path
    if not root.exists():
        return
    if not root.is_dir():
        raise CommandError(f"project path is not a directory: {path}")
    for child in root.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, onerror=_retry_remove_after_permission_error)
        else:
            _unlink_allowing_readonly_parent(child)


def _archive_relative_name(name: str) -> str | None:
    normalized = name.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized in {"", "."}:
        return None
    parts = normalized.split("/")
    if normalized.startswith("/") or any(part in {"", ".", ".."} for part in parts):
        raise CommandError(f"unsafe path in project snapshot: {name}")
    return normalized


def _validated_tar_entries(tf: tarfile.TarFile) -> tuple[list[tuple[tarfile.TarInfo, str]], int | None]:
    entries: list[tuple[tarfile.TarInfo, str]] = []
    root_mode: int | None = None
    symlink_paths: set[str] = set()
    for member in tf.getmembers():
        relative = _archive_relative_name(member.name)
        if relative is None:
            if member.isdir():
                root_mode = member.mode & DIR_MODE_MASK
            continue
        if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
            raise CommandError(f"unsupported file type in project snapshot: {member.name}")
        parts = relative.split("/")
        if any("/".join(parts[:end]) in symlink_paths for end in range(1, len(parts))):
            raise CommandError(f"snapshot path traverses a symlink: {member.name}")
        if member.issym():
            symlink_paths.add(relative)
        if member.islnk():
            link_relative = _archive_relative_name(member.linkname)
            if link_relative is None:
                raise CommandError(f"unsafe hard-link target in project snapshot: {member.linkname}")
        entries.append((member, relative))
    return entries, root_mode


def _restore_tree(path: Path, snapshot: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    kind, data = _snapshot_bytes(snapshot)
    if kind == "tar":
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            entries, root_mode = _validated_tar_entries(tf)
            # Validate the complete archive before emptying the project tree.
            # Extraction is intentionally manual: Python 3.14's data filter
            # rejects legitimate project symlinks that point outside the tree.
            root = path.resolve() if path.is_symlink() else path
            _remove_tree(root)
            root.mkdir(parents=True, exist_ok=True)
            hardlinks: list[tuple[tarfile.TarInfo, str]] = []
            directory_modes: list[tuple[Path, int]] = []
            for member, relative in entries:
                target = root / relative
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    directory_modes.append((target, member.mode & DIR_MODE_MASK))
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    file_stream = tf.extractfile(member)
                    if file_stream is None:
                        raise CommandError(f"unreadable file in project snapshot: {member.name}")
                    target.write_bytes(file_stream.read())
                    target.chmod(member.mode & FILE_MODE_MASK)
                elif member.issym():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.symlink_to(member.linkname)
                elif member.islnk():
                    hardlinks.append((member, relative))
            for member, relative in hardlinks:
                source_relative = _archive_relative_name(member.linkname)
                if source_relative is None:
                    raise CommandError(f"unsafe hard-link target in project snapshot: {member.linkname}")
                link_source = root / source_relative
                target = root / relative
                if not link_source.exists():
                    raise CommandError(f"missing hard-link target in project snapshot: {member.linkname}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.hardlink_to(link_source)
            for directory, mode in sorted(directory_modes, key=lambda item: len(item[0].parts), reverse=True):
                directory.chmod(mode)
            if root_mode is not None:
                root.chmod(root_mode)
        return
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in zf.namelist():
            _archive_relative_name(name)
        root = path.resolve() if path.is_symlink() else path
        _remove_tree(root)
        root.mkdir(parents=True, exist_ok=True)
        zf.extractall(root)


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
            target.chmod(member.mode & FILE_MODE_MASK)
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
            _restore_tree(root, str(snapshot))
    else:
        _remove_tree(root)
        with contextlib.suppress(FileNotFoundError):
            root.rmdir()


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
