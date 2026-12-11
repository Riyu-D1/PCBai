# Trust roadmap

Status: plan only, written 2026-12-10. No stage below has been completed merely because code exists or CI passes.

## What “trusted” means for an EDA tool

There is no general certification that makes a PCB tool trusted. Trust is earned evidence that the tool produces files humans and manufacturers can rely on:

1. **Correct interfaces** — the tool reads and writes the real KiCad project format without corrupting user work.
2. **Standards-shaped outputs** — fabrication outputs are the formats manufacturers request (Gerber/drill, BOM, CPL), with deterministic names and manifests. Following a file format is not the same as a factory accepting a particular board.
3. **Fab acceptance** — a real fab preview/DFM accepts uploaded files. This is stronger than local DRC but still not proof the assembled board works.
4. **Powered boards** — physical boards are assembled, powered, measured, and debugged. Only this begins to prove a design.
5. **Repeated outside use** — people who did not write the tool can install it, understand failures, undo mistakes, and complete real projects.
6. **Operational maturity** — updates do not strand users, signing keys are protected, support questions have owners, and data handling is boring and predictable.

Local ERC/DRC, clean CI, screenshots, and a successful gate are only inputs to these stages. They are not the destination.

## Ordered milestones

### 0. Good outputs — current engineering target

Evidence required:

- strict KiCad ERC/DRC/parity evidence for committed generated examples;
- deterministic undoable edits through the journal;
- release zip validation with a manifest;
- truthful docs with no fixture data presented as live supplier data;
- no claims of ordered/powered/working hardware except human-recorded events.

Exit question: would Riyu use this on a low-cost board he is prepared to debug?

### 1. Three owner boards ordered and powered

Before any paid product work:

- fabricate three different owner-designed boards through the normal human-reviewed flow;
- record `ordered`, `received`, `powered`, and `working` only through `pcbai events add` after the physical event happened;
- write postmortems for every wrong footprint, rotation, pin, connector, DFM surprise, and schematic/generator defect;
- turn recurring defects into deterministic checks or verified block/rotation data.

“Working” can be scoped per board: power rails correct, programming/communication works, or the board performs its intended function. The event note must say which meaning was verified.

### 2. Ten outside users

Recruit ten people who are not Riyu and not Devin sessions. At least five should already know KiCad; at least two should be new to ordering assembled boards. Evidence:

- clean-machine install completed without the author watching;
- each user opens or generates a project and reaches a clear gate outcome;
- usability issues are logged verbatim and fixed or deliberately rejected;
- no user needs to paste secrets into files committed to a repo;
- users can find undo, DRC evidence, part provenance, and the human sign-off gate.

This is a qualitative bar, not a marketing count. Ten GitHub stars or downloads are not ten users.

### 3. Desktop packaging

Only after the workflow is understandable:

- package the local web app/API for macOS and Windows first, because Linux users can already run the CLI;
- keep KiCad as a detected external dependency rather than hiding it inside PCBai;
- add signed updates only when signing keys can be owned by the guardian/entity;
- test upgrade, downgrade refusal, corrupt-update refusal, and offline launch.

### 4. Licence keys

Only after desktop packaging and repeat usage:

- implement the offline-first key format in ADR 0020;
- test expired, wrong-edition, seat-overflow, revoked, clock-rollback, and offline-grace cases;
- keep community features keyless;
- never use licence enforcement to lock users out of their own KiCad files.

### 5. Hosted product

Last, not first:

- implement accounts, sync, team review, hosted supplier refresh, and audit retention only after legal/privacy ownership exists;
- publish a data inventory and deletion policy before beta;
- keep hosted processing optional; local community use must not depend on the hosted service;
- revisit AGPL/process-isolation boundaries with counsel before hosting any copyleft-adjacent tool behavior.

## Current honest position

PCBai is at milestone 0. No owner board has been ordered, received, powered, or recorded working through this run. There are no verified ten outside users. Desktop packaging, licence keys, and hosted accounts are plans, not product features.
