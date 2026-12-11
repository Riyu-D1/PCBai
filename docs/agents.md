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

The MCP `plan_read`/`plan_update` helpers operate on this Markdown plan. Non-manager actors are append-only; project metadata remains in `pcbai.yaml`.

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

## Host setup

See [agent-hosts.md](agent-hosts.md) for executed Claude Code/Codex install commands, Cursor/Devin MCP configuration, and a 60-second first task for each host. See [agent-tests.md](agent-tests.md) for the current host-by-host verification status; installation evidence must not be confused with completed separate-agent design-task transcripts.

## Worked example: what was actually run on the ESP32-S3 example

This run was performed on 2026-12-09 against `examples/esp32s3-usbc-breakout`, the generated and routed example committed in this repository. It is evidence that the role loop can consume real PCBai outputs; it is not a generated-board success story, not a claim that six separate agents were run, and not evidence that the board works on hardware. It is historical evidence: after A5 the examples no longer configure the fixture provider and use the dated snapshot by default.

Actual commands run:

```bash
pcbai status examples/esp32s3-usbc-breakout --json
pcbai check examples/esp32s3-usbc-breakout --json
pcbai bom fit examples/esp32s3-usbc-breakout --json
pcbai gate status examples/esp32s3-usbc-breakout --json
pcbai pinmap examples/esp32s3-usbc-breakout --json
pcbai journal examples/esp32s3-usbc-breakout --json
```

Actual facts returned:

- `status`: 27 components, a generated project configuration, the stored `spec`, fixture provider configuration (`provider: fixture`, `database: fixture-parts.sqlite`), and existing firmware/gate/order/report artifact directories.
- `check`: 0 errors and 7 warnings. All 7 warnings were `review_single_pin_net` for intentionally single-pin nets on USB-C SBU pins, USBLC6 pins, and the ESP32-S3R8-reserved IO35/IO36/IO37 pins.
- `bom fit`: 19 BOM lines, all 19 `fitted`. The first line grouped C1/C2/C4 to fixture part `C19702` (`CL10A106KP8NNNC`) with `provider: fixture-sqlite` and `fixture: true` provenance. No live stock or price claim follows from that row.
- `gate status`: `ready_for_signoff`, unsigned, with the report at `build/pcbai/gate/gate-report.json`. Because report/artifact files had changed after earlier artifact generation, the response also carried `invalidated_by: report or artifacts changed`; this is a caution state, not approval.
- `pinmap`: wrote `pinmap.json`, `pins.h`, and `BOARD.md` under `build/pcbai/firmware/`; `pinmap.json` contained 53 rows for MCU ref `U3`, including repeated uses of the module's common pad 41 GND connections.
- `journal`: 2 entries, both `generate_project` batches. The generation history is inspectable and undoable as whole batches rather than as opaque file edits.

### How the six shipped roles use those facts

1. **Manager** records the current evidence in `.pcbai/PLAN.md`: strict KiCad ERC/DRC evidence is in `docs/progress.md`; `check` has no errors but 7 explicit single-pin-net warnings; the gate is ready but unsigned.
2. **Hardware** reviews the warnings rather than treating zero errors as proof. In particular, IO35/IO36/IO37 are intentionally unavailable on the selected ESP32-S3R8 module variant, so single-pin nets there are expected rather than a routing instruction.
3. **Cost** reports all 19 lines fitted only against frozen fixture data. It must repeat the fit with a current snapshot or configured live provider before any real purchasing decision.
4. **Coder** has no mutation task in this run. If hardware requests one, it must use journalable commands and re-run ERC/DRC; the two existing `generate_project` journal entries show the expected batching model.
5. **Firmware** consumes the 53-row pinmap and checks strapping/USB/PSRAM pins before writing pin definitions. Duplicate pad-41 rows represent multiple physical GND pads with the same pad number, not separate GPIOs.
6. **Reviewer** would recommend human review, not automatic ordering: the fixture data is frozen, the gate is unsigned, the invalidation caution must be explained, and hardware has never been powered.

## Honest boundaries

- No hardware was ordered, assembled, powered, or validated in this example. The only supported source of such a claim is an explicit human-recorded `pcbai events add ordered|received|powered|working ... --note ...` entry. A `dfm_preview_checked` event is only a human-observed fab-preview record and is not hardware evidence.
- The generated artifacts were file outputs only; they were not accepted by JLCPCB.
- The fixture part data is provenance-bearing test data, not live supplier data.
- The blocked gate is the correct outcome. A ready gate would still require human review and explicit `gate sign`.
- The deterministic generator, spec expander, autorouter bridge, and undoable LCSC library importer are implemented, but their outputs remain drafts requiring KiCad/human review.
