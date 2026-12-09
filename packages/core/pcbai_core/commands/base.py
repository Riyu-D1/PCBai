"""Invertible commands that mutate KiCad project files.

Commands are small, explicit objects. Each command knows how to apply itself to
a project directory and how to compute its inverse *before* applying, so the
journal can undo even across process restarts (the inverse is serialized with
the command).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..kicad.project import open_project
from ..kicad.sexpr import (
    Node,
    SAtom,
    children,
    first_child,
    parse,
    parse_file,
    write_file,
    write_node,
)
from ..models import Command as CommandRecord


class CommandError(RuntimeError):
    pass


class UnsupportedCommandError(CommandError):
    """Raised for command types that are specified but not implemented yet.

    The error is intentionally explicit so callers (MCP, CLI) can surface a
    structured "unsupported" failure instead of a fake success.
    """

    code = "unsupported_command"

    def __init__(self, command_type: str, reason: str) -> None:
        self.command_type = command_type
        super().__init__(f"command type {command_type!r} is not implemented: {reason}")


# ---------------------------------------------------------------------------
# Shared atom/node helpers


def q(value: str) -> SAtom:
    """Quoted string atom."""
    return SAtom(value, quoted=True)


def b(value: str) -> SAtom:
    """Bare (unquoted) symbol atom."""
    return SAtom(value, quoted=False)


def fmt(number: float) -> str:
    """Format a coordinate the way KiCad does: no trailing zeros."""
    if float(number).is_integer():
        return str(int(number))
    return str(round(float(number), 6)).rstrip("0").rstrip(".")


def num(number: float) -> SAtom:
    return SAtom(fmt(number), quoted=False)


def new_uuid() -> str:
    return str(uuid4())


def serialize_node(node: list[Node]) -> str:
    return write_node(node)


def deserialize_node(text: str) -> list[Node]:
    parsed = parse(text)
    if not parsed or not isinstance(parsed[0], list):
        raise CommandError("failed to re-parse a serialized node from the journal")
    return parsed[0]


# ---------------------------------------------------------------------------
# Lookup helpers


def find_symbol(root_node: list[Node], ref: str) -> list[Node] | None:
    from ..kicad.project import symbol_reference

    for symbol in children(root_node, "symbol"):
        if symbol_reference(symbol) == ref:
            return symbol
    return None


def require_symbol(root_node: list[Node], ref: str) -> list[Node]:
    symbol = find_symbol(root_node, ref)
    if symbol is None:
        raise CommandError(f"no schematic symbol with reference {ref}")
    return symbol


def find_footprint(root_node: list[Node], ref: str) -> list[Node] | None:
    from ..kicad.project import footprint_reference

    for fp in children(root_node, "footprint"):
        if footprint_reference(fp) == ref:
            return fp
    return None


def require_footprint(root_node: list[Node], ref: str) -> list[Node]:
    fp = find_footprint(root_node, ref)
    if fp is None:
        raise CommandError(f"no pcb footprint with reference {ref}")
    return fp


def find_by_uuid(root_node: list[Node], node_type: str, uuid: str) -> list[Node] | None:
    for node in children(root_node, node_type):
        uuid_node = first_child(node, "uuid")
        if uuid_node is not None and len(uuid_node) > 1 and str(uuid_node[1]) == uuid:
            return node
    return None


def remove_by_uuid(root_node: list[Node], node_type: str, uuid: str) -> bool:
    node = find_by_uuid(root_node, node_type, uuid)
    if node is not None:
        root_node.remove(node)
        return True
    return False


def get_property(node: list[Node], key: str) -> str | None:
    for prop in children(node, "property"):
        if len(prop) >= 3 and prop[1] == key and isinstance(prop[2], str):
            return str(prop[2])
    return None


def set_property(node: list[Node], key: str, value: str | None) -> None:
    target = None
    for prop in children(node, "property"):
        if len(prop) >= 2 and prop[1] == key:
            target = prop
            break
    if value is None:
        if target is not None:
            node.remove(target)
    elif target is not None:
        while len(target) < 3:
            target.append(SAtom("", quoted=True))
        target[2] = SAtom(value, quoted=True)
    else:
        node.append([b("property"), q(key), q(value)])


def _walk_nodes(node: Node) -> Iterator[list[Node]]:
    if isinstance(node, list):
        yield node
        for child in node:
            yield from _walk_nodes(child)


def net_reference_for(root_node: list[Node], net_name: str) -> int | str:
    """Return KiCad's numeric net id when declared, or the KiCad 10 net name.

    KiCad 10 accepts name-based ``(net "GND")`` entries on copper objects and
    some boards do not carry a numeric net table at all. Prefer the numeric id
    when the board declares one; otherwise validate that the net name exists
    somewhere in the board and use the name form rather than inventing an id.
    """
    for net in children(root_node, "net"):
        if len(net) >= 3 and str(net[2]) == net_name:
            try:
                return int(str(net[1]))
            except ValueError:
                break
    found = False
    for node in _walk_nodes(root_node):
        for net in children(node, "net"):
            if len(net) >= 2 and str(net[1]) == net_name:
                found = True
            if len(net) >= 3 and str(net[2]) == net_name:
                found = True
    if found:
        return net_name
    raise CommandError(
        f"net {net_name!r} is not declared in the pcb; sync the netlist first"
    )


def net_atom(reference: int | str) -> SAtom:
    return num(reference) if isinstance(reference, int) else q(reference)


def net_number_for(root_node: list[Node], net_name: str) -> int | str:
    return net_reference_for(root_node, net_name)


def insert_at(parent: list[Node], index: int, node: Node) -> None:
    parent.insert(min(index, len(parent)), node)


# ---------------------------------------------------------------------------
# Base classes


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


class UnsupportedCommand(BaseCommand):
    """Explicit stub for specified-but-unimplemented command types."""

    reason: str = "not part of this implementation slice"

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        raise UnsupportedCommandError(self.type, self.reason)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> BaseCommand:
        raise UnsupportedCommandError(cls.type, cls.reason)


class RouteNetCommand(UnsupportedCommand):
    type = "route_net"
    reason = "routing depends on the router bridge slice; use add_track/add_via for manual routing"


class ImportLcscLibraryCommand(UnsupportedCommand):
    type = "import_lcsc_library"
    reason = "library import depends on the parts/library slice (external easyeda2kicad)"


# ---------------------------------------------------------------------------
# Legacy schematic property command (kept for journal backwards compatibility)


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

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = open_project(root)
        root_node = parse_file(project.sch_path)[0]
        assert isinstance(root_node, list)
        symbol = require_symbol(root_node, self.ref)
        existing = get_property(symbol, self.key)
        return {"ref": self.ref, "key": self.key, "value": existing, "had_property": existing is not None and existing != ""}

    def _set(self, root: Path, key: str, value: str | None) -> None:
        project = open_project(root)
        parsed = parse_file(project.sch_path)
        root_node = parsed[0]
        assert isinstance(root_node, list)
        symbol = require_symbol(root_node, self.ref)
        set_property(symbol, key, value)
        write_file(project.sch_path, parsed)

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


# ---------------------------------------------------------------------------
# Registry


def command_classes() -> dict[str, type[BaseCommand]]:
    from .component import (
        AddComponentCommand,
        AssignLcscCommand,
        LabelCommand,
        RemoveComponentCommand,
        SetDnpCommand,
        SetFieldCommand,
        SetFootprintPropCommand,
        SetValueCommand,
        SwapPartCommand,
        WireCommand,
    )
    from .generation import GenerateProjectCommand
    from .library import ImportLcscLibraryCommand as ImplementedImportLcscLibraryCommand
    from .pcb import (
        AddTrackCommand,
        AddViaCommand,
        AddZoneCommand,
        FlipFootprintCommand,
        MoveFootprintCommand,
        RotateFootprintCommand,
        SetOutlineCommand,
    )
    from .pcb import RouteNetCommand as ImplementedRouteNetCommand

    classes: list[type[BaseCommand]] = [
        SetSymbolPropertyCommand,
        SetFieldCommand,
        SetValueCommand,
        SetFootprintPropCommand,
        SetDnpCommand,
        AssignLcscCommand,
        SwapPartCommand,
        AddComponentCommand,
        RemoveComponentCommand,
        WireCommand,
        LabelCommand,
        MoveFootprintCommand,
        RotateFootprintCommand,
        FlipFootprintCommand,
        SetOutlineCommand,
        AddZoneCommand,
        AddTrackCommand,
        AddViaCommand,
        RouteNetCommand,
        ImplementedRouteNetCommand,
        ImportLcscLibraryCommand,
        ImplementedImportLcscLibraryCommand,
        GenerateProjectCommand,
    ]
    return {cls.type: cls for cls in classes}


COMMAND_TYPES: dict[str, type[BaseCommand]] = command_classes()


def command_from_record(record: CommandRecord) -> BaseCommand:
    cls = COMMAND_TYPES.get(record.type)
    if cls is None:
        raise CommandError(f"unknown command type {record.type!r}")
    result: BaseCommand = cls.from_params(record.params, record.inverse)  # type: ignore[attr-defined]
    return result


def dump_journal_line(record: CommandRecord, result: str = "ok", message: str | None = None) -> str:
    from ..models import JournalEntry

    entry = JournalEntry(command=record, result=result, message=message)
    return json.dumps(entry.model_dump(mode="json"), sort_keys=True)
