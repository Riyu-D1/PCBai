# ADR 0016: KiCanvas interaction wrapping and footprint-source 3D model reporting

## Status

Accepted on 2026-12-10.

## Context

Run 1 embedded KiCanvas as a mostly read-only viewer. Its default document view zoomed to the drawing-sheet page rather than the board/schematic objects, its focus overlay intercepted product clicks, and board pad hits were ambiguous between footprint and net objects. KiCanvas exposes viewer objects through nested shadow-DOM application elements but does not intentionally present that as a stable React-facing API. Separately, exported GLB mesh names are not a reliable source for deciding whether a footprint's declared 3D model file exists, because substituted STEP models carry their own internal mesh/material structure.

## Decision

PCBai wraps the bundled MIT-licensed KiCanvas build rather than fork-patching it. The wrapper waits for the nested `kc-board-app`/`kc-schematic-app` viewer, disables only the embed focus overlay with `controlslist="nooverlay"`, listens to the viewer's `kicanvas:select` event, and forwards string references into React. Board viewers fit objects with `zoom_to_board()`; schematic viewers fit the interactive object bounding box with a small margin. React can call `viewer.select(ref)` for external highlighting. For board clicks, `contextMenuCallback` is cleared after the viewer loads: the first hit is the footprint selection PCBai needs, while the KiCanvas disambiguation menu would otherwise require a second click. A transparent SVG hit-layer fallback is not used because the real object-selection path is working in both viewers.

The 3D missing-model list is computed from `(model ...)` entries in the authoritative `.kicad_pcb` footprints. `${KIPRJMOD}` resolves to the project directory and KiCad-versioned 3D-model variables resolve to the installed system model tree when present. Clicking a row highlights the exact same-named GLB node when KiCad exported one; a small marker overlay is also placed at that node so the selection remains visible when a substituted or missing model has no useful mesh. This marker is a UI aid, not evidence about fabrication or 3D-model correctness.

## Consequences

Positive: both viewers support direct click-to-select and React-driven highlight without maintaining a fork, board placement editing can happen in the same screen, and missing-model reporting is independent of GLB implementation details.

Negative: the wrapper depends on KiCanvas internals (`viewer`, `:Interactive`, `contextMenuCallback`) that are not a documented stable API; upgrading the bundled viewer requires runtime regression tests. Model-path resolution approximates KiCad environment variables and cannot prove that a manufacturer accepts a missing or substituted visual model.
