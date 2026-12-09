"""Invertible commands that mutate KiCad project files.

Commands are small, explicit objects. Each command knows how to apply itself to
a project directory and how to compute its inverse *before* applying, so the
journal can undo even across process restarts (the inverse is serialized with
the command).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..kicad.project import open_project
from ..kicad.sexpr import (
    Node,
    SAtom,
    children,
    first_child,
    parse_file,
    write_file,
)
from ..models import Command as CommandRecord


class CommandError(RuntimeError):
    pass


def _load(path: Path) -> list[Node]:
    return parse_file(path)


def _save(path: Path, root: list[Node]) -> None:
    write_file(path, root)


def _by_ref(nodes: list[list[Node]], ref: str, ref_getter) -> list[Node] | None:
    for node in nodes:
        if ref_getter(node) == ref:
            return node
    return None


class BaseCommand:
    """Base class for project-mutating commands."""

    type: str = "base"

    def __init__(self) -> None:
        self.inverse: dict[str, Any] | None = None

    def compute_inverse(self, root: Path) -> dict[str, Any] | None:
        raise NotImplementedError

    def apply(self, root: Path) -> None:
        raise NotImplementedError

    def apply_inverse(self, root: Path) -> None:
        raise NotImplementedError

    def params(self) -> dict[str, Any]:
        raise NotImplementedError

    def record(self, actor: str = "agent:unknown") -> CommandRecord:
        return CommandRecord(type=self.type, params=self.params(), inverse=self.inverse, actor=actor)

    @classmethod
    def from_record(cls, record: CommandRecord) -> BaseCommand:
        return command_from_record(record)


class SetSymbolPropertyCommand(BaseCommand):
    """Set (or create) a property on a schematic symbol identified by reference."""

    type = "set_symbol_property"

    def __init__(self, ref: str, key: str, value: str) -> None:
        super().__init__()
        self.ref = ref
        self.key = key
        self.value = value

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "key": self.key, "value": self.value}

    def _find(self, root_node: list[Node]) -> list[Node]:
        from ..kicad.project import symbol_reference

        for symbol in children(root_node, "symbol"):
            if symbol_reference(symbol) == self.ref:
                return symbol
        raise CommandError(f"no schematic symbol with reference {self.ref}")

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = open_project(root)
        root_node = parse_file(project.sch_path)[0]
        assert isinstance(root_node, list)
        symbol = self._find(root_node)
        from ..kicad.project import property_value

        existing = property_value(symbol, self.key, default=None)  # type: ignore[arg-type]
        return {"ref": self.ref, "key": self.key, "value": existing, "had_property": existing is not None and existing != ""}

    def _set(self, root: Path, key: str, value: str | None) -> None:
        project = open_project(root)
        parsed = parse_file(project.sch_path)
        root_node = parsed[0]
        assert isinstance(root_node, list)
        symbol = self._find(root_node)
        target = None
        for prop in children(symbol, "property"):
            if len(prop) >= 2 and prop[1] == key:
                target = prop
                break
        if value is None:
            if target is not None:
                symbol.remove(target)
        elif target is not None:
            while len(target) < 3:
                target.append(SAtom("", quoted=True))
            target[2] = SAtom(value, quoted=True)
        else:
            symbol.append(["property", SAtom(key, quoted=True), SAtom(value, quoted=True)])
        _save(project.sch_path, parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        self._set(root, self.key, self.value)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        if self.inverse.get("had_property"):
            self._set(root, self.inverse["key"], self.inverse.get("value") or "")
        else:
            self._set(root, self.inverse["key"], None)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SetSymbolPropertyCommand:
        cmd = cls(ref=params["ref"], key=params["key"], value=params["value"])
        cmd.inverse = inverse
        return cmd


class MoveFootprintCommand(BaseCommand):
    """Move a PCB footprint to a new absolute position/rotation."""

    type = "move_footprint"

    def __init__(self, ref: str, x: float, y: float, rotation: float | None = None) -> None:
        super().__init__()
        self.ref = ref
        self.x = x
        self.y = y
        self.rotation = rotation

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "x": self.x, "y": self.y, "rotation": self.rotation}

    def _find(self, root_node: list[Node]) -> list[Node]:
        from ..kicad.project import footprint_reference

        for fp in children(root_node, "footprint"):
            if footprint_reference(fp) == self.ref:
                return fp
        raise CommandError(f"no pcb footprint with reference {self.ref}")

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = open_project(root)
        root_node = parse_file(project.pcb_path)[0]
        assert isinstance(root_node, list)
        fp = self._find(root_node)
        from ..kicad.project import position

        x, y, rot = position(fp)
        return {"ref": self.ref, "x": x, "y": y, "rotation": rot}

    def _move(self, root: Path, x: float, y: float, rotation: float) -> None:
        project = open_project(root)
        parsed = parse_file(project.pcb_path)
        root_node = parsed[0]
        assert isinstance(root_node, list)
        fp = self._find(root_node)
        from ..kicad.project import position

        _, _, old_rotation = position(fp)
        rotation_delta = rotation - old_rotation
        at = first_child(fp, "at")
        if at is None:
            fp.append(["at", str(x), str(y), str(rotation)])
        else:
            while len(at) < 3:
                at.append("0")
            at[1] = str(x)
            at[2] = str(y)
            if len(at) > 3:
                at[3] = str(rotation)
            else:
                at.append(str(rotation))
        if rotation_delta:
            for pad in children(fp, "pad"):
                pad_at = first_child(pad, "at")
                if pad_at is None or len(pad_at) < 3:
                    continue
                try:
                    pad_rotation = float(pad_at[3]) if len(pad_at) > 3 else 0.0
                except (TypeError, ValueError):
                    pad_rotation = 0.0
                adjusted = (pad_rotation + rotation_delta) % 360
                text = str(int(adjusted)) if adjusted.is_integer() else str(round(adjusted, 6)).rstrip("0").rstrip(".")
                if len(pad_at) > 3:
                    pad_at[3] = text
                else:
                    pad_at.append(text)
        _save(project.pcb_path, parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        rot = self.rotation if self.rotation is not None else float(self.inverse["rotation"])
        self._move(root, self.x, self.y, rot)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        self._move(root, float(self.inverse["x"]), float(self.inverse["y"]), float(self.inverse["rotation"]))

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> MoveFootprintCommand:
        cmd = cls(ref=params["ref"], x=float(params["x"]), y=float(params["y"]), rotation=params.get("rotation"))
        cmd.inverse = inverse
        return cmd


COMMAND_TYPES: dict[str, type[BaseCommand]] = {
    SetSymbolPropertyCommand.type: SetSymbolPropertyCommand,
    MoveFootprintCommand.type: MoveFootprintCommand,
}


def command_from_record(record: CommandRecord) -> BaseCommand:
    cls = COMMAND_TYPES.get(record.type)
    if cls is None:
        raise CommandError(f"unknown command type {record.type!r}")
    return cls.from_params(record.params, record.inverse)  # type: ignore[attr-defined]


def dump_journal_line(record: CommandRecord, result: str = "ok", message: str | None = None) -> str:
    from ..models import JournalEntry

    entry = JournalEntry(command=record, result=result, message=message)
    return json.dumps(entry.model_dump(mode="json"), sort_keys=True)
