# PCBai MCP server and tools

`pcbai-mcp` is a stdio MCP server implemented with the official Python MCP SDK. It keeps one open project per server process. Tools return structured JSON content in a consistent envelope:

```json
{
  "ok": true,
  "data": {},
  "error": null
}
```

Failures use `ok: false`, structured `error.code/message/details`, and `isError=true` at the MCP layer. Tools either perform the documented deterministic/external-process work or return an explicit structured failure; the server does not invent results.

## Evidence used in this document

The example outputs below were actually produced on 2026-12-09 by instantiating `create_server()`, by running the documented CLI commands, or by running the pytest suites cited in `docs/progress.md`. Project/BOM examples used a small SQLite **fixture** parts database with `example.invalid` provenance. Fixture values are not live stock or pricing. Long outputs are excerpts.

## Starting and registering the server

```bash
python -m pip install -e packages/core -e packages/mcp
pcbai-mcp
```

Autorouting and zone refill are external-tool dependent. The router bridge and block catalog currently resolve inside the source checkout, so use the documented editable installs rather than a non-editable wheel install. Install the optional router bridge with `cd packages/router-bridge && npm install && node test/selftest.js`, or set `PCBAI_FREEROUTING` to a Freerouting executable. Zone refill uses KiCad's `pcbnew` Python module; when using a venv on Linux, create it with system site packages enabled or otherwise make KiCad's Python modules importable. Without one autorouter, `generate(route=true)` still writes the unrouted project honestly and `route_run` returns a journaled result whose nested `ok` is false rather than pretending routing succeeded.

Equivalent through the CLI:

```bash
pcbai mcp serve
```

### Claude Code

```bash
claude mcp add pcbai -- pcbai-mcp
```

### Cursor

Cursor-compatible MCP JSON shape:

```json
{
  "mcpServers": {
    "pcbai": {
      "command": "pcbai-mcp",
      "args": []
    }
  }
}
```

### Codex and other stdio hosts

Use command `pcbai-mcp` with no arguments and stdio transport. For hosts using a Codex-style TOML shape, the equivalent is:

```toml
[mcp_servers.pcbai]
command = "pcbai-mcp"
args = []
```

Devin sessions do not use a repository-local MCP client configuration file. For Devin agents, include the command in environment/instructions when MCP registration is available; otherwise use the documented `pcbai` CLI plus `AGENTS.md`. Do not represent that as a tested Devin MCP integration.

## Tool inventory in this checkout

The exact inventory returned by the running server on 2026-12-09 was:

```json
[
  "bom_export",
  "bom_fit",
  "check_run",
  "commands_apply",
  "component_get",
  "cpl_export",
  "design_graph",
  "drc_run",
  "erc_run",
  "fab_review",
  "gate_run",
  "gate_sign",
  "gate_status",
  "generate",
  "gerbers_export",
  "library_import_lcsc",
  "net_get",
  "parts_alternatives",
  "parts_get",
  "parts_search",
  "pinmap_export",
  "journal_read",
  "plan_read",
  "plan_update",
  "project_open",
  "project_status",
  "render",
  "refill_zones",
  "route_run",
  "spec_expand",
  "spec_blocks",
  "spec_validate",
  "undo"
]
```

