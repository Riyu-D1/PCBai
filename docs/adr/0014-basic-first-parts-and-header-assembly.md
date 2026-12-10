# ADR 0014: Basic-first default parts and hand-soldered headers

## Status

Accepted — run 2, 2026-12-10.

## Context

Run-1 blocks often selected convenient Extended parts even when JLCPCB Basic or Preferred parts were available. The run-2 target for the ESP32 example is at most three Extended BOM lines, with the module and USB-C connector allowed to be Extended. Through-hole pin headers are also a special case: they can be ordered as parts, but hand soldering them is normal for a dev-board-style breakout and avoids treating them as required SMT assembly lines.

## Decision

Prefer Basic rows from the Bouni `kicad-jlcpcb-tools` basic/preferred snapshot when electrically compatible values exist in the fixed block library. Use a Preferred SRV05-4 ESD array instead of the Extended USBLC6-4SC6 because the SRV05-4 row is present in the snapshot with the same functional four-channel arrangement; the exact pin substitution remains unverified on hardware and is still subject to pin-1/orientation review.

Use the red 0603 LED as the default because it is Basic. Explicit green remains available but selects an Extended part.

Group boot/reset/user tactile switches under the generic `SW_Push` BOM value and record their function in the hidden `FUNCTION` field. This reflects that they are the same physical part while preserving schematic intent.

Mark through-hole headers DNP by default, while retaining their LCSC/MPN fields as sourcing evidence. `params.assemble=true` opts into fabrication assembly explicitly. This is a design default, not a claim that JLCPCB cannot assemble those parts.

Record LCSC, MPN, library type, provider, fetch date, and source URL in every block's `block.yaml`; fixture databases remain test/example data rather than supplier proof.

## Consequences

The regenerated ESP32 example has exactly three Extended BOM lines in fixture fitting: the ESP32 module, USB-C receptacle, and grouped tactile switches. This meets the run-2 target while keeping the example honest. Users who want fully assembled headers must opt in and accept the additional Extended assembly lines.

The passive defaults are only as current as their dated snapshot/evidence. Nothing in this decision proves electrical performance, footprint correctness, orientation, or hardware operation.
