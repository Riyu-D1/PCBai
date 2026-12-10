"""Component- and schematic-level commands: fields, DNP, parts, wires, labels."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from ..kicad.project import (
    footprint_reference,
    open_project,
    pcb_footprints,
    schematic_hierarchy_files,
    schematic_hierarchy_instances,
    symbol_instance_references,
    symbol_reference,
)
from ..kicad.sexpr import Node, child_value, children, first_child, parse_file, write_file
from .base import (
    BaseCommand,
    CommandError,
    b,
    deserialize_node,
    find_footprint,
    find_symbol,
    find_symbol_in_hierarchy,
    find_symbols_in_hierarchy,
    get_property,
    insert_at,
    new_uuid,
    num,
    q,
    remove_by_uuid,
    require_annotated_reference,
    restore_symbol_property_units,
    serialize_node,
    set_property,
    set_symbol_property_in_hierarchy,
    symbol_property_units_inverse,
)

PCBAI_FOOTPRINT_URI = "${KIPRJMOD}/pcbai.pretty"
PCBAI_FOOTPRINT_DESCRIPTION = "PCBai vendored footprints"


def _fp_table_pcbai_entry(table: Path) -> list[Node] | None:
    if not table.exists():
        return None
    parsed = parse_file(table)
    if not parsed or not isinstance(parsed[0], list):
        raise CommandError(f"cannot parse KiCad footprint library table {table}")
    for lib in children(parsed[0], "lib"):
        if child_value(lib, "name") == "pcbai":
            return lib
    return None




def _configured_kicad_path_variables() -> dict[str, str]:
    """Read user-defined KiCad path variables without inventing defaults."""
    home = Path.home()
    if os.environ.get("KICAD_CONFIG_HOME"):
        config_root = Path(os.environ["KICAD_CONFIG_HOME"])
    elif os.name == "nt":
        config_root = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming"))) / "kicad"
    elif os.uname().sysname == "Darwin":
        config_root = home / "Library" / "Preferences" / "kicad"
    else:
        config_root = Path(os.environ.get("XDG_CONFIG_HOME", str(home / ".config"))) / "kicad"

    def version_key(config: Path) -> tuple[int, ...]:
        try:
            return tuple(int(part) for part in config.parent.name.split("."))
        except ValueError:
            return (0,)

    variables: dict[str, str] = {}
    for config in sorted(config_root.glob("*/kicad_common.json"), key=version_key, reverse=True):
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        raw_vars = data.get("environment", {}).get("vars", {})
        if isinstance(raw_vars, dict):
            for key, value in raw_vars.items():
                if isinstance(key, str) and isinstance(value, str) and key not in variables:
                    variables[key] = value
    return variables


def _expand_kicad_path_variables(project_root: Path, uri: str) -> Path:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name == "KIPRJMOD":
            return str(project_root)
        value = os.environ.get(name)
        if value is None:
            value = _configured_kicad_path_variables().get(name)
        if value is None:
            raise CommandError(f"pcbai footprint library uses undefined KiCad path variable {name!r}")
        return value

    expanded = re.sub(r"\$\{([^}]+)\}", replace, uri)
    candidate = Path(expanded)
    if not candidate.is_absolute():
        candidate = project_root / candidate
    return candidate


def _project_local_footprint_dir(project_root: Path, entry: list[Node] | None) -> Path:
    if entry is None:
        return project_root / "pcbai.pretty"
    uri = child_value(entry, "uri")
    if first_child(entry, "disabled") is not None:
        raise CommandError("existing pcbai footprint library is disabled in fp-lib-table")
    if child_value(entry, "type") != "KiCad":
        raise CommandError(f"existing pcbai footprint library type {child_value(entry, 'type')!r} is not a KiCad footprint-directory library")
    candidate = _expand_kicad_path_variables(project_root, uri)
    if candidate.suffix != ".pretty":
        raise CommandError(f"existing pcbai footprint library is not a .pretty directory: {uri}")
    try:
        candidate.resolve().relative_to(project_root.resolve())
    except ValueError as exc:
        raise CommandError(f"existing pcbai footprint library is outside the project: {uri}") from exc
    return candidate


def _relative_project_path(project_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _inverse_path(project_root: Path, value: Any) -> Path:
    path = Path(str(value))
    return path if path.is_absolute() else project_root / path


def _canonical_pcbai_entry(entry: list[Node]) -> bool:
    return (
        child_value(entry, "type") == "KiCad"
        and child_value(entry, "uri") == PCBAI_FOOTPRINT_URI
        and child_value(entry, "descr") == PCBAI_FOOTPRINT_DESCRIPTION
    )


def _add_pcbai_table_entry(table: Path) -> None:
    if table.exists():
        parsed = parse_file(table)
        if not parsed or not isinstance(parsed[0], list):
            raise CommandError(f"cannot parse KiCad footprint library table {table}")
        root = parsed[0]
    else:
        root = ["fp_lib_table", ["version", "7"]]
    if _fp_table_pcbai_entry(table) is not None:
        raise CommandError("fp-lib-table changed while adding the component")
    root.append([
        "lib",
        ["name", q("pcbai")],
        ["type", q("KiCad")],
        ["uri", q(PCBAI_FOOTPRINT_URI)],
        ["options", q("")],
        ["descr", q(PCBAI_FOOTPRINT_DESCRIPTION)],
    ])
    write_file(table, [root])


def _active_schematic_references(project: Any) -> set[str]:
    """Return references active in this project's schematic hierarchy."""
    references: set[str] = set()
    active_paths: dict[Path, set[str]] = {}
    for path, instance_path in schematic_hierarchy_instances(project.sch_path):
        active_paths.setdefault(path, set()).add(instance_path)
    for path in schematic_hierarchy_files(project.sch_path):
        parsed = parse_file(path)
        if not parsed or not isinstance(parsed[0], list):
            continue
        sheet_paths = active_paths.get(path, set())
        for symbol in children(parsed[0], "symbol"):
            instance_refs = symbol_instance_references(symbol, project.name, sheet_paths)
            if instance_refs:
                references.update(instance_refs)
            elif first_child(symbol, "instances") is None:
                ref = symbol_reference(symbol)
                if ref:
                    references.add(ref)
    return references


