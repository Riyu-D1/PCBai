# Changelog

All notable changes to PCBai are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). PCBai is pre-1.0:
outputs are drafts requiring human review, and nothing is hardware-proven.

## [0.1.0] - 2026-12-12 (draft, unreleased)

First desktop-oriented release. Run 2 built the core orderability engine;
run 3 added the Electron desktop CAD application and hardened the platform.

### Added — desktop application (run 3)

- Electron desktop shell: per-launch localhost API sidecar with token auth,
  native File/Workspace menus, `.kicad_pro` file association, open-file
  routing, drag/drop project open, OS-backed encrypted LLM key storage via
  `safeStorage`. PyInstaller sidecar; unsigned dmg/NSIS/AppImage/deb
  packaging through electron-builder.
- CAD workspace: persistent project browser (Files/Design/Nets/Findings),
  Schematic/PCB/3D/Parts/Manufacture tabs, right inspectors, collapsible
  Messages/Checks/Journal/Agents bottom panel, shared component/net
  selection, cross-probing, keyboard shortcuts, light/dark themes.
- Schematic-to-PCB synchronization: inserts missing footprints in place,
  replaces changed footprint assignments, applies KiCad netlist pad
  connectivity, corrects hierarchical sheet component links. Whole-board
  autoroute on sync (existing copper is replaced, not preserved — see
  Known limitations).
- KiCad 10 PCB net highlighting in the vendored KiCanvas viewer, including
  legacy numbered-net resolution, flip persistence, exact copper picking,
  and deep links. WebGL overlay inversion fixed (the "cyan board" bug).
- Inspector autosave and crash recovery: versioned localStorage recovery
  records, debounced save, Ctrl/Cmd+S flush, explicit restore/discard,
  external-change detection.
- Projects home environment reporting (KiCad version validation, parts
  snapshot provenance, MCP, JLC Open API configuration state).

### Added — core/platform

- Design-graph memoization for long-running servers: mtime/size signature
  invalidation over the schematic hierarchy and PCB, bounded at 32 entries.
  Warm graph reads cost microseconds instead of a full reparse (~0.6 s on a
  small project, more on large ones).
- Atomic API command batches: a failing batch rolls the applied prefix back
  in reverse order; the rollback is journaled and reported in the error.
- JLC Open API integration hardened for the live-probed contract: signed
  exact-byte POSTs, batch limits, price-tier bounds, credential redaction.
  Live behavior remains unverified without user credentials.
- Cross-platform KiCad CI coverage (macOS/Windows install + validation jobs)
  and a no-KiCad test skip mechanism; integration tests skip cleanly where
  kicad-cli is absent.

### Fixed

- Packaged autorouter: pnpm's symlinked `node_modules` broke inside the
  packaged app (dangling links after electron-builder copy). The bridge is
  now staged self-contained with `pnpm deploy --prod`; the installed app
  autoroutes through the Electron binary as the Node runtime.
- Web refresh UX: prior data stays visible during refreshes and after
  refresh errors; project-change events are debounced (400 ms) instead of
  triggering refetch storms.
- Windows portability: snapshot download no longer holds the sqlite handle
  across the atomic rename (WinError 32); test-suite path/mtime/line-ending
  assumptions corrected; no-KiCad skip no longer crashes test collection.
- `validate-gallery.py` resolves kicad-cli through the same discovery as the
  core instead of assuming it is on PATH (macOS).

### Verification evidence (run 3 closeout)

- Full python suite on macOS: 648 passed, 30 skipped, 0 failed; ruff and
  mypy clean; web lint + 37 vitest + production build green.
- Installed-app end-to-end on macOS 15.6.1 (Intel): generate, library
  insert, sync+autoroute, honest ERC errors for unwired parts, undo to
  clean board (ERC 0 / DRC 0), 3D glb export, gate `ready_for_signoff`,
  release `ready_for_jlcpcb_upload`, close/reopen — screenshots in
  `docs/screenshots/macos/`.
- Desktop performance on Intel MacBook Pro: synthetic 520-component 4-layer
  board — PCB workspace load 1.15 s, steady frames 16.8/17.5 ms
  (median/p95), one initial render jank of 861 ms, warm graph API 16 ms.
- Gallery validation 8/8 examples; third-party KiCad project validation 7/7.

### Known limitations (honest, not regressions)

- Sync is whole-board rerouting: hand-routed copper is replaced, not
  preserved, when autorouting succeeds.
- The autorouter is outer-layer oriented on 4-layer boards; inner layers
  are not used for signal routing.
- Schematic net highlighting is not implemented (PCB net highlighting is).
- Placement uses bounding-box/courtyard approximations.
- No separate Console tab in the CAD shell; degraded-environment UI evidence
  is partial.
- One-time viewer mount cost: ~0.4–0.9 s jank on first board render of a
  large design on an Intel Mac; steady-state interaction is 60 fps.
- ubuntu-latest CI runners (26.04) cannot load pcbai-written KiCad files
  with the PPA kicad build — under investigation; the official
  `kicad/kicad:10.0-full` container path is green.
- macOS installers are unsigned (Gatekeeper approval required on first
  launch); no Windows/macOS clean-install CI smoke yet.
- Nothing is hardware-proven, ordered, fab-accepted, assembled, or powered.
