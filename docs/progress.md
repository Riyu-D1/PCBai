# PCBai progress

Last updated: 2026-12-10 11:25 UTC

## Run 2 baseline

- [x] PR #1 merged into `main` as `f3de168c9f86e59768e5d21b92af016ccf9bc250`; GitHub check runs on that commit report `python-and-docs`, `example-acceptance`, and `web-example` successful.
- [x] Run-2 baseline written at `docs/run2-baseline.md` before feature work. Baseline validation commands run on 2026-12-10: `python3 -m pytest -q` (**360 passed, 1 skipped, 2 warnings**), `ruff check .` (**passed**), `mypy` (**clean, 67 source files**), and web `pnpm test` (**14 passed**).
- [x] Required external skill sources cloned/read; selected skills installed in `.agents/skills/` and documented in `docs/skills-used.md`.
- [ ] Remaining Part A gaps are open. The baseline directly confirmed the two largest product gaps: the ESP32 schematic had **0 wires / 89 global labels**, and its placement clusters passives away from the pins they serve on a fixed **90×70 mm** board.

## Run 2 Part A progress

- [x] A1 repository/platform/rules implementation is complete on [PR #3](https://github.com/Riyu-D1/PCBai/pull/3): `python-and-docs`, `example-acceptance`, `web-example`, `python-unit-macos-latest`, `python-unit-windows-latest`, and Devin Review are green. The PR remains open because it touches licence/JLCPCB restricted-merge categories, not because validation is missing. During validation we found and fixed two root causes: literal `(condition "true")` is not a valid unconditional KiCad custom-rule form, and pad/via hole spacing must be separated from hole-size constraints.
- [x] JLCPCB capabilities were re-fetched on 2026-12-10 from `https://jlcpcb.com/capabilities/pcb-capabilities`; 2-layer and new 4-layer `.kicad_dru` files now encode the dated source, minimum track/clearance, hole/via geometry, annular rings, hole spacing/clearance, edge clearance, silk clearance, and silk text dimensions.
- [x] KiCad library licence/provenance is now explicit: vendored footprint/symbol source commits are recorded in `THIRD_PARTY_NOTICES.md` and `docs/licenses.md`, and `packages/core/pcbai_core/gen/data/KICAD_LIBRARIES_LICENSE.md` is included in the built core wheel (verified by inspecting `pcbai_core-0.1.0-py3-none-any.whl`: licence present, 28 footprints present, symbol library present).
- [x] A2 readable schematics is implemented on branch `devin/run2-a2-readable-schematics`. Generated schematics use deterministic 2.54 mm-grid block clusters, real wires, power symbols for rails, no global labels, no-connect markers, filled title blocks, and short labels only on inter-block signal stubs. Large designs above 40 physical BOM components use a root sheet plus per-block hierarchical child sheets with sheet pins/hierarchical labels for non-power interface nets. Verified with `python3 -m pytest tests/generation/test_schematic_quality.py -q` (**7 passed**), including a 41-header hierarchy whose root sheet has 41 sheet symbols, whose exported `h0_IO1` net connects all 41 headers, and whose KiCad ERC is clean. The quality gate now checks symbol overlap plus Reference/Value/label text against symbols and other text using conservative geometric text boxes. On the committed examples, strict checks pass with fast-test **33 wires / 0 labels / 0 global labels / 0 quality errors / ERC 0 / DRC 0 / parity 0** and ESP32-S3 **131 wires / 73 labels / 0 global labels / 0 quality errors / ERC 0 / DRC 0 / parity 0**. The KiCad-exported netlist test also fails if one exported net merges pins from multiple design nets; both examples currently have no merged design nets. SVG/PNG renders are committed in `docs/screenshots/` and were visually inspected. Remaining honesty caveat: text geometry is approximate rather than exact font metrics, and nothing here is proven on hardware.
- [x] A3 credible placement/routing is implemented on branch `devin/run2-a3-layout-routing`. Placement is now netlist-anchored: USB-C is flush with the bottom edge, the ESD array sits between USB and MCU, headers are on opposite edges, mounting holes are in corners, the ESP32 antenna keepout is at the top board edge, regulator capacitors cluster around the regulator, and the high-frequency MCU decoupler rail terminal measures **<2 mm** from the served U3 power pin in `tests/generation/test_layout_quality.py`. RF collision geometry uses the physical fabrication outline plus antenna keepout rather than either the small pad bbox or the oversized rectangular bbox. Auto sizing trial-places candidates and shrinks only when placement succeeds; explicit sizes are respected. Reference designators are then placed in collision-free silkscreen space where possible and hidden rather than overlapping when no nearby position exists. Generated projects write the `Power` net class and copy the selected JLC `.kicad_dru` sidecar. GND stitching vias are inserted after routing, never as router endpoints. Gate reports now measure real board copper: vias, segments, total track length, longest net, nets routed on both copper layers, and unrouted items. The regenerated ESP32 example was routed with external Freerouting using prioritized item selection and validates with strict KiCad **ERC errors 0 / DRC violations 0 / unconnected 0** under the re-fetched JLC 2-layer rules. Its measured layout is **55 vias (including stitching), 403 segments, 1903.947 mm total track, longest net +3V3 at 146.545 mm, 20 nets on both layers**; the regression ceiling is **<60 vias** as justified in ADR 0011. Fast-test validates with the same ERC/DRC/unconnected zero counts and measures **3 vias / 45 segments**. `kicad-cli pcb render` top/bottom PNGs and refreshed PCB SVG/PNG are committed in `docs/screenshots/` and were visually inspected. Full validation after the A3 implementation: `python3 -m pytest -q` (**390 passed, 1 skipped**), `ruff check .` (**passed**), `mypy` (**clean, 68 source files**), plus `tests/repo` and layout tests (**22 passed**). Remaining honesty caveats: KiCad schematic parity still reports net_conflict warnings because intentionally unlabelled point-to-point wires inside blocks receive KiCad anonymous net names while the PCB carries PCBai design net names; these are warnings rather than fabrication DRC violations, but parity is not clean. Freerouting is optional/external, the built-in tscircuit fallback still uses uniform 0.25 mm copper, the intra-footprint hole-clearance exception is explicitly documented in ADR 0012/question 8, and nothing is proven on hardware.  

- [x] A4 Basic-first parts, rotations, and package verification are implemented on branch `devin/run2-a4-parts-rotations`. Block defaults now prefer dated JLC fixture rows marked Basic/Preferred where possible, each selectable part records LCSC/MPN/library type/provider/date/source evidence in `block.yaml`, red is the LED default because it is Basic, and through-hole headers are DNP unless `params.assemble=true`. Regenerated ESP32 validation on 2026-12-10 reports strict KiCad **ERC errors 0 / DRC violations 0 / unconnected 0**; the only parity findings are the documented **89 `net_conflict` warnings**. Gate evidence for qty 5 is `ready_for_signoff`, unfitted 0, blocking 0, exactly **3 Extended BOM lines**, estimated fixture parts cost **$45.168**, and unchanged measured routing of **55 vias / 403 segments / 1903.947 mm / 0 unrouted**. Fast-test reports the same strict zero ERC/DRC/unconnected counts, 12 documented `net_conflict` warnings, exactly 1 Extended BOM line, and estimated fixture parts cost **$8.844** for qty 5. `rules/rotations.csv` imports Apache-2.0 Fabrication-Toolkit rows as community/unverified data only, records GPL-3.0 matthewlai provenance without copying it, supports exact human verification through `pcbai rotations verify`, and keeps visual cards unless a rule is human-verified. `pcbai parts verify-footprints` compares KiCad footprint pad count/pitch with cached keyless EasyEDA component geometry; a live endpoint smoke check for C14663 returned a 2-pad/1.4 mm-pitch match. Validation after regeneration: `pytest -q` **419 passed, 1 skipped**; ruff clean; mypy clean across 69 source files; web `pnpm test` **15 passed** and `pnpm build` passed. Nothing is hardware-proven.


- [x] A5 snapshot-first parts data is implemented on [PR #7](https://github.com/Riyu-D1/PCBai/pull/7). `pcbai parts update` downloaded the real public Bouni/z2amiller `current-parts` snapshot on 2026-12-10 and validated **834,178 rows**, **842,219,520 bytes**, sha256 `2fbc5555fdeb684d99009a1f796c5937cb7d6f871b2e999aa5775c98036996e5`, publish date **2026-12-10**. Examples and new-project defaults no longer configure fixture providers; fixture SQL moved under `tests/fixtures/parts/` and CI explicitly injects it only for deterministic gates. CLI/MCP/API gate paths can bootstrap the snapshot on first use, with CLI `--no-download-parts` and a human-mode warning that the download is hundreds of MB. Gate cost strings now say `parts cost (snapshot YYYY-MM-DD)` whenever snapshot-backed. Snapshot rows older than 7 days produce `orderability_stale_snapshot`; `pcbai parts update --force` is the one-command refresh, and the web order gate has a refresh card/button. The refresh card was exercised in a real browser by temporarily ageing local provenance (it showed snapshot date 2026-11-01, age 39 days, and the refresh button); the provenance file was restored immediately afterward. `pcbai doctor` now reports snapshot provenance/age/size/hash plus JLC Open API key presence without contacting JLCPCB or claiming live access. Final local evidence commands: `pcbai gate run examples/esp32s3-usbc-breakout --boards 5 --json` with no fixture/snapshot environment override returned `ready_for_signoff`, 0 unfitted lines, exactly **3 Extended lines**, cost **$45.15** for qty 5, source `parts cost (snapshot 2026-12-10); snapshot-sqlite; supplier price tiers captured at snapshot time`, and no stale warning; the same fast-test command returned `ready_for_signoff`, 0 unfitted lines, exactly **1 Extended line**, and cost **$8.838** for qty 5 with the same snapshot date. Updated Playwright README evidence shows dated snapshot provenance in BOM rows and the dated cost string in the order gate. Validation: `pytest -q` **436 passed, 1 skipped**; `ruff check .` passed; `mypy` clean across 69 source files; web `pnpm test` **17 passed**; `pnpm build` passed. Nothing is hardware-proven and snapshot data is not live.

- [x] A6 interactive viewers and inspectors are implemented on [PR #8](https://github.com/Riyu-D1/PCBai/pull/8). KiCanvas is wrapped rather than forked (ADR 0016): board/schematic initial views fit objects, direct clicks select real symbols/footprints, React can highlight a selected reference, the KiCanvas focus overlay no longer swallows clicks, and board pad disambiguation is resolved as footprint-first selection. The board inspector now exposes numeric X/Y/rotation/side, 0.1/1 mm nudges, rotate 90°, flip, automatic post-edit DRC, visible undo, and findings hover highlight; all mutations use journal commands. The schematic inspector exposes value/footprint/LCSC/DNP fields, pins and nets, datasheet links, real supplier search + assign, and BOM alternatives swapped through one `swap_part` journal command. Hierarchical child-sheet DNP and swap commands now update/undo all matching symbol units instead of silently editing only the root sheet. The 3D screen computes missing models from authoritative footprint `(model ...)` paths, lists the missing refs/paths, highlights on click using GLB footprint nodes plus a marker overlay, and keeps loading/top/bottom/iso controls. Live GUI validation command: `cd packages/web && node scripts/validate-viewer-interactions.mjs` against the local API/Vite servers; result passed **board object zoom, board click select, board nudge journaled, board undo, board numeric/side inspector fields, board rotate 90 journaled, board flip journaled, schematic click select, schematic pins table, schematic DNP journaled, schematic supplier search, schematic alternative swap journal type, 3D footprint missing-model list, and 3D highlight/presets**. Validation: `pytest -q` **446 passed, 1 skipped**; ruff clean; mypy clean across 65 source files; web `pnpm test` **19 passed**; `pnpm build` passed. Nothing is hardware-proven.

- [x] A7 agent-surface evidence is implemented on [PR #9](https://github.com/Riyu-D1/PCBai/pull/9). `docs/agent-run-log.md` now records two real separate-agent Devin sessions. Run 1 (`adc78de55cdc402ca9effbeea89fd02c`, commit `a080734a970cb8e4208ff6e1936a692235ceb3d3`) was **not clean**: the agent added the I2C header/pull-ups and reached 0 unrouted/non-zone DRC errors only after hundreds of low-level track/undo operations, but the gate stayed blocked by 112 stale zone-fill violations because MCP had no zone-refill operation and autorouting/`pcbnew` dependencies were absent. Fixes from that log added undoable core/MCP `refill_zones`, read-only MCP `journal_read`, corrected routing/journal documentation, documented generated-project regeneration semantics, and added ADR 0017. Run 2 (`9d6347aca5f7475baa791c06494bdd32`, commit `c0011d8311005b2231fb5859a7235cb0649f8855`) was **clean**: exactly 35 MCP calls, one `generate_project` journal entry (`cmd-b6f9c2faec73`), no hand-edited KiCad S-expressions, autorouting through tscircuit, **ERC 0 errors / 0 warnings**, **DRC 0 errors / 16 documented net_conflict warnings**, **0 unrouted items**, **gate ready_for_signoff with 0 blockers**, unsigned as required. Post-run friction fixes added MCP `spec_blocks`, compact inverse summaries in `journal_read`, effective `spec.yaml` writeback, corrected render/gate documentation, readable unnumbered-pad DFM labels, and editable-install routing/catalog documentation. `pcbai mcp doctor --json` was run for real: server started, initialized, listed **33 tools**, opened a temporary KiCad project, and `project_status` succeeded. Validation after all A7 fixes: `python3 -m pytest -q` **456 passed, 1 skipped**; `ruff check .` passed; `mypy` clean across 67 source files. Nothing is hardware-proven; the clean run is workflow evidence, not evidence that the changed board works electrically.

## Current status

PCBai is still in early development and is **not** hardware-proven. The monorepo now contains a tested KiCad file/parser layer, design graph, broad invertible command journal, validators, parts providers/fit scoring, fabrication exporters, gate/signoff logic, release/pin-1 artifacts, deterministic fab-review parsing, pinmap export, deterministic project generation, tscircuit autorouting writeback plus optional external Freerouting fallback, an undoable external LCSC library importer, a FastAPI local API, a React web app with KiCanvas/3D/order-gate evidence, an official-MCP-SDK stdio server exposing the required tool names, a complete Typer command surface, and six agent-role skills.

The ESP32-S3 USB-C breakout example is generated, fully routed, validated by KiCad with zero strict ERC/DRC violations, fitted against the dated public parts snapshot (`2026-12-10` in the local validation cache), and produces order artifacts. No board has been ordered, assembled, or powered.

## Environment verified here

- `kicad-cli version`: `10.0.8`
- Python available in this environment: system `3.10.12`; uv-installed `3.12.16`
- Node: `v22.12.0`; pnpm: `9.15.9`
- KiCad CLI discovery: `/usr/bin/kicad-cli`

## Milestones

### Phase 0 — Research & skeleton
- [x] KiCad 10 installed in environment; `kicad-cli version` reported `10.0.8`
- [x] `docs/research.md`, `docs/architecture.md`, `docs/licenses.md`, first ADRs — present and checked by `tests/repo/test_docs_ci.py`
- [x] Monorepo scaffold, uv + pnpm workspaces, ruff/mypy/pytest/vitest wired — local tests run; CI still must stay green on `main`
- [x] `.env.example`, `LICENSE` (MIT), `THIRD_PARTY_NOTICES.md`, README with honest status

### Phase 1 — Core engine + CLI + MCP
- [x] S-expression layer: parser/writer round-trip tests and KiCad-load oracle coverage exist in `tests/core`; large real PCB round-trip was smoke-tested locally earlier
- [x] DesignGraph with nets/pins/placements — covered by core/API/MCP tests; KiCad power symbols are correctly excluded from physical BOM/placement validation
- [x] Command system + journal + undo + git commit integration — property/footprint/component/wire/label/outline/zone/track/via commands are implemented with inverses; `route_net`, `import_lcsc_library`, and whole-project `generate_project` are also implemented as undoable command batches. Git commits are created only when the project root itself is the git worktree, so parent repositories are not swept into command commits
- [x] kicad-cli wrapper for ERC, DRC, netlist, position, gerbers/drill, GLB, render, SVG
- [x] Validators — ERC/DRC adapters, parity, DFM/review/BOM-CPL checks, package/rotation rules, and initial JLC orderability checks exist; depth still needs hardware review
- [x] Parts providers and fit scoring — fixture, snapshot reader/update flow, Open API client adapter, package normalization, fit scoring, provenance, and wiped-snapshot guards exist; public Bouni snapshot downloads were checksum/row-count verified locally; after A5 the dated public snapshot is the default and fixture databases are tests/demos only
- [x] Fab outputs — BOM/CPL/gerber helpers and a versioned release package with manifest/report copies exist and were produced for the ESP32-S3 example
- [x] Gate — report, signoff, invalidation, stock blocking, artifact regeneration, pin-1 visual artifacts, missing-supplier findings, and project-configured provider selection exist; the example reached `ready_for_signoff` using dated snapshot data
- [x] Generation pipeline and block library — deterministic generation, placement, copper pours, autorouting, zone refill, and project-local symbol/footprint libraries implemented; dense explicit-size placement fails explicitly rather than writing known footprint/keepout overlap (ADR 0009)
- [x] Pinmap extraction and `pins.h`/`BOARD.md` generation — ESP32 example exports 53 rows using real U3 pin numbers/names
- [x] Fab review deterministic parser and draft reply — covered by MCP/API tests
- [x] CLI and MCP server — MCP has all required tool names through the official SDK; generation/routing/import are implemented rather than structured stubs
- [x] Agent skills — manager, hardware, coder, cost, firmware, reviewer skills plus AGENTS/marketplace/Cursor metadata exist; they still need real-project use review
- [x] Example board acceptance — routed ESP32-S3 example exists, produces artifacts, and passes the strict checks below with zero violations

### Phase 2 — Web app
- [x] API server and React screens exist with bearer-token auth
- [x] All nine required screens captured through Playwright into `docs/screenshots/` and embedded in `README.md`
- [x] KiCanvas schematic/board viewers render real project files through the bundled MIT-licensed KiCanvas browser build
- [x] 3D screen renders the real exported `board.glb`
- [x] Order gate displays generated pin-1/polarity SVG artifacts and persists human visual-check decisions
- [~] Structured edit coverage, SSE behavior, and interactive depth have tests but still need broader real-project use review

### Phase 3 — Hardening and breadth
- [x] Second example — `examples/fast-test` is generated and KiCad-validated; evidence below
- [x] KiKit panelization option — `pcbai panelize` invokes external KiKit; locally validated with KiKit 1.8.1 in `/tmp/kikit-venv`
- [x] InteractiveHtmlBom option — `pcbai ibom` invokes external `generate_interactive_bom`; locally validated with InteractiveHtmlBom 2.12.0 in `/tmp/kikit-venv`
- [x] Netlist/placement diff between git revisions — `pcbai diff <rev>` compares authoritative KiCad-exported schematic netlists, PCB pad connectivity, placements, values, and footprints; hierarchical child sheets are staged from git revisions
- [x] KiCad 10 design-variant BOM read support — component-level `dnp`, BOM/POS flags, Value/Footprint/LCSC field overrides are applied through CLI/API BOM fitting; sheet-level variants and pin-map overrides are documented limitations
- [x] KiCad 11 IPC adapter detection + docs — `pcbai doctor` reports socket/pipe environment, `kipy`, and CLI `api-server` availability; local KiCad 10.0.8 does not provide the IPC server
- [x] Performance — reproducible 507-component benchmark script exists at `scripts/benchmark-performance.py`; measured numbers below
- [x] Windows/macOS path handling — unit coverage exists for spaces/unicode, `~`, project-relative databases, and platform-native candidate paths; actual Windows/macOS hosts were not available here

## What passed locally

- `pytest -q` → **360 passed, 1 skipped, 2 warnings** (one FastAPI/opentelemetry deprecation warning chain and one KiCad SWIG deprecation warning) in 66.50 s. The skipped test is an optional integration test whose external precondition is not configured in this environment.
- `ruff check .` → **passed**.
- `mypy` → **Success: no issues found in 67 source files**.
- `cd packages/web && pnpm test` → **14 passed** in 0.979 s.
- `cd packages/web && pnpm build` → production build **passed**, with only Vite chunk-size warnings.
- `cd packages/router-bridge && node test/selftest.js` → **selftest passed**; bridge routed 2/2 test nets without degradation.
- MCP exact inventory test confirms all 30 required tool names and the three required resource URIs are registered.
- CI workflows run the strict ESP32 ERC/DRC acceptance commands, the reusable `action.yml` check, fixture-backed gate/artifact verification, order-artifact upload, and a Playwright nine-screen capture as CI artifacts. On `13d3b099defe470aad6f79fa0cf944474288dbed`, `python-and-docs`, `example-acceptance`, `web-example`, and Devin Review all passed on the pull request.

## ESP32-S3 example evidence

Commands run in `examples/esp32s3-usbc-breakout` on 2026-12-09:

```bash
kicad-cli sch erc --severity-error --exit-code-violations esp32s3-usbc-breakout.kicad_sch --output /tmp/esp-erc-new.json --format json
kicad-cli pcb drc --schematic-parity --severity-error --exit-code-violations esp32s3-usbc-breakout.kicad_pcb --output /tmp/esp-drc-new.json --format json
```

Observed results:

- ERC exit code **0**; JSON violations **0**.
- DRC exit code **0**; violations **0**, unconnected items **0**, schematic parity items **0**.
- The earlier `lib_footprint_mismatch` was root-caused to footprint-embedded zone coordinates: KiCad 10 stores those zones in absolute board coordinates, while PCBai had copied library-local coordinates unchanged. ADR 0008 records the format decision. The zone is now physically under the ESP32 antenna area, the autorouter treats it as a copper obstacle, and the warning is gone rather than suppressed.
- Routed board contains 1826 `(segment` entries and 233 `(via` entries in the validated PCB; board sha256: `6e1e30f49082a44ff3ec4c88b4c329f4f5cc46a102c5b9b19639e4462d588932`.
- Gate report in `order/v20261209-200657/gate-report.json`: `ready_for_signoff`, stock ok **true**, unfitted lines **0**, blocking findings **0**, estimated fixture parts cost **$53.58 for qty 5**.
- Produced release artifacts include `BOM.csv`, `CPL.csv`, `esp32s3-usbc-breakout-gerbers.zip`, `board.glb`, `manifest.json`, pin-1 SVGs, and top/bottom preview PNGs.
- Firmware outputs exist at `build/pcbai/firmware/pinmap.json`, `pins.h`, and `BOARD.md`; U3 is correctly inferred as the MCU.

## Routing/undo evidence

- Real CLI route run on the copied ESP32-S3 project: all nets routed in **185919 solver steps**, **1927** trace segments/vias written, no unrouted nets, zones refilled.
- Real optional Freerouting CLI 2.6.0 run on a freshly generated unrouted fast-test project: Specctra DSN export/import through external `pcbnew` processes succeeded, **87** trace segments/vias were written, Freerouting reported **0** unrouted items, zones refilled, and strict KiCad DRC exited **0** with zero violations/unconnected/schematic-parity items. With the Node/tscircuit backend unavailable, `generate(..., route=True)` also used the automatic fallback successfully and wrote **74** trace segments/vias on a fresh fast-test project. Freerouting remains optional and is never vendored or imported.
- One undo of that route restored the exact original PCB bytes/hash in the earlier local verification.
- `tests/commands/test_command_ops.py::test_generate_project_is_one_undoable_batch` proves a no-route generated project is created and removed as one undoable `generate_project` batch. Cancellation tests now prove interrupted generation restores PCB content, empty directories, executable permissions, symlinks, read-only directories, and rejects malicious symlink traversal before deleting the original tree.
- Real external `easyeda2kicad` import of `C25804` succeeded: symbol `0603WAF1002T5E`, footprint `R0603.kicad_mod`, STEP/WRL models, and an undoable journal entry.

## Web evidence

The final Playwright capture command was:

```bash
cd packages/web
PCBAI_API_TOKEN=screenshot-token node scripts/capture-example-screenshots.mjs
```

It captured all nine files `docs/screenshots/web-01-projects.png` through `web-09-journal.png` at 20:10–20:11 UTC after the keepout-aware reroute. Manual image inspection confirmed:

- overview cards show 19/19 BOM lines fitted and gate `ready_for_signoff`;
- schematic and board render through KiCanvas rather than fallback text;
- 3D renders the exported GLB;
- BOM rows are fitted with dated snapshot provenance;
- order gate shows pin-1 SVG artifacts for D1, D2, U1, U2, and U3.

## Review rounds already handled

- First Devin Review round: all findings resolved earlier in the session.
- Second Devin Review round: all ten findings resolved; fixes pushed through `3f7c1da9e69e588caca6082b647f8370d6d08a5f`.
- Third Devin Review round: all ten findings resolved; fixes pushed through `4be8d0a0cbdddd0693bdd3bd8f8f654da9f74993`.
- Fourth Devin Review round: eight open findings handled (seven fixed, security signoff finding rejected as the specified local MCP trust model); fixes pushed through `63472bfe4f1135b2bf6e497883a08b59f8bc3f21`.
- Fifth Devin Review round: nine open findings handled (eight fixed, PLAN.md role finding rejected as the same local stdio trust model); fixes pushed through `686ca485f2a4c5a88ff07013e3cf8cfb6cc1294f`.
- Sixth Devin Review round: two InteractiveHtmlBom findings fixed; fixes pushed through `5f610413b83dec275b59385de3f25bc3e9e862fb`.
- Seventh Devin Review round: three open findings fixed (sanitized BOM filename, inline absolute parts database, mounting-hole dry-fit exclusion); fixes pushed through `f3c5d0ef0af4a128e35c31b03ffcdb75a0a2e29f`.
- Eighth Devin Review round: three open findings fixed (move/rotate carrying embedded footprint zones, rotated keepout geometry passed to the autorouter, dense explicit-size placement failing explicitly instead of violating keepouts); fixes pushed through `b0e78b28421dacce6ca1cea8ad20fe3d5fc06f12`.
- Later 2026-12-09 rounds: flipped-footprint routing placement/oracle issues, complete embedded-zone transforms, interruption rollback, exact byte-preserving route undo, stale unsupported command scaffolding, and Freerouting jar probing were fixed through `98898b1ecf869bb4d3670e7aa457381a6f7b4da0`.
- Generation rollback review round: file-only rollback was replaced by validated tar snapshots preserving symlinks, empty directories, executable bits, hardlinks, and read-only directories; manual extraction avoids Python 3.14 filter rejection of legitimate project links while rejecting symlink traversal before deletion. Fixes are pushed through `762798e80a046bbfe851521032f917c625b41845`.
- Final multi-project/path hardening rounds: privileged file bits are not recreated during rollback; file-hinted routing/editing uses the selected board; stored-spec connectivity is checked before rerouting; symlinked project identity and standalone project links are distinguished; child sheets are not mistaken for independent projects; suffix-named generation directories journal correctly; and generic MCP edit batches reject project generation in favour of the dedicated generate tool. Fixes are pushed through `13d3b099defe470aad6f79fa0cf944474288dbed`; the following Devin Review completed with no open findings.

## Phase 3 evidence

Commands/tests run on 2026-12-09:

```bash
cd examples/fast-test
kicad-cli sch erc fast-test.kicad_sch --output /tmp/fast-erc.json --format json
kicad-cli pcb drc fast-test.kicad_pcb --output /tmp/fast-drc.json --format json
```

Both commands exited **0**; ERC violations **0**, DRC violations **0**, DRC unconnected items **0**, schematic parity items **0**.

Integration commands validated locally with explicit executables:

```bash
PCBAI_KIKIT=/tmp/kikit-venv/bin/kikit pcbai panelize examples/fast-test --json
PCBAI_INTERACTIVE_HTML_BOM=/tmp/kikit-venv/bin/generate_interactive_bom pcbai ibom examples/fast-test --json
```

They wrote `build/pcbai/order/fast-test-panel.kicad_pcb` and `build/pcbai/order/ibom/fast-test.html` respectively. These generated paths are gitignored.

Diff/variant/path coverage commands:

```bash
python3 -m pytest -q tests/core/test_diff.py
python3 -m pytest -q tests/parts_fab/test_parts_fab.py::test_kicad10_component_variants_are_applied_to_bom
python3 -m pytest -q tests/core/test_paths.py
```

At the points run, these reported **5 passed**, **1 passed**, and **4 passed** respectively. The diff tests require local `kicad-cli` because the implementation uses KiCad's own exported netlist rather than PCBai's connectivity guess.

Performance command:

```bash
PYTHONPATH=packages/core python3 scripts/benchmark-performance.py --led-count 250 --runs 5
```

Observed output on this VM: **507 components**, **761 nets**, **507 placements**; generation **23.305 s**; design-graph parse median **1.328 s** over five runs (`1.751, 1.375, 1.328, 1.324, 1.253`); KiCad render **1.45 s** to a **76,815-byte** PNG. The board/render were temporary benchmark outputs, not hardware validation.

## What failed / is not yet proven

- No PCBai-generated board has been ordered, assembled, or powered.
- No JLC Open API live access; no credentials were provided or used. Recorded/public snapshot/fixture tests only.
- Local example gate validation uses the dated public parts snapshot when present; deterministic CI still uses labelled fixture data. Neither is live pricing or stock.
- `spec_expand.parts_fit` uses fixture/project/environment provider configuration when available. If none is configured or the database is unavailable, it still reports a warning and an empty fit list rather than inventing supplier data.
- Windows/macOS unit legs run in CI, but KiCad/ERC/DRC and GUI validation are still Linux-hosted here.
- Directories containing multiple independent KiCad projects are only partially supported: file-hinted reads/edits/routing select the requested board, but undo is explicitly refused there because the journal is directory-scoped. Keeping each KiCad project in its own directory remains the supported editing layout.
- Separate-agent MCP workflow evidence now exists in `docs/agent-run-log.md`; it validates the fast-test workflow only, not a real hardware design or external non-Devin host.

## Next

Assess the remaining Definition-of-Done gaps honestly: hardware unproven, real-agent skill use, platform validation outside Linux, and manual merge review for the restricted categories listed in `docs/questions.md`.

## Open questions

Tracked in `docs/questions.md`.
