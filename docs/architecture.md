# PCBai architecture

Architecture decision date: 2026-12-09. The package boundaries and trust model below describe the implemented v1 architecture; remaining unproven hardware/process limitations are tracked in `docs/progress.md` rather than represented as missing architecture.

PCBai is a local-first orderability engine for KiCad projects. The architecture separates deterministic project mutation and validation from agent orchestration and user interfaces. KiCad remains the source of truth for board semantics; PCBai files and models are working views, not replacements for KiCad files.

## System overview

```mermaid
flowchart LR
    subgraph User surfaces
        CLI[pcbai CLI]
        MCP[MCP stdio server]
        API[local FastAPI]
        Web[local web app]
    end

    subgraph Core[packages/core deterministic engine]
        Project[Project loader]
        Sexpr[S-expression layer]
        Graph[DesignGraph]
        Commands[Command journal / undo]
        Validators[Validators]
        Parts[Parts providers]
        Fab[Fabrication outputs]
        Gate[Human release gate]
    end

    KiCad[KiCad files\n.kicad_sch / .kicad_pcb]
    KicadCli[kicad-cli external process]
    Router[Router bridge\nexternal/Node process]
    Providers[(fixture / snapshot / live part data)]
    Release[(draft release artifacts)]

    CLI --> Core
    MCP --> Core
    API --> Core
    Web --> API

    Project --> KiCad
    Project --> Sexpr
    Sexpr --> Graph
    Graph --> Commands
    Commands --> Sexpr
    Commands --> Validators
    Validators --> KicadCli
    Validators --> Parts
    Parts --> Providers
    Commands --> Router
    Router --> Commands
    Validators --> Fab
    Fab --> Gate
    Gate --> Release
```

## Trust boundaries

```mermaid
flowchart TB
    Human[Human reviewer\nordering and sign-off authority]
    Agent[Agent roles\nmanager/hardware/coder/cost/firmware/reviewer]
    Engine[PCBai core engine\nsingle writer]
    Files[KiCad project files]
    External[External tools and services\nkicad-cli, routers, providers]

    Human -->|explicit command or approval| Engine
    Agent -->|proposed command| Engine
    Engine -->|atomic validated mutation| Files
    Engine -->|subprocess invocation| External
    External -->|reports/data| Engine
    Engine -->|evidence-bearing findings| Agent
    Engine -->|draft package, never an order| Human
```

The core engine is the only writer. Agents can propose commands, inspect evidence, and review outputs, but they do not independently edit project files. Ordering, payment, credentials, and fabrication sign-off are outside the agent authority boundary.

## Command and undo model

```mermaid
sequenceDiagram
    participant A as Agent or human
    participant E as Core engine
    participant J as Journal
    participant S as S-expression document
    participant V as Validators

    A->>E: submit Command(type, params)
    E->>S: parse current project
    E->>E: validate preconditions
    E->>S: apply mutation
    E->>V: run narrow invariant checks
    alt mutation valid
        E->>J: append command + inverse + actor + result
        E-->>A: success with evidence
    else mutation invalid
        E->>S: restore pre-command bytes/state
        E->>J: append failed command without inverse
        E-->>A: failure with findings
    end
```

Undo applies recorded inverse commands in reverse order. It is not implemented by rolling back arbitrary file bytes, because that would erase later independent work. Undo across external side effects is forbidden: external actions must be represented as gated proposals, not hidden mutations.

## Schematic/PCB synchronization

`sync_pcb` is the incremental counterpart to whole-project generation. It exports KiCad's authoritative schematic netlist, applies that connectivity to pads already embedded in the PCB, synchronizes schematic value/custom fields/DNP onto linked footprints, inserts missing footprints from vendored/project/system footprint libraries, and replaces footprints when the schematic footprint property changes. Existing meaningful board net names are preserved when their connectivity matches, while legacy numeric PCB net tables remain numeric. The command stores the pre-sync PCB bytes as its inverse because one operation can alter footprints, pad nets, copper, and zone fills together; undo verifies the unchanged post-sync semantic state before restoring bytes so later unjournaled KiCad edits are not erased.

