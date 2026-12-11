# PCBai handoff — 2026-12-11

This handoff is for continuing the work in a local Devin CLI session on Riyansh's Mac. It describes the cloud session state honestly; it is not a release claim.

## Repository state

- `main`: `28c6cba7996761bb67bc9ade6e36b3fab8bccb54` (`Merge pull request #20 ...`). Run-2 PRs #1–#20 are merged.
- Run-3 work is **not merged**. It is in open stacked PRs plus one pushed/unopened autosave branch.
- Stack tip before handoff: branch `devin/run3-autosave-recovery`, commit `780dc3c419dd8ad7d139b2ca4fc2d60bb1796fa8` plus this handoff-state correction commit; use `git rev-parse devin/run3-autosave-recovery` after fetching for the final exact tip.
- Repository visibility was still `PRIVATE` in the cloud session. The integration token received `HTTP 403: Resource not accessible by integration` when attempting to make it public. Making it public remains a user action unless suitable credentials exist locally.
- Secret scan before handoff: `/tmp/gitleaks git --redact --no-banner .` scanned **797 commits / 53.15 MB** and reported **no leaks found**. No credentials were intentionally committed.

## Done and locally verified

The most important verified evidence is in `docs/progress.md`; highlights:

- Run-2 consolidation: PRs #3–#20 were merged in order locally, `main` matched the run-2 tip tree exactly, superseded branches were deleted, and the full history scan found no secrets.
- CAD UX research/spec: `docs/ux-research.md`, `docs/desktop-ux.md`, and architecture rationale exist.
- Electron desktop shell: PyInstaller API sidecar, native menus/file associations/drag-drop, OS-backed `safeStorage` LLM key handling, Linux AppImage/deb builds, and Linux xvfb launch/API/render smoke were locally verified.
- CAD workspace shell: project browser, editor tabs, inspectors, bottom panel, shared cross-probing selection, shortcuts, and light/dark screenshots exist.
- KiCad 10 PCB net highlighting: KiCanvas string-net identity, legacy numbered-net resolution, flip persistence, exact copper picking, sparse legacy net lookup, deep links, and click-to-inspector synchronization were browser-verified. Schematic net highlighting is still absent.
- Schematic→PCB sync: component insertion/replacement, pad-net synchronization, atomic whole-board routing, API/CLI/MCP/web paths, and browser undo evidence exist.
- Gallery validation: `python3 scripts/validate-gallery.py` passed **8/8** locally with strict KiCad ERC/DRC, exact logical-netlist equivalence, routed copper, and zero unconnected items.
- Outside-project validation: `python3 scripts/validate-third-party.py` passed **7/7** locally for KiCad 8/9/10 public projects. Gates are intentionally blocked for fixture/upstream reasons.
- Desktop E2E: real Electron flow passed locally on Linux/xvfb: generate project, add `C90`, place/route, ERC/DRC, undo to clean board, 3D export/reload, gate, release validation, close/reopen. Results included `clean_erc.error=0`, `clean_drc.error=0`, gate `ready_for_signoff`, release check `ready_for_jlcpcb_upload`.
- Desktop performance fixture: synthetic 4-layer board with **520 components**, **1,040 tracks**; PCB viewer load **2.857 s**, round trip **4.850 s**, post-load frame median/p95/max **16.7/16.7/16.7 ms**. One initial software-rendering jank of **616.7 ms** is documented.
- Linux installed-artifact smoke passed for a locally built `.deb` and AppImage. macOS/Windows clean-runner install smoke is workflow definition only until hosted Actions run.
- Autosave/crash recovery on `devin/run3-autosave-recovery`: web lint passed, production build passed, **37/37 web tests passed**, and `node packages/web/scripts/validate-autosave-recovery.mjs` passed **12/12** live Chromium checks.

## In progress / next step

Autosave/crash recovery is implemented and locally verified but is not PR-reviewed, not opened as a PR, and not merged. Relevant files:

- `packages/web/src/recovery.ts` / `recovery.test.ts` — versioned localStorage recovery record store.
- `packages/web/src/useAutosave.ts` / `useAutosave.test.ts` — debounce, Ctrl/Cmd+S flush, explicit restore/consume/discard state.
- `packages/web/src/App.tsx` — provider, topbar save state, restore/discard actions, external-change detection, Ctrl/Cmd+S handler.
- `packages/web/src/screens/Board.tsx` — dirty placement-draft tracking and explicit restore.
- `packages/web/src/screens/Schematic.tsx` — dirty component-draft tracking and explicit restore.
- `packages/web/src/screens/Projects.tsx` — project-card recovery inspect/restore/discard UI.
- `packages/web/src/api/client.ts` / `client.test.ts` — local mutation origin events.
- `packages/web/scripts/validate-autosave-recovery.mjs` — live browser regression.

