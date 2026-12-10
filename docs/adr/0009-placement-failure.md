# ADR 0009: Fail unplaceable dense boards instead of writing overlap

Status: accepted

Date: 2026-12-09

## Context

The first placement heuristic used a scan-packer but silently fell back to an in-outline position when no collision-free location existed. On a dense 90 × 60 mm ESP32-S3 breakout this placed the regulator at the edge of the module antenna keepout. Even when KiCad DRC did not classify the pad itself as a keepout violation, the geometry contradicted the footprint's design intent.

## Decision

Placement reserves footprint bounding boxes and footprint keepout rectangles. If an explicit board size cannot be scan-packed without overlap, generation fails with a `PlacementError` before writing project files. For `size_mm: auto`, PCBai grows the estimated board deterministically in 5 mm steps until the same placement heuristic succeeds. PCBai does not silently write a known-overlapping generated layout.

## Consequences

ADR 0011 refines the geometry model and auto-sizing implementation for run 2; this ADR remains the baseline decision that known overlap must fail explicitly.


Impossible explicit-size specs fail honestly with an actionable error instead of producing a board that needs a human to discover the overlap. Auto sizing is more conservative and may produce larger boards than the initial area estimate. The scan-packer is still a simple heuristic, not a proof that a smaller manual layout is impossible.
