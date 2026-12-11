# PCBai CLI

`pcbai` is the Typer command surface over `pcbai-core`. Every leaf command accepts `--json` and emits a structured envelope: `ok: true` with `data`, or `ok: false` with `error.code`, `error.message`, and structured `error.details`. Missing core algorithms are explicit `not_implemented` errors; the CLI does not fabricate output.

Install in editable mode during development:

```bash
python -m pip install -e packages/core -e packages/cli -e packages/mcp -e packages/api
```

## Evidence used in this document

The project outputs below were actually run on 2026-12-09 on a temporary KiCad test project containing two components (`R1`, `C1`), two nets, two placements, KiCad 10.0.8 at `/usr/bin/kicad-cli`, and a small SQLite **fixture** parts database. The `doctor` excerpt and `serve` behavior were re-verified on 2026-12-10. The fixture row uses `https://example.invalid` provenance and must not be interpreted as live supplier data. Long JSON outputs are excerpted; ellipses mark omitted fields, not hidden success.

## Command inventory

| Command | Core-backed behavior in this checkout |
|---|---|
| `pcbai init PATH [--name NAME] [--overwrite]` | Creates blank KiCad project files and `pcbai.yaml`. |
| `pcbai open PATH` | Opens and summarizes an existing project. |
| `pcbai status PATH` | Reports project paths, graph counts, journal length, artifacts, and gate state. |
| `pcbai check PATH [--validators local,parity,review,dfm,erc,drc]` | Runs deterministic local checks plus optional KiCad validators. |
| `pcbai erc PATH` | Runs external `kicad-cli sch erc` and adapts findings. |
| `pcbai drc PATH` | Runs external `kicad-cli pcb drc --schematic-parity` and adapts findings. |
| `pcbai render PATH [--side top|bottom] [--width N] [--output PNG]` | Renders through external `kicad-cli`. |
| `pcbai graph PATH` | Emits the derived design graph. |
| `pcbai parts update --url URL [--sha256 HEX] [--cache-dir DIR] [--force]` | Downloads and verifies a snapshot into the local cache. |
| `pcbai parts search QUERY [--project PATH] [--limit N]` | Searches the configured provider. |
| `pcbai parts get LCSC [--project PATH]` | Gets one provider row or `not_found`. |
| `pcbai parts alternatives PATH --ref REF` | Proposes alternatives; never applies them. |
| `pcbai parts verify-footprints PATH [--refresh]` | Compares project KiCad footprints with cached unofficial EasyEDA package geometry. |
| `pcbai bom fit PATH [--boards N] [--margin X] [--variant NAME] [--no-download-parts]` | Fits BOM lines against provider data, applying component-level KiCad 10 variant overrides when selected. When no supplier DB is configured, the dated snapshot is downloaded on first use unless `--no-download-parts` is passed. |
| `pcbai bom export PATH [--output CSV] [--variant NAME]` | Writes the JLCPCB BOM CSV, applying component-level KiCad 10 variant overrides when selected. |
| `pcbai cpl export PATH [--output CSV]` | Writes the JLCPCB CPL CSV. |
| `pcbai gerbers export PATH [--output-dir DIR]` | Exports Gerber/drill files through `kicad-cli` and writes a flattened/filtered upload zip containing only JLCPCB-relevant copper, mask, silkscreen, edge, paste, and drill files. |
| `pcbai panelize PATH [--rows N] [--cols N] [--output PCB]` | Creates a grid/V-cut panel through external KiKit when installed. |
| `pcbai ibom PATH [--output-dir DIR]` | Creates a self-contained interactive HTML BOM through external InteractiveHtmlBom when installed. |
| `pcbai gate run PATH [--boards N] [--margin X] [--no-download-parts]` | Runs validators/BOM fit and writes `build/pcbai/gate/gate-report.json`. When no supplier DB is configured, the dated snapshot is downloaded on first use unless `--no-download-parts` is passed. |
| `pcbai gate status PATH` | Reads gate state and invalidates stale signoff. |
| `pcbai gate report PATH [--format markdown|html] [--output FILE]` | Exports the gate report as printable Markdown or self-contained browser-printable HTML without using `kicad-cli`. |
| `pcbai gate sign PATH --name NAME` | Applies explicit human signoff only when the gate is ready. |
| `pcbai spec from-text "INTENT"` | Prints the deterministic host-agent prompt template and schema; no LLM is called. |
| `pcbai spec validate SPEC.yaml` | Validates the generation spec and returns structured errors. |
| `pcbai spec expand SPEC.yaml` | Expands blocks into components, nets, and warnings without writing files. |
| `pcbai generate SPEC.yaml --out DIR [--route]` | Generates a real KiCad project as one undoable command batch. |
| `pcbai route PATH [--router auto|tscircuit|freerouting]` | Routes a stored generated spec, writes copper, refills zones, and journals one undoable command. `auto` tries tscircuit first, then external Freerouting when installed. |
| `pcbai pinmap PATH [--mcu-ref REF] [--output-dir DIR]` | Writes `pinmap.json`, `pins.h`, and `BOARD.md`. |
| `pcbai fab-review PATH --message FILE [--output MD]` | Deterministically parses fab feedback, attaches relevant board-DFM evidence, and writes a draft reply. |
| `pcbai library import-lcsc LCSC [--output-dir DIR]` | Runs external `easyeda2kicad` and journals the imported symbol/footprint/model files as one undoable command. |
| `pcbai undo PATH [N]` | Replays up to `N` inverse journal entries; errors when none exist or no inverse exists. |
| `pcbai journal PATH` | Reads `.pcbai/journal.jsonl`. |
| `pcbai diff REV PATH` | Compares components, KiCad-exported schematic netlists, PCB connectivity, and placements between a git revision and the worktree. |
| `pcbai release PATH [--version NAME] --signoff NAME` | Packages existing signed gate artifacts; refuses unsigned/missing gates. |
| `pcbai release RELEASE_DIR_OR_ZIP --check` | Validates the exact JLCPCB upload trio: root-level filtered Gerber/drill zip, `BOM.csv`, and `CPL.csv`. |
| `pcbai events add ordered\|received\|powered\|working\|dfm_preview_checked PATH --note TEXT` | Appends an explicit human-recorded project event to `pcbai.yaml` and the project README. Hardware types are the only supported source of real-world hardware status claims; `dfm_preview_checked` records only a human-observed fab preview result. |
| `pcbai rotations verify FOOTPRINT --deg N --by NAME [--rules CSV]` | Records a named human-verified exact rotation correction. |
| `pcbai doctor` | Reports community edition, feature registry, Python, KiCad, git, node, snapshot provenance/age, JLC Open API key configuration, provider environment, and versions. |
| `pcbai mcp serve` | Starts the MCP stdio server; with `--json`, prints launch metadata without blocking. |
| `pcbai mcp doctor [--server-command CMD]` | Starts the MCP stdio server, lists registered tools, and performs the read-only `project_status` call. |
| `pcbai serve [--host H] [--port P]` | Starts the local FastAPI server; with `--json`, prints launch metadata without blocking. |