Immediate next step: open a PR for `devin/run3-autosave-recovery` stacked after [PR #39](https://github.com/Riyu-D1/PCBai/pull/39), let Devin Review run, triage findings, then continue the stack merge process. Do not merge or enqueue stacked PRs unless the user explicitly changes the operating rule.

## Not started or not closed

- Schematic net highlighting is not implemented.
- Hosted GitHub Actions are not proven green. Jobs repeatedly failed before runner allocation because the private repo/account billing state reported: “recent account payments have failed or your spending limit needs to be increased.”
- Hosted macOS/Windows installer builds and clean install smoke tests are not proven.
- JLC Open API live success behavior is unverified: no credentials were used; only synthetic/recorded permission-denied responses are tested.
- Claude Code/Codex/Cursor separate-host design-task transcripts are not complete. Host binaries/sign-in are required.
- Nothing is hardware-proven, ordered, fab-accepted, assembled, powered, or working.
- Human JLCPCB preview upload remains a Riyu-only step.
- Rotation-import licensing remains a documented deviation in ADR 0013.
- The autorouter remains limited; four-layer generation has truthful stackup/zones/keepouts, but routing is still outer-layer oriented.
- Placement uses bounding-box/courtyard-style approximations; irregular board-outline exactness is not guaranteed.
- Command batches are not truly atomic across independent commands.
- No separate Console tab exists in the CAD shell.
- Browser evidence for degraded KiCad/MCP/JLC environment states is still absent; unit coverage exists.
- PR #39's latest review state must be checked before opening the autosave PR.

## PR stack in merge order

Stack #24, bottom to top:

1. [PR #22](https://github.com/Riyu-D1/PCBai/pull/22) — `devin/run3-ux-research` `6f6f5773d862cc593a4225b8640c94d57846d289` — CAD UX research and desktop layout spec.
2. [PR #23](https://github.com/Riyu-D1/PCBai/pull/23) — `devin/run3-electron-desktop` `86cf3f68652d980abcc29e99e3cd3bc030a76b63` — Electron shell and sidecar.
3. [PR #25](https://github.com/Riyu-D1/PCBai/pull/25) — `devin/run3-cad-workspace` `663fd79f58fe72278cc8871c09903214d484af00` — CAD workspace shell/screenshots.
4. [PR #26](https://github.com/Riyu-D1/PCBai/pull/26) — `devin/run3-pcb-sync` `345e62228a2b77e3d838bbf7ba13c526a3f270f9` — schematic connectivity to PCB sync/routing.
5. [PR #27](https://github.com/Riyu-D1/PCBai/pull/27) — `devin/run3-cross-platform-kicad` `28b20689f7b9c1999bd18a4b28cd2b2986b2c91f` — macOS/Windows KiCad workflow definitions.
6. [PR #28](https://github.com/Riyu-D1/PCBai/pull/28) — `devin/run3-jlc-open-api` `fa24f555a8f2a625453e9a6fcb3368133de1a083` — JLC Open API detail contract hardening.
7. [PR #29](https://github.com/Riyu-D1/PCBai/pull/29) — `devin/run3-fab-review-evidence` `a8fe5938dbec0e37aed4a9012ddb4369a4b8f7ff` — public fab-review evidence and deterministic parser grammar.
8. [PR #31](https://github.com/Riyu-D1/PCBai/pull/31) — `devin/run3-desktop-e2e` `2c270c6b243b81e9248f205fe081b5d0900fb434` — desktop end-to-end validation.
9. [PR #32](https://github.com/Riyu-D1/PCBai/pull/32) — `devin/run3-desktop-performance` `072a402f11cfaaf1f59b5f4bc3a6f2b02fa78c50` — 500-component desktop performance evidence.
10. [PR #33](https://github.com/Riyu-D1/PCBai/pull/33) — `devin/run3-installer-smoke` `bc1e8f325c165e596258b29b3be7e6ee8a0a392f` — installed-artifact smoke validation.
11. [PR #34](https://github.com/Riyu-D1/PCBai/pull/34) — `devin/run3-agent-host-evidence` `d08c1d258397bd46ae9cf83b71e8684cc57f5050` — external-agent evidence boundaries.
12. [PR #35](https://github.com/Riyu-D1/PCBai/pull/35) — `devin/run3-pipeline-validation` `a8adb309687b708b2e8ae179c1c3c7dcbf3f1539` — gallery/outside-project validation evidence.
13. [PR #36](https://github.com/Riyu-D1/PCBai/pull/36) — `devin/run3-four-layer-generation` `7cd1efdbbf554d440a4bd00341b7153f8602dc63` — declared four-layer board generation.
14. [PR #37](https://github.com/Riyu-D1/PCBai/pull/37) — `devin/run3-hierarchical-sheet-links` `bfab9c912366584755b067c10897a9a89b6c3439` — hierarchical sheet/footprint links.
15. [PR #38](https://github.com/Riyu-D1/PCBai/pull/38) — `devin/run3-projects-home` `f055e299648b9ba4c247c08bbbbcce3b33359cec` — Projects-home environment/project cards.
16. [PR #39](https://github.com/Riyu-D1/PCBai/pull/39) — `devin/run3-net-highlight` `85ab66ab0690a4a9fdb8f2f34b9881ef23b103dc` — KiCad 10 PCB net highlighting.

Outside stack #24:

- [PR #21](https://github.com/Riyu-D1/PCBai/pull/21) — `devin/run3-consolidation-evidence` `b753944aa4ea1fe06d9546337c56e2e3b65c0e73` — run-3 consolidation evidence.
- [PR #30](https://github.com/Riyu-D1/PCBai/pull/30) — `devin/run3-kicanvas-overlay` `444c0867cc5c8dbc9c4ead5f198b2105bec5e258` — KiCanvas WebGL overlay inversion fix.
- `devin/run3-autosave-recovery` — pushed branch, no PR yet, based on `85ab66ab0690a4a9fdb8f2f34b9881ef23b103dc` plus autosave/handoff commits.

## Exact commands

Use Node 22 and put it first on `PATH` if necessary:

```bash
export PATH="$HOME/.local/node/bin:$PATH"
```

Core validation:

```bash
python3 -m pytest -q
python3 -m ruff check .
python3 -m mypy packages/core/pcbai_core packages/cli packages/mcp packages/api/pcbai_api
python3 -m pytest tests/docs/test_docs.py -q
python3 scripts/validate-gallery.py --report /tmp/gallery-report.json --work /tmp/gallery-work
python3 scripts/validate-third-party.py --work /tmp/pcbai-third-party-work --cache /tmp/pcbai-third-party-cache --report /tmp/pcbai-third-party-report.json
```

Web validation:

```bash
pnpm install
pnpm --filter @pcbai/web lint
pnpm --filter @pcbai/web test
pnpm --filter @pcbai/web build
```

Browser/API validation used in the cloud session:

```bash
PYTHONPATH=packages/core:packages/api PCBAI_API_TOKEN=screenshot-token \
  python3 -m uvicorn pcbai_api.app:app --host 127.0.0.1 --port 8765

cd packages/web
npm run dev -- --host 127.0.0.1 --port 5190

PCBAI_API=http://127.0.0.1:8765 PCBAI_WEB=http://127.0.0.1:5190 PCBAI_TOKEN=screenshot-token \
  node packages/web/scripts/validate-viewer-interactions.mjs

PCBAI_API=http://127.0.0.1:8765 PCBAI_WEB=http://127.0.0.1:5190 PCBAI_TOKEN=screenshot-token \
  node packages/web/scripts/validate-autosave-recovery.mjs
```

Desktop validation:

```bash
pnpm --filter @pcbai/desktop build
xvfb-run -a pnpm --filter @pcbai/desktop test:e2e
xvfb-run -a node packages/desktop/scripts/perf-500-board.mjs
xvfb-run -a node packages/desktop/scripts/smoke-installed.mjs /opt/PCBai/pcbai
```

Packaging:

```bash
python3 -m PyInstaller --clean --noconfirm packages/desktop/packaging/pcbai-api.spec
pnpm --filter @pcbai/desktop exec electron-builder --publish never --linux
```

Secret scan:

```bash
gitleaks git --redact --no-banner .
```

## Local Mac continuation notes

1. Clone/fetch `Riyu-D1/PCBai` and checkout `devin/run3-autosave-recovery`.
2. Install KiCad 10, Node 22, Python 3.12+, and pnpm.
3. Run the fast checks first: web lint/test/build, then focused Python tests, then the browser validation commands above.
4. Make the repository public if desired/possible, then verify whether hosted Actions can start.
5. Check the open PR reviews before opening the autosave PR; do not assume hosted CI is green.
