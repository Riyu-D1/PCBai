# PCBai progress

Last updated: 2026-12-12 00:10 UTC

Legend:

- `[x]` means the stated implementation/evidence exists in `main` (or the named artifact/branch) and was verified by the command or artifact named in the entry. It never means hardware-proven, fab-accepted, or ordered.
- `[~]` means partial: detection-only, unit/fixture-only, narrower than the requirement, blocked on a documented external decision, or otherwise not safe to treat as complete.
- `[ ]` means not done.

## Run 3 closeout audit (2026-12-12, Riyansh's Intel Mac, macOS 15.6.1, KiCad 10.0.4)

This section is the honest run-3 final state. It supersedes the in-progress
language in the detailed entries below: every run-3 PR is merged.

- [x] **Merge state:** the full run-3 chain (#22-#30 consolidated in #40, plus #30) and all follow-up fix PRs (#41-#44, #46, #47) are merged to `main`. Nothing run-3 remains in open stacked branches. `main` tip after the closeout merges is recorded in the final report; the repository is public.
- [x] **Local full verification (this Mac):** `pytest` **648 passed, 30 skipped, 0 failed**; `ruff check` clean; `mypy` clean (77 source files); web lint, **37/37** vitest, production build green; viewer interactions **29/29**; autosave validation green; gallery validation **8/8**; desktop dev-mode E2E green (gate `ready_for_signoff`, release `ready_for_jlcpcb_upload`); third-party KiCad corpus **7/7** (`{"failed": 0, "ok": true, "validated": 7}`).
- [x] **macOS installer proof (this Mac):** unsigned x64 dmg built (`PCBai-0.1.0-x64.dmg`, ~123 MB), copied to `/Applications`, and driven end-to-end by `packages/desktop/scripts/verify-installed-macos.mjs` over CDP: project generation, library component insert, sync+autoroute (copper segments present), honest ERC errors for the unwired insert (2 errors), undo to a clean board (ERC 0 / DRC 0), 3D glb export, gate `ready_for_signoff`, release check `ready_for_jlcpcb_upload`, close and reopen with persisted content. Seven committed screenshots in `docs/screenshots/macos/`. The packaged autorouter initially failed because pnpm symlinked node_modules broke when copied (PR #46); the fix stages the bridge self-contained with `pnpm deploy` and routes through Electron-as-Node.
- [x] **Performance (this Intel Mac):** synthetic 520-component 4-layer board (2.26 MB, 1,040 tracks): open project 331 ms, overview 1.85 s, schematic workspace 432 ms, PCB workspace load 1.15 s, steady frame median/p95 **16.8/17.5 ms**, workspace roundtrip 1.54 s, warm graph API **16 ms** (graph cache). One initial render jank of **861 ms** is confirmed real on this hardware — see gap (g).
- [~] **Hosted CI:** runners are finally allocating (the multi-hour queue stall matched upstream GitHub bug actions/runner#3872). Status as of this edit: `kicad` workflow green on all legs; `ci` python-unit-macos and python-unit-windows green; ubuntu kicad-dependent jobs failed because the ubuntu-latest (26.04) runner image's PPA kicad build cannot load pcbai-written files — extensively bisected in throwaway PR #45 (ruled out env vars, LD_LIBRARY_PATH, file location, users, missing `.kicad_prl`; clean ubuntu 24.04/26.04 docker passes with identical versions), fixed by moving those jobs into the official `kicad/kicad:10.0-full` container (PR #50, CI running). The e2e web-capture leg and desktop-release installer matrix remain unproven until those runs complete; do not treat hosted CI as fully green yet.
- [~] **Windows/Linux installers:** the desktop-release matrix ran for the first time and failed at the router-bridge staging step (pnpm 10 rejects `deploy` without `--legacy`); fixed in PR #49. No Windows or Linux installer artifact has been produced or smoke-tested yet.
- [x] **Atomic command batches (gap d):** implemented and merged in PR #48 — a failing multi-command batch rolls the applied prefix back in reverse order, journaled, with the rollback outcome in the error. Regression test: second-command failure leaves the first edit absent with undo entries in the journal.
- [ ] **Hand-routing preservation (gap a):** not implemented. `sync_pcb` strips all top-level copper and autoroutes the authoritative schematic connectivity; existing hand routing survives only when routing fails or an external-write conflict is detected. Proper preservation needs connectivity/island analysis, existing-copper obstacle modeling in `build_board_route_input`, and incremental routing semantics — deeper CAD work than the closeout could honestly absorb. The README documents the whole-board-rerouting behavior explicitly.
- [ ] **Schematic net highlighting (gap b):** not implemented. PCB net highlighting is complete and verified; the schematic viewer has no equivalent.
- [ ] **Inner-layer-aware routing (gap c):** not implemented. The tscircuit path routes outer layers only; 4-layer boards get truthful stackups/zones/keepouts but no inner-layer signal routing.
- [~] **Console tab (gap e):** not implemented as a separate tab; Messages/Checks/Journal/Agents bottom-panel coverage exists.
- [~] **Degraded-environment UI evidence (gap f):** `/environment` reporting exists and unit coverage exists; browser evidence of degraded KiCad/MCP/JLC states is still absent.
- [~] **Initial viewer jank (gap g):** measured, not fixed. The one-time ~0.4-0.9 s mount cost on large boards is dominated by KiCanvas parse/render on this hardware; steady-state interaction afterwards is 60 fps.
- [ ] **Human-only steps (unchanged):** JLC Open API live credentials, the JLCPCB preview upload, and separate-agent host transcripts in Claude Code/Codex/Cursor remain Riyu-only; instructions live in `docs/HANDOFF.md` and `docs/questions.md`.

## Run 3 desktop implementation

- [x] CAD UX research and desktop layout specification exist at `docs/ux-research.md` and `docs/desktop-ux.md`; KiCad evidence includes source-confirmed editor pane structure, not only screenshots/marketing pages. This is a design specification, not proof that the implementation is complete.
- [x] Electron was chosen over Tauri 2 for the first desktop shell; the comparison and rationale are in `docs/architecture.md`. Main reasons: one bundled Chromium renderer for canvas/WebGL consistency, mature CDP/Playwright automation, and lower-risk native shell integration. Installer size is the accepted tradeoff.
- [x] Desktop shell implementation exists in `packages/desktop`: Electron main/preload process, per-launch localhost API sidecar token, native File/Workspace menus, `.kicad_pro` file association metadata, open-file routing, drag/drop project open support, OS-backed encrypted LLM key storage through `safeStorage`, and a disabled-until-configured update hook. Unsigned signing environment hooks exist in the release workflow.
- [x] PyInstaller API sidecar builds and starts on Linux. Local verification on 2026-12-11: `python3 -m PyInstaller ... packages/desktop/packaging/pcbai-api.spec` produced a **28 MB** `/tmp/pcbai-sidecar-dist/pcbai-api`; running it with a smoke token returned HTTP 200 `{"ok":true,"data":{"service":"pcbai-api","version":"0.1.0"}}` from `/health`.
- [x] Linux Electron packaging was locally verified after implementation: `electron-builder --publish never --linux` produced `packages/desktop/dist/PCBai-0.1.0-x86_64.AppImage` (**about 134 MB**) and `packages/desktop/dist/PCBai-0.1.0-amd64.deb` (**about 101 MB**). These are unsigned local artifacts, not release validation for macOS/Windows.
- [x] The unpacked Linux desktop app launched under `xvfb-run`; the embedded Python sidecar started on an ephemeral port and the renderer connected through CDP. The Playwright/CDP smoke check observed `file:...#/projects`, populated project examples, `window.pcbaiDesktop.apiBase` set, a token present, and `/projects` returning HTTP 200. This verifies shell/API/render integration on this Linux VM only.
- [~] Release workflow `.github/workflows/desktop-release.yml` is implemented for macOS `.dmg`, Windows NSIS `.exe`, Linux AppImage/`.deb`, sidecar smoke, artifact upload, and draft-release attachment. It has not yet produced a hosted cross-platform artifact set because repository Actions remain constrained by the account billing/public-visibility problem; do not treat the workflow as green.
- [x] Professional CAD workspace layout is implemented in the React shell: persistent left project browser (Files/Design/Nets/Findings), horizontal Schematic/PCB/3D/Parts/Manufacture workspace tabs, right inspectors in the editor workspaces, collapsible Messages/Checks/Journal/Agents bottom panel, shared component/net selection, cross-probe action, and keyboard shortcuts. Browser validation on 2026-12-11 against `examples/esp32s3-usbc-breakout` passed project open, component selection, cross-probe schematic→PCB selection preservation, GND net selection, bottom-panel real/empty states, workspace keyboard switching, collapse/expand, 3D highlight, and light/dark rendering at 1440×900. Twenty `docs/screenshots/cad-*.png` captures cover all main screens in both themes, including the updated Projects environment and project-card evidence. Remaining truthful gaps: no separate Console tab exists, and schematic net highlighting is not implemented.
- [x] KiCad 10 PCB net highlighting is implemented in the CAD workspace. The vendored KiCanvas parser now preserves string net identities from KiCad 10 `(net "NAME")` copper objects, resolves name filters through legacy numbered net tables, preserves the active highlight across board flips, and reports user copper-net clicks to the workspace; workspace net selection passes the authoritative net name to `highlight_net()`, and Escape clears the overlay. Browser validation on 2026-12-11 against `examples/esp32s3-usbc-breakout` observed **122,334 changed canvas pixels** when GND was selected, a pixel-exact return to baseline after clearing, normal exclusive component selection afterward, and no board-color regression. Committed evidence: `docs/screenshots/cad-light-04-board-net-baseline.png`, `docs/screenshots/cad-light-04-board-net-highlight.png`, and `docs/screenshots/cad-light-04-board-component-after-net.png`. Final validation of `packages/web/scripts/validate-viewer-interactions.mjs` passed all viewer checks, including direct GND highlight/clear, flip-round-trip persistence, copper-click inspector synchronization, geometrically correct overlapping-trace picks, sparse legacy net-number names, simulated legacy numbered-copper highlighting, consumed `?net=GND` deep-link highlight/clear, component selection, journaled board/schematic edits, supplier search, and 3D interactions; the overlapping-pick and sparse-net regressions failed before their fixes, and the legacy highlight regression was also shown to fail when name resolution was deliberately disabled. Web validation after review fixes: **28/28 tests passed**, lint passed, and production build passed. Schematic net highlighting remains unimplemented.
- [x] The Projects home now implements the specced environment and recent-project cards. `/environment` reports KiCad only after CLI discovery/version succeeds and the reported major version is 8, 9, or 10; unsupported/missing KiCad states carry install guidance and explicitly say viewing still works while ERC/DRC/export/gate do not. It validates the local parts snapshot with `SnapshotPartsProvider` and reports its row count/date, probes MCP readiness through `pcbai mcp doctor --json` rather than binary presence alone, and marks JLC Open API as configuration-only rather than a passing live capability. Project cards use real KiCad file/pcbai.yaml mtimes and invalidation-aware gate status/generated time; malformed or foreign-project gate reports surface as `invalid` instead of hiding the project or inheriting another project’s approval; gate status reads are non-mutating so an imported symlinked report cannot rewrite a victim report. Validation on 2026-12-11: **55 API tests passed**, **26 web tests passed**, production web build passed, and visible-browser validation passed in light and dark mode with ground-truth checks for KiCad 10.0.8, snapshot 2026-12-10 / 834,178 rows, MCP 34 tools, amber unconfigured JLC state, mixed gate pills, and real project mtimes; updated 1440×900 evidence is committed in `docs/screenshots/cad-*-01-projects.png` and `docs/screenshots/cad-*-01b-project-cards.png`. Unit regressions cover unsupported KiCad 7, missing MCP CLI, and credential-configured JLC states; browser evidence for those degraded states is still absent.
- [~] Cross-platform KiCad CI coverage is now defined in `.github/workflows/kicad.yml`: the existing Linux container acceptance job remains, and new macOS/Windows jobs install KiCad, resolve `kicad-cli`, run `pcbai check`, Gerber/BOM/CPL exports, and the fixture-backed order gate, then upload their JSON/CSV/zip evidence. The exact command sequence was run locally on Linux on 2026-12-11 and reached `ready_for_signoff`; hosted macOS/Windows runs are still not verified because Actions runners do not start while the repository remains private/billing-constrained.
- [~] JLC Open API integration is implemented and tightened for the live-probed component-detail contract: exact-byte signed JSON POSTs, batch limits, bare-list/wrapped response parsing, `unitPrice` tiers, first/second type names, solder-joint counts, and explicit business-error handling. Tests use a labelled synthetic successful-response shape plus a small recorded real permission-denied response, and an optional pytest performs one real `C25804` lookup only when user-supplied `JLCPCB_*` credentials exist. ADR 0023 documents why successful supplier responses are not redistributed. No credentials were available here, so live stock/price/currency behavior remains unverified and the requirement is not fully closed.
- [~] External-agent host verification is precisely documented in `docs/agent-tests.md`. MCP startup/tool listing/read-only status is verified locally (`pcbai mcp doctor` on 2026-12-11: **34 tools**, initialized), the Claude plugin package is synchronized and previously validated, and separate Devin MCP-only agent transcripts exist in `docs/agent-run-log.md`. Claude Code/Codex/Cursor installation shapes were validated in run 2, but their separate-agent design tasks were **not** run because the run-3 VM has no host binaries or signed-in credentials; this remains a human/sign-in step rather than a hidden completion.
- [x] Desktop end-to-end validation is implemented in `packages/desktop/scripts/e2e-user-flow.mjs` and wired as `pnpm --filter @pcbai/desktop test:e2e`. The real Electron webview generates a fresh KiCad project from the fast-test spec, adds component `C90` through the Schematic UI, verifies schematic/PCB placement and autorouted copper, runs ERC/DRC, undoes both mutation commands and verifies the clean generated board returns to zero error-severity ERC/DRC findings, opens PCB and 3D workspaces, exports/reloads `board.glb`, runs the order gate, validates the release package through the new UI action, closes Electron, reopens the saved project from the desktop home screen, and confirms persisted board content. It uses the checked-in fast-test fixture provider explicitly labelled test-only; this validates software flow, not live supplier behavior. Local Linux/xvfb result on 2026-12-11: `dirty_erc.error=2`, `clean_erc.error=0`, `clean_drc.error=0`, gate `ready_for_signoff`, release check `ready_for_jlcpcb_upload`, `reopened_project=true`. Evidence screenshots are written to `PCBAI_DESKTOP_E2E_EVIDENCE` when set, otherwise inside the temporary workspace. `.github/workflows/ci.yml` now defines a hosted Linux desktop-E2E leg using the KiCad 10 PPA and xvfb, but it has not run because hosted Actions remain blocked; it is definition only, not hosted evidence.
- [x] Desktop large-board responsiveness is implemented and measured in `packages/desktop/scripts/perf-500-board.mjs` with fixture builder `scripts/build-large-fixture.py`. The synthetic fixture is explicitly non-hardware evidence: **520 placed components**, **4 copper layers** verified through `pcbnew`, **1,040 copper track segments**, and a **2,260,343-byte** PCB. Local Linux/xvfb/Electron result on 2026-12-11: project open **121 ms**, overview **3,892 ms**, schematic load **877 ms**, PCB KiCanvas load **2,857 ms**, schematic→PCB reload round trip **4,850 ms**, post-load frame median/p95/max **16.7/16.7/16.7 ms**, initial PCB-load frame median/p95/max **16.7/16.8/616.7 ms**, and direct graph API fetch **595 ms**. Methodology, screenshot evidence, the measured initial-load jank, and hardware-GPU/macOS/Windows limitations are in `docs/desktop-performance.md`.
- [x] Inspector autosave and crash-recovery metadata are implemented on the unmerged `devin/run3-autosave-recovery` branch. Dirty Board placement fields (`ref`, `x`, `y`, `rotation`, `side`) and Schematic component fields (`ref`, `value`, `footprint`, `lcsc`, `dnp`) are stored only as versioned browser `localStorage` records under `pcbai-recovery-v1:<project>`; KiCad files remain the source of truth and recovery never rewrites them silently. The project shell debounces draft writes, Ctrl/Cmd+S flushes them immediately, reports `Saved`/`Saving…`/`Recovery available`/`External change` in the topbar, detects outside file edits separately from local API mutations, and the Projects home can inspect, restore, or discard real recovery metadata. Restore fills inspector drafts only after an explicit user action. Validation on 2026-12-11: web lint passed, production build passed, **37/37 web tests passed** (including recovery-store and autosave-hook regression tests), and `node packages/web/scripts/validate-autosave-recovery.mjs` passed **12/12** live Chromium checks covering Ctrl+S persistence, reload recovery, home inspect/restore, board/schematic draft restoration, returning-to-source cleanup, external-change detection, and discard. This branch is implemented and locally verified but not yet PR-reviewed or merged.

- [~] Installed-artifact smoke validation is implemented in `packages/desktop/scripts/smoke-installed.mjs` and `.github/workflows/desktop-release.yml`. The smoke launches the installed/copied executable, verifies the desktop bridge and API health, creates a blank KiCad project through the API, verifies its three KiCad files on disk, fetches its design graph, opens it through the desktop home UI, and waits for the project overview graph card. Local Linux validation on 2026-12-11 used freshly built unsigned artifacts (`PCBai-0.1.0-amd64.deb` **99 MB**, `PCBai-0.1.0-x86_64.AppImage` **131 MB**), installed the `.deb` with `apt-get install`, and passed the smoke flow for both `/opt/PCBai/pcbai` and the AppImage under `xvfb-run`. The release workflow now performs the analogous Linux install plus copied-macOS-app and silent-Windows-install smoke steps, but those hosted clean-runner runs remain unproven while Actions are blocked.
- [x] The run-3 full pipeline was rerun locally on 2026-12-11 against all **8** gallery boards with `python3 scripts/validate-gallery.py`; result `{"ok": true, "validated": 8}`. Strict KiCad ERC/DRC, exact logical-netlist equivalence, routed copper, and zero unconnected items passed for every board. The committed machine-readable evidence is `docs/evidence/run3-gallery-validation.json`.
- [x] The run-3 outside-project pipeline was rerun locally on 2026-12-11 against the pinned corpus of **7** public KiCad projects with `python3 scripts/validate-third-party.py`; result `{"failed": 0, "ok": true, "validated": 7}`. Open/check/graph/BOM/CPL/Gerber/gate operations completed for KiCad 8/9/10 projects including megadesk, ws2812-wifi-controller, dsoxlan, pmw3610-pcb, yammu-control-board, oomwoo-main-phone, and nest-mini-drop-in-pcb. Gates remain intentionally `blocked` because the validation uses an empty labelled fixture provider and some upstream projects carry their own ERC/DRC violations; this is software interoperability evidence, not orderability or hardware evidence. The committed machine-readable evidence is `docs/evidence/run3-third-party-validation.json`.
- [x] Hierarchical schematic-to-PCB component links are corrected in the stacked tree. Generated child-sheet components and footprints reinserted/replaced through `sync_project_pcb` now write KiCad's board-side symbol path (`/sheet_uuid/symbol_uuid`, with the root sheet UUID omitted), child `.kicad_sch` filename, and display sheet path; synchronization also corrects those links on existing footprints independently of the reference-only component map. Authoritative KiCad netlist component metadata supplies the package-owning symbol UUID and sheet path, so reannotated symbols keep their existing board identity while footprint references and pad connectivity follow the new annotation, reused-sheet instances keep distinct instance paths, deleted sheet instances are not relinked to a surviving instance, and split packages use KiCad's primary unit rather than first file order. Regression evidence: `test_large_design_uses_hierarchical_sheets`, `test_sync_corrects_existing_flat_board_symbol_links`, `test_missing_hierarchical_footprint_syncs_to_child_sheet_link`, `test_reannotation_preserves_symbol_identity_and_connectivity`, `test_link_correction_does_not_depend_on_component_map`, `test_reused_sheet_link_selection_preserves_exact_instance_path`, and the netlist-link tests in `tests/core/test_diff.py`; focused synchronization/diff validation passed **54 tests** and generation validation passed **106 tests**. This is file-format linking evidence only, not hardware validation.

## Run 2 baseline

- [x] PR #1 merged into `main` as `f3de168c9f86e59768e5d21b92af016ccf9bc250`. `gh run list --branch main` on 2026-12-10 shows successful `ci` and `kicad` runs on baseline commit `09f3351fe7a537e53de7fd2134f9ab5b4370f70a`; the most recent `e2e` run on merged commit `f3de168` is also successful.
- [x] Run-2 baseline written at `docs/run2-baseline.md` before feature work. Baseline validation commands run on 2026-12-10: `python3 -m pytest -q` (**360 passed, 1 skipped, 2 warnings**), `ruff check .` (**passed**), `mypy` (**clean, 67 source files**), and web `pnpm test` (**14 passed**).
- [x] Required external skill sources cloned/read; selected skills installed in `.agents/skills/` and documented in `docs/skills-used.md`.
- Baseline note, not a completion item: at that point the ESP32 schematic had **0 wires / 89 global labels**, and placement was not credible on a fixed **90×70 mm** board. Those baseline gaps are now addressed in the stacked A2/A3 branches, subject to the merge status below.

## Part A audit

- [x] A1 implementation is present on [PR #3](https://github.com/Riyu-D1/PCBai/pull/3): macOS/Windows Python-unit CI jobs exist, KiCad-dependent tests skip cleanly there, KiCad library licence/provenance is documented, and re-fetched JLCPCB rule files are present. PR validation reached green before later stacked work, including `python-unit-macos-latest` and `python-unit-windows-latest`.
- [~] A1 repository state is not final because [PR #3](https://github.com/Riyu-D1/PCBai/pull/3) is still open in the restricted licence/JLCPCB-rules category. The implementation is validated in the stack but is not in `main`.
- [x] JLCPCB capabilities were re-fetched on 2026-12-10 from `https://jlcpcb.com/capabilities/pcb-capabilities`. The 2-layer and 4-layer `.kicad_dru` files encode dated minimum track/clearance, hole/via geometry, annular rings, hole spacing/clearance, edge clearance, silk clearance, and silk text dimensions. The interpretation is now documented in `docs/formats/jlcpcb-rules.md`; this document was missing before the A8 audit.
- [x] KiCad library licence/provenance is explicit in the stacked tree: vendored footprint/symbol source commits are recorded in `THIRD_PARTY_NOTICES.md` and `docs/licenses.md`, and `packages/core/pcbai_core/gen/data/KICAD_LIBRARIES_LICENSE.md` is included in the built core wheel (verified by inspecting `pcbai_core-0.1.0-py3-none-any.whl`: licence present, 45 footprints present, symbol library present). This is still part of open restricted [PR #3](https://github.com/Riyu-D1/PCBai/pull/3).

- [x] A2 readable schematics are implemented on [PR #4](https://github.com/Riyu-D1/PCBai/pull/4). Generated schematics use deterministic 2.54 mm-grid block clusters, real wires, power symbols for rails, no global labels, no-connect markers, filled title blocks, and short labels only on inter-block signal stubs. Designs above 40 physical BOM components use a root sheet plus per-block hierarchical child sheets with sheet pins/hierarchical labels. Verification rerun during the A8 audit: `python3 -m pytest tests/generation/test_schematic_quality.py tests/generation/test_layout_quality.py -q` → **24 passed**. That suite includes per-block wire counts, a 41-header hierarchy with clean KiCad ERC, exported-netlist connectivity checks, symbol/text overlap checks, and power-pin/power-symbol checks. Text geometry remains approximate rather than exact font metrics.
- [x] A3 credible placement/routing is implemented on [PR #5](https://github.com/Riyu-D1/PCBai/pull/5). Placement applies block layout hints through a deterministic connectivity-seeded scan-pack algorithm: edge connectors flush to edges, mounting holes in corners, headers on opposite edges, decoupling capacitors anchored from the netlist, ESD between USB and MCU, regulator capacitors near the regulator, and the ESP32 antenna keepout at the board edge. Auto sizing shrinks only after trial placement succeeds. Generated projects write the `Power` net class, copy the selected JLC `.kicad_dru`, insert GND stitching after routing, and store routing metrics in the gate report. Current ESP32 gate metrics: **55 vias / 403 segments / 1903.947 mm / longest net +3V3 146.545 mm / 20 nets on both layers / 0 unrouted**. Fast-test: **3 vias / 45 segments / 66.194 mm / 0 unrouted**. The via ceiling is documented in ADR 0011. Placement is evidence of a draft layout, not a layout a human has approved.
- [x] A4 parts selection and package verification are implemented on [PR #6](https://github.com/Riyu-D1/PCBai/pull/6). Block defaults prefer dated rows marked Basic/Preferred where possible, part choices carry LCSC/MPN/library-type/provider/date/source evidence, red is the LED default because it is Basic, and through-hole headers are DNP unless `assemble=true`. Verification rerun during A8: `python3 -m pytest tests/generation/test_parts_selection.py tests/parts_fab/test_rotations.py tests/parts_fab/test_easyeda_geometry.py -q` → **18 passed**. Current snapshot gates have exactly **3 Extended** ESP32 BOM lines and **1 Extended** fast-test BOM line. `pcbai rotations verify` records exact human-verified rules, and EasyEDA geometry checks compare pad count/pitch through cached rate-limited keyless endpoint data.
- [~] The literal rotation-import requirement is only partially satisfied. Fabrication-Toolkit rows are imported with Apache-2.0 attribution and `verified=no`; matthewlai's GPL-3.0 CSV is documented but not copied into this MIT repository. Bouni/kicad-jlcpcb-tools itself downloads matthewlai's CSV rather than vendoring an MIT-licensed rotation CSV, so there are no Bouni rotation rows to copy directly; ADR 0013 records that licensing decision. This is a documented deviation, not a silent completion.
- [x] A5 snapshot-first parts data is implemented on [PR #7](https://github.com/Riyu-D1/PCBai/pull/7). The real public snapshot was downloaded on 2026-12-10 and validated at **834,178 rows**, **842,219,520 bytes**, sha256 `2fbc5555fdeb684d99009a1f796c5937cb7d6f871b2e999aa5775c98036996e5`, publish date **2026-12-10**. Examples and new-project defaults no longer configure fixture providers. Snapshot cost strings carry the date. Stale snapshots produce `orderability_stale_snapshot`, `pcbai parts update --force` refreshes them, and the web order gate has a refresh card/button exercised in a real browser. `pcbai doctor` reports snapshot provenance/age/size/hash plus JLC Open API key presence without contacting JLCPCB.
- [x] A6 interactive viewers/inspectors are implemented on [PR #8](https://github.com/Riyu-D1/PCBai/pull/8). KiCanvas object zoom, direct click selection, React highlight, board inspector numeric/nudge/rotate/flip/DRC/undo/findings-hover behavior, schematic inspector value/footprint/LCSC/DNP/pins/nets/search/swap behavior, and footprint-source 3D missing-model reporting were validated in a real browser by `node scripts/validate-viewer-interactions.mjs`. Hierarchical child-sheet DNP and swaps update/undo all matching units. Validation at that point: **446 passed, 1 skipped**; web **19 passed**; build passed.
- [x] A7 agent-surface evidence is implemented on [PR #9](https://github.com/Riyu-D1/PCBai/pull/9). `docs/agent-run-log.md` records a failed first separate-agent run and a clean repeat run. The clean run (`9d6347aca5f7475baa791c06494bdd32`) used only skills plus MCP, made the requested I2C sensor-header change, produced exactly 35 MCP calls and one `generate_project` journal entry, reached ERC **0 errors / 0 warnings**, DRC **0 errors / 16 documented net_conflict warnings**, **0 unrouted items**, and gate `ready_for_signoff` with **0 blockers**, unsigned. `pcbai mcp doctor --json` was run for real: server started, listed **33 tools**, opened a temporary KiCad project, and `project_status` succeeded. Follow-up review rounds hardened spec writeback, mounting-hole validation, block-parameter diagnostics, journal inverse size, and refill undo safety. Final PR checks are green: `python-and-docs`, `python-unit-macos-latest`, `python-unit-windows-latest`, `example-acceptance`, `web-example`, and Devin Review.
- [~] A8 is implemented on [PR #10](https://github.com/Riyu-D1/PCBai/pull/10). README product claims and this progress file have been corrected, but the PR is intentionally unmerged because it changes README product claims.

## Part B audit

- [~] B1 third-party KiCad import-first workflow is implemented on open [PR #12](https://github.com/Riyu-D1/PCBai/pull/12). `pcbai open`, graph construction, local checks, BOM fitting, gate evaluation, and BOM/CPL/Gerber exports were run against seven public pinned KiCad projects spanning KiCad 8, 9, and 10. The machine-readable URLs/licences/commits are in `tests/fixtures/third-party-projects.json` and human-readable provenance in `tests/fixtures/README.md`; upstream files are fetched in CI rather than committed.
- [x] Core B1 validation command run on 2026-12-10:

  ```bash
  PYTHONPATH=packages/core:packages/cli python3 scripts/validate-third-party.py \
    --work /tmp/pcbai-b1-final-work \
    --cache /tmp/pcbai-b1-cache \
    --report /tmp/pcbai-b1-final-report.json
  ```

  Result: `{"failed": 0, "ok": true, "validated": 7}`. Counts were components/placements: megadesk 28/28, ws2812-wifi-controller 20/20, dsoxlan 12/12, pmw3610-pcb 24/24, yammu-control-board 235/234, oomwoo-main-phone 349/349, nest-mini-drop-in-pcb 229/229. All seven produced nonempty BOM/CPL/Gerber outputs and gate reports.
- [x] B1 risk coverage is empirical: hierarchical schematics (7, 17, and 19 sheet-file projects), multi-unit symbols, alternate pin functions, custom footprints/symbol libraries, teardrops, text boxes, design variants, and a schematic rule area all appeared in the corpus and did not produce parser errors. No S-expression parser gap was found in these seven projects.
- [x] Web B1 validation command run by the GUI testing agent after fixes:

  ```bash
  cd packages/web
  node scripts/validate-third-party-open.mjs /tmp/pcbai-b1-ui-work/prepared-projects.json
  ```

  Result, exit 0: `web-open ok` for all seven projects with graph stats exactly matching the API graph, including yammu-control-board 235/234, oomwoo-main-phone 349/349, and nest-mini-drop-in-pcb 229/229. The real browser Open-project form was used; screenshots were written under `/tmp/pcbai-third-party-web/`.
- [x] GUI testing exposed and this branch fixes two import-first web/API defects: project-registry read paths mutated/reordered unlocked non-atomic registry writes and could lose concurrently opened projects; the validation script also used a 20 second timeout shorter than large-board Overview loads. Registry writes are now locked/atomic, read paths no longer mutate ordering, and the validation waits are sized for large boards. The Overview header no longer displays the project hash. Regression: `python3 -m pytest tests/surfaces/test_surfaces.py -q` → **15 passed**.
- [~] Third-party gate outcomes are intentionally `blocked`, not evidence of orderability. The validation injects an empty labelled fixture provider, so supplier fitting cannot succeed, and several upstream projects also carry their own ERC/DRC violations (for example oomwoo-main-phone reports 1006 DRC errors upstream). B1 validates that PCBai operations complete and report these facts without parser/runtime failure; it does not claim the third-party boards are manufacturable, correct, or hardware-proven.
- [x] Full local validation after the B1 edits: `python3 -m pytest -q` → **470 passed, 1 skipped, 2 warnings**; `python3 -m ruff check .` → **passed**; `mypy` across core/CLI/MCP/API → **clean, 67 source files**; `cd packages/web && pnpm test` → **21 passed**; `cd packages/web && pnpm build` → **passed** with the existing Vite chunk-size warning.

## Part B2 describe-to-board gallery

- [x] The deterministic block library is expanded with the thirteen run-2 blocks: `buck_3v3`, `lipo_charger_protect`, `rp2040_core`, `stm32g0_core`, `rs485_transceiver`, `can_transceiver`, `opamp_audio_stage`, `hbridge_driver`, `relay_channel`, `i2c_sensor_header`, `qwiic_connector`, `tvs_input_protection`, and `screw_terminal`. Each built-in has ports/params, selected parts carrying LCSC/MPN/library-type/provenance evidence, layout hints, catalog documentation in `blocks/<type>/block.yaml`, and expansion tests. Project-local declarative blocks are supported through `<project>/blocks/<type>/block.yaml`; authoring rules and limits are documented in `docs/blocks/authoring.md`.
- [x] Dense generated schematics are connectivity-first. The final correctness fix uses short per-pin labels on dense ICs, reserves power-symbol connection points, powers external supply nets with explicit flags, and avoids L-shaped power stubs across dense pin fields. This is recorded in ADR 0018. Strict KiCad ERC passes on all seven newly generated gallery boards, and exported KiCad netlists match the expanded logical design with **0** split/merged/missing-net mismatches.
- [x] Eight committed starter examples exist under `examples/`: ESP32-S3 USB-C breakout, RP2040 USB-C breakout, STM32G0 sensor node, Li-ion charger/protection/3V3 power board, RS-485/CAN interface, audio op-amp preamp, H-bridge motor-driver carrier, and relay I/O board. Each has `spec.yaml`, KiCad source files, `GENERATION_REPORT.md`, README evidence notes, and committed top/bottom KiCad renders.
- [x] Gallery validation command run on 2026-12-10:

  ```bash
  python3 scripts/validate-gallery.py --report /tmp/gallery-report.json --work /tmp/galval3
  ```

  Result, exit 0: `{"ok": true, "validated": 8}`. The script requires nonempty report/render files, strict `kicad-cli` ERC/DRC with `--exit-code-violations`, exact logical-netlist equivalence, no global labels, nonzero wires, no non-power symbol overlap errors, routed copper, zero unconnected items in the JSON DRC report, and required generation-report sections. Observed metrics:

  | Example | Segments | Vias | Track length mm | Unconnected |
  |---|---:|---:|---:|---:|
  | esp32s3-usbc-breakout | 403 | 55 | 1903.947 | 0 |
  | rp2040-usbc-breakout | 303 | 31 | 731.639 | 0 |
  | stm32g0-sensor-node | 110 | 13 | 284.404 | 0 |
  | lipo-3v3-power | 151 | 10 | 220.42 | 0 |
  | rs485-can-interface | 124 | 10 | 343.003 | 0 |
  | audio-opamp-preamp | 69 | 7 | 125.907 | 0 |
  | hbridge-motor-driver | 35 | 8 | 128.276 | 0 |
  | relay-io-board | 63 | 8 | 263.41 | 0 |

  The same command was rerun after Devin Review hardware findings with `--report /tmp/gallery-lipo-fix.json --work /tmp/gallery-lipo-check`; result, exit 0: `{"ok": true, "validated": 8}`. That review round corrected the Li-ion protection negative-leg port sides and DW01 current-sense references, removed the misleading controllable buck-enable port because the block ties enable high, replaced the incompatible wide-input TPS5430 buck with a low-input SY8088 synchronous buck design, regenerated the Li-ion example, corrected the audio feedback DC reference, and regenerated the audio example. The updated Li-ion/audio rows are the values shown above.

- [x] The web New board flow is implemented: text intent, prompt display, starter gallery, paste/edit spec editor, debounced live validation, inline built-in block documentation, and project generation through the real `/projects/init-spec` API. Optional BYO OpenAI-compatible drafting is off by default, uses SDK-less HTTPS requests (plain HTTP only for localhost), and requires user-set `PCBAI_LLM_BASE_URL`/`PCBAI_LLM_API_KEY`; no provider SDK or credential is included. API regression tests cover disabled and mocked-enabled behavior.
- [x] GUI validation of the New board flow was performed in a real browser by the testing agent. It verified all eight starters, inline block documentation, prompt display, hidden BYO button with no env configuration, valid RP2040 starter loading, immediate invalid-spec/YAML feedback, and disabled generation while invalid. The supplementary command `node scripts/validate-new-board.mjs` exited 0 with `new board flow passed`. Two UX defects it found (stale loaded-starter status and doubled `spec:` YAML prefix) were fixed afterward.
- [~] Gallery quality validation is structural and KiCad-based, not proof of good electronics. Dense power symbols may visually overlap IC bodies because correctness was prioritized over decorative power routing; this is explicit in ADR 0018. The boards are unrouted-then-autorouted drafts, not hardware-proven or fab-accepted.
- [x] Focused validation after the B2 edits: `python3 -m pytest tests/generation/test_generation.py tests/generation/test_schematic_quality.py tests/generation/test_layout_quality.py tests/generation/test_parts_selection.py tests/api/test_api_web_v1.py -q` → **144 passed**; web `pnpm test` → **21 passed**; web `pnpm build` → **passed** with the existing chunk-size warning; `python3 -m pytest -q` → **489 passed, 1 skipped, 2 warnings** in 267.07 s; `python3 -m ruff check .` → **passed**; `mypy` across core/CLI/MCP/API → **clean, 67 source files**.


## Part B3 web editing

- [x] Project-local block catalogs are exposed to the web component-add flow. `/projects/{key}/library/components` reads `<project>/blocks/` as well as the built-in catalog, so custom declarative blocks can contribute components without changing `pcbai_core`.
- [x] Component add is implemented for block-catalog rows and LCSC numbers. Catalog additions insert the schematic symbol through a journalable `AddComponentCommand` and then apply `sync_pcb`; LCSC additions first invoke the external `easyeda2kicad` importer through `ImportLcscLibraryCommand`, insert the imported symbol, and sync it. `sync_pcb` inserts missing footprints, replaces footprints when the schematic footprint property changes, applies KiCad-exported netlist connectivity to pads, and can reroute the whole board. KiCad 10 instance/pin/property structures are emitted so KiCanvas renders the inserted symbol without crashing. Wire/label connectivity still belongs in KiCad or explicit wire/label commands; the user reruns sync after those edits.
- [x] LCSC library import now registers the generated symbol/footprint libraries in project `sym-lib-table` and `fp-lib-table` files and undo restores the prior tables. Mocked API regression coverage asserts registration/undo; no live LCSC network import was run here.
- [x] The web Schematic screen has an add-component details panel; selecting a catalog part or entering an LCSC number inserts the part and refreshes the graph. If routed synchronization fails after an LCSC insertion, the error identifies the already-inserted reference, the screen selects it instead of inviting a duplicate retry, and the failed sync remains an undo-skipped journal error. Board and Schematic screens include an “Open in KiCad” control that reveals the real project file paths and directs wire/label edits to KiCad.
- [x] Project-wide find and keyboard shortcuts are implemented. Ctrl/Cmd+K opens a command palette; exact component refs open the schematic selection, exact nets open board net context, `U` undoes the last journal entry, `D` runs DRC, and `G` opens the order gate.
- [x] File-watch live reload now reflects external KiCad schematic value edits in the graph. The regression fix is in `packages/core/pcbai_core/graph/build.py`: when schematic and PCB disagree, the schematic value is preferred because the schematic is the source of component identity in KiCad. Regression test: `test_schematic_value_is_preferred_when_pcb_is_stale`.
- [x] Automated browser validation command run on 2026-12-10:

  ```bash
  cd packages/web
  PCBAI_API_TOKEN=screenshot-token \
  PCBAI_API_URL=http://127.0.0.1:8765 \
  PCBAI_WEB_URL=http://127.0.0.1:5173 \
  node scripts/validate-web-edit.mjs
  ```

  Result, exit 0: all checks passed, including path reveal, catalog add, KiCanvas survival after component add, undo, project-wide net/component find, file-watch reload, D shortcut, and G gate shortcut. The command creates/mutates a temporary copy of `examples/fast-test`, not the committed example.
- [x] Focused visible-browser retest by the testing agent verified the fixed inserted catalog symbol renders with pins/value, inspector warnings explain that it is unconnected/absent from the PCB, and `U` cleanly removes it. Recording/evidence: `/home/ubuntu/screencasts/rec-b3-retest/rec-b3-retest-edited.mp4`, `/home/ubuntu/screenshots/ss_cfdbec19.png`, `/home/ubuntu/screenshots/ss_zoom_47231eec.png`, `/home/ubuntu/screenshots/ss_520af311.png`.
- [~] Board canvas rendering is cyan in this VM's visible Chrome even for untouched examples while the same files render correctly headless; this is assessed as a GPU/WebGL environment quirk, not validated as a product defect. It needs a normal desktop browser check before any product claim is made.
- [x] Incremental component insertion is no longer schematic-only. Local validation on 2026-12-11 copied `examples/fast-test`, added `R99`, synthesized authoritative-netlist connectivity for its two pads, ran `SyncPcbCommand(route=True, router="tscircuit")`, and strict KiCad DRC reported zero errors with routed copper present. Unit coverage also verifies stable generated net-name preservation, insertion of multiple missing footprints at distinct collision-free positions, legacy numeric net preservation, footprint replacement after schematic footprint edits, existing footprint value/field sync, byte-exact undo, the API command route, the MCP `pcb_sync` tool, external LCSC footprint resolution, failed-route rollback as an undo-skipped error, and preservation of KiCad saves included in the synchronized input during router crashes/failures. The same file-based sync ran without errors on copies of three third-party projects (`nest-mini`: 94 pad-net updates, `pmw3610`: 4 pad-net and 22 property updates, `yammu`: 7 pad-net updates; all three output PCBs loaded successfully with KiCad `pcbnew.LoadBoard`). Remaining limits: successful routing replaces all existing copper rather than incrementally preserving it, new-part placement is conservative collision avoidance rather than layout intelligence, safe whole-net renames update existing copper, but split/merged nets are left for DRC/user review rather than risking a silent short; PCB-only custom fields are preserved rather than deleted when a schematic field is removed, PCB-only mechanical footprints are not auto-deleted, and generalized autorouting currently treats the board as a two-layer rectangular routing problem.
- [x] Web validation after B3 edits: `pnpm test` → **21 passed**; `pnpm build` → **passed** with the existing chunk-size warning. Full Python validation after the final B3 fixes: `python3 -m pytest -q` → **495 passed, 1 skipped, 2 warnings** in 180.01 s; `python3 -m ruff check .` → **passed**; `mypy` across core/CLI/MCP/API → **clean, 67 source files**.

## Part B4 agent fleet

- [x] Host setup documentation exists at `docs/agent-hosts.md` with one-command MCP setup and a 60-second first task for Claude Code, Cursor, Codex CLI, and Devin. The guide uses `pcbai-mcp` as a stdio server, includes sacrificial-copy first-task prompts, and states host boundaries honestly.
- [x] Commands actually executed on 2026-12-10 in isolated temporary homes: `claude mcp add pcbai --scope user -- pcbai-mcp` (Claude Code 2.1.341; added successfully, with the expected untrusted-folder `Not checked` health state), `codex mcp add pcbai -- pcbai-mcp` (Codex CLI 0.175.0; generated `[mcp_servers.pcbai] command = "pcbai-mcp"`), the documented Python one-liners writing `.cursor/mcp.json` and `.devin/mcp_config.json`, and JSON validation of both files. Cursor/Devin host binaries were not present on the VM; no sign-in, credential, or external service was used.
- [x] The Claude plugin package is real and executable. `claude plugin validate .` and `claude plugin validate plugins/pcbai` pass; `claude plugin details pcbai` lists all six skills (`manager`, `hardware`, `coder`, `cost`, `firmware`, `reviewer`). The marketplace now points at the small `./plugins/pcbai` package rather than treating the whole repository as a plugin, and `scripts/sync-claude-plugin.py --check` verifies the packaged skills are byte-identical to `skills/`.
- [x] Role-skill run-2 entrypoints are present: manager documents `/pcbai-plan` bootstrapping from `pcbai status/check/gate status/journal`; reviewer documents `pcbai diff <revision> <project> --json`; coder includes example payloads for every structured command type through `import_lcsc_library`.
- [x] The API exposes `/projects/{key}/agents` with PLAN.md markdown, raw journal entries, journal entries grouped by actor, pending questions parsed from `Open questions for human`, and a copyable specialist brief. API regression coverage: `test_agents_surface_summarizes_plan_journal_questions_and_brief`.
- [x] The web app has a read-only Agents screen and navigation entry showing the plan, actor journal, pending human questions, and copyable brief. Browser validation command run on 2026-12-10:

  ```bash
  cd packages/web
  PCBAI_API_TOKEN=screenshot-token \
  PCBAI_API_URL=http://127.0.0.1:8765 \
  PCBAI_WEB_URL=http://127.0.0.1:5173 \
  node scripts/validate-agents-screen.mjs
  ```

  Result, exit 0: Agents navigation/PLAN render, pending human question, actor grouping, specialist-brief content, clipboard copy, and zero browser errors all passed.
- [x] B4 validation: `python3 -m pytest -q` → **512 passed, 1 skipped, 2 warnings** in 205.41 s; `python3 -m ruff check .` → **passed**; `mypy` across core/CLI/MCP/API → **clean, 67 source files**; `cd packages/web && pnpm test` → **21 passed**; `cd packages/web && pnpm build` → **passed** with the existing Vite chunk-size warning.


## Part B5 gate and release

- [x] Gate report v2 is implemented in `pcbai_core.fab.release`. Markdown and printable HTML reports include Ordering readiness, Parts with snapshot/fetch date/provider provenance, Basic/Preferred/Extended counts, required quantity/stock margin, alternatives for problem lines, Orientation state/source and pin-1 card links only where checks are needed, Layout metrics, DFM, Cost estimate, Artifacts, and Sign-off. The footer explicitly says the report is not evidence of ordering, fab acceptance, assembly, power-up, or working hardware.
- [x] Printable export does not depend on `kicad-cli`: `pcbai gate report <project> --format html --output <file>` renders real HTML through the declared BSD-3-Clause `mistune` dependency. Standalone exports rewrite pin-1 card links to existing local artifact files; release-directory reports keep relative `pin1/` links. The initial raw-Markdown-in-`<pre>` defect found by GUI testing was fixed and retested.
- [x] Browser/print validation after the fix was performed by the testing agent on `/tmp/pcbai-b5-gate-print.html`: headings/tables rendered as HTML, orientation rows were real anchors, the D1 pin-1 SVG opened successfully, and browser print produced `/tmp/pcbai-b5-gate-print.pdf` (2 pages) with the print-instruction banner hidden. Evidence: `/home/ubuntu/screencasts/rec-b5-retest/rec-b5-retest-edited.mp4`, `/home/ubuntu/screenshots/ss_1c0ff970.png`, `/home/ubuntu/screenshots/ss_zoom_a842e8b2.png`, `/home/ubuntu/screenshots/ss_zoom_c1d36fbf.png`.
- [x] JLC upload readiness validation is implemented. Gerber zips are flattened and filtered during export; `pcbai release <release-dir-or-zip> --check` rejects nested/stray files, duplicate layer mappings, missing copper/mask/silkscreen/Edge.Cuts layers, nonconsecutive inner copper layers, missing drill files, missing exact sibling `BOM.csv`/`CPL.csv`, wrong BOM/CPL headers, and ambiguous input directories. Positive validation run on 2026-12-10:

  ```bash
  PYTHONPATH=packages/core:packages/cli python3 -m pcbai_cli.main release /tmp/pcbai-b5-gate/order/v20261210-190153 --check --json
  ```

  Result: top-level `ok: true`; zip `ok: true`; zero errors/strays; drill file `fast-test.drl`; layers `B_Cu`, `B_Mask`, `B_Paste`, `B_Silkscreen`, `Edge_Cuts`, `F_Cu`, `F_Mask`, `F_Paste`, `F_Silkscreen`.
- [x] `docs/ordering/jlcpcb.md` documents the human upload walkthrough and JLC-preview comparison checklist: board dimensions, layer count, copper/mask/silkscreen appearance, drill alignment, BOM rows/substitutions, CPL placement/rotation, polarized parts, rotation corrections, and live price/stock. This is guidance only; PCBai did not contact JLCPCB and no file is claimed accepted by JLCPCB.
- [x] Human-recorded hardware events are implemented as the only supported source of ordered/received/powered/working claims. `pcbai events add ordered|received|powered|working <project> --note ...` writes the event into `pcbai.yaml` with `recorded_by: human` and appends it under `## Hardware events` in the project README. Positive validation used a temporary copy only, with the note `validation copy only; no physical order was placed`; command output was `ok: true` and both files contained the event. Agent instructions explicitly prohibit running these commands unless the user confirms the physical event already happened.
- [x] Full local validation after the printable-report fix: `python3 -m pytest -q` → **520 passed, 1 skipped, 2 warnings** in 215.56 s; `python3 -m ruff check .` → **passed**; `mypy` across core/CLI/MCP/API → **clean, 68 source files**; `cd packages/web && pnpm test` → **21 passed**; `cd packages/web && pnpm build` → **passed** with the existing Vite chunk-size warning.
- [~] B5 is software/file validation only. The positive release validation did not order a board, sign a real gate, contact JLCPCB, or prove hardware. The temporary `ordered` event was explicitly labelled validation-only and was not written to any committed example.

## Part C product UI

- [x] The design system is documented in `docs/design/system.md` and implemented as one tokenized styling approach in `packages/web/src/index.css` plus the internal primitives in `packages/web/src/ui/` (`Button`, `Card`, `PageHeader`, `Pill`, `StateBlock`, form controls, and formatting helpers). ADR 0019 records the decision not to add Tailwind/Radix as a parallel styling system; native controls remain, but they are token-styled rather than browser-default. Light/dark contrast pairs documented in the design system all meet WCAG AA 4.5:1.
- [x] The product information architecture is implemented: left project rail, project switcher, command palette, Overview/Schematic/Board/3D/Parts/Gate/Agents/Journal/Settings/Fab-review navigation, top-bar project/KiCad/git/gate state, Undo/Run-DRC/Run-gate actions, viewport-filling viewer routes, and right-side inspectors. Viewer layout regressions found in screenshots were fixed: KiCanvas columns no longer collapse controls, and the Three.js canvas now resizes to the real host instead of remaining a fixed 800×480 rectangle.
- [x] First-run onboarding and local serving are implemented. Projects shows Open/New/Examples with the three-step flow; `pcbai serve` prints one local `/app/?token=...` URL when the web build exists. FastAPI serves the static shell without exposing project APIs: manual verification returned `/health` **200**, `/app/` **200**, `/` **200**, a built asset **200**, and unauthenticated `/projects` **401**. The query token is moved into local storage and removed from the URL by `AuthGate`; uvicorn access logs are disabled because URLs can initially carry the token.
- [x] User-facing screens use designed empty/loading/error states, formatted numbers/dates, exact timestamps in tooltips where humanised, and no raw JSON. Project paths are not primary card content; Overview/Projects show names or basenames with the path only in a tooltip/Settings, and the KiCad path card hides the absolute path behind an explicit reveal/copy affordance. DRC status messages no longer print absolute report paths into cards/toasts.
- [x] Keyboard/accessibility smoke validation ran in a real Chromium page: the first twelve Tab stops reached branded/navigational controls with visible 2–3 px focus outlines, and Ctrl+K opened then Escape closed the labelled command palette. Result: `focus visible pass`, `command palette keyboard pass`. The command shortcut label is platform-aware (`Ctrl+K` here rather than a hard-coded macOS glyph).
- [x] The SSE project-event stream now writes heartbeat comments and checks client disconnection. Before this fix, closed browser tabs could leave one one-second polling task per opened project alive indefinitely because an idle stream never wrote again. Manual stream verification used `timeout 12 curl -N .../projects/esp32s3-usbc-breakout/events`; output included `event: connected` and `: heartbeat` before the intentional timeout exit **124**.
- [x] Final capture command run on 2026-12-10:

  ```bash
  cd packages/web
  PCBAI_API_TOKEN=screenshot-token node scripts/capture.mjs
  ```

  Result, exit 0: all eleven screens captured in light and dark at 1440×900 (`web-light-01` through `web-dark-11`) plus `new-board-flow.webm` (**12.96 s**, **1,726,184 bytes**). The frames were reviewed after capture: the flow shows New board/spec generation, the generated board viewer loading, top-bar KiCad/git/gate state resolving to `missing`, and the Gate empty state. The PNGs and WebM are committed under `docs/screenshots/` and embedded in the README.
- [x] GUI validation commands rerun after the Part C fixes:

  ```bash
  node scripts/validate-new-board.mjs
  node scripts/validate-web-edit.mjs
  node scripts/validate-viewer-interactions.mjs
  node scripts/validate-agents-screen.mjs
  ```

  Results, all exit 0: `new board flow passed`; `web edit validation passed`; all 17 viewer interaction checks passed; Agents navigation/PLAN/questions/actor grouping/brief copy passed. The validation scripts were updated for intentional product copy changes and to scope inspector `Undo`/value selectors so they do not confuse top-bar or component-add controls with inspector controls.
- [x] Final Part C validation on this branch: `python3 -m pytest tests -q` → **529 passed, 1 skipped, 2 warnings** in 219.13 s; `python3 -m ruff check packages tests` → **passed**; `python3 -m mypy packages` → **clean, 68 source files**; `cd packages/web && pnpm test` → **21 passed**; `cd packages/web && pnpm build` → **passed** with the existing Vite chunk-size warning.
- [~] The screenshots are truthful local-product evidence using the committed example and snapshot/fixture-backed services available in this environment. They are not evidence of human-approved design quality, ordering, fabrication acceptance, or working hardware. KiCanvas's canvas internals keep their own rendering colors/interactions; the surrounding product shell is tokenized.

## Part D licensing and product groundwork

- [x] Open-core licensing/product plan exists at `docs/business/licensing-plan.md`: the current MIT engine/CLI/MCP/local app remains MIT, proposed paid surfaces are operational convenience/collaboration rather than access to KiCad files or safety evidence, and initial Pro/Team prices are explicitly hypotheses. The minor/guardian-owned-entity prerequisite is documented for Stripe/contracts/app-store/signing accounts. Vendor price comparisons for Fusion, Altium, Flux, atopile, and Quilter carry sources and a 2026-12-10 check date.
- [x] Trust roadmap exists at `docs/business/trust-roadmap.md`: no generic certification makes an EDA tool trusted; milestones are good outputs → three owner boards ordered/powered → ten outside users → desktop packaging → licence keys → hosted. Current position is milestone 0; no hardware/user-count claims are made.
- [x] ADR 0020 records the deferred designs for Ed25519-signed JSON licence keys, opt-in-only telemetry with forbidden-content rules, and signed Tauri update channels. No key parsing/enforcement, telemetry events, account, billing, update endpoint, or updater implementation exists.
- [x] Tauri packaging spike exists at `docs/desktop/tauri-spike.md`. It recommends a thin Tauri shell embedding `packages/web/dist` plus a localhost Python FastAPI sidecar with ephemeral port/per-launch token, treats KiCad as an external detected dependency, and records Apple/Microsoft/Tauri signing/update-key implications. No local package was built because a preinstalled-Python shell would not be a real product and a production sidecar requires a per-platform validation matrix.
- [x] Minimal code surface is implemented in `packages/core/pcbai_core/features.py`: `product_edition()` returns `community` and `feature_registry()` is intentionally empty because no feature is gated. `pcbai doctor --json` and `/settings/status` both report the same `edition`/`features`, and the web Settings screen renders the edition. Regression evidence: `test_doctor_reports_community_edition_and_empty_feature_registry` and `test_settings_status_reports_local_configuration_without_secrets`.
- [x] Part D focused validation on the rebased branch: `python3 -m pytest tests/api/test_api_web_v1.py tests/cli/test_cli_surface.py tests/core/test_validators.py -q` → **81 passed**; ruff on touched Python files → **passed**; `cd packages/web && pnpm build` → **passed** with the existing Vite chunk-size warning.
- [~] Part D is intentionally planning/product groundwork only. It does not implement accounts, billing, licence keys, telemetry, hosted services, desktop packaging, signing, update distribution, or live supplier automation, and it does not make any paid-service signup or legal commitment.

## Part E testing and CI closure

- [x] The missing automated coverage is implemented on [PR #19](https://github.com/Riyu-D1/PCBai/pull/19): schematic quality, placement/metrics, third-party project parsing, gallery generation, rotation/package verification, and a recorded split-archive snapshot download test. The archive fixture is deliberately tiny and labelled; the test verifies chunk reassembly, extraction, SHA-256 provenance, row count, and snapshot metadata without network access.
- [x] Browser-flow validation exists for the required product paths: `validate-new-board.mjs` covers New board/spec generation; `validate-third-party-open.mjs` covers Open project with a real third-party KiCad project; `validate-web-edit.mjs` covers select → edit → undo, keyboard shortcuts, project-wide find, file-watch reload, DRC, and gate actions; `validate-gate-signoff.mjs` covers disabled and enabled human sign-off states; `capture.mjs` covers every screen in both light and dark themes. The canonical-project-route regression is also exercised by starting `validate-web-edit.mjs` from a display-name URL and waiting for the ID URL before mutation shortcuts run.
- [x] CI workflow coverage exists as required: `.github/workflows/ci.yml` has Linux plus macOS/Windows Python-unit jobs, docs checks, and TypeScript lint/test/build; `.github/workflows/kicad.yml` runs generation quality, third-party validation, gallery validation, strict example ERC/DRC, gate/pinmap/order checks, and `scripts/smoke.sh` in the KiCad container; `.github/workflows/e2e.yml` runs the Playwright validation scripts, captures light/dark screenshots, compares them with committed evidence, and uploads screenshots/diff reports on failure.
- [x] End-to-end smoke rerun on this branch:

  ```bash
  PATH=/home/ubuntu/.local/node/bin:$PATH bash scripts/smoke.sh
  ```

  Output, exit 0: `generate: ok`; `check: 0 errors`; `bom fit: 7 fitted lines`; `gate: ready_for_signoff`; `release check: ok`; `smoke: ok`. This is software/file validation only.
- [x] Deterministic screenshot evidence was recaptured after removing mutable journal/signoff/registry state from captures. The repeat comparison command was:

  ```bash
  PCBAI_SCREENSHOT_DIR=/tmp/pcbai-screenshots-final3 \
  PCBAI_SCREENSHOT_DIFF_REPORT=/tmp/pcbai-screenshot-diff-final3-after-baseline.json \
  node scripts/compare-screenshots.mjs
  ```

  Output, exit 0: `screenshot diff passed for 22 images (tolerance 2.0%)`. A negative sensitivity check then painted a red rectangle into a copy of one board PNG; the comparator failed exactly `web-dark-04-board.png`, proving the check detects substantive pixel changes rather than passing vacuously.
- [x] Review-driven hardening on [PR #19](https://github.com/Riyu-D1/PCBai/pull/19) is implemented and tested: mutating routes require unique registry project IDs; ambiguous same-name projects return structured 400 errors; sibling KiCad projects keep the selected board identity; shared multi-project directories refuse directory-scoped evidence mutations such as gate run/signoff, visual checks, and 3D export; capture folders use ownership markers inside the folder being replaced.
- [x] Exact local validation on this F branch after the final event-safety fix: `PYTHONPATH=packages/core:packages/cli:packages/api:packages/mcp python3 -m pytest -q` → **549 passed, 1 skipped, 2 warnings** in 211.08 s; `python3 -m ruff check .` → **passed**; `python3 -m mypy packages` → **clean, 69 source files**; `cd packages/web && pnpm lint` → **passed**; `pnpm test` → **21 passed**; `pnpm build` → **passed** with the existing Vite chunk-size warning.
- [~] GitHub Actions on the upper stack is externally blocked at runner allocation by the repository account billing/spending-limit error (`recent account payments have failed or your spending limit needs to be increased`). This is not green CI and is not treated as green here; local/Linux validation is the evidence recorded in this section.

## Part F documentation and product evidence

- [x] README now matches the implemented capability list, has no VitalQ reference, embeds the current dark screenshots plus the committed guided-flow WebM, documents host installation snippets, and records the clean-container quickstart execution. The quickstart claim is limited to installation/software flow: `pcbai doctor`, real snapshot `parts update`, `init`, `check`, web build, and `serve` health all succeeded in a clean `python:3.12` container; no hardware/fab claim follows.
- [x] `docs/architecture.md` documents generated schematic layout, placement/routing algorithms, KiCanvas embedding, viewer selection/highlighting, viewer fitting, journal/undo, parts provenance, gate evidence, and the local API/web split. `docs/mcp-tools.md` and `docs/cli.md` document the current commands/tools with real output excerpts, including `serve`, `mcp doctor`, snapshot refresh, release validation, rotations verification, human events, and smoke.
- [x] Operator/product documents exist and were updated in the stack: `docs/blocks/authoring.md`, `docs/ordering/jlcpcb.md`, `docs/design/system.md`, `docs/business/licensing-plan.md`, `docs/business/trust-roadmap.md`, `docs/agent-run-log.md`, `docs/skills-used.md`, this file, and `docs/questions.md`.
- [x] `docs/ordering/jlcpcb.md` now distinguishes the human-only JLCPCB no-payment upload/preview step from hardware events. `dfm_preview_checked` records only what a human observed in the fab preview; it is not an order, fabrication production acceptance, or hardware evidence. ADR 0021 records that event-type decision.
- [x] The human upload package for Riyu is prepared locally at `/home/ubuntu/pcbai-jlc-upload` from release `v20261210-203636`: `esp32s3-usbc-breakout-gerbers.zip` (68 KiB), `BOM.csv` (714 bytes), `CPL.csv` (529 bytes), and `RELEASE_VERSION.txt`. The package passed `pcbai release --check`; only Riyu can upload it to JLCPCB and record the observed preview outcome.
- [~] [PR #20](https://github.com/Riyu-D1/PCBai/pull/20) is open as the F documentation/evidence layer and is restricted because it changes committed product evidence/documentation tied to README claims. Do not treat this documentation layer as merged.

## Run 2 Definition of Done audit

Status against the brief's final checklist on the current stacked tree:

- [ ] **`main` green on all workflows:** not done. [PR #1](https://github.com/Riyu-D1/PCBai/pull/1) is merged and restricted PRs are listed in `docs/questions.md`, but A1-F1 remain open in stack #11 and upper-stack GitHub Actions cannot start because of the account billing/spending-limit error.
- [x] **Readable ESP32 schematic:** real wires/power symbols, schematic-quality tests, strict ERC/DRC evidence, and readable SVG/PNG renders are committed in `docs/screenshots/`.
- [x] **Credible ESP32 layout:** auto-sized board, netlist-anchored decoupling, edge connectors, antenna keepout, via metrics under the committed ceiling, strict re-fetched JLC rules, and committed top/bottom renders. This is draft layout evidence, not human design approval.
- [~] **Eight-gallery validation:** eight committed gallery examples validate locally with strict ERC/DRC/quality checks and renders. The workflow exists, but hosted CI is not green because runners do not start.
- [x] **Orderable part evidence:** ESP32 has exactly three Extended snapshot BOM lines; block parts carry LCSC/provenance.
- [x] **Snapshot-first supplier data:** dated snapshot is the default, fixture data is test-only, UI/CLI cost surfaces carry snapshot/provider/date provenance, and the JLC Open API path is documented with recorded-response tests but no live credential test.
- [~] **Rotation corrections:** source/verification states, gate display, and `pcbai rotations verify` are implemented. The literal complete upstream row import remains a licensing deviation documented in ADR 0013.
- [x] **Package/pin-count checks:** cached, rate-limited EasyEDA geometry checks are implemented and tested on example parts.
- [x] **Interactive viewers/editing:** click selection, journal-backed inspector edits, undo, and KiCad file-watch reload are browser-validated in schematic and board viewers.
- [x] **3D evidence:** per-footprint missing-model reporting and click highlight are implemented and browser-validated.
- [x] **Third-party imports:** seven real KiCad projects are listed with URLs/licences and pass open/parse/graph/check/fit/export validation without parser errors; their gates may remain blocked for upstream/fixture reasons.
- [x] **Agent workflow:** `docs/agent-run-log.md` records the failed first run and clean repeat MCP-only agent run plus resulting fixes; `pcbai mcp doctor` exists and was executed.
- [x] **Host install docs:** the documented Claude Code, Codex, Cursor JSON, and Devin JSON installation commands were executed; Cursor/Devin host binaries were not present, so host UI behavior remains unvalidated and the docs say so.
- [x] **Gate/release/events:** gate report v2 includes layout metrics and printable HTML/PDF-browser export; `pcbai release --check` validates the upload trio; human-recorded events are the only supported source of ordered/received/powered/working wording.
- [x] **Product UI:** design system, internal UI primitives, light/dark themes, designed states, hidden raw paths/JSON, keyboard shortcuts/command palette, and accessibility smoke evidence exist.
- [x] **Visual evidence/diff:** new light/dark screenshots and the guided-flow WebM are committed and embedded; screenshot-diff CI exists and the comparator passed 22/22 locally plus a negative-control alteration.
- [x] **Business/product groundwork:** licensing/trust docs, key/telemetry/update ADRs, community `edition`, empty feature registry, and Tauri spike exist; no accounts/billing/keys/telemetry/deploy/publishing were implemented.
- [x] **Licences:** KiCad library CC-BY-SA 4.0 + exception notices and new dependency licence rows are present; no GPL/AGPL code is vendored.
- [x] **README/progress truthfulness:** status line has no VitalQ reference, capability claims match current software, quickstart was executed in a clean container, and this file carries command evidence for ticks.
- [ ] **Human JLCPCB preview step:** not done by definition. The validated package and checklist are prepared; only Riyu can upload without payment and record the observed result with `pcbai events add dfm_preview_checked`.

## Merge state

Open stack:

1. [PR #3](https://github.com/Riyu-D1/PCBai/pull/3) — restricted licence/JLCPCB-rules surface.
2. [PR #4](https://github.com/Riyu-D1/PCBai/pull/4) — readable schematics.
3. [PR #5](https://github.com/Riyu-D1/PCBai/pull/5) — placement/routing.
4. [PR #6](https://github.com/Riyu-D1/PCBai/pull/6) — restricted external parts-service/provenance surface.
5. [PR #7](https://github.com/Riyu-D1/PCBai/pull/7) — restricted README/licensing/external parts-service surface.
6. [PR #8](https://github.com/Riyu-D1/PCBai/pull/8) — interactive viewers/inspectors.
7. [PR #9](https://github.com/Riyu-D1/PCBai/pull/9) — MCP agent-surface validation/repair.
8. [PR #10](https://github.com/Riyu-D1/PCBai/pull/10) — restricted truthfulness/README product-claims audit.
9. [PR #12](https://github.com/Riyu-D1/PCBai/pull/12) — third-party KiCad import validation.
10. [PR #13](https://github.com/Riyu-D1/PCBai/pull/13) — restricted describe-to-board gallery, README/licensing/provenance surface.
11. [PR #14](https://github.com/Riyu-D1/PCBai/pull/14) — web component insertion, project-wide find, shortcuts, KiCad path reveal, and file-watch correction.
12. [PR #15](https://github.com/Riyu-D1/PCBai/pull/15) — restricted agent host setup/README surface, role plugin packaging, and Agents coordination screen.
13. [PR #16](https://github.com/Riyu-D1/PCBai/pull/16) — restricted licence/dependency surface for printable gate reports plus JLC release validation and human-recorded hardware events.
14. [PR #17](https://github.com/Riyu-D1/PCBai/pull/17) — restricted README/licensing surface for the product web design system and one-command local web serving.
15. [PR #18](https://github.com/Riyu-D1/PCBai/pull/18) — restricted licensing/paid-service product groundwork and deferred desktop/update/key/telemetry design.
16. [PR #19](https://github.com/Riyu-D1/PCBai/pull/19) — restricted testing/CI evidence closure with README evidence presentation and lint dependency/licence tracking.
17. [PR #20](https://github.com/Riyu-D1/PCBai/pull/20) — restricted documentation/product-evidence closure.

None of A1-F1 is merged into `main` yet. Under the run-2 rule, the restricted PRs require Riyu's explicit merge decision; the unrestricted upper PRs are stacked behind them.

## Current verification rerun for A8

Commands run in this branch on 2026-12-10:

```bash
python3 -m pytest tests/generation/test_schematic_quality.py tests/generation/test_layout_quality.py -q
# 24 passed

python3 -m pytest tests/generation/test_parts_selection.py tests/parts_fab/test_rotations.py tests/parts_fab/test_easyeda_geometry.py -q
# 18 passed

python3 -m pytest tests/mcp/test_server.py tests/cli/test_cli_surface.py tests/repo/test_agent_surface_docs.py -q
# 45 passed
```

Full local validation after the audit edits:

- `python3 -m pytest -q` → **467 passed, 1 skipped, 2 warnings** in 222.13 s.
- `python3 -m ruff check .` → **passed**.
- `mypy` across core/CLI/MCP/API → **clean, 67 source files**.
- `cd packages/web && pnpm test` → **21 passed**.
- `cd packages/web && pnpm build` → **passed**, with the existing Vite chunk-size warning.

Strict KiCad commands rerun in both committed examples:

```bash
kicad-cli sch erc --severity-error --exit-code-violations <board>.kicad_sch --output <report> --format json
kicad-cli pcb drc --schematic-parity --severity-error --exit-code-violations <board>.kicad_pcb --output <report> --format json
```

Observed strict results for both `examples/esp32s3-usbc-breakout` and `examples/fast-test`: ERC exit **0** with **0 error-severity violations**; DRC exit **0** with **0 error-severity violations**, **0 unconnected items**, and **0 schematic-parity items**. Warning-severity `net_conflict` findings still exist in full gate reports: they come from intentionally unlabelled internal wires receiving KiCad anonymous names while generated copper carries PCBai design net names; they are not hidden or reclassified as errors.

Snapshot-backed gates rerun with no fixture/snapshot environment override:

```bash
pcbai gate run examples/esp32s3-usbc-breakout --boards 5 --json
pcbai gate run examples/fast-test --boards 5 --json
```

Observed results:

- ESP32: `ready_for_signoff`, unsigned, **0** unfitted, **0** blocking findings, exactly **3 Extended** BOM lines, **$45.15** for qty 5, source `parts cost (snapshot 2026-12-10); snapshot-sqlite; supplier price tiers captured at snapshot time`.
- fast-test: `ready_for_signoff`, unsigned, **0** unfitted, **0** blocking findings, exactly **1 Extended** BOM line, **$8.838** for qty 5, same snapshot source.

These gates are supplier-data/orderability checks only. They are not proof that either board works.

## Audited older milestones

### Phase 0 — Research & skeleton

- [x] KiCad 10 installed in the validation environment; `kicad-cli version` reported `10.0.8`.
- [x] `docs/research.md`, `docs/architecture.md`, `docs/licenses.md`, and ADRs exist and are checked by `tests/repo/test_docs_ci.py`.
- [x] Monorepo scaffold, Python/web test tooling, ruff/mypy/pytest/vitest wiring, `.env.example`, MIT licence, third-party notices, and honest README status exist.
- [x] CI workflows exist for Python/docs, KiCad acceptance, and web example evidence. Main-branch run status is recorded above; cross-platform legs are in open [PR #3](https://github.com/Riyu-D1/PCBai/pull/3).

### Phase 1 — Core engine + CLI + MCP

- [x] S-expression parser/writer round-trip and KiCad-load oracle coverage exist in `tests/core`; the current generated examples are real KiCad-loadable evidence.
- [x] DesignGraph nets/pins/placements are used by validators, API, MCP, web inspectors, and generated examples; KiCad power symbols are excluded from physical BOM/placement validation.
- [x] Command system, journal, undo, and optional project-root git commit integration exist. Property/footprint/component/wire/label/outline/zone/track/via commands have inverses; routing/import/generation are undoable batches. Zone refill now stores exact pre-refill bytes plus a semantic post-refill hash so formatting-only journaled undos do not block undo while semantic external edits refuse restoration.
- [x] The kicad-cli wrapper covers ERC, DRC, netlist, position, gerbers/drill, GLB, render, and SVG and is exercised by the example evidence above.
- [~] Validators exist and the examples pass strict error-severity ERC/DRC, but several PCBai-specific validators remain heuristic detection aids rather than human-reviewed engineering judgement. Do not treat this as a completed design-review substitute.
- [~] Parts providers/fit scoring are real for fixture and dated snapshot data; the snapshot path is validated against a real download. The JLC Open API adapter exists but has never been credential-tested here, so live behavior is unproven.
- [x] Fabrication outputs are produced for the examples: BOM/CPL, Gerber zip, manifest, GLB, previews, pin-1 artifacts. Existence/format checks pass; assembler acceptance is unknown.
- [x] Gate report/signoff/invalidation/stock blocking/artifact regeneration/pin-1 visual artifacts/missing-supplier findings/provider selection exist; both examples reach unsigned `ready_for_signoff` with dated snapshot data.
- [x] Generation pipeline and tested block library implement deterministic generation, placement, copper pours, autorouting writeback, zone refill, project-local symbol/footprint libraries, effective-spec writeback, and explicit failure for dense impossible placement.
- [x] Pinmap extraction and `pins.h`/`BOARD.md` generation exist; the ESP32 example exports 53 rows using real U3 pin numbers/names. No firmware compiled from them has run on hardware.
- [x] Fab-review deterministic parser and draft reply are regression-tested against short attributed public JLCPCB review/rejection quotations and can attach relevant deterministic board-DFM evidence. The corpus is only four public cases, and the output remains a human-reviewed draft rather than proof that a fab message or board is correct.
- [x] CLI and MCP server expose the documented surface through the official SDK; `pcbai mcp doctor` verifies startup/tool listing/read-only status, and a separate MCP-only agent completed the A7 workflow.
- [x] Agent skills exist for manager, hardware, coder, cost, firmware, and reviewer roles and were used by the separate-agent MCP run. Evidence is one Devin-hosted fast-test workflow, not a non-Devin host or hardware project.
- [x] Example board acceptance exists: both examples are routed, produce artifacts, and pass the strict error-severity ERC/DRC/unconnected/parity commands above.

### Phase 2 — Web app

- [x] Local FastAPI server and React screens exist with bearer-token auth.
- [x] Nine required screens were captured through Playwright into `docs/screenshots/` and embedded in `README.md`; captures are software evidence only.
- [x] KiCanvas schematic/board viewers render real project files and support object zoom, click-to-select, and React highlight as validated live in A6.
- [x] The 3D screen renders the exported `board.glb`, computes missing models from footprint model paths, highlights footprints, and exposes loading/top/bottom/iso controls.
- [x] Order gate displays generated pin-1/polarity SVG artifacts and persists human visual-check decisions.
- [x] The A6-specified structured edit surface is implemented and browser-validated: board placement fields/nudges/rotate/flip/DRC/undo and schematic value/footprint/LCSC/DNP/search/swap. Wire/label editing is intentionally out of scope until Part B.

### Phase 3 — Hardening and breadth

- [x] `examples/fast-test` is generated and KiCad-validated with the strict commands above.
- [x] KiKit panelization is an optional external invocation; locally validated with KiKit 1.8.1 in `/tmp/kikit-venv`.
- [x] InteractiveHtmlBom is an optional external invocation; locally validated with InteractiveHtmlBom 2.12.0 in `/tmp/kikit-venv`.
- [~] `pcbai diff <rev>` compares authoritative KiCad netlists, PCB connectivity, placements, values, and footprints in tests, but evidence is synthetic/unit-level rather than a corpus of third-party project revisions.
- [~] KiCad 10 component-level design-variant BOM support is implemented and unit-tested; sheet-level variants and pin-map overrides remain documented limitations, so this is not complete variant support.
- [~] KiCad 11 IPC support is detection plus documentation only. Local KiCad 10.0.8 does not provide the IPC server, so no live IPC workflow has been validated.
- [x] A reproducible 507-component benchmark exists at `scripts/benchmark-performance.py`; measured numbers are recorded below. It is a synthetic performance benchmark, not product validation.
- [~] Windows/macOS Python-unit legs now run in the open A1 PR, but KiCad/ERC/DRC and GUI validation are still Linux-hosted. Treat cross-platform support as partial.

## Environment verified here

- `kicad-cli version`: `10.0.8`
- Python available in this environment: system `3.10.12`; uv-installed `3.12.16`
- Node: `v22.12.0`; pnpm: `9.15.9`
- KiCad CLI discovery: `/usr/bin/kicad-cli`

## Performance evidence

```bash
PYTHONPATH=packages/core python3 scripts/benchmark-performance.py --led-count 250 --runs 5
```

Observed output on this VM during run 1: **507 components**, **761 nets**, **507 placements**; generation **23.305 s**; design-graph parse median **1.328 s** over five runs (`1.751, 1.375, 1.328, 1.324, 1.253`); KiCad render **1.45 s** to a **76,815-byte** PNG. The board/render were temporary benchmark outputs, not hardware validation.

## What failed / is not yet proven

- No PCBai-generated board has been ordered, assembled, powered, or shown to work.
- No fabrication output has been accepted by JLCPCB.
- No JLC Open API live access was tested; no credentials were provided or used.
- Snapshot data is dated supplier data captured at snapshot time, not live stock/pricing.
- Fixture data is tests-only and must never be presented to users as live supplier data.
- Windows/macOS validation is Python-unit CI only; KiCad and GUI behavior are Linux-validated here.
- Directories containing multiple independent KiCad projects are only partially supported: file-hinted reads/DRC select the requested board, but undo, command mutations, gate run/signoff, visual checks, 3D export, and project-event records are explicitly refused there because journals/evidence/artifacts are directory-scoped. One KiCad project per directory remains the supported editing layout.
- MCP `commands_apply` applies sequentially and can leave earlier commands journaled if a later command fails; unlike the API batch endpoint, it does not prevalidate the whole batch before mutation.
- `sync_pcb` routing replaces existing copper with a whole-board autoroute rather than incrementally preserving hand routing; generated-project whole-block additions should still update the spec and regenerate as documented.
- `spec_blocks` and the autorouter bridge are currently source-checkout/editable-install coupled in the ways documented in `docs/mcp-tools.md`.
- The clean A7 agent run validates workflow mechanics only, not electrical correctness or hardware.
- The literal Bouni rotation-row import is a documented licensing/deviation gap recorded in ADR 0013.

## Next

Parts A-F are implemented in the local stacked tree, but their restricted merge dispositions are unresolved and none is in `main`. The remaining work is closure, not new feature scope: keep Devin Review triaged, and resolve the GitHub billing/spending-limit blocker before claiming green hosted CI. Resolve the restricted-merge decisions in `docs/questions.md` before treating any milestone as landed in `main`.

## Open questions

Tracked in `docs/questions.md`.
