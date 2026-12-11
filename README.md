# PCBai

> Status: early development. Nothing here is proven on hardware. Treat every output as a draft that a human must check before ordering.

PCBai is an orderability engine and agent toolkit for KiCad + JLCPCB. It reads and writes KiCad projects, generates simple boards from a tested block library, checks parts against JLCPCB/LCSC data, gates fabrication outputs behind explicit human sign-off, and helps review fabrication pushback against the board files.

## What it does

- Reads and writes KiCad 10 schematic and PCB S-expression files in place; the KiCad files remain the source of truth.
- Generates draft boards from a deterministic block library and project-local declarative blocks: wired or hierarchical schematics, netlist-informed placement, auto-sized outlines, net classes, copper pours/stitching, autorouter writeback, and layout metrics. The committed gallery has eight starter designs, each with KiCad ERC/DRC evidence and renders. These are drafts for review, not validated engineering.
- Synchronizes schematic connectivity into the PCB: missing footprints are inserted, changed footprint assignments are replaced in place, pad nets follow KiCad's exported netlist, and the explicit sync command can reroute the whole board. Sync is journaled and undoable; it is whole-board rerouting, not incremental copper preservation.
- Runs KiCad ERC/DRC through `kicad-cli` and adds schematic/layout quality checks plus JLCPCB-oriented orderability checks from dated rule files.
- Fits BOM lines against the dated public parts snapshot by default; fixture data is tests-only, and the JLC Open API is optional when a user configures their own keys.
- Produces JLCPCB-format BOM/CPL files, Gerber/drill release packages, GLB/render previews, pin-1 review artifacts, and human-signoff gate records.
- Provides a guided local New board flow with starter specs, live spec validation, inline block documentation, and an optional user-configured OpenAI-compatible drafting endpoint. The local web app also has schematic/board/3D viewers with click-to-select inspectors, journal-backed edits, undo, DRC/gate actions, snapshot refresh, per-footprint missing-model reporting, and a read-only Agents coordination screen for PLAN.md/journal actors/human questions.
- Exposes the same engine through a CLI, an MCP stdio server, a local FastAPI server, and agent skills.

## What it does not do

- It does not order boards, contact JLCPCB, or use your credentials.
- It does not sign off on fabrication output autonomously.
- It does not claim generated boards are correct or proven.
- It does not vendor GPL/AGPL KiCad ecosystem code; external tools are invoked as separate processes where licensing requires that.

## Host tools

Ubuntu (official KiCad 10 PPA commands, checked 2026-12-10):

```bash
sudo add-apt-repository --yes ppa:kicad/kicad-10.0-releases
sudo apt update
sudo apt install --install-recommends kicad
```

macOS with Homebrew:

```bash
brew install --cask kicad
brew install node pnpm
```

Windows PowerShell with winget:

```powershell
winget install -e --id KiCad.KiCad
winget install -e --id OpenJS.NodeJS.LTS
npm install -g pnpm
```

On Ubuntu, install a current Node.js LTS release from your preferred trusted source, then `npm install -g pnpm`. `kicad-cli` must be on `PATH`; Homebrew links it as `kicad-cli`, while Windows may require adding KiCad's `bin` directory or setting `PCBAI_KICAD_CLI`.

