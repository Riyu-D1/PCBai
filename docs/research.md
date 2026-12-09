# Research notes

Fetch/verification date for URLs below: 2026-12-09, unless a page gives its own date. These notes inform design decisions; they are not a claim that PCBai currently implements any referenced capability.

## KiCad command line

Source: KiCad 10 command-line documentation, <https://docs.kicad.org/10.0/en/cli/cli.html>, plus local `kicad-cli 10.0.8 --help` output.

Verified facts:

- `kicad-cli sch erc` runs ERC and can emit JSON or text reports, select units and severities, and return non-zero on violations with `--exit-code-violations`.
- `kicad-cli pcb drc` runs DRC, can emit JSON or text reports, supports `--schematic-parity`, `--refill-zones`, severity selection, and violation exit codes.
- `kicad-cli pcb export pos` exports placement/position data in ASCII, CSV, or Gerber formats, with millimetre units, front/back/both side selection, DNP exclusion, drill-origin handling, and SMD/through-hole filtering.
- KiCad remains the authority for schematic/board semantics. PCBai should invoke `kicad-cli` as an external process rather than reimplementing ERC/DRC or linking KiCad code.

Implication: implement ERC/DRC as subprocess adapters that preserve KiCad output and exit codes while normalizing findings into PCBai's evidence-bearing report model.

## KiCad S-expression formats

Source: KiCad file-format documentation entry point, <https://dev-docs.kicad.org/en/fileformats/>, fetched 2026-12-09.

The `.kicad_sch` and `.kicad_pcb` formats are versioned S-expression documents. They contain ordering, formatting, UUIDs, generated tokens, and format details that matter to humans and to KiCad. A lossy object model can easily corrupt files even if the semantic netlist survives.

Implication: PCBai needs its own small S-expression syntax tree that preserves atoms, ordering, comments where possible, and byte-level formatting sufficiently for stable round trips. Semantic operations should sit above that layer, not replace it.

## JLCPCB assembly files

Sources:

- JLCPCB KiCad BOM/CPL guide, <https://jlcpcb.com/help/article/how-to-generate-the-bom-and-centroid-file-from-kicad>, fetched 2026-12-09.
- Fabrication Toolkit repository, <https://github.com/bennymeg/Fabrication-Toolkit>, fetched 2026-12-09.

Verified facts:

- JLCPCB describes the BOM minimum fields as Comment, Designator, Footprint, and JLCPCB/LCSC Part #.
- JLCPCB uses CPL, centroid, and pick-and-place as names for the placement file. Expected columns are Designator, Mid X, Mid Y, Rotation, and Layer; coordinates are in millimetres.
- Fabrication Toolkit generates Gerbers, BOM, pick-and-place/CPL, and IPC netlist outputs for production workflows and documents KiCad 10 support in its releases.

Implication: PCBai should generate these narrow CSV formats itself from project data, while keeping the exact emitted columns documented and fixture-tested. It should not infer stock or assembly acceptability from the file format.

## Existing JLCPCB/KiCad ecosystem projects

### Bouni/kicad-jlcpcb-tools

Source: <https://github.com/Bouni/kicad-jlcpcb-tools>, fetched 2026-12-09. License file fetched from `master/LICENSE` on the same date: MIT.

This long-running KiCad plugin popularized workflows around JLCPCB/LCSC part assignment, BOM/CPL generation, database-backed part metadata, and footprint rotation corrections. Its database format is not automatically a safe live source of truth for PCBai, but its UX and correction-table concepts are relevant.

### yaqwsx/jlcparts

Source: <https://github.com/yaqwsx/jlcparts>, fetched 2026-12-09. License file fetched on the same date: MIT.

`jlcparts` builds a static, searchable snapshot of JLCPCB/LCSC part data. This demonstrates that snapshot-based offline browsing is practical and useful, but snapshot age must be displayed because stock and prices change.

### aklofas/kicad-happy

Source: <https://github.com/aklofas/kicad-happy>, fetched 2026-12-09. License file fetched on the same date: MIT.

kicad-happy is a broad agent-skill collection for KiCad review, sourcing, manufacturing preparation, and simulation. Its repository reports corpus validation and many detectors, but those are upstream claims, not PCBai validation. Useful ideas are evidence-oriented findings and explicit human review; PCBai should independently test any rule it adopts.

### John-owo/pcb-agent-workflow

Source: <https://github.com/John-owo/pcb-agent-workflow>, fetched 2026-12-09. License file fetched on the same date: MIT.

This workflow documents a KiCad 10 + JLCPCB board designed with agent assistance. Especially relevant practices are a single writer, read-only reviewers, restorable versions before mutation, documented handoff, release-package hashes, and keeping ordering/payment/sign-off with the human. The project is in Traditional Chinese with some English material; implementation details should be checked before reuse.

## Autorouting

Sources:

- Freerouting, <https://github.com/freerouting/freerouting>, fetched 2026-12-09. License file fetched on the same date: GPL-3.0.
- tscircuit autorouter, <https://github.com/tscircuit/tscircuit-autorouter>, fetched 2026-12-09. License file fetched on the same date: MIT.

Freerouting is GPL-licensed and remains an optional external executable, never vendored or imported. The tscircuit autorouter is MIT-licensed TypeScript and runs behind PCBai’s narrow Node bridge. On 2026-12-09 both paths were locally exercised: tscircuit routed the ESP32-S3 example, and Freerouting CLI 2.6.0 routed a generated fast-test copy through Specctra DSN/SES with strict KiCad DRC reporting zero errors and zero unconnected items. Router output remains a proposal requiring DRC and human review.

Implication: the router boundary should exchange a simple explicit job/result format and treat routing output as a proposal requiring DRC and human review.

## easyeda2kicad

Source: <https://github.com/wokwi/easyeda2kicad>, fetched 2026-12-09. License file fetched from `master/LICENSE` on the same date: MIT.

Contrary to an early repository note, the current upstream license file is MIT, not AGPL. It can still be treated as an optional external conversion tool because format conversion behavior is easier to isolate and test behind a process boundary.

## KiCanvas

Source: <https://github.com/theacodes/kicanvas> and `LICENSE.md`, fetched 2026-12-09. License: MIT.

KiCanvas is an interactive browser-based KiCad schematic/board viewer written in TypeScript and using Canvas/WebGL. The project describes itself as early alpha. It is useful for local visualization, but PCBai should not present rendering completeness as correctness or use it as a substitute for KiCad validation.

## Parts data sources

PCBai expects three provider classes:

1. Fixture provider: deterministic, committed or user-supplied examples for tests; must be labelled as fixture data.
2. Snapshot provider: dated local data derived from a public snapshot or export; must expose snapshot date and never imply live stock.
3. Open API/live provider: user-authenticated live data where available; must record fetch time and source URL or endpoint category.

No live JLCPCB or LCSC API credentials were available during this research. Therefore no current price, stock, lifecycle, or assembly-classification claim is recorded here.

## Hardware validation boundary

The owner's VitalQ wearable project motivates the workflow, but its boards have not been powered up. No PCBai-generated board has been ordered, assembled, or powered. Every generated release package must therefore be labelled as draft until a human performs independent review and fabrication sign-off.
