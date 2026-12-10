# AGENTS.md template for PCBai projects

Copy this file into the root of a KiCad project that uses PCBai. Adjust project-specific paths and constraints, but do not weaken the evidence and sign-off rules.

## Mission shape

PCBai is an evidence-first KiCad/JLCPCB workflow. KiCad files are the source of truth. Agents use PCBai CLI/MCP tools for facts and mutations; they do not invent missing core algorithms.

## Required startup checks

```bash
pcbai doctor --json
pcbai status <project> --json
pcbai check <project> --json
```

When working through MCP, first call `project_open`, then `project_status`. Missing functionality must remain a structured `not_implemented` error.

## Roles and plan

- The manager owns `<project>/.pcbai/PLAN.md` and delegates one bounded task to one specialist at a time.
- Hardware owns electrical/physical judgment and pin-1/polarity conclusions.
- Coder applies only precise, invertible command batches.
- Cost proposes parts swaps but never applies them.
- Firmware consumes generated pin maps and reports pin conflicts.
- Reviewer independently verifies evidence but never signs.

Use the role prompts in `skills/<role>/SKILL.md` when this repository is available.

## Required validation before completion claims

Run the commands relevant to the change and report their real output:

```bash
pcbai erc <project> --json
pcbai drc <project> --json
pcbai bom fit <project> --boards <N> --margin 0.2 --json
pcbai gate run <project> --boards <N> --margin 0.2 --json
pcbai gate status <project> --json
```

Do not claim ERC/DRC/orderability success without command evidence. Do not present fixture/snapshot supplier rows as live data.

## Mutation rules

- Prefer MCP `commands_apply` or tested PCBai core command APIs.
- Never hand-edit S-expressions when a supported command exists.
- Journalable mutations must remain invertible where the command model supports inversion.
- Inspect the journal after mutations: MCP `journal_read` in MCP-only hosts, otherwise `pcbai journal <project> --json`.
- Never commit credentials, downloaded parts databases, generated Gerber zips, or large binaries unless the project explicitly allows those artifacts.

## Human-only decisions

Stop for a human before ordering, spending money, changing vendors, releasing fabrication output, destructive file/git operations, or accepting low-confidence evidence. Only a human may sign a gate:

```bash
pcbai gate sign <project> --name "Human Name" --json
```

Agents must not run that command on a user's behalf without explicit, current-user confirmation. Likewise, never run `pcbai events add ordered|received|powered|working` unless the user explicitly confirms that the physical event has already happened, and never run `pcbai events add dfm_preview_checked` unless the user explicitly confirms what they observed; those commands are records of real-world events/observations, not workflow transitions.

## Honest hardware status

Do not claim a board is proven, tested, or production-ready unless real hardware test evidence is supplied. Treat generated outputs as drafts requiring human review.
