# ESP32-S3 USB-C breakout example

This is a generated KiCad 10 project. It is a draft example, not a validated hardware design.

## What is included

- `spec.yaml` — input contract for generation.
- `esp32s3-usbc-breakout.kicad_sch` / `.kicad_pcb` — generated, fully routed project.
- `pcbai.kicad_sym`, `pcbai.pretty/`, `sym-lib-table`, `fp-lib-table` — project-local KiCad libraries used by the generated files.
- `fixture-parts.sql` — a small labelled fixture subset copied from the public Bouni/JLCPCB parts snapshot fetched on 2026-12-09. It is not live stock or pricing.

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

On 2026-12-09, `kicad-cli` 10.0.8 reported ERC violations: 0, DRC errors: 0, DRC unconnected items: 0, and schematic parity findings: 0 for this copy. KiCad still reports one warning: the ESP32 footprint does not exactly match its project-library copy. That warning is visible in `docs/progress.md`; it is not hidden or treated as hardware validation.
