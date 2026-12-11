# Third-party notices

PCBai is original MIT-licensed code. This file tracks external projects whose behavior, formats, or small logic rules are studied, invoked, depended on, or ported with attribution.

## Runtime/build dependencies

- pydantic — MIT — data validation.
- PyYAML — MIT — YAML parsing.
- mistune — BSD-3-Clause — Markdown rendering for printable gate reports.
- Typer — MIT — CLI framework.
- Rich — MIT — terminal formatting.
- FastAPI — MIT — local API framework.
- Uvicorn — BSD-3-Clause — ASGI server.
- MCP Python SDK — MIT — Model Context Protocol server.
- React/Vite/TypeScript/three.js — MIT — web application stack.
- ESLint, @eslint/js, typescript-eslint, eslint-plugin-react-hooks — MIT — development-only TypeScript/React lint tooling.
- KiCanvas — MIT — browser KiCad viewer bundled in `packages/web/public/kicanvas/` from upstream commit `b031159eb74aaa7eef2b026fd85d35bc05ff2095` with small documented PCBai compatibility patches; upstream license included beside it.
- Electron — MIT — desktop shell runtime; packaged Electron artifacts also contain the upstream `LICENSE` and `LICENSES.chromium.html` notices for Chromium/Node components.
- electron-builder/electron-updater — MIT — installer packaging and future update hook.
- PyInstaller — GPL-2.0-or-later with a special exception for frozen applications — build-time packager for the Python localhost sidecar; not linked into PCBai source.

## Vendored KiCad library data

- KiCad footprint libraries — CC-BY-SA 4.0 with the KiCad library exception — 41 `.kicad_mod` files in `packages/core/pcbai_core/gen/data/footprints/` are byte-identical to upstream `kicad-footprints` commit `eccfd9e53926f0d28096f0b80a9e49ecb21f19f5`; three Phoenix terminal footprints are byte-identical to the installed KiCad 10.0.8 library; `ESP32-S3-WROOM-1.kicad_mod` is the same upstream footprint with its copper keepout layer list reduced to front/back copper for PCBai's current two-layer generator. Source: <https://gitlab.com/kicad/libraries/kicad-footprints>.
- KiCad symbol libraries — CC-BY-SA 4.0 with the KiCad library exception — `packages/core/pcbai_core/gen/data/pcbai.kicad_sym` contains symbols copied or adapted from upstream `kicad-symbols` commit `63659d9742145fe38f5a04081971d3ca3944c313` and the installed KiCad 10.0.8 library, then combined into PCBai's compact generator library. Source: <https://gitlab.com/kicad/libraries/kicad-symbols>.
- The required upstream license text and exception are included at `packages/core/pcbai_core/gen/data/KICAD_LIBRARIES_LICENSE.md`. The exception covers use of library data in electronic designs; it does not remove attribution/share-alike duties when redistributing the library collection itself.

- lucide-react — ISC — browser UI icon components.

## EasyEDA/JLCEDA CAD data access

`pcbai parts verify-footprints` reads package PAD geometry through the unofficial public EasyEDA component endpoint also used by easyeda2kicad. Responses are cached only on the user's machine. Official-library CAD data is attributed here as required: **JLCEDA/EasyEDA Official Library — <https://lceda.cn/> and <https://easyeda.com>**. PCBai does not copy the CAD responses into this repository.

## External processes, never vendored or linked

- KiCad — GPL-3.0 — `kicad-cli` is invoked as an external executable.
- Freerouting — GPL-3.0 — optional external executable.
- easyeda2kicad — MIT — optional external executable used only through its CLI.
- KiKit — MIT — optional external panelization executable.
- InteractiveHtmlBom — MIT — optional external executable used only through its CLI.

## Referenced open-source rule/format sources

- Bouni/kicad-jlcpcb-tools — MIT — JLC BOM/CPL conventions, rotation correction table format, and the optional public parts snapshot downloaded at runtime (snapshot data is not vendored).
- bennymeg/Fabrication-Toolkit — Apache-2.0 — JLC fabrication output conventions; community rotation regex rows in `rules/rotations.csv` are adapted from `plugins/transformations.csv` with `verified=no` provenance. Source: <https://github.com/bennymeg/Fabrication-Toolkit>.
- matthewlai/JLCKicadTools — GPL-3.0 — rotation table provenance was reviewed but its CSV is not copied into this MIT repository; see `docs/adr/0013-rotation-correction-licensing.md`.
- yaqwsx/jlcparts — MIT — parts snapshot schema inspiration.
- tscircuit autorouter packages — MIT — optional autorouting implementation behind the router bridge.
- kicad-happy — MIT — finding/evidence presentation ideas.
- pcb-agent-workflow — MIT — release package and review workflow ideas.

Exact versions and source URLs are recorded in `docs/licenses.md` as implementation lands.
