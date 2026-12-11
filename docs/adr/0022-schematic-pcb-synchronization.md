# ADR 0022: File-based schematic/PCB synchronization

Date: 2026-12-11

## Status

Accepted. Supersedes the incremental-sync part of ADR 0017; the regeneration guidance for whole generated blocks remains valid.

## Context

Run 2 exposed `add_component` as schematic-only. That was safe but not product-complete: a user or agent could add a symbol and never see a footprint, pad netlist, or route on the PCB. KiCad 10 has no supported `kicad-cli pcb import netlist` command, and the GPL `pcbnew` API must remain an external process boundary.

## Decision

Implement synchronization in PCBai's file layer:

1. Export KiCad's authoritative schematic netlist through `kicad-cli sch export netlist`.
2. Apply pin connectivity to pads embedded in the PCB, preserving meaningful existing board net names when they represent the same connectivity and using numeric net nodes for legacy board files.
3. Insert missing footprints from the vendored library, project footprint libraries, or installed KiCad footprint libraries at deterministic collision-free positions.
4. Replace a footprint when the schematic footprint property changes, preserving its physical center, rotation, and side.
5. Expose the operation as one byte-restorable `sync_pcb` journal command through CLI, API, MCP, and the web insertion flow.
6. With `route=true` (the default UI path), run a fresh whole-board autoroute derived from actual embedded footprint geometry. Existing segments/vias are replaced only after a router produces a successful result; router unavailability or solver failure must not silently delete hand routing. Refill zones afterward.
7. Propagate only safe whole-net renames to existing copper. Split or merged nets are left for DRC/user review rather than risking a silent short.

## Consequences

Positive: added components are real PCB parts rather than schematic-only placeholders; schematic connectivity edits have an explicit deterministic sync path; the same command works for generated and third-party projects rather than depending on a stored PCBai spec.

Negative: successful routing is whole-board replacement, not incremental copper preservation. Users must invoke sync after editing wires/labels in KiCad; PCBai does not autoroute automatically on every file-save because that would be expensive and destructive. Placement is collision-free but minimal, not a professional layout engine. PCB-only mechanical footprints are not deleted automatically because they are not reliably distinguishable from unintended extra footprints. PCB-only custom fields are likewise preserved rather than deleted when a schematic field disappears, so field removal is not yet fully synchronized.
