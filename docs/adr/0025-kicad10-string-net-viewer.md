# ADR 0025: KiCad 10 string net identity in the bundled viewer

## Status

Accepted — run 3, 2026-12-11.

## Context

The bundled upstream KiCanvas build predates KiCad 10's board net representation. Its PCB parser expects legacy numeric net references such as `(net 3 "GND")` plus a numbered board net table. KiCad 10 board files instead attach net names directly to copper objects, for example `(net "GND")`, and need not contain a numbered net table. The permissive parser therefore parsed those objects with missing net identity: `board.nets` was empty, pads/tracks/vias/zones could not be matched by name, and calling KiCanvas `highlight_net()` painted nothing even when the React inspector had selected a real net.

PCBai's desktop layout requires component-or-net selection to be visible in the PCB canvas. Reimplementing copper rendering or maintaining a parallel hit/overlay renderer would duplicate KiCanvas badly.

## Decision

Keep the MIT-licensed KiCanvas bundle, but maintain a small documented local patch for KiCad 10 net identity. The patch:

- accepts either numeric or string net scalars on tracks, vias, and zones;
- accepts single-string pad net expressions while retaining legacy number-plus-name expressions;
- matches highlight filters against either a net number or a net name, so KiCad 10 string identity and legacy pad objects both work;
- resolves a string filter through the legacy numbered board net table when that table exists, so numbered tracks/vias/zones on legacy boards are not omitted;
- looks up legacy net names by declared net number rather than array position;
- uses exact line/circular copper hit geometry to prefer the actually hit net when bounding boxes overlap, and refuses an ambiguous automatic net pick when KiCanvas cannot offer its disambiguation menu;
- exposes string net names through the existing `netname` accessors;
- treats a null highlight filter as "clear the overlay" rather than as no filter, and treats numeric net zero as a real filter instead of a falsy wildcard;
- remembers the active net filter across full layer repaints such as board flipping;
- emits `kicanvas:select` for copper net objects chosen by user clicks, allowing the workspace inspector to remain authoritative.

The React bridge passes the authoritative design-graph net name directly to `highlight_net()`. It does not synthesize net numbers or depend on `board.nets` for KiCad 10 files. Because KiCanvas uses one overlay layer for both footprint selection rectangles and net highlights, the bridge coordinates them as one visual selection: component selection clears any net overlay before painting the component rectangle, while net selection first clears component selection and then queues the net repaint after KiCanvas's deferred overlay clear. `packages/web/scripts/validate-viewer-interactions.mjs` is the durable browser regression: selecting GND must change the canvas pixels, the highlight must survive a flip round trip, clicking copper must synchronize the inspector net, an overlapping-bbox pick must choose the geometrically hit trace, a name filter must repaint simulated legacy numbered copper exactly like the KiCad 10 board, sparse legacy net numbers must still resolve to their declared names, a `?net=GND` deep link must survive viewer initialization, and Escape must restore the exact pre-selection pixels.

## Consequences

Positive: net selection is visible in the real board canvas for KiCad 10 projects, clearing is exact, user copper clicks stay synchronized with the inspector, board flipping preserves the highlight, legacy numeric boards remain supported, and the fix is at the parser/identity layer rather than a board-specific overlay hack.

Negative: PCBai now carries a second small patch to a minified upstream viewer artifact, so KiCanvas upgrades must manually reapply or replace this behavior. The highlight can be visually broad when a large ground pour is selected; that is accurate connectivity evidence, not an error. Schematic net highlighting is still not implemented.
