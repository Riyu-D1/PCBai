# PCBai progress

Last updated: 2026-12-09 17:20 UTC

## Current status

PCBai is still in early development and is **not** hardware-proven. The monorepo now contains a tested KiCad file/parser layer, design graph, initial invertible command journal, validators, parts providers/fit scoring, fabrication exporters, gate/signoff logic, deterministic fab-review parsing, pinmap export, a FastAPI local API, a React web shell, and an official-MCP-SDK stdio server exposing the required tool names.

The implementation is incomplete. Generation, the full example board, routing, release packaging, complete command coverage, web screenshots, and several validator/fab details remain unfinished or are being integrated from parallel branches.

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
- [~] Command system + journal + undo — property and footprint movement commands work and are journaled; many required command types are still missing
- [x] kicad-cli wrapper for ERC, DRC, netlist, position, gerbers/drill, GLB, render, SVG
- [~] Validators — ERC/DRC adapters, parity, initial DFM/review/BOM-CPL checks exist; complete JLC/orderability/design-review coverage is not done
- [~] Parts providers and fit scoring — fixture, snapshot reader, Open API client adapter, package normalization, fit scoring exist; snapshot download/update flow and breadth are incomplete
- [~] Fab outputs — BOM/CPL/gerber helpers exist; full release package with manifest/previews/GLB is incomplete
- [~] Gate — report, signoff, invalidation, stock blocking, and artifact regeneration exist; full cost/pin-1/release evidence is incomplete
- [ ] Generation pipeline and block library — not yet integrated
- [x] Pinmap extraction and `pins.h`/`BOARD.md` generation — covered by MCP/parts tests
- [x] Fab review deterministic parser and draft reply — covered by MCP/API tests
- [~] CLI and MCP server — MCP has all required tool names through the official SDK; CLI surface is partial
- [ ] Agent skills — files exist but still need review against the full role requirements
- [ ] Example board acceptance — no ERC/DRC-clean fully routed ESP32-S3 example yet

### Phase 2 — Web app
- [~] API server and initial React screens exist with bearer-token auth; all nine screens, structured edit coverage, SSE, 3D, and Playwright evidence are incomplete

### Phase 3 — Hardening and breadth
- [ ] Second example, diff, performance, platform tests — not started

## What passed locally

- `PYTHONPATH=packages/core:packages/cli:packages/mcp:packages/api python3 -m pytest tests -q` → **114 passed, 1 external deprecation warning** at commit `995e24288948d51b1787e6e078a2c61835487c14`.
- `cd packages/web && pnpm test -- --run` → **11 passed** before the MCP integration commit; web files were not changed by that commit.
- `cd packages/web && pnpm build` → production build passed before the MCP integration commit; web files were not changed by that commit.
- `python3 -m ruff check packages/mcp/pcbai_mcp/server.py tests/mcp/test_server.py` → passed after the MCP interface alignment.
- MCP exact inventory test confirms all 30 required tool names and the three required resource URIs are registered.

## Review rounds already handled

- First Devin Review round: all findings resolved earlier in the session.
- Second Devin Review round: all ten findings resolved; fixes pushed through `3f7c1da9e69e588caca6082b647f8370d6d08a5f`.
- Third Devin Review round: all ten findings resolved; fixes pushed through `4be8d0a0cbdddd0693bdd3bd8f8f654da9f74993`.
- Fourth Devin Review round: eight open findings handled (seven fixed, security signoff finding rejected as the specified local MCP trust model); fixes pushed through `63472bfe4f1135b2bf6e497883a08b59f8bc3f21`.

## What failed / is not yet proven

- No PCBai-generated board has been ordered, assembled, or powered.
- No full ERC/DRC-clean generated board yet.
- No fully routed ESP32-S3 example yet.
- No complete web screenshot set yet.
- No JLC Open API live access; no credentials were provided or used. Recorded/fixture tests only.
- Snapshot provider download freshness and real snapshot content are not yet verified end-to-end.
- Several MCP tools intentionally return structured `not_implemented` for generation, routing, and LCSC library import until those core slices land.

## Next

Integrate the active parallel branches for generation/examples, command coverage, parts/fab/gate validators, CLI/skills/docs, and API/web screens. Then rerun the full test suite, KiCad validation, PR CI, and end-to-end example pipeline; update this file again with exact evidence.

## Open questions

Tracked in `docs/questions.md`.
