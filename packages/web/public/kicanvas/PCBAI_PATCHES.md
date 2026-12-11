# PCBai-local KiCanvas patches

The bundled `kicanvas.js` is upstream KiCanvas commit `b031159eb74aaa7eef2b026fd85d35bc05ff2095` with small local compatibility patches. Keep this file current if the bundle is replaced.

## KiCad 10 string net identity (ADR 0025)

Upstream expects legacy numeric board nets. KiCad 10 writes direct string references such as `(net "GND")`. The patched bundle:

- parses numeric or string `net` scalars on segments, vias, and zones;
- parses `(net "NAME")` pad expressions into a net object with `name` while retaining legacy `(net 3 "NAME")` parsing;
- matches highlight filters against either net numbers or net names;
- resolves string highlight filters through the legacy numbered board net table when one exists;
- looks up legacy net names by their declared net number rather than by array position;
- prefers exact line/circular copper hit geometry when net bounding boxes overlap and refuses an ambiguous automatic net pick when KiCanvas cannot offer its disambiguation menu;
- returns direct string nets from `netname` accessors;
- treats numeric net zero as a real filter;
- treats `highlight_net(null)` as an explicit overlay clear;
- keeps the active net highlight across layer repaints such as board flipping;
- emits `kicanvas:select` when a user click chooses a copper net object, so the host application can synchronize its inspector.

React is responsible for coordinating footprint selection and net highlighting because upstream KiCanvas uses one overlay layer for both. The viewer patch only preserves and reports the net state; it does not decide PCBai's workspace selection model.

## WebGL overlay color inversion

The cyan/green overlay inversion is a separate KiCanvas rendering concern. Do not assume that patch is present merely because this file documents the string-net patch; inspect the bundle and the relevant ADR before merging or upgrading.