| Tool | Input | Behavior in this checkout |
|---|---|---|
| `project_open` | `path` | Opens project and stores it in server process state. |
| `project_status` | none | Project paths plus component/net/placement counts and gate-file state. |
| `design_graph` | none | Complete derived graph; not paginated in v1. |
| `component_get` | `ref` | Component or `not_found`. |
| `net_get` | `name` | Net with pins/positions or `not_found`. |
| `render` | optional `target` (`sch`, `pcb_top`, `pcb_bottom`, `pcb_3d`), `width`, `output` | Runs `kicad-cli` schematic/board renders. `crop` is declared but currently returns `not_implemented`; omit it. |
| `check_run` | none | Runs deterministic parity/review/local checks and records findings. |
| `erc_run` | none | Runs external KiCad ERC and adapts findings. |
| `drc_run` | optional `schematic_parity` | Runs external KiCad DRC and adapts findings. |
| `commands_apply` | `commands`, optional `actor`, `git_commit` | Applies journaled invertible commands. Registered mutation types include component field/value/footprint/DNP/LCSC edits, add/remove component, wire/label, footprint move/rotate/flip, outline, zones, tracks, vias, zone refill, automatic routing, LCSC library import, and whole-project generation. |
| `refill_zones` | optional `actor` | Refills copper zones through KiCad as one journaled undoable command; use this after manual `add_track`/`add_via` edits instead of `route_run`, which strips and reroutes copper. |
| `pcb_sync` | optional `route`, `router`, `actor` | Synchronizes KiCad's exported schematic netlist into the PCB, inserts missing footprints at collision-free positions, and optionally replaces copper with a fresh whole-board autoroute; journals one undoable `sync_pcb` command. |
| `journal_read` | optional `limit`, `actor`, `include_inverse` | Reads journaled project mutations without changing them. Inverse snapshots are summarized by default; pass `include_inverse=true` only when the full inverse payload is needed. |
| `undo` | optional `actor` | Undoes newest successful invertible command. |
| `parts_search` | `query`, optional `limit` | Searches project-configured fixture/snapshot/JLC provider. |
| `parts_get` | `lcsc`, optional `live` | Gets exact part or `not_found`; `live=true` uses the credential-gated JLC Open API client. |
| `parts_alternatives` | `ref`, optional `limit` | Scores fitted alternatives; never applies them. |
| `bom_fit` | optional `download_parts` (default true) | Groups BOM and scores supplier fit; may download the dated public snapshot on first use when no DB is configured. |
| `bom_export` | optional `output`, `max_refs_per_row` | Writes JLCPCB BOM CSV. |
| `cpl_export` | optional `output`, `rotation_corrections` | Writes JLCPCB CPL CSV. |
| `gerbers_export` | optional `output_dir` | Runs KiCad Gerber/drill export and zip. |
| `gate_run` | optional `boards`, `margin`, `download_parts` (default true) | Runs supported validators, fits the BOM, and writes the gate report; may download the dated public snapshot on first use when no DB is configured. |
| `gate_status` | optional `report_path` | Reads report and signoff validity. |
| `gate_sign` | `actor`, `name`, optional `report_path` | Requires exact `actor: "human"` and non-empty name; agents are forbidden. |
| `spec_validate` | optional `spec`/`spec_file` | Validates the generation spec and returns `{ok, errors[]}`. |
| `spec_expand` | optional `spec`/`spec_file` | Dry-run expansion to `{components, nets, power_nets, parts_fit, warnings}`. When the spec or environment configures a parts provider, `parts_fit` contains proposed-only supplier-fit rows; when no provider is available it stays empty with a warning rather than inventing data. |
| `spec_blocks` | none | Lists tested generation block types with descriptions, params, ports, layout hints, and rationale so agents do not need to inspect `blocks/*/block.yaml` internals. |
| `generate` | optional `spec`/`spec_file`, `out_dir`, `route`, `overwrite` | Generates a real KiCad project as one undoable `generate_project` journal command; `overwrite=true` replaces existing design files. |
| `route_run` | optional `router` (`auto`, `tscircuit`, `freerouting`) | Runs the autorouter on a generated project, replacing existing copper before writing tracks/vias and refilling zones; journals one undoable `route_net` command. `auto` tries tscircuit first and then external Freerouting when present. |
| `pinmap_export` | optional `output_dir`, `mcu_ref` | Writes `pinmap.json`, `pins.h`, `BOARD.md`. |
| `fab_review` | `text` or `path`, optional `output` | Deterministic fab-message findings plus human-review draft. |
| `library_import_lcsc` | `lcsc`, optional `output_dir`, `overwrite` | Runs external `easyeda2kicad` as a separate executable and journals one undoable `import_lcsc_library` command. |
| `plan_read` | none | Reads the single agent-coordination plan `.pcbai/PLAN.md`. |
| `plan_update` | `section`, `content`, optional `actor`, `append` | Updates `.pcbai/PLAN.md`; non-manager actors are append-only. |

## Session workflow

Call `project_open` first. Other project tools return `no_project` otherwise. Example actual `project_open` output excerpt:

```json
{
  "data": {
    "kicad_version": 20250114,
    "name": "demo",
    "path": "/tmp/pcbai-evidence/demo",
    "pcb": "/tmp/pcbai-evidence/demo/demo.kicad_pcb",
    "schematic": "/tmp/pcbai-evidence/demo/demo.kicad_sch"
  },
  "error": null,
  "ok": true
}
```

Actual `project_status` output excerpt:

```json
{
  "data": {
    "components": 2,
    "gate_report": null,
    "gate_status": null,
    "nets": 2,
    "placements": 2
  },
  "error": null,
  "ok": true
}
```

## Design facts

Actual `component_get` call:

```json
{
  "name": "component_get",
  "arguments": {"ref": "R1"}
}
```

Actual output:

```json
{
  "data": {
    "dnp": false,
    "fields": {
      "LCSC": "C25804"
    },
    "footprint": "Resistor_SMD:R_0603_1608Metric",
    "in_bom": true,
    "in_pos": true,
    "lib_id": "Device:R",
    "ref": "R1",
    "value": "10k"
  },
  "error": null,
  "ok": true
}
```

Actual `net_get` output for `GND` showed two real pad positions:

```json
{
  "data": {
    "name": "GND",
    "pins": [
      {
        "component_ref": "R1",
        "layer": "F.Cu",
        "number": "1",
        "position_mm": [10.0, 10.8]
      },
      {
        "component_ref": "C1",
        "layer": "B.Cu",
        "number": "1",
        "position_mm": [19.2, 20.0]
      }
    ]
  },
  "error": null,
  "ok": true
}
```

## Checks and parts

Actual `check_run` output excerpt:

```json
{
  "data": {
    "summary": {
      "errors": 0,
      "infos": 0,
      "warnings": 1
    }
  },
  "error": null,
  "ok": true
}
```

The warning was `C1 (100nF) has no LCSC part number`; it was not suppressed.

Actual `parts_get` output excerpt:

```json
{
  "data": {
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
  },
  "error": null,
  "ok": true
}
```

Actual `bom_fit` summary facts: two lines total, one unfitted (`C1` without LCSC), and `R1` fitted to the fixture row. Do not quote the fixture price or stock as live supplier state.

## Mutation and undo

`commands_apply` accepts objects shaped as:

```json
{
  "commands": [
    {
      "type": "set_symbol_property",
      "params": {"ref": "R1", "key": "LCSC", "value": "C99999"}
    }
  ],
  "actor": "agent:example"
}
```

In this checkout, component field/value/footprint/DNP/LCSC edits, add/remove component, wire/label, footprint move/rotate/flip, outline, zone, track, via, generated-project routing, and LCSC library import commands are implemented with inverses. Unsupported or malformed command types still fail explicitly rather than being simulated.

Successful commands are appended to `.pcbai/journal.jsonl` with inverse data. `undo` replays the newest inverse and appends an undo journal entry rather than rewriting history.


### Generated projects versus incremental edits

`commands_apply`/`add_component` adds the schematic symbol; follow it with `sync_pcb`/`pcb_sync` to insert the missing footprint and apply KiCad's exported schematic netlist to PCB pads. With `route=true` (the default), synchronization strips existing segments/vias and autoroutes the whole board from current embedded footprint geometry, then refills zones. This keeps schematic and PCB connectivity in sync but is not incremental copper preservation. For a project generated from a stored spec, whole-block changes should still edit the spec input, validate/expand it, and call `generate` again with `overwrite=true`. For small manual copper work, use footprint/track/via commands and then `refill_zones`; do not call `route_run` merely to refill zones because routing replaces existing copper.

## Fabrication outputs and gate

`bom_export`, `cpl_export`, and `gerbers_export` write real files. `gate_run` runs ERC, DRC, parity, DFM, and BOM fitting, evaluates blockers, and writes `build/pcbai/gate/gate-report.json`.

`gate_sign` is intentionally restricted:

- `actor` must be exactly `"human"`;
- `name` must be non-empty;
- the gate report must already be `ready_for_signoff`.

Agent callers must not invoke it merely because a workflow reached the end; they need explicit current-user confirmation and must identify the accountable human.

## Pinmap and fabrication review

Actual `pinmap_export` output:

```json
{
  "data": {
    "files": {
      "board_md": "/tmp/pcbai-evidence/demo/build/pcbai/mcp-firmware/BOARD.md",
      "pinmap": "/tmp/pcbai-evidence/demo/build/pcbai/mcp-firmware/pinmap.json",
      "pins_h": "/tmp/pcbai-evidence/demo/build/pcbai/mcp-firmware/pins.h"
    }
  },
  "error": null,
  "ok": true
}
```

The demo has no `U1`, so the files contain no MCU rows; that is honest output rather than a guessed pin map.

Actual `fab_review` call:

```json
{
  "name": "fab_review",
  "arguments": {"text": "The annular ring near R1 is too small."}
}
```