## Spec prompt template

Actual command:

```bash
pcbai spec from-text "ESP32-S3 USB-C breakout with two headers" --json
```

Actual output excerpt:

```json
{
  "data": {
    "note": "PCBai does not call an LLM; paste the host agent's YAML into spec validate or the web project form.",
    "prompt": "You are filling a PCBai generation spec. Return only YAML, with no Markdown fence and no explanation. ..."
  },
  "ok": true
}
```

The prompt contains the current `spec_version`, valid block types, power inputs, rail sources, and connection shape. PCBai only validates/expands the YAML after the host agent supplies it.

## KiCad 10 design variants in BOMs

`bom fit` and `bom export` accept `--variant NAME`. PCBai reads per-component variant data from the schematic `(instances ... (variant ...))` form introduced for KiCad 10: `dnp`, `in_bom`, `in_pos_files`, and field overrides. `Value`, `Footprint`, and custom fields such as `LCSC` are applied before BOM grouping and supplier fitting. If the variant name is absent, PCBai uses the base component unchanged rather than inventing an error or a partial override.

Current limitation: sheet-level variants, `symbol_override`, pin-map overrides, and exclude-from-simulation are parsed nowhere else and do not affect BOM output. This is read-only support; PCBai does not edit variant data. Format behavior was checked against the KiCad 10.0 design-variant manual and KiCad writer source on 2026-12-09.