With `route=true`, synchronization intentionally replaces all existing segments/vias with a fresh whole-board autoroute derived from the embedded footprint geometry rather than pretending partial copper can remain authoritative after connectivity changes. Replacement footprints preserve side/rotation/center and bottom-side replacements receive mirrored child geometry/layers. Placement of newly inserted parts deterministically avoids footprints and, for copper retained by sync-only operation, tracks/vias; routed sync prefers those free positions but may use copper that a successful whole-board route will replace; if routing fails, synchronization is rolled back so retained copper cannot short against new pads and the command errors rather than becoming a successful no-op journal entry. This is not a constraint-driven layout engine; users can then move footprints with the normal journaled placement commands and rerun sync. The generalized router currently treats arbitrary boards as two-layer rectangular routing problems, hierarchical child-sheet paths are approximated with the root-sheet UUID, and PCB-only custom fields are preserved rather than deleted even if the schematic field is removed; those are explicit limitations rather than hidden fake support.

## Generation and validation pipeline

```mermaid
flowchart LR
    Spec[Human-approved block spec]
    Blocks[Versioned deterministic block library]
    Compose[Composition engine]
    Project[KiCad schematic + PCB]
    Sync[Schematic/PCB parity]
    ERC[KiCad ERC]
    DRC[KiCad DRC]
    Order[Orderability checks]
    Parts[Parts fit + availability evidence]
    Outputs[BOM/CPL/Gerber package]
    Gate[Human sign-off gate]

    Spec --> Compose
    Blocks --> Compose
    Compose --> Project
    Project --> Sync
    Sync --> ERC
    Sync --> DRC
    ERC --> Order
    DRC --> Order
    Order --> Parts
    Parts --> Outputs
    Outputs --> Gate
```

Generation is deterministic for a fixed spec, block versions, rules, random seeds, and input data. A green pipeline means only that the checks actually run passed; it does not mean the board is manufacturable, electrically correct, or proven on hardware.

### Generated schematic readability

The schematic generator lays out each block as a compact cluster on a 2.54 mm grid and orders blocks left-to-right by signal flow (power input, regulation, MCU, peripherals, headers, mechanical parts). Built-in blocks have hand-conventional local arrangements rather than purely geometric packing: USB-C CC resistors sit between connector and ESD array, regulator input/output capacitors sit on their respective sides, MCU decoupling sits beside the power pins, LEDs are series-wired, and mounting holes form a spaced mechanical cluster.

Connectivity is written electrically rather than as pin-applied labels. Intra-block nets use real wires. Rails use power symbols on short stubs, with explicit `PWR_FLAG` wiring only where a power output requires it. Inter-block signals use one short labelled stub per disconnected block island; labels are never the sole connection at a component pin. Single unused pins receive explicit no-connect markers.

Designs up to 40 physical BOM components are generated on one sheet. Above that threshold PCBai writes a root sheet plus one hierarchical child sheet per block. Non-power interface nets become sheet pins and hierarchical labels; power rails remain global power symbols rather than sheet pins. Project discovery and graph construction can read the unique readable files in such a hierarchy. Instance-aware expansion of a reused child sheet file is still a future parser gap, but generated PCBai hierarchies use one file per block instance.

`pcbai_core.gen.schematic_quality` is the deterministic quality gate. It parses the generated schematic and checks positive wire count per block, zero global labels, symbol visible-body overlap, labels at wire endpoints rather than pins, power pins on power-symbol nets, no-connect correctness, and generated Reference/Value/label text against symbol bodies and other text. The text boxes are conservative geometric approximations, not exact font metrics. KiCad ERC and schematic/PCB parity remain the authoritative electrical checks; the quality gate exists because ERC does not measure readability.

