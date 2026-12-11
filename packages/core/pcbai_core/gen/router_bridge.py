"""Bridge to the Node autorouter package (packages/router-bridge).

The bridge is a JSON stdin/stdout protocol. When Node.js or the router
dependencies are unavailable, routing degrades gracefully: the board keeps
its ratsnest and the unrouted nets are reported honestly.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..models import RouterResult
from ..resources import resource_root
from .expand import ExpandedDesign
from .pcb import Placement
from .symbols import load_footprint, transform_footprint_local_point


def bridge_dir() -> Path:
    configured = os.environ.get("PCBAI_ROUTER_BRIDGE_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return resource_root() / "packages" / "router-bridge"


def node_executable() -> str | None:
    return os.environ.get("PCBAI_NODE") or shutil.which("node")


@dataclass
class RouteInput:
    width_mm: float
    height_mm: float
    clearance_mm: float = 0.15
    track_width_mm: float = 0.25
    via_drill_mm: float = 0.3
    via_diameter_mm: float = 0.6


def bridge_available() -> tuple[bool, str]:
    node = node_executable()
    if node is None:
        return False, "node is not installed"
    root = bridge_dir()
    if not root.exists():
        return False, f"router-bridge package not found at {root}"
    entry = root / "dist" / "index.js"
    src = root / "index.js"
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
    keepouts = []
    comp_by_ref = {c.ref: c for c in design.components}
    for ref, placement in placements.items():
        comp = comp_by_ref[ref]
        fp = load_footprint(comp.footprint.split(":")[-1])
        rot = placement.rotation
        rcx, rcy = transform_footprint_local_point(fp.center_x, fp.center_y, rot, placement.side)
        origin_x = placement.x - rcx
        origin_y = placement.y - rcy
        for keepout_index, keepout in enumerate(fp.keepouts):
            local_cx = (keepout.min_x + keepout.max_x) / 2
            local_cy = (keepout.min_y + keepout.max_y) / 2
            rx, ry = transform_footprint_local_point(local_cx, local_cy, rot, placement.side)
            # KiCad's numeric footprint rotation is the negative of a normal
            # Cartesian counter-clockwise angle. A bottom-side mirror makes the
            # footprint transform a reflection, but the resulting symmetric
            # rectangle still has that same effective axis angle; at non-right
            # angles flipping the sign would tilt the obstacle the wrong way.
            ccw_rotation = -rot
            keepouts.append({
                "id": f"{ref}.keepout{keepout_index}",
                "x": round(origin_x + rx, 4),
                "y": round(origin_y + ry, 4),
                "width": round(keepout.max_x - keepout.min_x, 4),
                "height": round(keepout.max_y - keepout.min_y, 4),
                "rotation": round(ccw_rotation, 6),
                "layers": keepout.layers,
            })
        for pad_index, pad in enumerate(fp.pads):
            net = design.pin_net.get((ref, pad.number)) if pad.number else ""
            # rotate pad offset around footprint origin
            pad_x, pad_y = transform_footprint_local_point(pad.x, pad.y, rot, placement.side)
            px = origin_x + pad_x
            py = origin_y + pad_y
            obstacle_w = pad.height if int(round(rot + pad.rotation)) % 180 else pad.width
            obstacle_h = pad.width if int(round(rot + pad.rotation)) % 180 else pad.height
            if pad.pad_type == "np_thru_hole":
                # The autorouter's hole-edge distance calculation is approximate
                # for rectangular obstacles. Model non-plated holes as a slightly
                # larger keepout so KiCad's stricter drilled-hole clearance is met.
                obstacle_w += 0.3
                obstacle_h += 0.3
            pads.append(
                {
                    "id": f"{ref}.{pad.number or 'mechanical' + str(pad_index)}",
                    "net": net or f"__unconnected_{ref}_{pad_index}",
                    "x": round(px, 4),
                    "py_placeholder": None,
                    "y": round(py, 4),
                    "width": obstacle_w,
                    "height": obstacle_h,
                    "type": "smd" if pad.pad_type == "smd" else "th",
                    "layer": "top" if placement.side == "Top" else "bottom",
                }
            )
    for p in pads:
        del p["py_placeholder"]
    return {
        "board": {"width": width, "height": height},
        "pads": pads,
        "keepouts": keepouts,
        "nets": sorted(design.nets.keys()),
        # JLCPCB's 1oz two-layer minimum copper clearance is 0.10mm. The
        # grid-based autorouter uses the stricter 0.20mm hole/copper target so
        # approximation/rounding does not produce a real KiCad violation.
        "clearance_mm": 0.2,
        "track_width_mm": 0.25,
        "hole_clearance_mm": 0.2,
        "via_hole_diameter": 0.3,
        "via_pad_diameter": 0.6,
    }


@dataclass
class BridgeOutcome:
    result: RouterResult
    # raw router traces: [{net, points: [[x, y], ...], width_mm, layer}]
    traces: list[dict[str, object]] = field(default_factory=list)
    # raw router vias: [{net, x, y, drill, size}]
    vias: list[dict[str, object]] = field(default_factory=list)


def invoke_router(payload: dict[str, object], net_names: list[str], timeout_s: int = 120) -> BridgeOutcome:
    """Run the router bridge for an already serialized board."""

    def unavailable(message: str) -> BridgeOutcome:
        return BridgeOutcome(
            RouterResult(
                ok=False,
                router="tscircuit",
                unrouted_nets=net_names,
                message=message,
            )
        )

    ok, reason = bridge_available()
    if not ok:
        return unavailable(f"router unavailable: {reason}; board left as unrouted ratsnest")
    entry = bridge_dir() / "index.js"
    try:
        proc = subprocess.run(
            [node_executable() or "node", str(entry)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
            env={**os.environ, **({"ELECTRON_RUN_AS_NODE": "1"} if os.environ.get("PCBAI_NODE_IS_ELECTRON") == "1" else {})},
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


def run_router(
    design: ExpandedDesign,
    placements: dict[str, Placement],
    width: float,
    height: float,
    timeout_s: int = 120,
    max_steps: int = 1000000,
) -> BridgeOutcome:
    payload = build_route_input(design, placements, width, height)
    payload["max_steps"] = max_steps
    return invoke_router(payload, sorted(design.nets.keys()), timeout_s=timeout_s)