## Quickstart

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -e packages/core -e packages/cli -e packages/mcp -e packages/api
pcbai doctor
pcbai parts update  # downloads hundreds of MB on first use
pcbai init examples/my-board --name my-board
pcbai check examples/my-board --json
```

KiCad 10 is required for ERC/DRC/exports. Set `PCBAI_KICAD_CLI` if `kicad-cli` is not on `PATH`.

The quickstart commands above were executed in a clean `python:3.12` Docker container on 2026-12-10: `pcbai doctor`, the real `pcbai parts update` snapshot download, `pcbai init`, and `pcbai check` all returned `ok: true`; `pnpm install`, the web production build, and `pcbai serve` also completed with health HTTP 200. That validates installation and local software flow in that container, not hardware or fabrication output.

For the local web app:

```bash
pnpm install
pnpm --filter @pcbai/web build
pcbai serve
```

`pcbai serve` prints one local `/app/` URL with the bearer token embedded. Static UI files are unauthenticated; every project/API/file request still requires the token.

For the desktop development shell:

```bash
pnpm install
pnpm --filter @pcbai/web build
pnpm --filter @pcbai/desktop start
```

The Linux/xvfb desktop end-to-end flow can be run with:

```bash
pnpm --filter @pcbai/desktop test:e2e
```

It creates a temporary generated board and exercises project generation, add/place/route, ERC/DRC, undo, 3D, gate artifacts, release validation, save, close, and reopen. Set `PCBAI_DESKTOP_E2E_EVIDENCE=/path/to/dir` to keep screenshots outside the temporary workspace. The flow uses the repository's labelled test fixture provider, not live supplier data.

Desktop large-board responsiveness can be measured with:

```bash
PCBAI_DESKTOP_PERF_EVIDENCE=/tmp/pcbai-desktop-perf xvfb-run -a pnpm --filter @pcbai/desktop perf:500
```

It builds a synthetic 4-layer, 520-component fixture and records real Electron workspace load/switch/frame timings. Current measured numbers, methodology, and limitations are in `docs/desktop-performance.md`; the fixture is not a hardware design.

The desktop shell spawns the same local FastAPI sidecar and uses the same React frontend. Installable packages are built by `.github/workflows/desktop-release.yml`: macOS `.dmg`, Windows NSIS `.exe`, Linux AppImage and `.deb`. They are unsigned development artifacts for now and must remain draft-release artifacts until OS signing/notarisation and update keys are deliberately configured. KiCad is not bundled; install KiCad 8–10 separately for ERC/DRC/export features.

For the MCP server:

```bash
claude mcp add pcbai --scope user -- pcbai-mcp
```

See `docs/cli.md`, `docs/mcp-tools.md`, `docs/agents.md`, and `docs/agent-hosts.md` for details. The host guide includes executed Claude/Codex setup commands, Cursor/Devin MCP configuration, and a 60-second first task per host.


## Local web app evidence

The React web app is local-first and uses bearer-token authentication for API and file assets. The images below are Playwright captures of the routed ESP32-S3 USB-C breakout example; they are evidence of the software UI, not proof that the board works.

| Projects | Overview | Schematic |
|---|---|---|
| ![Projects](docs/screenshots/web-dark-01-projects.png) | ![Overview](docs/screenshots/web-dark-02-overview.png) | ![Schematic](docs/screenshots/web-dark-03-schematic.png) |

| Board | 3D | Parts |
|---|---|---|
| ![Board](docs/screenshots/web-dark-04-board.png) | ![3D](docs/screenshots/web-dark-05-3d.png) | ![Parts](docs/screenshots/web-dark-06-parts.png) |

| Gate | Agents | Journal |
|---|---|---|
| ![Gate](docs/screenshots/web-dark-07-gate.png) | ![Agents](docs/screenshots/web-dark-08-agents.png) | ![Journal](docs/screenshots/web-dark-09-journal.png) |

| Settings | Fab review | Guided flow |
|---|---|---|
| ![Settings](docs/screenshots/web-dark-10-settings.png) | ![Fab review](docs/screenshots/web-dark-11-fab-review.png) | Guided flow: New board → Generate → Board → Gate |

<video src="docs/screenshots/new-board-flow.webm" controls width="720"></video>

The guided-flow recording is a real Playwright WebM capture of the New board → Generate → Board → Gate flow, committed as UI evidence. `packages/web/scripts/capture.mjs` captures every screen in both light and dark themes at 1440×900. The light-theme PNGs are committed beside these dark-theme images.

## Repository layout

- `packages/core` — deterministic engine and data model
- `packages/cli` — `pcbai` command line interface
- `packages/mcp` — MCP stdio server
- `packages/api` — local FastAPI service
- `packages/web` — local React/TypeScript web app
- `packages/desktop` — Electron shell, native menus/file integration, Python sidecar packaging, and installer configuration
- `packages/router-bridge` — Node JSON bridge to autorouting libraries
- `blocks` — deterministic design block library
- `rules` — fabrication rules, package aliases, rotation corrections
- `examples` — generated example projects
- `skills` — host-agent role skills
- `docs` — architecture, research, decisions, progress, and operator documentation

## License

MIT. See `LICENSE` and `THIRD_PARTY_NOTICES.md`.
