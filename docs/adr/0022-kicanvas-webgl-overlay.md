# ADR 0022: KiCanvas WebGL overlay approximation

## Status

Accepted, 2026-12-11.

## Context

KiCanvas uses Canvas2D for schematics and WebGL2 for boards. Both renderers expose the same `composite_operation` layer API, and board selection/net highlighting uses the Canvas2D `overlay` operation.

Canvas2D implements the real conditional overlay blend. The upstream WebGL2 renderer cannot represent that operation with fixed-function blending; it substituted `ONE_MINUS_DST_COLOR, ONE_MINUS_SRC_ALPHA`. For an opaque white highlight over saturated copper colors this approximates color inversion. On the fast-test board, the dominant selected copper color changed from RGB `(226, 114, 153)` to `(29, 141, 102)`, the exact inverse distance-zero result. Users saw this as the cyan/green board-highlight corruption.

## Decision

Patch the vendored KiCanvas build so non-`source-over` WebGL layers render as translucent source-over overlays instead of attempting fixed-function overlay blending. The overlay alpha is reduced to 0.35 so the board remains legible and the highlight remains visible.

The exact upstream source patch is committed at `packages/web/public/kicanvas/patches/0001-webgl-overlay-no-inversion.patch`. The bundled `kicanvas.js` remains a reproducible build of upstream commit `b031159eb74aaa7eef2b026fd85d35bc05ff2095` plus that patch.

## Consequences

This is not a mathematically exact Canvas2D overlay implementation. Exact overlay depends on destination color per pixel and is not generally available as a WebGL2 fixed-function blend mode. Implementing it exactly would require a substantially larger framebuffer/shader architecture change in upstream KiCanvas. The approximation removes the inversion bug portably and keeps the selection/net highlight visible.

`packages/web/scripts/validate-kicanvas-overlay.mjs` is the regression test. It checks real browser screenshots before and after selecting R1: the selected dominant copper color must visibly change, but must remain far from the inverse of the original color. `--all` covers Chromium default/disabled-GPU/SwiftShader configurations plus Firefox and WebKit where host dependencies are available.