## Project and inspection commands

Actual command:

```bash
pcbai status /tmp/pcbai-evidence/demo --json
```

Actual output excerpt:

```json
{
  "data": {
    "artifacts": [],
    "components": 2,
    "gate": {
      "status": "missing"
    },
    "journal_entries": 0,
    "kicad_version": 20250114,
    "name": "demo",
    "nets": 2,
    "path": "/tmp/pcbai-evidence/demo",
    "placements": 2
  },
  "ok": true
}
```

`open` returns the project paths and parsed `pcbai.yaml`; `graph` returns complete component, pin, net, and placement models. `check` defaults to `local,parity,review` and does not require KiCad unless `erc` or `drc` is explicitly included in `--validators`.

Actual `check` excerpt from the test project:

```json
{
  "data": {
    "summary": {
      "errors": 0,
      "infos": 0,
      "warnings": 1
    },
    "validators": ["local", "parity", "review"]
  },
  "ok": true
}
```

The warning was real and useful: `C1 (100nF) has no LCSC part number`.

## Doctor

Actual command:

```bash
pcbai doctor --json
```

Actual output excerpt:

```json
{
  "data": {
    "edition": "community",
    "features": [],
    "git": {
      "ok": true,
      "path": "/usr/bin/git",
      "version": "git version 2.56.1"
    },
    "kicad_cli": {
      "ok": true,
      "path": "/usr/bin/kicad-cli",
      "version": "10.0.8"
    },
    "node": {
      "ok": false,
      "path": null,
      "version": null
    },
    "parts_provider": {
      "ok": true,
      "provider": "snapshot-sqlite"
    },
    "parts_snapshot": {
      "configured": true,
      "snapshot_date": "2026-12-10",
      "stale": false
    },
    "python": {
      "ok": true,
      "version": "3.10.12"
    }
  },
  "ok": true
}
```

`doctor` reports facts; it does not fail merely because optional node or a global parts provider is absent.

## KiCad-backed commands

These commands invoke `kicad-cli` as an external process. Set `PCBAI_KICAD_CLI` if KiCad 10 is not on `PATH`.

```bash
pcbai erc /tmp/pcbai-evidence/demo --json
pcbai drc /tmp/pcbai-evidence/demo --json
pcbai render /tmp/pcbai-evidence/demo --side top --json
pcbai gerbers export /tmp/pcbai-evidence/demo --json
```

The test project's ERC output contained real warnings, including:

```json
{
  "message": "The current configuration does not include the footprint library 'Resistor_SMD'",
  "rule": "footprint_link_issues",
  "severity": "warning",
  "source": "kicad_erc"
}
```

Actual render output:

```json
{
  "data": {
    "exit_code": 0,
    "render": "/tmp/pcbai-evidence/demo/build/pcbai/renders/demo-top.png",
    "side": "top"
  },
  "ok": true
}
```

Actual Gerber export output excerpt:

