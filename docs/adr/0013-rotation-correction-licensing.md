# ADR 0013: Rotation correction provenance and licensing

## Status

Accepted — run 2, 2026-12-10.

## Context

JLCPCB rotation corrections are community knowledge, not measurements PCBai can derive locally. The run-2 brief asked PCBai to import corrections associated with Bouni/kicad-jlcpcb-tools, matthewlai/JLCKicadTools, and Fabrication-Toolkit while preserving licence and verification status.

The repositories do not all provide the data on the same terms:

- Bouni/kicad-jlcpcb-tools is MIT, but current versions download the rotation CSV rather than vendoring the rows.
- matthewlai/JLCKicadTools is GPL-3.0 and contains a small CSV of rotation rows.
- bennymeg/Fabrication-Toolkit is Apache-2.0 and contains `plugins/transformations.csv` with regex rotation rows.
- PCBai is MIT and should not quietly mix copyleft data into the repository.

## Decision

Import the deduplicated rows from Fabrication-Toolkit's Apache-2.0 `plugins/transformations.csv` into `rules/rotations.csv` with `source` and `verified` columns. Keep every imported row `verified=no`; they are hints that still require the visual pin-1 check.

Do not copy matthewlai/JLCKicadTools' GPL-3.0 CSV into this MIT repository. Record the licensing decision here instead. The `pcbai rotations verify <footprint> --deg N --by NAME` command is the supported path for turning a human inspection into an exact, verified local rule.

Exact human-verified footprint rules override broader community rules. Offsets are parsed and preserved in the CSV format, but CPL generation currently applies only rotation corrections.

## Consequences

Positive: PCBai gets useful community orientation hints with a licence-compatible source and does not pretend they are verified.

Negative: Fabrication-Toolkit's table has broad and sometimes conflicting regex rows; because all rows are unverified, a wrong hint cannot bypass the visual check. Humans must verify exact footprints before the visual card is skipped.
