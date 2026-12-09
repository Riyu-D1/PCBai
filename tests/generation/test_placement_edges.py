"""Regression tests for edge-placement fallback."""

import pytest
from pcbai_core.gen import expand_spec, validate_spec
from pcbai_core.gen.pcb import plan_placement
from pcbai_core.gen.symbols import load_footprint

from tests.generation.test_generation import base_spec


def test_deferred_long_header_keeps_horizontal_rotation_inside_board():
    spec = base_spec(
        board={
            "name": "deferred-header",
            "size_mm": [55, 40],
            "layers": 2,
            "shape": "rect",
            "mounting_holes": {"count": 4, "diameter_mm": 3.2},
        },
        blocks=[
            {"type": "usbc_sink_5v", "id": "usb"},
            {"type": "button", "id": "boot", "params": {"function": "boot"}},
            {"type": "button", "id": "reset", "params": {"function": "reset"}},
            {"type": "swd_uart_header", "id": "uart"},
            {"type": "mounting_holes", "id": "mh", "params": {"count": 4, "diameter_mm": 3.2}},
        ],
        connections=[],
    )
    validated, errors = validate_spec(spec)
    assert errors == []
    design = expand_spec(validated)
    placements = plan_placement(design, 55, 40)
    header = next(c for c in design.components if c.block_id == "uart" and c.prefix == "J")
    fp = load_footprint(header.footprint)
    placement = placements[header.ref]
    width = fp.height_mm if int(placement.rotation) % 180 else fp.width_mm
    height = fp.width_mm if int(placement.rotation) % 180 else fp.height_mm
    assert placement.rotation == pytest.approx(90.0)
    assert placement.x - width / 2 >= 0
    assert placement.x + width / 2 <= 55
    assert placement.y - height / 2 >= 0
    assert placement.y + height / 2 <= 40