```json
{
  "data": {
    "files": [
      "/tmp/pcbai-evidence/demo/build/pcbai/order/demo-gerbers.zip",
      "/tmp/pcbai-evidence/demo/build/pcbai/order/drill/demo.drl",
      "/tmp/pcbai-evidence/demo/build/pcbai/order/gerbers/demo-B_Cu.gbl",
      "/tmp/pcbai-evidence/demo/build/pcbai/order/gerbers/demo-Edge_Cuts.gm1",
      "/tmp/pcbai-evidence/demo/build/pcbai/order/gerbers/demo-F_Cu.gtl"
    ],
    "zip": "/tmp/pcbai-evidence/demo/build/pcbai/order/demo-gerbers.zip"
  },
  "ok": true
}
```

## Schematic-to-PCB synchronization

```bash
pcbai sync /path/to/project --json
pcbai sync /path/to/project --no-route --json
```

`sync` reads KiCad's exported schematic netlist, applies those net assignments to existing PCB pads, inserts schematic footprints that are missing from the PCB, and replaces footprints whose schematic footprint assignment changed while preserving the old footprint's side, rotation, and approximate physical center. New footprints are placed at deterministic positions near the board outline. Sync-only mode treats existing footprints, tracks, and vias as obstacles; routed mode prefers those free positions but may use space occupied only by copper that a successful whole-board route will replace; if routing fails, synchronization is rolled back so retained copper cannot short against new pads and the command reports an error rather than being journaled as a successful sync. Anonymous KiCad `Net-(...)` names reuse meaningful existing board net names when connectivity matches; explicit schematic net names are authoritative. Conservative whole-net renames update existing copper, while split or merged nets are left for KiCad DRC/user review rather than rewritten into a possible short.

With default `--route`, sync first checks that the selected autorouter can run, then replaces existing segments/vias only after a successful whole-board route and refills zones. This is not incremental routing; manual copper is not preserved. With `--no-route`, only connectivity/footprint synchronization is written and existing copper is left untouched. If KiCad saves the board externally while sync or routing is in progress, sync fails rather than overwriting that external save; a save already included in the synchronized input is preserved by rollback/undo. The command is journaled with the complete pre-sync PCB bytes; `pcbai undo` restores the prior PCB when the post-sync board is unchanged and refuses rather than erasing later unjournaled KiCad edits. PCB-only custom fields are preserved rather than deleted when a schematic field is removed.

## Parts provider commands

The default supplier source is the dated public Bouni/z2amiller `current-parts` snapshot. When a project has no `parts.database` configured and no global provider environment override exists, the first CLI `bom fit` or `gate run` downloads that snapshot automatically. Pass `--no-download-parts` to refuse the network download and get an explicit error instead. `PCBAI_PARTS_SNAPSHOT` or `PCBAI_PARTS_FIXTURE` select global provider databases explicitly; the fixture provider is for tests/demos only and remains labelled fixture data. With `--project`, `parts.provider` and `parts.database` in `pcbai.yaml` override the default.

`pcbai parts update` downloads the moving snapshot chunks over HTTPS, reassembles the split zip, extracts it, opens the SQLite database, validates variant-specific row counts, records byte size, records the sha256 of the exact downloaded bytes, and preserves the upstream chunk `Last-Modified` timestamp as the snapshot publish date when available. The upstream publisher does not provide a stable checksum for the moving snapshot, so PCBai cannot verify against a future upstream hash unless the caller pins one with `--sha256`; the row-count/SQLite/zip checks are integrity checks, not proof of supplier correctness. Use `pcbai parts update --force` as the one-command refresh. Snapshot data older than 7 days adds an `orderability_stale_snapshot` warning; the local web order gate shows the same state with a **Refresh parts snapshot** button. Snapshot prices and stock are never live.

On 2026-12-10 the real download in this environment produced 834,178 rows, 2fbc5555fdeb684d99009a1f796c5937cb7d6f871b2e999aa5775c98036996e5 as the downloaded sha256, and publish date 2026-12-10. Sizes and hashes change whenever upstream republishes.

