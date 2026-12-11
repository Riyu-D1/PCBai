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

from ..kicad.project import (
    open_project,
    schematic_hierarchy_files,
    schematic_hierarchy_instances,
    symbol_instance_references,
    symbol_reference,
)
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


def require_annotated_reference(ref: str) -> None:
    if ref.endswith("?"):
        raise CommandError(f"cannot edit unannotated reference {ref!r}; annotate the schematic so each component has a unique reference")


def find_symbols_in_hierarchy(project: Any, ref: str) -> list[tuple[Path, list[Node], list[Node], list[Node]]]:
    """Find every unit/instance of a reference across a schematic hierarchy.

    KiCad shared sheets store the authoritative per-instance reference in
    instances/project/path/reference. Match that annotation when present;
    fall back to the stored Reference property only for files without KiCad
    instance metadata.
    """
    matches: list[tuple[Path, list[Node], list[Node], list[Node]]] = []
    active_paths: dict[Path, set[str]] = {}
    for path, instance_path in schematic_hierarchy_instances(project.sch_path):
        active_paths.setdefault(path, set()).add(instance_path)
    for path in schematic_hierarchy_files(project.sch_path):
        parsed = parse_file(path)
        if not parsed or not isinstance(parsed[0], list):
            continue
        root_node = parsed[0]
        sheet_paths = active_paths.get(path, set())
        for symbol in children(root_node, "symbol"):
            instance_refs = symbol_instance_references(symbol, project.name, sheet_paths)
            has_instances = first_child(symbol, "instances") is not None
            if ref in instance_refs or (not has_instances and symbol_reference(symbol) == ref):
                matches.append((path, parsed, root_node, symbol))
    return matches


def find_symbol_in_hierarchy(project: Any, ref: str) -> tuple[Path, list[Node], list[Node], list[Node]] | None:
    """Find the first symbol for a reference across a schematic hierarchy."""
    matches = find_symbols_in_hierarchy(project, ref)
    return matches[0] if matches else None


def _symbol_uuid(symbol: list[Node]) -> str | None:
    uuid_node = first_child(symbol, "uuid")
    return str(uuid_node[1]) if uuid_node is not None and len(uuid_node) > 1 else None


def symbol_property_units_inverse(project: Any, ref: str, key: str) -> list[dict[str, Any]]:
    """Record per-unit property state for schematic symbols in a hierarchy."""
    units: list[dict[str, Any]] = []
    per_file_index: dict[Path, int] = {}
    project_root = Path(project.path).resolve()
    for path, _parsed, _root, symbol in find_symbols_in_hierarchy(project, ref):
        index = per_file_index.get(path, 0)
        per_file_index[path] = index + 1
        existing = get_property(symbol, key)
        try:
            stored_path = path.resolve().relative_to(project_root).as_posix()
        except ValueError:
            stored_path = str(path)
        units.append({
            "path": stored_path,
            "uuid": _symbol_uuid(symbol),
            "index": index,
            "existed": existing is not None,
            "value": existing,
        })
    return units


def set_symbol_property_in_hierarchy(project: Any, ref: str, key: str, value: str | None) -> int:
    """Set a property on every unit of a reference, writing each sheet once."""
    matches = find_symbols_in_hierarchy(project, ref)
    parsed_by_path: dict[Path, list[Node]] = {}
    for path, parsed, _root, _symbol in matches:
        parsed_by_path[path] = parsed
    # Preflight every sheet before mutating any in-memory copy. In particular,
    # a split component must not update its writable unit and then fail on a
    # read-only sibling, because failed commands are not journaled for undo.
    for path in parsed_by_path:
        try:
            with open(path, "r+b"):
                pass
        except OSError as exc:
            raise CommandError(f"cannot write schematic sheet {path}: {exc}") from exc
    for _path, _parsed, _root, symbol in matches:
        set_property(symbol, key, value)
    for path, parsed in parsed_by_path.items():
        write_file(path, parsed)
    return len(matches)


def restore_symbol_property_units(units: list[dict[str, Any]], ref: str, key: str, project_root: Path | None = None) -> int:
    """Restore per-unit property states recorded by symbol_property_units_inverse."""
    parsed_by_path: dict[Path, list[Node]] = {}
    changed: set[Path] = set()
    restored = 0
    for unit in units:
        path = Path(str(unit["path"]))
        if not path.is_absolute() and project_root is not None:
            path = project_root / path
        parsed = parsed_by_path.get(path)
        if parsed is None:
            parsed = parse_file(path)
            parsed_by_path[path] = parsed
        if not parsed or not isinstance(parsed[0], list):
            continue
        root_node = parsed[0]
        from ..kicad.project import symbol_reference

        all_symbols = list(children(root_node, "symbol"))
        units_in_file = [symbol for symbol in all_symbols if symbol_reference(symbol) == ref]
        target = None
        uuid = unit.get("uuid")
        if uuid:
            # Reference edits intentionally change the key used to collect
            # units_in_file. UUIDs are the stable identity for undo in that case.
            target = next((item for item in all_symbols if _symbol_uuid(item) == uuid), None)
        if target is None:
            index = int(unit.get("index", 0))
            if 0 <= index < len(units_in_file):
                target = units_in_file[index]
        if target is None:
            continue
        set_property(target, key, unit.get("value") if unit.get("existed") else None)
        changed.add(path)
        restored += 1
    for path in changed:
        write_file(path, parsed_by_path[path])
    return restored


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
        require_annotated_reference(self.ref)
        project = open_project(root)
        units = symbol_property_units_inverse(project, self.ref, self.key)
        if not units:
            raise CommandError(f"no schematic symbol with reference {self.ref}")
        first = units[0]
        return {
            "ref": self.ref,
            "key": self.key,
            "value": first["value"],
            "had_property": first["existed"] and first["value"] != "",
            "units": units,
        }

    def _set_first(self, root: Path, key: str, value: str | None) -> None:
        project = open_project(root)
        found = find_symbol_in_hierarchy(project, self.ref)
        if found is None:
            raise CommandError(f"no schematic symbol with reference {self.ref}")
        path, parsed, _root_node, symbol = found
        set_property(symbol, key, value)
        write_file(path, parsed)

    def _set(self, root: Path, key: str, value: str | None) -> None:
        project = open_project(root)
        if set_symbol_property_in_hierarchy(project, self.ref, key, value) == 0:
            raise CommandError(f"no schematic symbol with reference {self.ref}")

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        self._set(root, self.key, self.value)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        units = self.inverse.get("units")
        if isinstance(units, list) and units:
            restore_symbol_property_units(units, self.ref, str(self.inverse["key"]), Path(root) if Path(root).is_dir() else Path(root).parent)
        elif self.inverse.get("had_property"):
            self._set_first(root, self.inverse["key"], self.inverse.get("value") or "")
        else:
            self._set_first(root, self.inverse["key"], None)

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
        ClearLcscCommand,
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
        RefillZonesCommand,
        RotateFootprintCommand,
        SetOutlineCommand,
        SyncPcbCommand,
    )
    from .pcb import RouteNetCommand as ImplementedRouteNetCommand

    classes: list[type[BaseCommand]] = [
        SetSymbolPropertyCommand,
        SetFieldCommand,
        SetValueCommand,
        SetFootprintPropCommand,
        SetDnpCommand,
        AssignLcscCommand,
        ClearLcscCommand,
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
        ImplementedRouteNetCommand,
        RefillZonesCommand,
        SyncPcbCommand,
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
