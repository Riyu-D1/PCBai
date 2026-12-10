# ADR 0011: Credible generated layout uses netlist anchors and post-route stitching

Status: accepted

Date: 2026-12-10

## Context

The run-1 placement heuristic put the ESP32 module in the middle of the board, placed passives by coarse block type rather than the pins they serve, and produced a 90 × 70 mm board even when content could fit smaller. The first routed ESP32 example needed more than 200 vias, which a reviewer would immediately redo.

## Decision

PCBai uses a deterministic, understandable placement pipeline rather than a black-box optimizer:

1. Mounting holes go to corners.
2. Connectors, buttons, and headers go to their requested board edges; USB-C connectors are allowed to be flush with the edge.
3. RF centre components move their asymmetric antenna keepout to a board edge.
4. Remaining parts scan-pack near netlist-derived electrical anchors, with stronger affinity inside the same block and explicit power-pin anchors for decoupling parts.
5. RF footprint collision geometry uses the physical fabrication outline plus the separate antenna keepout instead of either the small pad bounding box or the much larger rectangular courtyard bounding box.
6. Placement fails rather than writing overlap. `size_mm: auto` first finds a size that placement can satisfy, then trial-places smaller deterministic candidates and keeps the smallest successful one.

Generated projects write an explicit KiCad `Power` net class (0.3 mm track, 0.6/0.3 mm via) and assign generated power nets to it. The fabrication preset is copied as the board's `.kicad_dru` sidecar so KiCad custom DRC is active when the project is opened or checked.

GND stitching vias are inserted after autorouting as plane copper, not before routing as autorouter endpoints. Pre-route stitching made the external router avoid or use the vias as route endpoints and measurably increased via count. Post-route candidates are rejected when they are inside footprint geometry or too close to existing non-GND copper.

For optional external Freerouting, PCBai uses the prioritized item-selection strategy. On the ESP32-S3 example it reduced the routed result enough to meet the run-2 regression ceiling while remaining strict-DRC clean. The built-in tscircuit fallback remains uniform-width 0.25 mm copper because mixed net-width expansion was observed to violate real KiCad clearance; the wider Power class is still present in the project for netclass-aware external routing.

## Consequences

The ESP32-S3 example now has decoupling within 2 mm of the served module power pin, edge connectors, headers on opposite edges, corner mounting holes, an antenna keepout at the board edge, 53 total vias including stitching, and zero strict ERC/DRC/unconnected/parity findings. The regression ceiling is 60 vias: it is close enough to the achieved 53 to catch substantial routing regressions, while leaving room for small deterministic placement or router-version changes. The placer is still a heuristic, not proof of an optimal or hardware-correct layout.
