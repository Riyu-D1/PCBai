# fast-test example

Small generated USB-C → 3.3 V regulator → indicator LED board. It is the second PCBai example: simpler than the ESP32-S3 breakout and useful for fast regression checks.

Status: software-generated draft only. It has not been ordered, assembled, or powered.

Validated on 2026-12-10 with KiCad 10.0.8:

- ERC: 0 violations.
- DRC: 0 violations and 0 unconnected items under the re-fetched JLC 2-layer custom rules.
- Schematic parity: 12 `net_conflict` warnings remain because deliberately unlabelled point-to-point wires inside blocks get KiCad anonymous net names while the PCB carries PCBai design net names. This is visible rather than hidden.
- PCBai routing metrics: 3 vias, 45 segments, 66.194 mm of track, 0 unrouted items.

Parts data comes from the dated public Bouni `kicad-jlcpcb-tools` snapshot, not a fixture default. Download or refresh it with:

```bash
pcbai parts update --force
```

Regenerate the project with:

```bash
pcbai generate examples/fast-test/spec.yaml --out examples/fast-test --overwrite --no-route
pcbai route examples/fast-test --router freerouting
```

Gate validation on 2026-12-10 used the Bouni `current-parts` snapshot published 2026-12-10 (834,178 rows, sha256 `2fbc5555fdeb684d99009a1f796c5937cb7d6f871b2e999aa5775c98036996e5` as downloaded here). It reported exactly 1 Extended BOM line, 0 unfitted lines, 0 blocking findings, and an estimated parts cost of $8.838 for quantity 5 (`parts cost (snapshot 2026-12-10)`). Rotation corrections shown by the gate are community/unverified unless explicitly recorded by a human.