### Generated placement and routing

Placement is deliberately deterministic and inspectable rather than a black-box optimization pass. The placer first reserves mounting holes and edge components, then places centre modules, then scan-packs the remaining parts near electrical anchors derived from `pin_net` connectivity. Same-block and power-pin anchors carry higher weights, so decoupling capacitors are placed by the pins they serve rather than by a static block-local offset list. Scan-packing uses footprint fabrication outlines plus explicit keepout rectangles. For RF modules this preserves the real L-shaped exclusion of body plus antenna keepout; using the whole rectangular courtyard bbox would waste the board, while using only pads under-estimates the module body. If no overlap-free placement exists, generation fails. `size_mm: auto` trial-places deterministic candidate sizes and shrinks only when placement still succeeds; explicit sizes are respected exactly.

Reference designators are planned after component placement with the same conservatism: candidate positions spiral outward around each physical body, must remain inside the outline, and must clear every component body rectangle plus a margin approximating KiCad's silkscreen rule. A reference that cannot fit nearby is hidden rather than emitted as clipped or overlapping silkscreen. This is not exact font metrics; it is a deterministic readability guard verified by KiCad DRC on generated examples.

Generated projects write a KiCad `Power` net class and copy the selected fabrication preset as the board-side `.kicad_dru` file. The built-in tscircuit backend is a fallback and currently emits uniform 0.25 mm copper because mixed post-expanded widths were observed to violate KiCad clearance. Optional external Freerouting remains the quality-oriented backend and receives the KiCad project/board context through Specctra export; PCBai invokes its prioritized item-selection strategy. GND stitching vias are inserted only after routing and are never router endpoints. Gate reports measure the real board copper: via count, segment count, total track length, longest net, number of nets with segments on both copper layers, and KiCad-reported unrouted items.

### Web viewer selection and highlighting

The web app embeds the MIT-licensed KiCanvas browser build as a local static asset; it does not reimplement KiCad rendering. The bundle carries small documented PCBai patches for viewer defects, including KiCad 10 string net identity (ADR 0025). `KiCanvasEmbed` fetches project files through the bearer-authenticated API and inserts them as named `kicanvas-source` children so KiCanvas can detect the real `.kicad_sch`/`.kicad_pcb` document types. Hierarchical schematics are supplied as a file list rather than as one concatenated document.

Selection is intentionally thin and inspectable. KiCanvas owns hit testing inside its canvas and emits `kicanvas:select`; PCBai maps the selected item's `reference` field to the React inspector. In the board viewer the normal disambiguation context menu is disabled because a pad is often both footprint and net: the first hit is treated as the footprint so one click selects a part. Programmatic inspector selection calls KiCanvas `viewer.select(ref)` and uses a ref-backed guard so that echo does not clear the React state. Workspace net selection passes the authoritative net name to KiCanvas `highlight_net()`; KiCad 10 string references and legacy numeric references are matched in the patched viewer. Net/project-wide search results are encoded in the route query (`?ref=` or `?net=`), while the React screen remains authoritative for edit forms. This boundary keeps graphical picking in KiCanvas and journaled mutation state in PCBai.

Viewer fitting is defensive because KiCanvas board and schematic viewers expose different layer behavior. Boards prefer `zoom_to_board` and fall back to the `:Interactive` layer bounding box; schematics use the interactive layer directly. PCBai waits for KiCanvas's viewer load barrier before changing the camera so it does not fit against a zero-sized or uninitialized viewport. If the viewer cannot load, the screen shows a designed unavailable state instead of a misleading substitute render.

## Desktop application shell

Decision date: 2026-12-11. PCBai uses **Electron**, not Tauri 2, for the first downloadable desktop application.

