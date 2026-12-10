# ADR 0018: Dense generated schematics prefer electrical correctness over wire aesthetics

Date: 2026-12-10
Status: accepted

## Context

The run-2 gallery added dense microcontroller, power, protection, interface, audio, motor, and relay blocks. The original schematic router attempted direct Manhattan wires inside every block. On dense SOIC/QFN/LQFP blocks those wires crossed adjacent pins or overlapping wire segments, causing KiCad to merge unrelated nets even though the expanded logical design was correct.

## Decision

For blocks containing a dense integrated circuit, intra-block signal connections use short wire stubs terminated in sheet labels rather than long direct wires. Power symbols for dense IC power pins may sit directly on the pin instead of at the end of a decorative L-shaped stub. External supply nets that are not global rail names receive an explicit PWR_FLAG where they feed a `power_in` pin.

Dense-block layouts spread supporting components around the IC. Schematic validation treats unintended net merges and ERC/DRC failures as hard errors; power-symbol visual overlap is a known readability tradeoff, not hidden evidence of correctness.

## Consequences

Generated gallery schematics export netlists matching the expanded design and pass strict KiCad ERC. They are less elegant than a hand-drawn schematic around dense power pins. Future work can implement collision-aware wire routing and rotated power symbols, but must preserve the netlist-equivalence regression tests.
