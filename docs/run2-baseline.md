# Run 2 baseline

Date: 2026-12-10. Branch: `devin/run2-product-foundation`, based on `main` commit `f3de168c9f86e59768e5d21b92af016ccf9bc250` from merged PR #1.

This file is the required pre-feature baseline for the run-2 brief. It records what exists, what was re-verified by running it here, and the gap list used to sequence Part A. It is not a product-quality claim.

## Repository state verified first

- PR #1 is merged into `main` as squash commit `f3de168c9f86e59768e5d21b92af016ccf9bc250`.
- GitHub check runs on that exact `main` commit were queried with `gh api repos/Riyu-D1/PCBai/commits/f3de168.../check-runs`: `python-and-docs`, `example-acceptance`, and `web-example` all completed with `success`.
- No pre-commit hook configuration exists (`.pre-commit-config.yaml` and `.husky` are absent).

## Documents and inputs read

Read before writing this baseline: `README.md`, `docs/progress.md`, `docs/architecture.md`, `docs/questions.md`, all ADRs, `docs/agents.md`, `docs/mcp-tools.md`, `docs/cli.md`, the six shipped `skills/*/SKILL.md` files, all current `blocks/*/block.yaml` files, `rules/rotations.csv`, `rules/package_aliases.yaml`, `rules/jlcpcb_2layer.kicad_dru`, the ESP32 example README/spec/project config, and the package/file layout. `rules/jlcpcb_4layer.kicad_dru` does not exist.

Notable consistency problem found while reading: `docs/mcp-tools.md` still says `route_net` and `import_lcsc_library` “fail explicitly as unsupported” in the mutation section, while the same document's inventory and evidence sections describe both as implemented. That is a truthfulness bug, not a missing feature.

## Commands actually run on this baseline

On 2026-12-10 in this checkout:

```bash
python3 -m pytest -q
# 360 passed, 1 skipped, 2 warnings in 63.31s

ruff check .
# All checks passed!

mypy
# Success: no issues found in 67 source files

cd packages/web && PATH=/home/ubuntu/.local/node/bin:$PATH pnpm test
# Test Files 4 passed; Tests 14 passed

pcbai doctor --json
# ok true; Python 3.10.12; KiCad CLI 10.0.8 at /usr/bin/kicad-cli;
# node not found because ~/.local/node/bin is not on PATH;
# no global parts provider configured

pcbai status examples/esp32s3-usbc-breakout --json
# ok true; 27 components; generated project configuration present

pcbai check examples/esp32s3-usbc-breakout --json
# ok true; deterministic warnings include intentional single-pin nets

pcbai bom fit examples/esp32s3-usbc-breakout --json
# ok true; BOM rows fit only against the labelled fixture SQLite provider

pcbai gate status examples/esp32s3-usbc-breakout --json
# ok true; ready_for_signoff, unsigned, invalidated_by: report or artifacts changed

kicad-cli sch export svg esp32s3-usbc-breakout.kicad_sch --output /tmp/pcbai-run2-render --no-background-color
# wrote a real 1.4 MB SVG to /tmp/pcbai-run2-render/esp32s3-usbc-breakout.svg
```

The local fixture SQLite files exist but remain untracked, as intended.

## Facts measured from the committed ESP32 example

A small Python inspection script counted the committed schematic/PCB contents directly:

- schematic `(wire` count: **0**
- schematic `(label` count: **0**
- schematic `(global_label` count: **89**
- schematic `(power` count: **4**
- schematic `(symbol` count: **146**
- schematic `(junction` count: **0**
- PCB `(segment` count: **1826**
- PCB `(via` count: **234** when counting the `(via` token; run-1 docs used the stricter `(via ` count of 233
- PCB `(zone` count: **16**
- board outline: **90 × 70 mm**, matching the explicit spec rather than auto-sizing

Placement inspection through `build_design_graph` showed 27 placements. Most passives are in a horizontal strip near `y=6.8–9.8 mm` (`C1`–`C5`, `R1`–`R7`, `D1`/`D2`) rather than derived from the pins/nets they serve. `U3` is at `(45.00, 42.15)`. `J1` is near the bottom edge, `J2`/`J3` are near the top edge, and buttons are near the bottom edge. This passes DRC but does not satisfy the run-2 “credible placement” bar.

## What exists now