Actual output excerpt:

```json
{
  "data": {
    "draft_reply": "Thank you for the fabrication review. We are checking the following points against the PCB files:\n\n1. The annular ring near R1 is too small. for R1. Check drill-to-copper annular ring against the quoted process.\n\nWe will reply with either corrected files or measurements and a decision. This draft must be reviewed by a human before sending.",
    "findings": [
      {
        "message": "The annular ring near R1 is too small.",
        "proposed_action": "Check drill-to-copper annular ring against the quoted process.",
        "ref": "R1",
        "severity": "error"
      }
    ]
  },
  "error": null,
  "ok": true
}
```

## Generation, routing, and library-import evidence

Actual `spec_validate` output for `examples/fast-test/spec.yaml` on 2026-12-09:

```json
{
  "ok": true,
  "data": {"ok": true, "errors": [], "spec_version": 1, "blocks": 3},
  "error": null
}
```

Actual `spec_expand` output excerpt for the same spec (7 fit rows total; one row shown):

```json
{
  "ok": true,
  "data": {
    "components": [
      {"ref": "J1", "value": "USB_C_Receptacle", "footprint": "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", "lcsc": "C5184243", "block": "usb"}
    ],
    "nets": {"usb_D+": [["J1", "A6"], ["J1", "B6"], ["U1", "1"]]},
    "power_nets": ["+3V3", "+5V", "GND"],
    "parts_fit": [
      {"refs": ["C1", "C2"], "lcsc": "C19702", "fit": {"status": "fitted"}, "proposed_only": true}
    ],
    "warnings": []
  },
  "error": null
}
```

Actual `generate` no-route output excerpt for the same spec:

```json
{
  "ok": true,
  "data": {
    "project": "/tmp/pcbai-mcp-docgen",
    "files": ["fast-test.kicad_sch", "fast-test.kicad_pcb", "fast-test.kicad_pro", "pcbai.kicad_sym", "pcbai.pretty", "sym-lib-table", "fp-lib-table"],
    "warnings": ["copper zones refilled"],
    "findings": [],
    "unrouted_nets": ["+3V3", "+5V", "GND", "led_led_a", "usb_CC1", "usb_CC2", "usb_D+", "usb_D-"],
    "router": null,
    "journal_entry": {"command": {"type": "generate_project"}, "result": "ok"}
  },
  "error": null
}
```

Actual CLI `pcbai route PATH --router auto` output excerpt on the routed ESP32-S3 example (the MCP tool returns the same command result shape with actor `agent:mcp`):

```json
{
  "ok": true,
  "router": "tscircuit",
  "segments_and_vias": 1927,
  "unrouted_nets": [],
  "zones_refilled": true,
  "messages": ["all nets routed in 185919 solver steps", "copper zones refilled", "router wrote 1927 trace segments/vias"]
}
```

Actual CLI `pcbai route PATH --router freerouting --json` output excerpt on a freshly generated unrouted fast-test project (the MCP tool returns the same command result shape with actor `agent:mcp`):

```json
{
  "ok": true,
  "router": "freerouting",
  "segments_and_vias": 87,
  "unrouted_nets": [],
  "zones_refilled": true,
  "messages": ["Freerouting completed with 0 unrouted items; verify with KiCad DRC", "copper zones refilled", "router wrote 87 trace segments/vias"]
}
```

Actual CLI `library import-lcsc C25804` output excerpt (the MCP tool returns the same command result shape with actor `agent:mcp`):

```json
{
  "ok": true,
  "data": {
    "converter": "easyeda2kicad",
    "lcsc": "C25804",
    "symbols": ["0603WAF1002T5E"],
    "footprints": ["/tmp/pcbai-libdoc/C25804/C25804.pretty/R0603.kicad_mod"],
    "models": ["R0603.step", "R0603.wrl"],
    "journal_entry": {"command": {"type": "import_lcsc_library"}, "result": "ok"}
  }
}
```

## Resources

The server exposes exactly these resources:

- `pcbai://project/plan` — Markdown content of `.pcbai/PLAN.md`;
- `pcbai://project/gate-report` — gate report JSON or structured not-found JSON;
- `pcbai://project/findings` — consolidated findings summary written by check/gate tools.

The plan resource and plan tools both concern the workflow's human-readable `<project>/.pcbai/PLAN.md`; project metadata remains in `pcbai.yaml`.
