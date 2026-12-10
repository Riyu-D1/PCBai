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


## Generated-project rule

If the project was generated from a stored PCBai spec and the requested change adds a new circuit block or component footprint, do not use `add_component` as a shortcut: it is schematic-only and no netlist-sync command exists. Use MCP `spec_blocks` (or the documented block catalog when not embedded) to choose only tested block types/ports, update the spec, validate/expand it, regenerate a copy or approved overwrite target, and route again. `generate(overwrite=true)` replaces prior design files and copper.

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