- KiCad 10 S-expression parser/writer, project discovery, design graph, validators, command journal, inverse undo, generation pipeline, router bridge, optional external Freerouting adapter, external easyeda2kicad importer, CLI, MCP server, FastAPI server, and React web app.
- Two committed generated examples: `esp32s3-usbc-breakout` and `fast-test`.
- JLC-oriented BOM/CPL/gerber/gate/release paths, pin-1 review artifacts, pinmap generation, fab-review parser, variant read support, KiKit/InteractiveHtmlBom external integrations, and agent role skills.
- Web screens for Projects, Overview, Schematic, Board, 3D, BOM/parts, Order gate, Fab review, and Journal, with Playwright captures committed.
- CI exists for Linux Python/docs, KiCad example acceptance, and web screenshot smoke coverage; `main` is currently green on those checks.

## Run-2 gap list

### Part A gaps confirmed or already visible

1. **A1 repository/platform/rules**
   - No macOS or Windows Python unit-test CI jobs exist.
   - `rules/jlcpcb_4layer.kicad_dru` is absent; the 2-layer file is dated 2026-12-09 and must be re-fetched/re-encoded from the live capabilities page.
   - KiCad symbol/footprint-library provenance and licence text are incomplete for vendored data under `packages/core/pcbai_core/gen/data/`.

2. **A2 readable schematics**
   - Confirmed zero wires and 89 global labels in the ESP32 schematic. This is the exact “every pin is a global label” failure the brief says to replace.
   - No schematic quality test exists for wires per block, overlap, power-pin rails, or text collisions.
   - No hierarchical-sheet generation support is visible in the current generator.

3. **A3 credible placement/routing**
   - Confirmed passives clustered away from the pins they serve; placement is not netlist-derived beyond coarse block positions.
   - Board `size_mm` is explicit 90×70; no auto-shrink sizing exists.
   - Layout metrics are not present in the gate report; no via-count regression threshold exists.
   - The routed board has roughly 233–234 vias, far above the target of under 60 for the ESP32 example.

4. **A4 parts quality**
   - Block definitions mostly have `lcsc: null`; parts are selected later without block-level provenance evidence.
   - `rules/rotations.csv` intentionally has no imported community corrections and lacks source/verification columns.
   - Package/pin-count verification against the EasyEDA endpoint is not implemented.

5. **A5 real dated parts data**
   - `pcbai doctor` reports no provider configured globally.
   - Example `pcbai.yaml` and `spec.yaml` still configure the fixture provider, contrary to the run-2 default-real-data requirement.
   - Snapshot auto-download on first use, stale-snapshot warnings, and one-click refresh are absent.

6. **A6 viewers/editing**
   - `docs/progress.md` already records that KiCanvas selection callbacks are not wired.
   - Board/schematic inspectors with journaled move/rotate/flip/value/LCSC/DNP/swap edits do not exist as product UI.
   - 3D missing-model reporting is unavailable; the brief now requires deriving it from footprint `model` paths instead of the GLB.

7. **A7 outside-agent evidence**
   - `docs/agents.md` has a same-session role walkthrough, not a separate agent completing a real change through skills+MCP.
   - `pcbai mcp doctor` does not exist.

8. **A8 truthfulness**
   - The MCP docs contradiction noted above must be fixed.
   - The README status line still contains the VitalQ reference and must become exactly: “Status: early development. Nothing here is proven on hardware. Treat every output as a draft that a human must check before ordering.”
   - Several `[x]` entries in `docs/progress.md` are detection/unit-level rather than product-level and need re-audit after A2–A6.

### Part B–D gaps visible from the baseline

- Only two examples exist, both microcontroller/USB breakout oriented; there is no eight-project general-purpose gallery.
- No third-party KiCad import corpus or parser compatibility tests exist.
- No block-authoring documentation or project-local block lookup exists.
- No design-system document or internal component library exists; the web UI is a functional dashboard rather than a finished product UI.
- No gate-report v2/PDF, release zip checker, event recorder, host-specific executed install guide, web Agents screen, file-watch live reload, command palette, keyboard shortcuts, or onboarding flow exists.
- No licensing/trust roadmap, licence-key/telemetry/update ADRs, edition registry, or Tauri spike exists.

## Baseline decisions recorded here

- The full taste-skill asset pack is about 38 MB of images/media. Committing it would conflict with the repository rule against large vendored binaries/assets that are not required for this local EDA app. Only its `SKILL.md`, scripts/references needed for guidance, and source provenance are retained in `.agents/skills/`; `docs/skills-used.md` records this conflict explicitly.
- Node exists at `/home/ubuntu/.local/node/bin/node` but is not on the default `PATH`; validation commands must prepend that directory or the environment blueprint must do so later.
- Run 2 will use small PRs. Work that changes README product claims, licence categories/files, or paid/external-service surfaces remains restricted and will be listed in `docs/questions.md` even when CI is green.