def _embedded_symbol_definition(sch_root: list[Node], lib_id: str) -> list[Node] | None:
    lib_symbols = first_child(sch_root, "lib_symbols")
    if lib_symbols is None:
        return None
    for symbol in children(lib_symbols, "symbol"):
        if len(symbol) >= 2 and str(symbol[1]) == lib_id:
            return symbol
    return None


def _symbol_library_candidates(project_root: Path, library: str) -> list[Path]:
    names = []
    for base in (
        project_root,
        project_root / "symbols",
        project_root / "library" / library,
        Path(__file__).resolve().parents[1] / "gen" / "data",
        *[Path(p) for p in (os.environ.get("KICAD_SYMBOL_DIR"), os.environ.get("KICAD10_SYMBOL_DIR")) if p],
        Path("/usr/share/kicad/symbols"),
        Path("/usr/local/share/kicad/symbols"),
        Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"),
    ):
        names.append(base / f"{library}.kicad_sym")
    return names


def _load_symbol_definition(project_root: Path, lib_id: str) -> list[Node]:
    if ":" not in lib_id:
        raise CommandError(f"lib_id {lib_id!r} must be in Library:Symbol form")
    library, symbol_name = lib_id.split(":", 1)
    for candidate in _symbol_library_candidates(project_root, library):
        if not candidate.exists():
            continue
        try:
            parsed = parse_file(candidate)
        except Exception as exc:
            raise CommandError(f"cannot parse symbol library {candidate}: {exc}") from exc
        root_node = parsed[0]
        if not isinstance(root_node, list):
            continue
        for symbol in children(root_node, "symbol"):
            if len(symbol) >= 2 and str(symbol[1]) in {symbol_name, lib_id}:
                definition = copy.deepcopy(symbol)
                definition[1] = q(lib_id)
                return definition
    raise CommandError(
        f"symbol definition for {lib_id!r} was not found in the schematic, project, or installed KiCad symbol libraries"
    )


def _ensure_lib_symbols(sch_root: list[Node]) -> list[Node]:
    lib_symbols = first_child(sch_root, "lib_symbols")
    if lib_symbols is not None:
        return lib_symbols
    lib_symbols = [b("lib_symbols")]
    first_symbol = next((node for node in sch_root if isinstance(node, list) and node and node[0] == "symbol"), None)
    sheet_instances = first_child(sch_root, "sheet_instances")
    anchor = first_symbol if first_symbol is not None else sheet_instances
    insert_at(sch_root, sch_root.index(anchor) if anchor is not None else len(sch_root), lib_symbols)
    return lib_symbols


def _ensure_symbol_definition(project_root: Path, sch_root: list[Node], lib_id: str) -> bool:
    if _embedded_symbol_definition(sch_root, lib_id) is not None:
        return False
    lib_symbols = _ensure_lib_symbols(sch_root)
    lib_symbols.append(_load_symbol_definition(project_root, lib_id))
    return True


def _remove_symbol_definition(sch_root: list[Node], lib_id: str) -> None:
    lib_symbols = first_child(sch_root, "lib_symbols")
    if lib_symbols is None:
        return
    for symbol in list(children(lib_symbols, "symbol")):
        if len(symbol) >= 2 and str(symbol[1]) == lib_id:
            lib_symbols.remove(symbol)
            return




def _definition_pin_numbers(definition: list[Node]) -> list[str]:
    numbers: list[str] = []
    for unit in children(definition, "symbol"):
        unit_pins = children(unit, "pin")
        if not unit_pins:
            continue
        for pin in unit_pins:
            number_node = first_child(pin, "number")
            if number_node is not None and len(number_node) > 1:
                number = str(number_node[1])
                if number not in numbers:
                    numbers.append(number)
        if numbers:
            break
    return numbers


# Keys that must not be mirrored onto the pcb footprint node: "Footprint" is
# schematic-only metadata (the pcb's footprint link is the node head itself).
SCH_ONLY_KEYS = {"Footprint", "Reference"}


def _property_inverse(node: list[Node] | None, key: str) -> dict[str, Any] | None:
    if node is None:
        return None
    existing = get_property(node, key)
    return {"existed": existing is not None, "value": existing}


def _restore_property(node: list[Node], key: str, state: dict[str, Any]) -> None:
    set_property(node, key, state["value"] if state.get("existed") else None)