| Criterion | Electron | Tauri 2 | Decision consequence |
|---|---|---|---|
| Renderer consistency | Bundles a known Chromium version on every OS | Uses the OS webview: Chromium/WebView2 where available on Windows, WebKitGTK on Linux, WKWebView on macOS | Electron wins because the board canvas/WebGL/3D rendering bug must be tested against one consistent engine. System-webview variation would make the cyan-canvas and GPU matrix harder to diagnose. |
| Automated UI driving | Chromium/CDP and Playwright/Electron support are mature | tauri-driver/WebdriverIO works but adds a second driver/platform matrix | Electron wins for repeatable desktop E2E flows in CI. |
| Installer size | Larger because Chromium is bundled | Much smaller shell | Tauri wins size, but size is secondary to rendering correctness for a CAD canvas. |
| Python sidecar | Spawns a per-launch localhost PyInstaller sidecar with a random bearer token | Has polished sidecar support, but the same Python packaging matrix remains | Neutral: both need PyInstaller or equivalent validation. |
| KiCad dependency | External `kicad-cli` process discovery, never bundled or linked | Same | Neutral: GPL/process-boundary requirements are identical. |
| Native shell features | Menus, file associations, drag/drop, OS-backed secret encryption, installers, updater hooks are mature | Strong and lighter, but younger plugin/platform surface | Electron is the lower-risk implementation for this codebase and timeline. |
| Auto-update | electron-updater/electron-builder signing hooks are established | Tauri updater is well designed and smaller | Neutral enough; neither is enabled before signing keys exist. |

The shell is deliberately thin: it embeds the existing React build, spawns `pcbai_api` as a localhost sidecar, and does not implement a second editing engine. KiCad files remain the source of truth. The sidecar uses an ephemeral localhost port and per-launch random bearer token. Project files remain in user-chosen locations; no hidden cloud/project copy exists.

Python is packaged per OS with PyInstaller as `pcbai-api`. Shared runtime resources (`rules/`, `packages/router-bridge`) are copied as application resources and exposed through `PCBAI_RESOURCE_ROOT`/`PCBAI_ROUTER_BRIDGE_DIR`. Electron itself is exposed to the sidecar as a Node runtime with `ELECTRON_RUN_AS_NODE=1` for the router bridge, avoiding a separate Node installation requirement. KiCad is **not** bundled: the app detects an installed KiCad 8–10 through the existing `kicad-cli` discovery and explains reduced capability when absent.

Optional LLM/JLC credentials must never be written into KiCad projects. Desktop LLM settings use Electron `safeStorage` (OS-backed Keychain/DPAPI/libsecret encryption where available) and are passed only to the localhost sidecar process. Base URL/model metadata is non-secret application settings; the API key is encrypted at rest and never displayed. A future production keychain-specific implementation may replace `safeStorage` without changing the product contract.

Installers are built by `.github/workflows/desktop-release.yml`: macOS `.dmg` for Intel and Apple Silicon, Windows NSIS `.exe`, Linux AppImage and `.deb`. They are unsigned for now. Signing hooks are intentionally present but disabled (`identity: null` on macOS, no certificate configuration on Windows); guardian-owned OS signing certificates and updater keys remain prerequisites for publishing or auto-update. Draft releases only; the workflow must not publish a public release.

## KiCad integration and IPC detection

PCBai v1 treats KiCad files as the source of truth. It parses/writes the documented S-expression files directly, invokes `kicad-cli` as an external process for ERC/DRC/render/export work, and uses the legacy `pcbnew` Python module only inside a separate helper process for zone refill. The helper is external because KiCad's Python bindings are GPL-licensed; PCBai does not import or link them into package code.

KiCad's newer IPC API is not required for v1 and is not used to mutate boards. `pcbai doctor --json` still reports an honest `kicad_ipc` detection block with three independent facts: whether `kicad-cli --help` advertises `api-server`, whether the official `kicad-python` package's `kipy` module is importable, and whether `KICAD_API_SOCKET` is configured. This is detection only, so `used_by_pcbai` remains `false`. On the 2026-12-09 development machine, KiCad 10.0.8 did not advertise `api-server` and `kipy` was not installed.

