# fast-test example

Small generated USB-C → 3.3 V regulator → indicator LED board. It is the second PCBai example: simpler than the ESP32-S3 breakout and useful for fast regression checks.

Status: software-generated draft only. It has not been ordered, assembled, or powered.

Validated on 2026-12-10 with KiCad 10.0.8 strict checks:

- ERC: 0 violations.
- DRC: 0 violations, 0 unconnected items, 0 schematic-parity items.
- `pcbai gate run examples/fast-test --boards 5 --json`: `ready_for_signoff`, 0 unfitted lines, 1 Extended line (the USB-C receptacle), estimated fixture parts cost $8.844 for qty 5.
- PCBai routing metrics: 3 vias, 45 segments, 66.194 mm of track, 0 unrouted items.

The parts database is a labelled fixture subset. Basic/Preferred rows came from the public Bouni `kicad-jlcpcb-tools` snapshot; Extended rows are seeded compatibility fixture rows with MPN/class facts checked through the unofficial EasyEDA endpoint. It is not live stock or pricing. `fixture-parts.sqlite` is intentionally not committed. Rebuild it with:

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
pcbai generate examples/fast-test/spec.yaml --out examples/fast-test --route --overwrite
```
