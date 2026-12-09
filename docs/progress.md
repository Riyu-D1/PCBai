# PCBai progress

Last updated: 2026-12-09 17:32 UTC

## Current status

PCBai is still in early development and is **not** hardware-proven. The monorepo now contains a tested KiCad file/parser layer, design graph, broad invertible command journal, validators, parts providers/fit scoring, fabrication exporters, gate/signoff logic, release/pin-1 artifacts, deterministic fab-review parsing, pinmap export, a FastAPI local API, a React web shell, an official-MCP-SDK stdio server exposing the required tool names, a complete Typer command surface, and six agent-role skills.

The implementation is incomplete. Generation, the full example board, routing, web screenshot evidence, complete web depth, real supplier snapshot validation, and several hardware-facing details remain unfinished or are still being integrated from parallel branches.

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
- [x] DesignGraph with nets/pins/placements — covered by core/API/MCP tests
- [x] Command system + journal + undo — property/footprint/component/wire/label/outline/zone/track/via commands are implemented with inverses; `route_net` and `import_lcsc_library` fail explicitly as unsupported
- [x] kicad-cli wrapper for ERC, DRC, netlist, position, gerbers/drill, GLB, render, SVG
- [x] Validators — ERC/DRC adapters, parity, DFM/review/BOM-CPL checks, package/rotation rules, and initial JLC orderability checks exist; depth still needs hardware review
- [x] Parts providers and fit scoring — fixture, snapshot reader/update flow, Open API client adapter, package normalization, fit scoring, provenance, and wiped-snapshot guards exist; real large snapshot content still needs end-to-end validation
- [x] Fab outputs — BOM/CPL/gerber helpers and a versioned release package with manifest/report copies exist; release evidence still needs review on the final example
- [x] Gate — report, signoff, invalidation, stock blocking, artifact regeneration, pin-1 visual artifacts, missing-supplier findings, and project-configured provider selection exist; hardware evidence remains unproven
- [ ] Generation pipeline and block library — not yet integrated
- [x] Pinmap extraction and `pins.h`/`BOARD.md` generation — covered by MCP/parts tests
- [x] Fab review deterministic parser and draft reply — covered by MCP/API tests
- [x] CLI and MCP server — MCP has all required tool names through the official SDK; the CLI surface is implemented with structured unsupported errors where generation/routing/import backends are absent
- [x] Agent skills — manager, hardware, coder, cost, firmware, reviewer skills plus AGENTS/marketplace/Cursor metadata exist; they still need real-project use review
- [ ] Example board acceptance — no ERC/DRC-clean fully routed ESP32-S3 example yet

### Phase 2 — Web app
- [~] API server and initial React screens exist with bearer-token auth; all nine screens, structured edit coverage, SSE, 3D, and Playwright evidence are incomplete

### Phase 3 — Hardening and breadth
- [ ] Second example, diff, performance, platform tests — not started

## What passed locally

- `PYTHONPATH=packages/core:packages/cli:packages/mcp:packages/api python3 -m pytest tests -q` → **224 passed, 1 external deprecation warning** after integrating commands, parts/fab/gate depth, and the CLI/docs branch.
- `python3 -m ruff check packages tests` → **passed** after the same integration.
- `cd packages/web && pnpm test -- --run` → **11 passed** at 17:30 UTC.
- `cd packages/web && pnpm build` → production build **passed** at 17:30 UTC, with only Vite chunk-size warnings.
- MCP exact inventory test confirms all 30 required tool names and the three required resource URIs are registered.

## Review rounds already handled

- First Devin Review round: all findings resolved earlier in the session.
- Second Devin Review round: all ten findings resolved; fixes pushed through `3f7c1da9e69e588caca6082b647f8370d6d08a5f`.
- Third Devin Review round: all ten findings resolved; fixes pushed through `4be8d0a0cbdddd0693bdd3bd8f8f654da9f74993`.
- Fourth Devin Review round: eight open findings handled (seven fixed, security signoff finding rejected as the specified local MCP trust model); fixes pushed through `63472bfe4f1135b2bf6e497883a08b59f8bc3f21`.
- Fifth Devin Review round: nine open findings handled (eight fixed, PLAN.md role finding rejected as the same local stdio trust model); fixes pushed through `686ca485f2a4c5a88ff07013e3cf8cfb6cc1294f`.

## What failed / is not yet proven

- No PCBai-generated board has been ordered, assembled, or powered.
- No full ERC/DRC-clean generated board yet.
- No fully routed ESP32-S3 example yet.
- No complete web screenshot set yet.
- No JLC Open API live access; no credentials were provided or used. Recorded/fixture tests only.
- Snapshot provider download freshness and real snapshot content are not yet verified end-to-end.
- Several MCP tools intentionally return structured `not_implemented` for generation, routing, and LCSC library import until those core slices land.

## Next

Integrate the remaining active parallel branches for generation/examples and API/web screens. Then rerun the full test suite, KiCad validation, PR CI, and end-to-end example pipeline; capture web screenshots through the real UI; update this file again with exact evidence.

## Open questions

Tracked in `docs/questions.md`.
