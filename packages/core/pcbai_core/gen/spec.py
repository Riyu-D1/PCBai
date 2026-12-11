"""Versioned Spec validation for the generation pipeline.

The Spec is the contract between a host agent (which turns intent into YAML)
and the deterministic generator. Validation errors are written for humans:
they say what is wrong, where, and what the valid options are.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SPEC_VERSION = 1

BLOCK_TYPES = [
    "usbc_sink_5v",
    "ldo_3v3",
    "esp32s3_wroom1",
    "header_gpio",
    "led_indicator",
    "button",
    "i2c_pullups",
    "swd_uart_header",
    "mounting_holes",
    "buck_3v3",
    "lipo_charger_protect",
    "rp2040_core",
    "stm32g0_core",
    "rs485_transceiver",
    "can_transceiver",
    "opamp_audio_stage",
    "hbridge_driver",
    "relay_channel",
    "i2c_sensor_header",
    "qwiic_connector",
    "tvs_input_protection",
    "screw_terminal",
]

POWER_INPUTS = ["usbc_5v", "barrel_12v", "lipo", "header"]
RAIL_SOURCES = ["ldo", "buck", "input"]
SHAPES = ["rect", "rounded"]
FAB_PRESETS = ["jlcpcb_2layer", "jlcpcb_4layer"]


@dataclass
class SpecError:
    path: str
    message: str

    def render(self) -> str:
        return f"{self.path}: {self.message}"


@dataclass
class ValidatedSpec:
    raw: dict[str, Any]
    board: dict[str, Any]
    power: dict[str, Any]
    blocks: list[dict[str, Any]]
    connections: list[dict[str, str]]
    constraints: dict[str, Any] = field(default_factory=dict)


def _type_name(value: Any) -> str:
    return type(value).__name__


def safe_project_filename_stem(name: str) -> bool:
    """Whether a project name is a single portable file-name stem."""
    return (
        bool(name.strip())
        and name not in {".", ".."}
        and "/" not in name
        and "\\" not in name
        and ":" not in name
    )


def validate_spec(data: Any, search_paths: list[str | Path] | None = None) -> tuple[ValidatedSpec | None, list[str]]:
    errors: list[SpecError] = []

    from .blocks import known_block_types  # local import to avoid a cycle

    available_block_types = known_block_types(search_paths)

    def err(path: str, message: str) -> None:
        errors.append(SpecError(path, message))

    if not isinstance(data, dict):
        return None, [f"spec: expected a mapping at the top level, got {_type_name(data)}"]

    version = data.get("spec_version")
    if version is None:
        err("spec_version", f"missing; current spec_version is {SPEC_VERSION}")
    elif version != SPEC_VERSION:
        err(
            "spec_version",
            f"unsupported version {version!r}; this pcbai supports spec_version {SPEC_VERSION}",
        )

    board = data.get("board")
    if not isinstance(board, dict):
        err("board", "missing or not a mapping; expected e.g. board: {name: my-board, layers: 2}")
        board = {}
    board_name = board.get("name")
    if not board_name:
        err("board.name", "missing; give the board a name (used for file names)")
    elif not isinstance(board_name, str) or not safe_project_filename_stem(board_name):
        err(
            "board.name",
            "must be a plain file-name stem without path separators or ':'; it is not allowed to contain '/', '\\', or be '.'/'..'",
        )
    size = board.get("size_mm", "auto")
    if size != "auto":
        if (
            not isinstance(size, list)
            or len(size) != 2
            or not all(isinstance(v, (int, float)) and v > 0 for v in size)
        ):
            err("board.size_mm", "expected [width, height] in mm as positive numbers, or 'auto'")
        elif size[0] < 10 or size[1] < 10:
            err("board.size_mm", "board smaller than 10x10mm is below JLCPCB minimums")
    layers = board.get("layers", 2)
    if layers not in (2, 4):
        err("board.layers", f"expected 2 or 4, got {layers!r}")
    shape = board.get("shape", "rect")
    if shape not in SHAPES:
        err("board.shape", f"unknown shape {shape!r}; valid: {', '.join(SHAPES)}")
    stackup_preset = board.get("stackup_preset")
    if stackup_preset is not None and stackup_preset not in FAB_PRESETS:
        err("board.stackup_preset", f"unknown fabrication preset {stackup_preset!r}; valid: {', '.join(FAB_PRESETS)}")
    mh = board.get("mounting_holes")
    if mh is not None:
        if not isinstance(mh, dict):
            err("board.mounting_holes", "expected a mapping {count, diameter_mm}")
        else:
            count = mh.get("count", 0)
            dia = mh.get("diameter_mm", 3.2)
            if not isinstance(count, int) or count < 0 or count > 12:
                err("board.mounting_holes.count", "expected an integer between 0 and 12")
            if not isinstance(dia, (int, float)) or dia <= 0 or dia > 10:
                err("board.mounting_holes.diameter_mm", "expected a diameter in mm between 0 and 10")

    power = data.get("power")
    if not isinstance(power, dict):
        err("power", "missing; expected e.g. power: {input: usbc_5v, rails: [...]}")
        power = {}
    else:
        pin = power.get("input")
        if pin not in POWER_INPUTS:
            err("power.input", f"unknown input {pin!r}; valid: {', '.join(POWER_INPUTS)}")
        rails = power.get("rails")
        if not isinstance(rails, list) or not rails:
            err("power.rails", "expected at least one rail, e.g. {name: '3V3', v: 3.3, i_max_a: 0.6, source: ldo}")
        else:
            seen_rails: set[str] = set()
            for i, rail in enumerate(rails):
                path = f"power.rails[{i}]"
                if not isinstance(rail, dict):
                    err(path, "expected a mapping {name, v, i_max_a, source}")
                    continue
                name = rail.get("name")
                if not name or not isinstance(name, str):
                    err(f"{path}.name", "missing; rails need a name like '3V3'")
                elif name in seen_rails:
                    err(f"{path}.name", f"duplicate rail name {name!r}")
                else:
                    seen_rails.add(str(name))
                v = rail.get("v")
                if not isinstance(v, (int, float)) or v <= 0 or v > 48:
                    err(f"{path}.v", "expected a voltage in volts, 0 < v <= 48")
                imax = rail.get("i_max_a")
                if not isinstance(imax, (int, float)) or imax <= 0:
                    err(f"{path}.i_max_a", "expected a current limit in amps > 0")
                src = rail.get("source")
                if src not in RAIL_SOURCES:
                    err(f"{path}.source", f"unknown source {src!r}; valid: {', '.join(RAIL_SOURCES)}")

    blocks = data.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        err("blocks", "expected a non-empty list of blocks, e.g. - {type: esp32s3_wroom1, id: mcu}")
        blocks = []
    seen_ids: set[str] = set()
    for i, block in enumerate(blocks):
        path = f"blocks[{i}]"
        if not isinstance(block, dict):
            err(path, "expected a mapping {type, id, params?}")
            continue
        btype = block.get("type")
        if btype not in available_block_types:
            err(
                f"{path}.type",
                f"unknown block type {btype!r}; valid: {', '.join(available_block_types)}",
            )
        bid = block.get("id")
        if not bid or not isinstance(bid, str):
            err(f"{path}.id", "missing; every block needs a unique id used in connections")
        elif not bid.replace("_", "").isalnum():
            err(f"{path}.id", f"id {bid!r} must be alphanumeric/underscore")
        elif bid in seen_ids:
            err(f"{path}.id", f"duplicate block id {bid!r}")
        else:
            seen_ids.add(bid)
        params = block.get("params", {})
        if params is not None and not isinstance(params, dict):
            err(f"{path}.params", "expected a mapping of block-specific parameters")

    connections = data.get("connections", [])
    if connections is None:
        connections = []
    if not isinstance(connections, list):
        err("connections", "expected a list of {from, to} pairs")
        connections = []
    valid_connections: list[dict[str, str]] = []
    ports_by_block: dict[str, set[str]] = {}
    from .blocks import block_ports  # local import to avoid a cycle

    for i, block in enumerate(blocks):
        if isinstance(block, dict) and block.get("type") in available_block_types and block.get("id"):
            try:
                raw_params = block.get("params") or {}
                params = raw_params if isinstance(raw_params, dict) else {}
                ports_by_block[str(block["id"])] = block_ports(str(block["type"]), params, search_paths=search_paths)
            except (TypeError, ValueError) as exc:
                err(f"blocks[{i}].params", str(exc))
    for i, conn in enumerate(connections):
        path = f"connections[{i}]"
        if not isinstance(conn, dict) or "from" not in conn or "to" not in conn:
            err(path, "expected {from: 'block.PORT', to: 'block.PORT'}")
            continue
        for key in ("from", "to"):
            endpoint = conn.get(key)
            if not isinstance(endpoint, str) or "." not in endpoint:
                err(f"{path}.{key}", f"expected 'blockid.PORT', got {endpoint!r}")
                continue
            bid, port = endpoint.split(".", 1)
            if bid not in seen_ids:
                err(f"{path}.{key}", f"references unknown block id {bid!r}")
            elif ports_by_block and bid in ports_by_block and port not in ports_by_block[bid]:
                valid = ", ".join(sorted(ports_by_block[bid]))
                err(f"{path}.{key}", f"block {bid!r} has no port {port!r}; valid ports: {valid}")
        else:
            valid_connections.append({"from": str(conn["from"]), "to": str(conn["to"])})

    constraints = data.get("constraints", {}) or {}
    if not isinstance(constraints, dict):
        err("constraints", "expected a mapping")
        constraints = {}
    else:
        assembly = constraints.get("assembly", "economic")
        if assembly not in ("economic", "standard"):
            err("constraints.assembly", "expected 'economic' or 'standard'")

    if errors:
        return None, [e.render() for e in errors]
    return (
        ValidatedSpec(
            raw=data,
            board=board,
            power=power,
            blocks=blocks,
            connections=valid_connections,
            constraints=constraints,
        ),
        [],
    )


def validate_spec_text(text: str, search_paths: list[str | Path] | None = None) -> tuple[ValidatedSpec | None, list[str]]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, [f"spec: invalid YAML: {exc}"]
    return validate_spec(data, search_paths=search_paths)


def load_spec(path: str, search_paths: list[str | Path] | None = None) -> tuple[ValidatedSpec | None, list[str]]:
    with open(path, encoding="utf-8") as fh:
        return validate_spec_text(fh.read(), search_paths=search_paths)


def agent_spec_prompt(intent: str) -> str:
    """Return the copyable prompt a host agent uses to draft Spec YAML.

    PCBai intentionally does not call an LLM. The host agent owns the language
    reasoning; this string is only a deterministic prompt template plus the
    machine-readable shape that `validate_spec` accepts.
    """
    return f"""You are filling a PCBai generation spec. Return only YAML, with no Markdown fence and no explanation.

Required top-level keys:
- spec_version: {SPEC_VERSION}
- board: {{name, size_mm: [width_mm, height_mm] | auto, layers: 2 | 4, shape: rect | rounded, mounting_holes: {{count, diameter_mm}}}}
- power: {{input: one of {", ".join(POWER_INPUTS)}, rails: [{{name, v, i_max_a, source: one of {", ".join(RAIL_SOURCES)}}}]}}
- blocks: non-empty list of {{type, id, params?}}
- connections: list of {{from: "block.PORT", to: "block.PORT"}}

Available built-in block types: {", ".join(BLOCK_TYPES)}
Project-local blocks can additionally be loaded from a blocks/<type>/block.yaml directory when generating into or rerouting that project.
Use lowercase alphanumeric/underscore block ids. Reference only ports exposed by those blocks. Do not invent supplier data, part numbers, or hardware-proven claims.

Design intent:
{intent.strip()}
"""
