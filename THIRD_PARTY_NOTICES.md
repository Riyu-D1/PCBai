# Third-party notices

PCBai is original MIT-licensed code. This file tracks external projects whose behavior, formats, or small logic rules are studied, invoked, depended on, or ported with attribution.

## Runtime/build dependencies

- pydantic — MIT — data validation.
- PyYAML — MIT — YAML parsing.
- Typer — MIT — CLI framework.
- Rich — MIT — terminal formatting.
- FastAPI — MIT — local API framework.
- Uvicorn — BSD-3-Clause — ASGI server.
- MCP Python SDK — MIT — Model Context Protocol server.
- React/Vite/TypeScript/three.js — MIT — web application stack.
- KiCanvas — MIT — browser KiCad viewer embedded as a dependency when the web app is built.

## External processes, never vendored or linked

- KiCad — GPL-3.0 — `kicad-cli` is invoked as an external executable.
- Freerouting — GPL-3.0 — optional external executable.
- easyeda2kicad — AGPL-3.0 — optional external executable used only through its CLI.

## Referenced open-source rule/format sources

- Bouni/kicad-jlcpcb-tools — MIT — JLC BOM/CPL conventions and rotation correction table format.
- bennymeg/Fabrication-Toolkit — Apache-2.0 — JLC fabrication output conventions.
- yaqwsx/jlcparts — MIT — parts snapshot schema inspiration.
- tscircuit autorouter packages — MIT — optional autorouting implementation behind the router bridge.
- kicad-happy — MIT — finding/evidence presentation ideas.
- pcb-agent-workflow — MIT — release package and review workflow ideas.

Exact versions and source URLs are recorded in `docs/licenses.md` as implementation lands.
