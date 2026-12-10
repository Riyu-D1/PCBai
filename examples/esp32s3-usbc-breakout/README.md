# ESP32-S3 USB-C breakout example

This is a generated KiCad 10 project. It is a draft example, not a validated hardware design.

## What is included

- `spec.yaml` — input contract for generation.
- `esp32s3-usbc-breakout.kicad_sch` / `.kicad_pcb` — generated, fully routed project.
- `pcbai.kicad_sym`, `pcbai.pretty/`, `sym-lib-table`, `fp-lib-table` — project-local KiCad libraries used by the generated files.

## Parts data

Parts data comes from the dated public Bouni `kicad-jlcpcb-tools` snapshot, not a fixture default. Download or refresh it with:

```bash
pcbai parts update --force
```

Then run the gate:

```bash
pcbai gate run examples/esp32s3-usbc-breakout
```

## Validation snapshot

On 2026-12-10, KiCad 10.0.8 strict validation reported ERC violations: 0, DRC violations: 0, and DRC unconnected items: 0 under the re-fetched JLC 2-layer custom rules. Schematic parity still reports 89 `net_conflict` warnings because deliberately unlabelled point-to-point wires inside blocks get KiCad anonymous net names while the PCB carries PCBai design net names; this limitation is visible rather than hidden. PCBai's routing metrics are 55 vias, 403 segments, 1903.947 mm of track, and 0 unrouted items. This remains a software-generated draft, not hardware validation.

## Part-selection snapshot

Gate validation on 2026-12-10 used the Bouni `current-parts` snapshot published 2026-12-10 (834,178 rows, sha256 `2fbc5555fdeb684d99009a1f796c5937cb7d6f871b2e999aa5775c98036996e5` as downloaded here). It reported exactly 3 Extended BOM lines, 0 unfitted lines, 0 blocking findings, and an estimated parts cost of $45.15 for quantity 5 (`parts cost (snapshot 2026-12-10)`). The Extended lines are the ESP32-S3-WROOM module, USB-C connector, and tactile switches. Through-hole headers are generated DNP by default unless `params.assemble=true` is set in the spec. Rotation corrections for U1 and U2 are community/unverified and do not remove the visual orientation check.
