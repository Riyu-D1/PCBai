# PCBai agent workflow

PCBai does not call LLM APIs. The host agent (Claude Code, Cursor, Codex, Devin, or another MCP-capable agent) supplies reasoning; PCBai supplies deterministic tools, structured outputs, mutation journaling, and evidence files. This separation keeps the workflow model-agnostic and prevents agents from silently inventing missing core algorithms.

## Shipped agent surfaces

Role skills in Agent Skills format:

- `skills/manager/SKILL.md` — plan owner and coordinator
- `skills/hardware/SKILL.md` — electrical/physical design authority
- `skills/coder/SKILL.md` — bounded mutation implementer
- `skills/cost/SKILL.md` — BOM/stock/cost analyst
- `skills/firmware/SKILL.md` — pin-map and bring-up consumer
- `skills/reviewer/SKILL.md` — independent evidence reviewer

Additional host metadata:

- `.claude-plugin/marketplace.json` — marketplace manifest pointing at all six skills;
- `skills/marketplace.json` — copy kept beside the skills for direct inspection/reuse;
- `skills/cursor-rules/pcbai.mdc` — Cursor rules;
- `AGENTS.md` — Devin/Codex-friendly template intended to be copied/adapted in a KiCad project.

## Single plan

The manager owns `<project>/.pcbai/PLAN.md`. Required sections:

1. Goal
2. Constraints
3. Current state
4. Task list
5. Decisions
6. Open questions for human

The current MCP `plan_read`/`plan_update` helpers operate on `pcbai.yaml`, not on this Markdown plan. That limitation is intentional in the documentation: agents must not claim that MCP currently manages `.pcbai/PLAN.md` for them.

## The loop

```mermaid
flowchart TD
  H[Human goal and constraints] --> M[Manager]
  M --> P[Update .pcbai/PLAN.md]
  P --> S1[One bounded specialist task]
  S1 --> T[PCBai CLI/MCP evidence]
  T --> R[Reviewer verifies evidence and scope]
  R -->|blocked or unclear| M
  R -->|accepted| M
  M -->|more tasks| S1
  M -->|gate ready_for_signoff| H2[Human decision and explicit signoff]
```

Operational rules:

1. Establish facts before planning: `pcbai doctor`, `status`, `check`, and relevant `erc`/`drc` output.
2. The manager delegates exactly one bounded task to exactly one specialist at a time.
3. Specialists use real PCBai outputs and artifacts. A `not_implemented` result stops that path; it is not a prompt to improvise a fake replacement.
4. The coder mutates only through invertible commands where possible and verification is run after each batch.
5. The reviewer independently checks scope, evidence, findings, journal entries, and artifacts.
6. The gate is only input to a human decision. Agents never sign merely because the workflow reached the end.
7. Supplier rows always carry provenance. Fixture/snapshot rows are never described as live stock or pricing.

## Role handoffs

| Handoff | Required content |
|---|---|
| Manager → hardware | design question, refs/nets/files, constraints, acceptance criteria |
| Hardware → coder | exact refs/fields/values/footprints/positions/nets and verification commands |
| Cost → hardware | proposed swap, fit rationale, provenance, savings or `not estimated`, risks |
| Hardware → manager | accept/reject decision and evidence, including pin-1/polarity uncertainty |
| Firmware → hardware | pin conflicts: strapping, input-only, USB, voltage, pull-up/down, boot/reset |
| Reviewer → manager | `ready for human sign-off` or numbered blockers with evidence |

## Worked example: what was actually run

This example is **not** a generated-board success story. It is a real smoke run performed on 2026-12-09 against a temporary test project containing only `R1` and `C1`, intentionally incomplete connectivity, and a fixture parts database. Its purpose is to show how the roles consume real outputs.

Actual commands run:

```bash
pcbai status /tmp/pcbai-evidence/demo --json
pcbai check /tmp/pcbai-evidence/demo --json
pcbai parts search 10k --project /tmp/pcbai-evidence/demo --json
pcbai bom fit /tmp/pcbai-evidence/demo --json
pcbai bom export /tmp/pcbai-evidence/demo --json
pcbai cpl export /tmp/pcbai-evidence/demo --json
pcbai erc /tmp/pcbai-evidence/demo --json
pcbai drc /tmp/pcbai-evidence/demo --json
pcbai render /tmp/pcbai-evidence/demo --json
pcbai gerbers export /tmp/pcbai-evidence/demo --json
pcbai gate run /tmp/pcbai-evidence/demo --json
pcbai gate status /tmp/pcbai-evidence/demo --json
pcbai pinmap /tmp/pcbai-evidence/demo --json
pcbai fab-review /tmp/pcbai-evidence/demo --message /tmp/pcbai-evidence/demo/fab-message.txt --json
```

Actual facts returned:

- `status`: 2 components, 2 nets, 2 placements, no journal entries, gate missing before the gate run.
- `check`: 0 errors, 1 warning: `C1 (100nF) has no LCSC part number`.
- `parts search 10k`: one fixture row `C25804` / `RC0603FR-0710KL`, package `0603`, stock field `123`, `source.fixture: true`.
- `bom fit`: `R1` fitted to fixture `C25804`; `C1` remained unfitted because it had no LCSC assignment.
- `bom export` and `cpl export`: real CSVs were written under `build/pcbai/order/`.
- `erc`/`drc`/`render`/`gerbers export`: KiCad 10.0.8 was actually invoked; render and fabrication files were produced.
- `gate run`: the gate was **blocked**, because DRC reported unconnected pads and the BOM had an unfitted line.
- `pinmap`: files were written, but rows were empty because the test project has no `U1`; no MCU pinout was guessed.
- `fab-review`: message text `R1 annular ring is too small.` produced an error finding for `R1` and a draft reply explicitly marked for human review.

### How the roles would use those facts

The following role narration is a **worked interpretation of the actual outputs above**, not a claim that six separate agents were run:

1. **Manager** records the goal, target quantity, and constraints in `.pcbai/PLAN.md`; current state is copied from `status` and `check`, including the C1 warning.
2. **Cost** notes that `R1` has a fitted fixture part but fixture provenance means no live availability claim. `C1` cannot be costed until hardware assigns or selects a real LCSC part. Savings are `not estimated`.
3. **Hardware** inspects the unfitted line and ERC/DRC findings. It does not approve ordering. If proposing a capacitor, it must use provider/search evidence and datasheet/package fit rather than guessing.
4. **Coder** waits for an exact command-level change request. In this checkout, property/footprint/component/wire/label/outline/zone/track/via mutation commands are implemented with inverses; routing and LCSC library import remain explicitly unsupported rather than improvised.
5. **Firmware** reads the generated pinmap files, sees empty rows because no MCU exists, and reports that there is no firmware pin scope in this test project.
6. **Reviewer** reports `blocked`: unconnected DRC pads, unfitted C1, no valid signoff, and no proof that generated fabrication outputs are acceptable. The Gerber zip existing does not change that verdict.
7. **Manager** stops before ordering or signing. The next specialist task would be bounded, for example: "Hardware: determine whether C1 should be assigned a 0603 100nF LCSC part; provide evidence and exact coder instructions."

## Honest boundaries

- No hardware was ordered, assembled, powered, or validated in this example.
- The generated artifacts were file outputs only; they were not accepted by JLCPCB.
- The fixture part data is provenance-bearing test data, not live supplier data.
- The blocked gate is the correct outcome. A ready gate would still require human review and explicit `gate sign`.
- The deterministic generator, spec expander, router bridge, and LCSC library importer are not implemented in this checkout; CLI and MCP expose structured `not_implemented` failures for those surfaces.
