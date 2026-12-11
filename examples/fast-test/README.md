# fast-test example

Small generated USB-C → 3.3 V regulator → indicator LED board. It is the second PCBai example: simpler than the ESP32-S3 breakout and useful for fast regression checks.

Status: software-generated draft only. It has not been ordered, assembled, or powered.

Validated on 2026-12-10 with KiCad 10.0.8:

- ERC: 0 violations.
- DRC: 0 violations and 0 unconnected items under the re-fetched JLC 2-layer custom rules.
- Schematic parity: 12 `net_conflict` warnings remain because deliberately unlabelled point-to-point wires inside blocks get KiCad anonymous net names while the PCB carries PCBai design net names. This is visible rather than hidden.
- PCBai routing metrics: 3 vias, 45 segments, 66.194 mm of track, 0 unrouted items.

The parts database is a labelled fixture subset extracted from the public Bouni `kicad-jlcpcb-tools` snapshot; it is not live stock or pricing. `fixture-parts.sqlite` is intentionally not committed. Rebuild it with:

```bash
python3 - <<'PY'
import sqlite3
sql = open('fixture-parts.sql').read()
conn = sqlite3.connect('fixture-parts.sqlite')
conn.executescript(sql)
conn.commit()
conn.close()
PY
```

Regenerate the project with:

```bash
pcbai generate examples/fast-test/spec.yaml --out examples/fast-test --overwrite --no-route
pcbai route examples/fast-test --router freerouting
```

Part-selection snapshot from the same date: the fixture-backed gate reported exactly 1 Extended BOM line, 0 unfitted lines, 0 blocking findings, and an estimated fixture parts cost of $8.844 for quantity 5. Rotation corrections shown by the gate are community/unverified unless explicitly recorded by a human.
