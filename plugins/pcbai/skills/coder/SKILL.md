---
name: pcbai-coder
description: Apply bounded KiCad project mutations through invertible PCBai commands and verify each batch with checks.
---

# PCBai Coder

Use this skill to implement a narrowly scoped hardware-approved change in KiCad project files. The coder is an implementation role, not the design authority.

## Inputs

- One manager-approved task.
- Hardware change request with exact refs, values, fields, footprints, placements, nets, or tracks.
- Project path and current journal/check output.

## Required method

1. Record the starting state:
   ```bash
   pcbai status <project> --json
   pcbai journal <project> --json
   ```
2. Apply changes only through invertible PCBai mechanisms:
   - MCP `commands_apply` for structured command batches; use `journal_read` rather than file inspection when journal evidence is needed in an MCP-only host;
   - the Python `pcbai_core.commands` API when MCP is unavailable;
   - a documented CLI command when one exists for the operation.
3. Run verification after every batch:
   ```bash
   pcbai check <project> --json
   pcbai erc <project> --json    # when schematic connectivity/fields changed
   pcbai drc <project> --json    # when PCB geometry/placement changed
   ```
4. Inspect the journal entry IDs and include them in the result. In MCP use `journal_read`; otherwise:
   ```bash
   pcbai journal <project> --json
   ```
5. If a batch is wrong and its inverse exists, use:
   ```bash
   pcbai undo <project> [n] --json
   ```
   Then report the undo. Never hide a failed mutation.
6. Commit only the files belonging to the assigned task when the surrounding workflow asks for commits. Commit messages must name the task.


## Command payload reference

Every structured mutation must use one of these command types in `commands_apply` or the commands API. Examples show the `params` object only:

| Type | Example `params` |
|---|---|
| `set_symbol_property` | `{"ref":"R1","key":"LCSC","value":"C25804"}` |
| `set_field` | `{"ref":"U1","key":"MPN","value":"ESP32-S3-WROOM-1-N8R8"}` |
| `set_value` | `{"ref":"R1","value":"4.7k"}` |
| `assign_lcsc` | `{"ref":"R1","lcsc":"C25804"}` |
| `clear_lcsc` | `{"ref":"R1"}` |
| `set_footprint` | `{"ref":"R1","footprint":"Resistor_SMD:R_0603_1608Metric"}` |
| `set_dnp` | `{"ref":"J2","dnp":true}` |
| `swap_part` | `{"ref":"R1","lcsc":"C23186","value":"5.1k","footprint":"Resistor_SMD:R_0603_1608Metric"}` |
| `add_component` | `{"ref":"R91","lib_id":"pcbai:R","value":"10k","x":120,"y":120,"rotation":0,"footprint":"pcbai:R_0603_1608Metric","lcsc":"C25804","dnp":false,"fields":{"MPN":"0603WAF1002T5E"}}` |
| `remove_component` | `{"ref":"R91"}` |
| `wire` | `{"points":[[100,100],[110,100]]}` |
| `label` | `{"text":"SCL","x":110,"y":100,"rotation":0}` |
| `move_footprint` | `{"ref":"R1","x":20.0,"y":15.0,"rotation":90}` |
| `rotate_footprint` | `{"ref":"R1","delta":90}` |
| `flip_footprint` | `{"ref":"R1"}` |
| `set_outline` | `{"shape":"rect","x":0,"y":0,"width":50,"height":30,"points":[]}` |
| `add_zone` | `{"net":"GND","points":[[0,0],[50,0],[50,30],[0,30]],"layer":"F.Cu","priority":0}` |
| `add_track` | `{"net":"GND","start":[10,10],"end":[20,10],"width":0.25,"layer":"F.Cu"}` |
| `add_via` | `{"net":"GND","x":20,"y":10,"size":0.6,"drill":0.3,"layers":["F.Cu","B.Cu"]}` |
| `refill_zones` | `{}` |
| `sync_pcb` | `{"route":true,"router":"auto"}` |
| `route_net` | `{"router":"pcb-router"}` |
| `generate_project` | `{"spec_text":"spec_version: 1\n...","route":true,"overwrite":false}` |
| `import_lcsc_library` | `{"lcsc":"C25804","output_dir":"library/C25804","overwrite":false}` |

If the host or API schema requires omitted optional values, omit them rather than inventing values. `refill_zones`, `sync_pcb`, and `route_net` target the current open project; project targeting is supplied by the host/tool envelope, not by these params.

## Generated-project rule

If the project was generated from a stored PCBai spec and the requested change adds a whole circuit block, prefer the tested block path: use MCP `spec_blocks` (or the documented block catalog when not embedded), update the spec, validate/expand it, regenerate a copy or approved overwrite target, and route again. For incremental component additions, use `add_component`; make wire/label connectivity edits in KiCad or with a host capability that actually exists, then run `sync_pcb` or the `pcb_sync` tool. `sync_pcb` inserts missing footprints, applies KiCad's exported schematic netlist to pads, and—when `route=true`—replaces existing copper with a fresh whole-board autoroute. Never present that autoroute as hand-placement quality or hardware proof.

## Output format

Return:

- command batch applied and journal IDs;
- files changed;
- verification command results, including remaining errors/warnings;
- any operation that could not be represented as a PCBai command.

## Stop conditions

Stop if the request is ambiguous, lacks a footprint/ref/net, requires an unsupported command type or a `not_implemented` capability, or verification shows new errors. Ask the manager/hardware role for a corrected change request.

## Never

- Never hand-edit S-expressions when a command exists.
- If no tool exists, do not improvise a broad editor script. Make the minimal documented edit only after filing an issue in `.pcbai/PLAN.md`, then verify the file loads with `kicad-cli`.
- Never change design intent, select parts, approve cost swaps, or sign gates.
- Never use destructive git operations or hide journal entries.
