# PCBai progress

Last updated: 2026-12-09

## Current status

Bootstrapped the monorepo, package boundaries, core data model, initial KiCad project/file parsing, and KiCad 10 templates. KiCad 10.0.8 is installed in the build environment (`kicad-cli version`).

## Milestones

### Phase 0 — Research & skeleton
- [x] KiCad 10 installed in environment; `kicad-cli version` reported `10.0.8`
- [ ] `docs/research.md`, `docs/architecture.md`, `docs/licenses.md`, first ADRs
- [ ] Monorepo scaffold, uv + pnpm workspaces, ruff/mypy/pytest/vitest wired, CI green on empty packages
- [x] `.env.example`, `LICENSE` (MIT), `THIRD_PARTY_NOTICES.md`, README with honest status — partial: notices still being written

### Phase 1 — Core engine + CLI + MCP
- [ ] S-expression layer round-trip and oracle tests
- [ ] DesignGraph, netlist sync, commands/journal/undo
- [ ] kicad-cli wrapper
- [ ] Validators
- [ ] Parts providers and fit scoring
- [ ] Fab outputs
- [ ] Gate
- [ ] Generation pipeline and block library
- [ ] Pinmap
- [ ] Fab review
- [ ] CLI and MCP server
- [ ] Agent skills
- [ ] Example board acceptance

### Phase 2 — Web app
- [ ] API server, nine screens, Playwright coverage

### Phase 3 — Hardening and breadth
- [ ] Second example, diff, performance, platform tests

## What passed

- `PYTHONPATH=packages/core python3` smoke test: `init_project()` creates a project and `build_design_graph()` returns an empty graph for a blank KiCad 10 project.
- Manual `kicad-cli sch erc` against the blank schematic template exited 0.

## What failed / is not yet proven

- No full ERC/DRC-clean generated board yet.
- No routed example yet.
- No web app yet.
- No JLC Open API live access; no credentials were provided or used.

## Next

Integrate the parallel implementation branches, run tests, and honestly mark only what passes.

## Open questions

Tracked in `docs/questions.md`.