The JLC Open API client remains optional and credential-gated. A user can apply for free developer access at `https://api.jlcpcb.com`, then set `JLCPCB_APP_ID`, `JLCPCB_ACCESS_KEY`, and `JLCPCB_SECRET_KEY` (or the `JLC_OPEN_*` equivalents) without committing them. Keys alone do not replace the dated snapshot default; configure `parts.provider: jlc-open-api` in `pcbai.yaml` to use live Open API rows for `parts get`, BOM fitting, and gate evaluation. `pcbai doctor` reports which key pieces are configured but never contacts JLCPCB and never claims live access was tested. Parser tests use a labelled synthetic successful-response shape plus a small recorded real permission-denied response; successful supplier responses are not redistributed in the repository. An optional pytest performs one real `C25804` detail lookup only when the three `JLCPCB_*` variables are present. No credentials were available in this repository validation, so live price/stock/currency behavior remains unverified here.

Snapshot download support is real but network-dependent. A local `file://` smoke input was used:

```bash
pcbai parts update \
  --url file:///tmp/pcbai-evidence/parts.sqlite \
  --cache-dir /tmp/pcbai-evidence/cache \
  --json
```

Actual output:

```json
{
  "data": {
    "cache_dir": "/tmp/pcbai-evidence/cache",
    "sha256": "e4cf74855d08fc9c824da5dcec6fc5ffd0450c6b4a2a710c54c9fb8bc2c6e145",
    "snapshot": "/tmp/pcbai-evidence/cache/125a83047d85aa71/parts_snapshot.sqlite",
    "url": "file:///tmp/pcbai-evidence/parts.sqlite"
  },
  "ok": true
}
```

Actual search command and output excerpt:

```bash
pcbai parts search 10k --project /tmp/pcbai-evidence/demo --json
```

```json
{
  "data": {
    "provider": "fixture-sqlite",
    "query": "10k",
    "results": [
      {
        "lcsc": "C25804",
        "library_type": "Basic",
        "mpn": "RC0603FR-0710KL",
        "package": "0603",
        "source": {
          "fixture": true,
          "provider": "fixture-sqlite",
          "url": "https://example.invalid/provenance"
        },
        "stock": 123
      }
    ]
  },
  "ok": true
}
```

`parts get C25804 --project ...` returns the same row or a structured `not_found`. `parts alternatives` requires `--ref` and a component present in the orderable BOM. This command was also run for `R1`; with only one compatible fixture row available it returned that same `C25804` row with `package_match: true`, `pin_count_match: true`, and fixture provenance. It did not apply anything.

## EasyEDA package geometry verification

`pcbai parts verify-footprints PATH` compares each unique fitted LCSC/footprint pair in the project with the package PAD geometry returned by the same keyless endpoint used by easyeda2kicad:

```text
https://easyeda.com/api/products/{lcsc}/components
```

This endpoint is unofficial and unauthenticated. PCBai rate-limits uncached requests to one per second, stores JSON responses under `~/.cache/pcbai/easyeda/`, and reuses them for 30 days unless `--refresh` is passed. Package CAD data is from the JLCEDA/EasyEDA Official Library; use requires prominent attribution to <https://lceda.cn/> and <https://easyeda.com>. The check reports evidence rather than silently rewriting footprints.

Actual ESP32 example command on 2026-12-10:

```bash
pcbai parts verify-footprints examples/esp32s3-usbc-breakout --json
```

Summary after the uncached responses were cached:

```json
{"match": 17, "mismatch": 1, "review": 0, "total": 18, "unavailable": 0}
```

The one mismatch is intentional evidence, not hidden: `C99271` / `SW_Push_1P1T_NO_CK_KMR2` has two unique electrical numbers and four physical terminals in the KiCad footprint, while EasyEDA models five unique pads. USB-C combined pin names, duplicated ESP32 thermal pads, and passive pitch variation are why the result is a human-review signal rather than automatic proof.

## Rotation corrections

