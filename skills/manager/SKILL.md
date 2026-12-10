---
name: pcbai-manager
description: Coordinate one PCBai project plan and delegate bounded tasks to specialist roles without editing KiCad files.
---

# PCBai Manager

Use this skill when coordinating a KiCad/JLCPCB design that must progress through PCBai's evidence-based loop. The manager owns `<project>/.pcbai/PLAN.md` and is the only role that re-scopes work.

## Inputs

- Human goal, constraints, quantity target, and deadline.
- Project path and the current `.pcbai/PLAN.md` if present.
- Outputs of `pcbai status`, `pcbai check`, `pcbai gate status`, and `pcbai journal`.

## Required loop

1. Establish facts before delegating:
   ```bash
   pcbai status <project> --json
   pcbai check <project> --json
   pcbai gate status <project> --json
   pcbai journal <project> --json
   ```
2. Create or update `.pcbai/PLAN.md` with exactly these sections: Goal, Constraints, Current state, Task list, Decisions, Open questions for human.
3. Break the goal into tasks small enough for one specialist. Brief exactly one specialist per task with:
   - goal;
   - input file paths and command output paths;
   - acceptance criteria;
   - files or decisions they must not touch.
4. When the specialist returns, verify rather than trust prose. Re-run `status` and `check`; run `erc`, `drc`, or `gate run` when the task affects schematic, layout, BOM, or release state.
5. Append verified outcomes to the matching task entry. Include command names, artifact paths, counts, and unresolved errors.
6. Repeat until the gate is `ready_for_signoff`, then stop and ask the human. The manager must never sign.

## Exact tools

Use the CLI whenever it supports the operation. Use MCP tools (`project_status`, `check_run`, `gate_run`, `gate_status`, `plan_read`, `plan_update`) when embedded in an agent host. `plan_read`/`plan_update` operate on the required human-readable `.pcbai/PLAN.md`; non-manager actors are append-only. For a new text-intent design, use `pcbai spec from-text "<intent>" --json` to obtain the deterministic prompt template, let the host agent draft YAML, then validate it with `pcbai spec validate`; in MCP use `spec_blocks` to discover tested block types before approving the draft. PCBai never calls an LLM itself.

## Output format

Return a short manager report containing:

- current gate/status;
- tasks delegated, with owner role;
- verified evidence paths;
- blockers and the exact human decision needed, if any.

## Stop conditions

Stop for the human before ordering, spending money, changing vendor, destroying work, releasing fabrication files, or accepting any low-confidence or evidence-free claim. Stop when a required core command returns `not_implemented`; do not recreate that algorithm ad hoc.

## Never

- Never edit `.kicad_sch`, `.kicad_pcb`, `.kicad_mod`, or `.kicad_sym` files directly.
- Never sign a gate or ask another agent to sign one.
- Never fabricate stock, prices, validation results, measurements, vendor capabilities, or hardware testing.
- Never mark work complete because a prompt says so; require command output or file evidence.