References fetched 2026-12-09: [KiCad IPC API for add-on developers](https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/for-addon-developers/) and the [`kicad-python` PyPI project](https://pypi.org/project/kicad-python/). The IPC transport is a Unix socket on macOS/Linux and a named pipe on Windows; the official Python binding module is `kipy`.

## Package boundaries

```mermaid
flowchart TB
    Core[packages/core\nPython 3.10-compatible]
    Cli[packages/cli]
    Mcp[packages/mcp]
    Api[packages/api]
    WebPkg[packages/web\nReact/TypeScript]
    Bridge[packages/router-bridge\nNode TypeScript]
    BlocksDir[blocks/]
    RulesDir[rules/]
    SkillsDir[skills/]

    Cli --> Core
    Mcp --> Core
    Api --> Core
    WebPkg --> Api
    Bridge --> Core
    BlocksDir --> Core
    RulesDir --> Core
    SkillsDir --> AgentHosts[host agent runtimes]
```

- `packages/core` owns parsing, graph construction, mutation commands, validation adapters, parts-provider interfaces, fabrication file generation, and release gating.
- `packages/cli`, `packages/mcp`, and `packages/api` are thin adapters over core use cases.
- `packages/web` is a local UI and never calls live supplier services directly.
- `packages/router-bridge` isolates Node/TypeScript autorouting dependencies behind JSON input/output. Optional GPL-licensed Freerouting is invoked only as an external executable through Specctra DSN/SES files.
- `blocks` and `rules` are versioned data/code inputs with tests and provenance.
- `skills` teach host agents how to use the CLI/MCP interfaces; skills do not bypass the core engine.

## Data model principles

The shared pydantic models in `packages/core/pcbai_core/models.py` are the interchange format for CLI, MCP, API, and web results. Important properties:

- Findings carry severity, rule, message, location, evidence, confidence, and source.
- Parts carry source metadata including provider, fetch time, fixture status, and snapshot date. Fixture rows are deterministic test/demo inputs, never the default user-facing supplier source.
- Commands and journal entries carry actor and timestamp metadata.
- Optional numeric fields remain `None` when unknown; code must not fabricate stock, prices, pin counts, coordinates, or validation results.

## Parts evidence flow

Block defaults are data with provenance, not anonymous constants: each `blocks/*/block.yaml` entry records LCSC, MPN, JLC library type, provider, fetch date, and source URL. The BOM fit layer still uses the project's configured fixture/snapshot/Open API provider and keeps that provider's provenance separate from block-selection evidence.

Rotation corrections are similarly evidence-ranked. Community regex rows in `rules/rotations.csv` are unverified hints; exact rows written by `pcbai rotations verify` name the human verifier and override community rows. Gate reports expose `verified`, `community`, or `none` per polarized line, and only verified lines can remove the web visual-check card.

Package geometry verification is an explicit user-initiated CLI operation (`pcbai parts verify-footprints`). It reads the unofficial keyless EasyEDA component endpoint used by easyeda2kicad, caches responses in the user's cache directory, rate-limits uncached requests, and compares pad count/pitch as review evidence. It is not a hidden dependency of deterministic validation.

## Failure handling

- KiCad subprocess failure is represented as an execution error, not silently converted into passing validation.
- Provider failure leaves availability unknown unless a cached response is explicitly reused and labelled with its original fetch time.
- Router output is tentative until re-imported into KiCad files and validated.
- Fabrication output generation stops at the human gate unless a valid signed gate record exists for the exact artifact hash set.

## Non-goals

- No autonomous purchasing or credential use.
- No claim that ERC/DRC-clean output is a correct product.
- No vendoring or linking of GPL/AGPL tools.
- No hidden network dependency in core deterministic operations.