`rules/rotations.csv` contains Apache-2.0 Fabrication-Toolkit community regex rows with `Source` and `Verified` columns. Community rows are hints only and never remove the visual pin-1 card. Exact human-verified rules override broader community rows. Actual command:

```bash
pcbai rotations verify SOT-223-3_TabPin2 --deg 180 --by "Test Human" --rules /tmp/test-rot.csv --json
```

Actual output excerpt:

```json
{
  "data": {
    "footprint": "SOT-223-3_TabPin2",
    "rotation": 180.0,
    "verified": true,
    "verified_by": "Test Human"
  },
  "ok": true
}
```

The command appends an exact footprint regex with the verifier name and UTC timestamp. matthewlai/JLCKicadTools' GPL-3.0 CSV is deliberately not copied into this MIT repository; see ADR 0013.

## BOM and CPL

Actual command:

```bash
pcbai bom fit /tmp/pcbai-evidence/demo --json
```

Actual output excerpt:

```json
{
  "data": {
    "boards": 1,
    "lines": [
      {
        "designators": ["C1"],
        "fit": {
          "notes": ["no supplier part found"],
          "status": "unfitted"
        },
        "lcsc": null,
        "qty": 1,
        "value": "100nF"
      },
      {
        "designators": ["R1"],
        "fit": {
          "package_match": true,
          "pin_count_match": true,
          "status": "fitted"
        },
        "lcsc": "C25804",
        "qty": 1,
        "value": "10k"
      }
    ],
    "margin": 0.2,
    "provider": "fixture-sqlite"
  },
  "ok": true
}
```

`bom export` wrote this actual CSV:

```csv
Comment,Designator,Footprint,LCSC Part #
100nF,C1,Capacitor_SMD:C_0603_1608Metric,
10k,R1,Resistor_SMD:R_0603_1608Metric,C25804
```

`cpl export` wrote this actual CSV:

```csv
Designator,Mid X,Mid Y,Layer,Rotation
C1,20.000,20.000,Bottom,0
R1,10.000,10.000,Top,90
```

These are file-format outputs, not evidence that JLCPCB accepted them.

## Gate, signoff, and release

Actual command:

```bash
pcbai gate run /tmp/pcbai-evidence/demo --json
```

The test project was correctly **blocked**: KiCad DRC reported unconnected pads and the BOM had an unfitted `C1`. Actual `gate status` after the run:

```json
{
  "data": {
    "invalidated_by": "report or artifacts changed",
    "report": "/tmp/pcbai-evidence/demo/build/pcbai/gate/gate-report.json",
    "signed_off": false,
    "status": "blocked"
  },
  "ok": true
}
```

Because it was blocked, `gate sign` correctly could not succeed on this project. On a ready project, signoff is explicit:

```bash
pcbai gate sign <project> --name "Human Name" --json
```

Agents must not run this for a user without explicit confirmation.

`release` does not create a sham release. Omitting the accountable human produces `signoff_required`. An actual blocked-gate attempt with a name was:

```bash
pcbai release /tmp/pcbai-evidence/demo --signoff "Doc Human" --json
```

```json
{
  "error": {
    "code": "invalid_state",
    "details": {
      "invalidated_by": "report or artifacts changed",
      "report": "/tmp/pcbai-evidence/demo/build/pcbai/gate/gate-report.json",
      "signed_off": false,
      "status": "blocked"
    },
    "message": "Gate is not signed off; run pcbai gate sign first."
  },
  "ok": false
}
```

Release additionally requires existing signed gate artifacts.

## Human-recorded project events

A validation-only temporary project was used; no upload, payment, order, or hardware event occurred. Actual command:

```bash
pcbai events add dfm_preview_checked /tmp/pcbai-event-evidence --note "validation copy only; no upload, payment, or order" --json
```

Actual output:

