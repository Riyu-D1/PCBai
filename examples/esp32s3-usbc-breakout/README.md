# ESP32-S3 USB-C breakout example

This is a generated KiCad 10 project. It is a draft example, not a validated hardware design.

## What is included

- `spec.yaml` — input contract for generation.
- `esp32s3-usbc-breakout.kicad_sch` / `.kicad_pcb` — generated, fully routed project.
- `pcbai.kicad_sym`, `pcbai.pretty/`, `sym-lib-table`, `fp-lib-table` — project-local KiCad libraries used by the generated files.
- `fixture-parts.sql` — a small labelled fixture subset. Basic/Preferred rows came from the public Bouni/JLCPCB parts snapshot fetched on 2026-12-09; Extended rows are seeded compatibility fixture rows with MPN/class facts checked through the unofficial EasyEDA endpoint on 2026-12-10. It is not live stock or pricing.

## Rebuild the fixture database

The SQLite database itself is intentionally not committed. Build it with Python:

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

Then the gate can use the fixture provider configured in `pcbai.yaml`:

```bash
pcbai gate run examples/esp32s3-usbc-breakout
```

## Validation snapshot

On 2026-12-10, KiCad 10.0.8 strict validation reported ERC violations: 0, DRC violations: 0, DRC unconnected items: 0, and schematic parity findings: 0 for this copy. The board was routed with external Freerouting and measures 46 vias, 392 segments, 1854.552 mm of track, and 0 unrouted items in PCBai's gate report. Its fitted fixture BOM has exactly three Extended lines: the ESP32 module, USB-C receptacle, and grouped tactile switches. Through-hole headers are DNP by default for hand soldering; `params.assemble=true` opts into fab assembly. This remains a software-generated draft, not hardware validation.
