"""Bridge to the Node autorouter package (packages/router-bridge).

The bridge is a JSON stdin/stdout protocol. When Node.js or the router
dependencies are unavailable, routing degrades gracefully: the board keeps
its ratsnest and the unrouted nets are reported honestly.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..models import RouterResult
from .expand import ExpandedDesign
from .pcb import Placement
from .symbols import load_footprint

BRIDGE_DIR = Path(__file__).parents[3] / "router-bridge"


@dataclass
class RouteInput:
    width_mm: float
    height_mm: float
    clearance_mm: float = 0.15
    track_width_mm: float = 0.25
    via_drill_mm: float = 0.3
    via_diameter_mm: float = 0.6


def bridge_available() -> tuple[bool, str]:
    node = shutil.which("node")
    if node is None:
        return False, "node is not installed"
    if not BRIDGE_DIR.exists():
        return False, f"router-bridge package not found at {BRIDGE_DIR}"
    entry = BRIDGE_DIR / "dist" / "index.js"
    src = BRIDGE_DIR / "index.js"
    if not entry.exists() and not src.exists():
        return False, "router-bridge entry point missing"
    return True, "ok"


def build_route_input(
    design: ExpandedDesign,
    placements: dict[str, Placement],
    width: float,
    height: float,
) -> dict[str, object]:
    """Serialize the board into the SimpleRouteJson-ish shape the bridge consumes."""
    pads = []
    comp_by_ref = {c.ref: c for c in design.components}
    for ref, placement in placements.items():
        comp = comp_by_ref[ref]
        fp = load_footprint(comp.footprint.split(":")[-1])
        rot = placement.rotation
        for pad in fp.pads:
            if not pad.number:
                continue
            net = design.pin_net.get((ref, pad.number))
            # rotate pad offset around footprint origin
            rad = rot * 3.141592653589793 / 180.0
            import math

            c, s = math.cos(rad), math.sin(rad)
            rcx = fp.center_x * c - fp.center_y * s
            rcy = fp.center_x * s + fp.center_y * c
            origin_x = placement.x - rcx
            origin_y = placement.y - rcy
            px = origin_x + pad.x * c - pad.y * s
            py = origin_y + pad.x * s + pad.y * c
            pads.append(
                {
                    "id": f"{ref}.{pad.number}",
                    "net": net or "",
                    "x": round(px, 4),
                    "py_placeholder": None,
                    "y": round(py, 4),
                    "width": pad.width,
                    "height": pad.height,
                    "type": "smd" if pad.pad_type == "smd" else "th",
                    "layer": "top" if placement.side == "Top" else "bottom",
                }
            )
    for p in pads:
        del p["py_placeholder"]
    return {
        "board": {"width": width, "height": height},
        "pads": pads,
        "nets": sorted(design.nets.keys()),
        "clearance_mm": 0.15,
        "track_width_mm": 0.25,
    }


@dataclass
class BridgeOutcome:
    result: RouterResult
    # raw router traces: [{net, points: [[x, y], ...], width_mm, layer}]
    traces: list[dict[str, object]] = field(default_factory=list)
    # raw router vias: [{net, x, y, drill, size}]
    vias: list[dict[str, object]] = field(default_factory=list)


def run_router(
    design: ExpandedDesign,
    placements: dict[str, Placement],
    width: float,
    height: float,
    timeout_s: int = 120,
    max_steps: int = 1000000,
) -> BridgeOutcome:
    def unavailable(message: str) -> BridgeOutcome:
        return BridgeOutcome(
            RouterResult(
                ok=False,
                router="tscircuit",
                unrouted_nets=sorted(design.nets.keys()),
                message=message,
            )
        )

    ok, reason = bridge_available()
    if not ok:
        return unavailable(f"router unavailable: {reason}; board left as unrouted ratsnest")
    entry = BRIDGE_DIR / "index.js"
    payload = build_route_input(design, placements, width, height)
    payload["max_steps"] = max_steps
    try:
        proc = subprocess.run(
            ["node", str(entry)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return unavailable(f"router invocation failed: {exc}; board left as unrouted ratsnest")
    try:
        result = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return unavailable(f"router returned invalid JSON: {(proc.stderr or proc.stdout)[:200]}")
    if result.get("degraded"):
        message = str(result.get("message", "router dependencies unavailable"))
        if "ratsnest" not in message and "unrouted" not in message:
            message += "; board left as unrouted ratsnest"
        return unavailable(message)
    raw_traces = result.get("traces")
    raw_vias = result.get("vias")
    traces: list[dict[str, object]] = list(raw_traces) if isinstance(raw_traces, list) else []
    vias: list[dict[str, object]] = list(raw_vias) if isinstance(raw_vias, list) else []
    return BridgeOutcome(
        RouterResult(
            ok=bool(result.get("ok")),
            router="tscircuit",
            routed_nets=list(result.get("routed_nets", [])),
            unrouted_nets=list(result.get("unrouted_nets", [])),
            message=str(result.get("message", "")),
        ),
        traces,
        vias,
    )
