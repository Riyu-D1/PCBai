# PCBai agent surfaces

PCBai includes role-oriented operating instructions in `skills/`:

- `skills/manager/SKILL.md` — coordinates agents and verifies release evidence
- `skills/hardware/SKILL.md` — owns schematic/PCB and ERC/DRC judgment
- `skills/coder/SKILL.md` — implements deterministic project mutations
- `skills/cost/SKILL.md` — evaluates truthful BOM, stock, and cost data
- `skills/firmware/SKILL.md` — derives pin maps and bring-up facts
- `skills/reviewer/SKILL.md` — independently challenges unsupported readiness claims

`skills/marketplace.json` is a Claude-style plugin marketplace manifest pointing at those skill files. `skills/cursor-rules/pcbai.mdc` is a Cursor rules file. `skills/AGENTS.md.template` can be copied to repository root as `AGENTS.md` for hosts that support that convention.

## Shared non-negotiables

Agents must not fabricate stock, prices, capabilities, validation results, or hardware testing. They must not autonomously sign off fabrication output. If a core algorithm is absent, they should preserve the structured `not_implemented` result rather than approximate the algorithm locally.

## Local API shell

```bash
pip install -e packages/core -e packages/api
uvicorn pcbai_api.app:app --host 127.0.0.1 --port 8765
```

Useful endpoints include `GET /health`, `GET /project?path=...`, `GET /project/status`, `GET /project/check`, `GET /graph`, `POST /erc`, `POST /drc`, `POST /render`, `POST /gerbers`, `GET /pinmap`, and backend-gated endpoints for parts, BOM, CPL, gate, generation, routing, fabrication review, library inspection, and release.