class SetFieldCommand(BaseCommand):
    """Set an arbitrary field/property on a component, in schematic and pcb.

    The schematic symbol is the source of truth; user properties are mirrored
    onto the pcb footprint when one exists for the reference (KiCad does the
    same on schematic->pcb sync). Keys in SCH_ONLY_KEYS stay schematic-only.
    """

    type = "set_field"

    def __init__(self, ref: str, key: str, value: str) -> None:
        super().__init__()
        self.ref = ref
        self.key = key
        self.value = value

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "key": self.key, "value": self.value}

    def _load(self, root: Path) -> tuple[Any, Path, Any, Any, Any, Any]:
        project = open_project(root)
        sch_path = project.sch_path
        sch_parsed = parse_file(sch_path)
        found = find_symbol_in_hierarchy(project, self.ref)
        if found is not None:
            sch_path, sch_parsed, _hier_root, _symbol = found
        pcb_parsed = parse_file(project.pcb_path)
        sch_root = sch_parsed[0]
        pcb_root = pcb_parsed[0]
        assert isinstance(sch_root, list) and isinstance(pcb_root, list)
        return project, sch_path, sch_parsed, pcb_parsed, sch_root, pcb_root

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        require_annotated_reference(self.ref)
        project, _, _, _, _, pcb_root = self._load(root)
        units = symbol_property_units_inverse(project, self.ref, self.key)
        fp = find_footprint(pcb_root, self.ref)
        if not units and fp is None:
            raise CommandError(f"no component with reference {self.ref}")
        first = units[0] if units else None
        sch_state = (
            {"existed": bool(first["existed"]), "value": first["value"]}
            if first is not None
            else None
        )
        return {
            "ref": self.ref,
            "key": self.key,
            "sch": sch_state,
            "sch_units": units,
            "pcb": _property_inverse(fp, self.key) if self.key not in SCH_ONLY_KEYS else None,
        }

    def _write(
        self,
        root: Path,
        key: str,
        sch_state: dict[str, Any] | None,
        pcb_state: dict[str, Any] | None,
        forward_value: str | None = None,
        sch_units: list[dict[str, Any]] | None = None,
    ) -> None:
        project, sch_path, sch_parsed, pcb_parsed, sch_root, pcb_root = self._load(root)
        symbol = find_symbol(sch_root, self.ref)
        fp = find_footprint(pcb_root, self.ref)
        if symbol is None and not sch_units and fp is None:
            raise CommandError(f"no component with reference {self.ref}")
        changed_sch = changed_pcb = False
        if forward_value is not None:
            set_symbol_property_in_hierarchy(project, self.ref, key, forward_value)
        elif sch_units:
            restore_symbol_property_units(sch_units, self.ref, key, project.path)
        elif sch_state is not None and symbol is not None:
            _restore_property(symbol, key, sch_state)
            changed_sch = True
        if key not in SCH_ONLY_KEYS and fp is not None:
            if forward_value is not None:
                set_property(fp, key, forward_value)
            elif pcb_state is not None:
                _restore_property(fp, key, pcb_state)
            changed_pcb = True
        if changed_sch:
            write_file(sch_path, sch_parsed)
        if changed_pcb:
            write_file(project.pcb_path, pcb_parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        self._write(root, self.key, self.inverse.get("sch"), self.inverse.get("pcb"), forward_value=self.value, sch_units=self.inverse.get("sch_units"))

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        self._write(root, self.inverse["key"], self.inverse.get("sch"), self.inverse.get("pcb"), sch_units=self.inverse.get("sch_units"))

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SetFieldCommand:
        cmd = cls(ref=params["ref"], key=params["key"], value=params["value"])
        cmd.inverse = inverse
        return cmd


class SetValueCommand(SetFieldCommand):
    """Set a component's Value field."""

    type = "set_value"

    def __init__(self, ref: str, value: str) -> None:
        super().__init__(ref=ref, key="Value", value=value)

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "value": self.value}

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SetValueCommand:
        cmd = cls(ref=params["ref"], value=params["value"])
        cmd.inverse = inverse
        return cmd


class AssignLcscCommand(SetFieldCommand):
    """Assign an LCSC part number to a component."""

    type = "assign_lcsc"

    def __init__(self, ref: str, lcsc: str) -> None:
        super().__init__(ref=ref, key="LCSC", value=lcsc)

    @property
    def lcsc(self) -> str:
        return self.value

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "lcsc": self.value}

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> AssignLcscCommand:
        cmd = cls(ref=params["ref"], lcsc=params["lcsc"])
        cmd.inverse = inverse
        return cmd


class ClearLcscCommand(BaseCommand):
    """Clear every supported LCSC supplier-property alias as one undoable edit."""

    type = "clear_lcsc"
    aliases = ("LCSC", "LCSC Part #", "LCSC Part")

    def __init__(self, ref: str) -> None:
        super().__init__()
        self.ref = ref

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        require_annotated_reference(self.ref)
        return {
            key: SetFieldCommand(ref=self.ref, key=key, value="").compute_inverse(root)
            for key in self.aliases
        }

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        for key in self.aliases:
            command = SetFieldCommand(ref=self.ref, key=key, value="")
            command.inverse = self.inverse[key]
            command.apply(root)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        for key in reversed(self.aliases):
            command = SetFieldCommand(ref=self.ref, key=key, value="")
            command.inverse = self.inverse[key]
            command.apply_inverse(root)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> ClearLcscCommand:
        cmd = cls(ref=params["ref"])
        cmd.inverse = inverse
        return cmd


class SetFootprintPropCommand(SetFieldCommand):
    """Set the Footprint field on the schematic symbol.

    This is schematic-only by design: the pcb-side footprint link is the
    footprint node itself and is re-synced from the netlist, never edited in
    place (editing it would desynchronise geometry from the library part).
    """

    type = "set_footprint"

    def __init__(self, ref: str, footprint: str) -> None:
        super().__init__(ref=ref, key="Footprint", value=footprint)

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "footprint": self.value}

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SetFootprintPropCommand:
        cmd = cls(ref=params["ref"], footprint=params["footprint"])
        cmd.inverse = inverse
        return cmd


def _schematic_symbol_uuid(symbol: list[Node]) -> str | None:
    uuid_node = first_child(symbol, "uuid")
    return str(uuid_node[1]) if uuid_node is not None and len(uuid_node) > 1 else None


def _dnp_state(symbol: list[Node]) -> dict[str, Any]:
    node = first_child(symbol, "dnp")
    if node is None:
        return {"existed": False, "value": None}
    value = str(node[1]) if len(node) > 1 else "yes"
    return {"existed": True, "value": value}


