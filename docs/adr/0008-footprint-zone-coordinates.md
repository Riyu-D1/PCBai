# ADR 0008: Write footprint zones in KiCad 10 board coordinates

Status: accepted

Date: 2026-12-09

## Context

Some footprints, including ESP32-S3-WROOM-1, contain antenna keepout zones. PCBai initially copied zone polygon coordinates from the `.kicad_mod` library into `.kicad_pcb` unchanged. KiCad 10 interpreted those coordinates as board-frame coordinates for footprint-embedded zones, so the keepout landed near the board origin instead of under the module. This produced a `lib_footprint_mismatch` warning and hid real antenna-keepout routing violations.

KiCad's own board writer was inspected locally. For the KiCad 10.0 file format used by PCBai (`version 20260206`, before KiCad's later affine-transform format), footprint zone polygons are saved in absolute board coordinates even though pads and footprint graphics remain footprint-local.

## Decision

When embedding a footprint into a KiCad 10 board, transform each footprint-zone polygon point from footprint-local coordinates into absolute board coordinates using the footprint origin, rotation, and side. Parse footprint keepout zones into the autorouter input as copper obstacles so routed tracks and vias respect antenna keepouts. KiCad DRC remains the authoritative check after routing.

## Consequences

The ESP32-S3 example now reports zero DRC violations with zero unconnected items because the antenna keepout is in the correct physical location and the router respects it. Future KiCad file-format versions that store footprint children differently will need version-aware zone writing.