```json
{
  "data": {
    "event": {
      "at": "2026-12-10T22:16:22+00:00",
      "note": "validation copy only; no upload, payment, or order",
      "recorded_by": "human",
      "type": "dfm_preview_checked"
    },
    "pcbai_yaml": "/tmp/pcbai-event-evidence/pcbai.yaml",
    "readme": "/tmp/pcbai-event-evidence/README.md"
  },
  "ok": true
}
```

Use `ordered`, `received`, `powered`, or `working` only after the corresponding physical/commercial event has actually happened. `dfm_preview_checked` records a human's observed fab-preview outcome only and never implies ordering or hardware evidence.

## Pinmap and fabrication review

Actual command:

```bash
pcbai pinmap /tmp/pcbai-evidence/demo --json
```

```json
{
  "data": {
    "board_md": "/tmp/pcbai-evidence/demo/build/pcbai/firmware/BOARD.md",
    "pinmap": "/tmp/pcbai-evidence/demo/build/pcbai/firmware/pinmap.json",
    "pins_h": "/tmp/pcbai-evidence/demo/build/pcbai/firmware/pins.h",
    "rows": []
  },
  "ok": true
}
```

The empty `rows` are truthful: the test project has no `U1` MCU pins. Use `--mcu-ref` for a different reference.

For a message file containing `R1 annular ring is too small.`, actual command:

```bash
pcbai fab-review /tmp/pcbai-evidence/demo --message /tmp/pcbai-evidence/demo/fab-message.txt --json
```

returned one error finding for `R1` with rule evidence `annular-ring` and wrote `build/pcbai/fab-review/draft-reply.md`. The reply text explicitly says a human must review it before sending. Parser regression coverage uses short attributed public JLCPCB review/rejection quotations in `tests/fixtures/fab-review/real-public-cases.json`; those quotations are test fixtures only, not fab rules or supplier data. When the project board is available, relevant deterministic board-DFM observations are attached as advisory evidence, never as proof that the fab message is correct.

## End-to-end smoke

`scripts/smoke.sh` is the supported local/CI end-to-end smoke path. It uses a gallery spec to generate a fresh project, requires `node` and `kicad-cli` to be present, then runs schematic/layout/parity/DFM/ERC/DRC/local checks, BOM fit, gate evaluation, and release upload validation. It exits nonzero if any step reports errors, unfitted lines, blocking findings, or an invalid release package.

Validated on 2026-12-10:

```bash
PATH=/home/ubuntu/.local/node/bin:$PATH bash scripts/smoke.sh
```

Actual output:

```text
smoke workspace: /tmp/pcbai-smoke.6KqZJJ
generate: ok
check: 0 errors
bom fit: 7 fitted lines
gate: ready_for_signoff
release check: ok
smoke: ok
```

The generated workspace is temporary. The smoke result is software/file validation only, not fab acceptance or hardware evidence.

## Error shape

Generation, routing, spec expansion, and LCSC library import are implemented. Missing inputs or unavailable external tools still return the structured error envelope rather than partial success. In the tested cases of routing a project without its stored generation spec and importing the invalid LCSC identifier `not-a-part`, the CLI exited nonzero and no result was fabricated.

## Server commands

`pcbai mcp serve --json` does not start a blocking server; it verifies/describes the launch surface:

```json
{
  "data": {
    "command": "pcbai mcp serve",
    "note": "omit --json to start the blocking server",
    "transport": "stdio"
  },
  "ok": true
}
```

`pcbai mcp doctor --json` is the host troubleshooting command: it starts the real stdio server as a subprocess, initializes an official-SDK client session, lists tool names, and performs one read-only `project_status` call. It reports structured failure when startup, initialization, tool listing, or the read-only call cannot complete. For `pcbai mcp serve`, omit `--json` to run the stdio server. `pcbai serve` starts the FastAPI server on localhost. When `packages/web/dist/index.html` exists it prints one local `/app/` URL with the token embedded and serves the web shell from the same server; otherwise it prints the API token and the web-build instruction. `pcbai serve --json` only reports the host/port launch metadata.