def _set_symbol_dnp(symbol: list[Node], state: dict[str, Any] | None, dnp: bool | None = None) -> None:
    for node in list(children(symbol, "dnp")):
        symbol.remove(node)
    if state is not None:
        if state.get("existed"):
            symbol.append([b("dnp"), b(str(state.get("value") or "yes"))])
    elif dnp is not None:
        symbol.append([b("dnp"), b("yes" if dnp else "no")])


def _dnp_units_inverse(project: Any, ref: str) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    per_file_index: dict[Path, int] = {}
    project_root = Path(project.path).resolve()
    for path, _parsed, _root, symbol in find_symbols_in_hierarchy(project, ref):
        index = per_file_index.get(path, 0)
        per_file_index[path] = index + 1
        try:
            stored_path = path.resolve().relative_to(project_root).as_posix()
        except ValueError:
            stored_path = str(path)
        state = _dnp_state(symbol)
        units.append({
            "path": stored_path,
            "uuid": _schematic_symbol_uuid(symbol),
            "index": index,
            "existed": state["existed"],
            "value": state["value"],
        })
    return units


def _preflight_schematic_writes(paths: list[Path]) -> None:
    for path in paths:
        try:
            with open(path, "r+b"):
                pass
        except OSError as exc:
            raise CommandError(f"cannot write schematic sheet {path}: {exc}") from exc


def _set_dnp_in_hierarchy(project: Any, ref: str, dnp: bool) -> int:
    matches = find_symbols_in_hierarchy(project, ref)
    parsed_by_path: dict[Path, list[Node]] = {}
    for path, parsed, _root, _symbol in matches:
        parsed_by_path[path] = parsed
    _preflight_schematic_writes(list(parsed_by_path))
    for _path, _parsed, _root, symbol in matches:
        _set_symbol_dnp(symbol, None, dnp)
    for path, parsed in parsed_by_path.items():
        write_file(path, parsed)
    return len(matches)


def _restore_dnp_units(units: list[dict[str, Any]], ref: str, project_root: Path) -> int:
    parsed_by_path: dict[Path, list[Node]] = {}
    paths: list[Path] = []
    for unit in units:
        path = Path(str(unit["path"]))
        if not path.is_absolute():
            path = project_root / path
        if path not in paths:
            paths.append(path)
        if path not in parsed_by_path:
            parsed_by_path[path] = parse_file(path)
    _preflight_schematic_writes(paths)
    changed: set[Path] = set()
    restored = 0
    for unit in units:
        path = Path(str(unit["path"]))
        if not path.is_absolute():
            path = project_root / path
        parsed = parsed_by_path[path]
        if not parsed or not isinstance(parsed[0], list):
            continue
        root_node = parsed[0]
        from ..kicad.project import symbol_reference

        all_symbols = list(children(root_node, "symbol"))
        units_in_file = [symbol for symbol in all_symbols if symbol_reference(symbol) == ref]
        target = None
        uuid = unit.get("uuid")
        if uuid:
            target = next((item for item in all_symbols if _schematic_symbol_uuid(item) == uuid), None)
        if target is None:
            index = int(unit.get("index", 0))
            if 0 <= index < len(units_in_file):
                target = units_in_file[index]
        if target is None:
            continue
        _set_symbol_dnp(target, {"existed": unit.get("existed"), "value": unit.get("value")})
        changed.add(path)
        restored += 1
    for path in changed:
        write_file(path, parsed_by_path[path])
    return restored


