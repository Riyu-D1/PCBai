# fast-test example

Small generated USB-C → 3.3 V regulator → indicator LED board. It is the second PCBai example: simpler than the ESP32-S3 breakout and useful for fast regression checks.

Status: software-generated draft only. It has not been ordered, assembled, or powered.

Validated on 2026-12-09 with KiCad 10.0.8:

- `kicad-cli sch erc fast-test.kicad_sch --output /tmp/fastcommit-erc.json --format json` — exit 0, 0 violations.
- `kicad-cli pcb drc fast-test.kicad_pcb --output /tmp/fastcommit-drc.json --format json` — exit 0, 0 violations, 0 unconnected items, 0 schematic-parity items.
- `pcbai gate run examples/fast-test --boards 5 --json` — `ready_for_signoff`, 0 unfitted lines, 0 blocking findings, estimated fixture parts cost $9.678 for qty 5.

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
pcbai generate examples/fast-test/spec.yaml --out examples/fast-test --route --overwrite
```