class SetDnpCommand(BaseCommand):
    """Mark a component do-not-populate in schematic and pcb."""

    type = "set_dnp"

    def __init__(self, ref: str, dnp: bool) -> None:
        super().__init__()
        self.ref = ref
        self.dnp = bool(dnp)

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref, "dnp": self.dnp}

    def _sch_state(self, symbol: list[Node] | None) -> dict[str, Any] | None:
        if symbol is None:
            return None
        node = first_child(symbol, "dnp")
        if node is None:
            return {"existed": False, "value": None}
        value = str(node[1]) if len(node) > 1 else "yes"
        return {"existed": True, "value": value}

    def _pcb_state(self, fp: list[Node] | None) -> dict[str, Any] | None:
        if fp is None:
            return None
        attr = first_child(fp, "attr")
        tokens = [str(item) for item in attr[1:]] if attr is not None else []
        return {"attr_existed": attr is not None, "tokens": tokens}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = open_project(root)
        pcb_root = parse_file(project.pcb_path)[0]
        assert isinstance(pcb_root, list)
        fp = find_footprint(pcb_root, self.ref)
        units = _dnp_units_inverse(project, self.ref)
        if not units and fp is None:
            raise CommandError(f"no component with reference {self.ref}")
        first = units[0] if units else None
        return {
            "ref": self.ref,
            "sch": {"existed": bool(first["existed"]), "value": first["value"]} if first is not None else None,
            "sch_units": units,
            "pcb": self._pcb_state(fp),
        }

    def _write(self, root: Path, dnp: bool | None, inverse: dict[str, Any] | None) -> None:
        project = open_project(root)
        pcb_parsed = parse_file(project.pcb_path)
        pcb_root = pcb_parsed[0]
        assert isinstance(pcb_root, list)
        fp = find_footprint(pcb_root, self.ref)

        schematic_matches = 0
        if inverse is not None and inverse.get("sch_units") is not None:
            schematic_matches = _restore_dnp_units(inverse.get("sch_units", []), self.ref, project.path)
        elif inverse is None and dnp is not None:
            schematic_matches = _set_dnp_in_hierarchy(project, self.ref, dnp)
        elif inverse is not None:
            # Backwards compatibility for journals written before DNP tracked
            # split/hierarchical units. Those journals only knew the root sheet.
            sch_parsed = parse_file(project.sch_path)
            sch_root = sch_parsed[0]
            assert isinstance(sch_root, list)
            symbol = find_symbol(sch_root, self.ref)
            if symbol is not None:
                _set_symbol_dnp(symbol, inverse.get("sch"))
                write_file(project.sch_path, sch_parsed)
                schematic_matches = 1
        if schematic_matches == 0 and fp is None:
            raise CommandError(f"no component with reference {self.ref}")

        if fp is not None:
            attr = first_child(fp, "attr")
            if inverse is not None:
                state = inverse.get("pcb")
                if state is not None:
                    if attr is not None:
                        fp.remove(attr)
                    if state.get("attr_existed") or state.get("tokens"):
                        fp.append([b("attr"), *[b(t) for t in state.get("tokens", [])]])
            else:
                tokens = [str(item) for item in attr[1:]] if attr is not None else []
                tokens = [t for t in tokens if t != "dnp"]
                if dnp:
                    tokens.append("dnp")
                if attr is not None:
                    fp.remove(attr)
                if tokens:
                    fp.append([b("attr"), *[b(t) for t in tokens]])
            write_file(project.pcb_path, pcb_parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        self._write(root, self.dnp, None)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        self._write(root, None, self.inverse)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SetDnpCommand:
        cmd = cls(ref=params["ref"], dnp=bool(params.get("dnp", True)))
        cmd.inverse = inverse
        return cmd


class SwapPartCommand(BaseCommand):
    """Swap a component to a different part: LCSC plus optional value/footprint.

    One journal entry covers the whole swap so a single undo restores the
    original part completely.
    """

    type = "swap_part"

    def __init__(self, ref: str, lcsc: str, value: str | None = None, footprint: str | None = None) -> None:
        super().__init__()
        self.ref = ref
        self.lcsc = lcsc
        self.value = value
        self.footprint = footprint

    def params(self) -> dict[str, Any]:
        out: dict[str, Any] = {"ref": self.ref, "lcsc": self.lcsc}
        if self.value is not None:
            out["value"] = self.value
        if self.footprint is not None:
            out["footprint"] = self.footprint
        return out

    def _writes(self) -> dict[str, str]:
        writes = {"LCSC": self.lcsc}
        if self.value is not None:
            writes["Value"] = self.value
        if self.footprint is not None:
            writes["Footprint"] = self.footprint
        return writes

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = open_project(root)
        sch_root = parse_file(project.sch_path)[0]
        pcb_root = parse_file(project.pcb_path)[0]
        assert isinstance(sch_root, list) and isinstance(pcb_root, list)
        symbol = find_symbol(sch_root, self.ref)
        fp = find_footprint(pcb_root, self.ref)
        units_by_key = {key: symbol_property_units_inverse(project, self.ref, key) for key in self._writes()}
        if not any(units_by_key.values()) and fp is None:
            raise CommandError(f"no component with reference {self.ref}")
        prior: dict[str, Any] = {}
        for key in self._writes():
            prior[key] = {
                "sch": _property_inverse(symbol, key),
                "pcb": _property_inverse(fp, key) if key not in SCH_ONLY_KEYS else None,
            }
        return {"ref": self.ref, "prior": prior, "sch_units": units_by_key}

    def _run(self, root: Path, forward: bool) -> None:
        project = open_project(root)
        pcb_parsed = parse_file(project.pcb_path)
        pcb_root = pcb_parsed[0]
        assert isinstance(pcb_root, list)
        fp = find_footprint(pcb_root, self.ref)
        writes = self._writes()
        inverse = self.inverse or {}
        units_by_key = inverse.get("sch_units", {}) if isinstance(inverse, dict) else {}
        legacy_root_writes: dict[str, dict[str, Any]] = {}

        for key, new_value in writes.items():
            if forward:
                matches = set_symbol_property_in_hierarchy(project, self.ref, key, new_value)
                if matches == 0 and fp is None:
                    raise CommandError(f"no component with reference {self.ref}")
                if key not in SCH_ONLY_KEYS and fp is not None:
                    set_property(fp, key, new_value)
            else:
                prior = inverse["prior"][key]
                units = units_by_key.get(key)
                if units is not None:
                    restore_symbol_property_units(units, self.ref, key, project.path)
                else:
                    # Backwards compatibility for pre-hierarchy journals.
                    legacy_root_writes[key] = prior
                if key not in SCH_ONLY_KEYS and fp is not None and prior.get("pcb") is not None:
                    _restore_property(fp, key, prior["pcb"])

        if legacy_root_writes:
            sch_parsed = parse_file(project.sch_path)
            sch_root = sch_parsed[0]
            assert isinstance(sch_root, list)
            symbol = find_symbol(sch_root, self.ref)
            if symbol is not None:
                for key, prior in legacy_root_writes.items():
                    if prior.get("sch") is not None:
                        _restore_property(symbol, key, prior["sch"])
                write_file(project.sch_path, sch_parsed)
        if fp is not None:
            write_file(project.pcb_path, pcb_parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        self._run(root, forward=True)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        self._run(root, forward=False)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> SwapPartCommand:
        cmd = cls(
            ref=params["ref"],
            lcsc=params["lcsc"],
            value=params.get("value"),
            footprint=params.get("footprint"),
        )
        cmd.inverse = inverse
        return cmd


class AddComponentCommand(BaseCommand):
    """Add a schematic symbol instance for a new component.

    The pcb footprint is *not* added here on purpose: pcb placement derives
    from netlist sync, so generation adds the symbol first and the footprint
    appears when the netlist is applied to the pcb.
    """

    type = "add_component"

    def __init__(
        self,
        ref: str,
        lib_id: str,
        value: str,
        x: float,
        y: float,
        rotation: float = 0.0,
        footprint: str | None = None,
        lcsc: str | None = None,
        dnp: bool = False,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__()
        self.ref = ref
        self.lib_id = lib_id
        self.value = value
        self.x = x
        self.y = y
        self.rotation = rotation
        self.footprint = footprint
        self.lcsc = lcsc
        self.dnp = dnp
        self.fields = fields or {}

    def params(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "ref": self.ref,
            "lib_id": self.lib_id,
            "value": self.value,
            "x": self.x,
            "y": self.y,
            "rotation": self.rotation,
            "dnp": self.dnp,
        }
        if self.footprint:
            out["footprint"] = self.footprint
        if self.lcsc:
            out["lcsc"] = self.lcsc
        if self.fields:
            out["fields"] = dict(self.fields)
        return out

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = open_project(root)
        sch_root = parse_file(project.sch_path)[0]
        assert isinstance(sch_root, list)
        if self.ref in _active_schematic_references(project):
            raise CommandError(f"component {self.ref} already exists in the schematic hierarchy")
        for footprint in pcb_footprints(project.pcb_path):
            if footprint_reference(footprint) == self.ref:
                raise CommandError(f"component {self.ref} already exists on the PCB")
        if _embedded_symbol_definition(sch_root, self.lib_id) is None:
            # Validate before mutating that the definition can actually be embedded.
            _load_symbol_definition(project.path, self.lib_id)
            added_lib_symbol = True
        else:
            added_lib_symbol = False
        inverse: dict[str, Any] = {"ref": self.ref, "sch_uuid": None, "added_lib_symbol": added_lib_symbol}
        footprint_inverse = self._footprint_inverse(project.path)
        inverse.update(footprint_inverse)
        return inverse

    def _footprint_inverse(self, project_root: Path) -> dict[str, Any]:
        if not self.footprint or (":" in self.footprint and not self.footprint.startswith("pcbai:")):
            return {}
        footprint_name = self.footprint.split(":")[-1]
        source = Path(__file__).resolve().parents[1] / "gen" / "data" / "footprints" / f"{footprint_name}.kicad_mod"
        table = project_root / "fp-lib-table"
        entry = _fp_table_pcbai_entry(table)
        target_dir = _project_local_footprint_dir(project_root, entry)
        target = target_dir / source.name
        if not target.exists() and not source.exists():
            raise CommandError(f"footprint {self.footprint!r} is not present in the project or the vendored pcbai footprint library")
        inverse: dict[str, Any] = {
            "fp_table": _relative_project_path(project_root, table),
            "fp_table_existed": table.exists(),
            "added_fp_table_entry": entry is None,
        }
        if not target.exists():
            inverse["added_footprint"] = _relative_project_path(project_root, target)
            inverse["added_footprint_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
        return inverse

    def _ensure_pcbai_footprint(self, project_root: Path) -> None:
        if not self.inverse or not self.footprint or (":" in self.footprint and not self.footprint.startswith("pcbai:")):
            return
        footprint_name = self.footprint.split(":")[-1]
        source = Path(__file__).resolve().parents[1] / "gen" / "data" / "footprints" / f"{footprint_name}.kicad_mod"
        table = project_root / "fp-lib-table"
        target_dir = _project_local_footprint_dir(project_root, _fp_table_pcbai_entry(table))
        target = target_dir / source.name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
        if self.inverse.get("added_fp_table_entry"):
            _add_pcbai_table_entry(table)

    def _symbol_node(self, uuid: str, definition: list[Node], project_name: str, root_uuid: str) -> list[Node]:
        node: list[Node] = [
            b("symbol"),
            [b("lib_id"), q(self.lib_id)],
            [b("at"), num(self.x), num(self.y), num(self.rotation)],
            [b("unit"), b("1")],
            [b("body_style"), b("1")],
            [b("exclude_from_sim"), b("no")],
            [b("in_bom"), b("yes")],
            [b("on_board"), b("yes")],
            [b("in_pos_files"), b("yes")],
        ]
        if self.dnp:
            node.append([b("dnp"), b("yes")])
        def property_node(name: str, value: str, y_offset: float, hide: bool = False) -> list[Node]:
            property_node_out: list[Node] = [b("property"), q(name), q(value)]
            if hide:
                property_node_out.append([b("hide"), b("yes")])
            property_node_out.extend([
                [b("at"), num(self.x), num(self.y + y_offset), num(0)],
                [b("effects"), [b("font"), [b("size"), num(1.27), num(1.27)]]],
            ])
            return property_node_out

        node.append([b("uuid"), q(uuid)])
        node.append(property_node("Reference", self.ref, -2.0))
        node.append(property_node("Value", self.value, 2.0))
        hidden_index = 4.0
        if self.footprint:
            node.append(property_node("Footprint", self.footprint, hidden_index, hide=True))
            hidden_index += 2.0
        if self.lcsc:
            node.append(property_node("LCSC", self.lcsc, hidden_index, hide=True))
            hidden_index += 2.0
        for key, value in self.fields.items():
            node.append(property_node(key, value, hidden_index, hide=True))
            hidden_index += 2.0
        for pin_number in _definition_pin_numbers(definition):
            node.append([b("pin"), q(pin_number), [b("uuid"), q(new_uuid())]])
        node.append([
            b("instances"),
            [b("project"), q(project_name), [b("path"), q(f"/{root_uuid}"), [b("reference"), q(self.ref)], [b("unit"), b("1")]]],
        ])
        return node

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project = open_project(root)
        parsed = parse_file(project.sch_path)
        sch_root = parsed[0]
        assert isinstance(sch_root, list)
        if find_symbol(sch_root, self.ref) is not None:
            raise CommandError(f"component {self.ref} already exists in the schematic")
        self._ensure_pcbai_footprint(project.path)
        added_lib_symbol = _ensure_symbol_definition(project.path, sch_root, self.lib_id)
        if "added_lib_symbol" not in self.inverse:
            self.inverse["added_lib_symbol"] = added_lib_symbol
        uuid = self.inverse.get("sch_uuid") or new_uuid()
        self.inverse["sch_uuid"] = uuid
        sheet_instances = first_child(sch_root, "sheet_instances")
        index = sch_root.index(sheet_instances) if sheet_instances is not None else len(sch_root)
        definition = _embedded_symbol_definition(sch_root, self.lib_id)
        if definition is None:
            raise CommandError(f"symbol definition for {self.lib_id!r} was not embedded in the schematic")
        root_uuid_node = first_child(sch_root, "uuid")
        root_uuid = str(root_uuid_node[1]) if root_uuid_node is not None and len(root_uuid_node) > 1 else new_uuid()
        insert_at(sch_root, index, self._symbol_node(uuid, definition, project.name, root_uuid))
        write_file(project.sch_path, parsed)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None or not self.inverse.get("sch_uuid"):
            raise CommandError("command has no recorded inverse")
        project = open_project(root)

        footprint_path: Path | None = None
        if self.inverse.get("added_footprint"):
            footprint_path = _inverse_path(project.path, self.inverse["added_footprint"])
            expected_hash = str(self.inverse.get("added_footprint_sha256") or "")
            if footprint_path.exists() and hashlib.sha256(footprint_path.read_bytes()).hexdigest() != expected_hash:
                raise CommandError(f"cannot undo add_component: footprint file changed after insertion: {footprint_path}")

        table_path: Path | None = None
        table_root: list[Node] | None = None
        table_entry: list[Node] | None = None
        if self.inverse.get("added_fp_table_entry") and self.inverse.get("fp_table"):
            table_path = _inverse_path(project.path, self.inverse["fp_table"])
            if table_path.exists():
                parsed_table = parse_file(table_path)
                if parsed_table and isinstance(parsed_table[0], list):
                    table_root = parsed_table[0]
                    table_entry = _fp_table_pcbai_entry(table_path)
                    if table_entry is not None and not _canonical_pcbai_entry(table_entry):
                        raise CommandError(f"cannot undo add_component: pcbai footprint library entry changed after insertion: {table_path}")

        parsed = parse_file(project.sch_path)
        sch_root = parsed[0]
        assert isinstance(sch_root, list)
        if not remove_by_uuid(sch_root, "symbol", self.inverse["sch_uuid"]):
            raise CommandError(f"cannot undo add_component: symbol uuid {self.inverse['sch_uuid']} not found")
        if self.inverse.get("added_lib_symbol"):
            _remove_symbol_definition(sch_root, self.lib_id)
        write_file(project.sch_path, parsed)

        if footprint_path is not None:
            footprint_path.unlink(missing_ok=True)
        if table_path is not None and table_root is not None and table_entry is not None:
            table_root.remove(table_entry)
            remaining_libs = list(children(table_root, "lib"))
            if not remaining_libs and not self.inverse.get("fp_table_existed"):
                table_path.unlink(missing_ok=True)
            else:
                write_file(table_path, [table_root])

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> AddComponentCommand:
        cmd = cls(
            ref=params["ref"],
            lib_id=params["lib_id"],
            value=params["value"],
            x=float(params["x"]),
            y=float(params["y"]),
            rotation=float(params.get("rotation") or 0.0),
            footprint=params.get("footprint"),
            lcsc=params.get("lcsc"),
            dnp=bool(params.get("dnp", False)),
            fields=params.get("fields"),
        )
        cmd.inverse = inverse
        return cmd


class RemoveComponentCommand(BaseCommand):
    """Remove a component's schematic symbol and pcb footprint (if present)."""

    type = "remove_component"

    def __init__(self, ref: str) -> None:
        super().__init__()
        self.ref = ref

    def params(self) -> dict[str, Any]:
        return {"ref": self.ref}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        project = open_project(root)
        sch_root = parse_file(project.sch_path)[0]
        pcb_root = parse_file(project.pcb_path)[0]
        assert isinstance(sch_root, list) and isinstance(pcb_root, list)
        symbol = find_symbol(sch_root, self.ref)
        fp = find_footprint(pcb_root, self.ref)
        if symbol is None and fp is None:
            raise CommandError(f"no component with reference {self.ref}")
        inverse: dict[str, Any] = {"ref": self.ref, "sch": None, "pcb": None}
        if symbol is not None:
            inverse["sch"] = {"node": serialize_node(symbol), "index": sch_root.index(symbol)}
        if fp is not None:
            inverse["pcb"] = {"node": serialize_node(fp), "index": pcb_root.index(fp)}
        return inverse

    def _remove(self, root: Path) -> None:
        project = open_project(root)
        sch_parsed = parse_file(project.sch_path)
        pcb_parsed = parse_file(project.pcb_path)
        sch_root = sch_parsed[0]
        pcb_root = pcb_parsed[0]
        assert isinstance(sch_root, list) and isinstance(pcb_root, list)
        symbol = find_symbol(sch_root, self.ref)
        fp = find_footprint(pcb_root, self.ref)
        if symbol is None and fp is None:
            raise CommandError(f"no component with reference {self.ref}")
        if symbol is not None:
            sch_root.remove(symbol)
            write_file(project.sch_path, sch_parsed)
        if fp is not None:
            pcb_root.remove(fp)
            write_file(project.pcb_path, pcb_parsed)

    def _restore(self, root: Path) -> None:
        assert self.inverse is not None
        project = open_project(root)
        if self.inverse.get("sch"):
            sch_parsed = parse_file(project.sch_path)
            sch_root = sch_parsed[0]
            assert isinstance(sch_root, list)
            state = self.inverse["sch"]
            insert_at(sch_root, int(state["index"]), deserialize_node(state["node"]))
            write_file(project.sch_path, sch_parsed)
        if self.inverse.get("pcb"):
            pcb_parsed = parse_file(project.pcb_path)
            pcb_root = pcb_parsed[0]
            assert isinstance(pcb_root, list)
            state = self.inverse["pcb"]
            insert_at(pcb_root, int(state["index"]), deserialize_node(state["node"]))
            write_file(project.pcb_path, pcb_parsed)

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        self._remove(root)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None:
            raise CommandError("command has no recorded inverse")
        self._restore(root)

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> RemoveComponentCommand:
        cmd = cls(ref=params["ref"])
        cmd.inverse = inverse
        return cmd


def _remove_nodes_by_uuid(root: Path, file_attr: str, node_type: str, uuids: list[str]) -> None:
    project = open_project(root)
    path = getattr(project, file_attr)
    parsed = parse_file(path)
    root_node = parsed[0]
    assert isinstance(root_node, list)
    missing = [u for u in uuids if not remove_by_uuid(root_node, node_type, u)]
    if missing:
        raise CommandError(f"cannot undo: {node_type} node(s) with uuid {missing} not found")
    write_file(path, parsed)


class WireCommand(BaseCommand):
    """Place wire segment(s) on the schematic between consecutive points."""

    type = "wire"

    def __init__(self, points: list[list[float]]) -> None:
        super().__init__()
        if len(points) < 2:
            raise CommandError("wire needs at least two points")
        self.points = [[float(x), float(y)] for x, y in points]

    def params(self) -> dict[str, Any]:
        return {"points": [list(p) for p in self.points]}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        return {"uuids": []}

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project = open_project(root)
        parsed = parse_file(project.sch_path)
        sch_root = parsed[0]
        assert isinstance(sch_root, list)
        uuids: list[str] = self.inverse.get("uuids") or []
        if not uuids:
            uuids = [new_uuid() for _ in range(len(self.points) - 1)]
            self.inverse["uuids"] = uuids
        sheet_instances = first_child(sch_root, "sheet_instances")
        index = sch_root.index(sheet_instances) if sheet_instances is not None else len(sch_root)
        for seg_index, (start, end) in enumerate(zip(self.points, self.points[1:], strict=False)):
            wire: list[Node] = [
                b("wire"),
                [b("pts"), [b("xy"), num(start[0]), num(start[1])], [b("xy"), num(end[0]), num(end[1])]],
                [b("stroke"), [b("width"), num(0)], [b("type"), b("default")]],
                [b("uuid"), q(uuids[seg_index])],
            ]
            insert_at(sch_root, index + seg_index, wire)
        write_file(project.sch_path, parsed)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None or not self.inverse.get("uuids"):
            raise CommandError("command has no recorded inverse")
        _remove_nodes_by_uuid(root, "sch_path", "wire", list(self.inverse["uuids"]))

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> WireCommand:
        cmd = cls(points=[[float(x), float(y)] for x, y in params["points"]])
        cmd.inverse = inverse
        return cmd


class LabelCommand(BaseCommand):
    """Place a net label on the schematic."""

    type = "label"

    def __init__(self, text: str, x: float, y: float, rotation: float = 0.0) -> None:
        super().__init__()
        if not text:
            raise CommandError("label text must not be empty")
        self.text = text
        self.x = x
        self.y = y
        self.rotation = rotation

    def params(self) -> dict[str, Any]:
        return {"text": self.text, "x": self.x, "y": self.y, "rotation": self.rotation}

    def compute_inverse(self, root: Path) -> dict[str, Any]:
        return {"uuid": None}

    def apply(self, root: Path) -> None:
        if self.inverse is None:
            self.inverse = self.compute_inverse(root)
        project = open_project(root)
        parsed = parse_file(project.sch_path)
        sch_root = parsed[0]
        assert isinstance(sch_root, list)
        uuid = self.inverse.get("uuid") or new_uuid()
        self.inverse["uuid"] = uuid
        # Schematic at nodes require the rotation token even when it is 0;
        # omitting it makes KiCad fail to load the file.
        at_node: list[Node] = [b("at"), num(self.x), num(self.y), num(self.rotation)]
        label: list[Node] = [
            b("label"),
            q(self.text),
            at_node,
            [b("effects"), [b("font"), [b("size"), num(1.27), num(1.27)], [b("thickness"), num(0.15)]]],
            [b("uuid"), q(uuid)],
        ]
        sheet_instances = first_child(sch_root, "sheet_instances")
        index = sch_root.index(sheet_instances) if sheet_instances is not None else len(sch_root)
        insert_at(sch_root, index, label)
        write_file(project.sch_path, parsed)

    def apply_inverse(self, root: Path) -> None:
        if self.inverse is None or not self.inverse.get("uuid"):
            raise CommandError("command has no recorded inverse")
        _remove_nodes_by_uuid(root, "sch_path", "label", [self.inverse["uuid"]])

    @classmethod
    def from_params(cls, params: dict[str, Any], inverse: dict[str, Any] | None) -> LabelCommand:
        cmd = cls(
            text=params["text"],
            x=float(params["x"]),
            y=float(params["y"]),
            rotation=float(params.get("rotation") or 0.0),
        )
        cmd.inverse = inverse
        return cmd
