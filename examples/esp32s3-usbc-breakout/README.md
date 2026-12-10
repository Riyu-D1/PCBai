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

On 2026-12-10, KiCad 10.0.8 strict validation reported ERC violations: 0, DRC violations: 0, and DRC unconnected items: 0 under the re-fetched JLC 2-layer custom rules. Schematic parity still reports 89 `net_conflict` warnings because deliberately unlabelled point-to-point wires inside blocks get KiCad anonymous net names while the PCB carries PCBai design net names; this limitation is visible rather than hidden. PCBai's routing metrics are 55 vias, 403 segments, 1903.947 mm of track, and 0 unrouted items. This remains a software-generated draft, not hardware validation.

## Part-selection snapshot

On 2026-12-10 the generated fixture-backed BOM was refitted after Basic/Preferred-first block selection. PCBai's gate reported exactly 3 Extended BOM lines, 0 unfitted lines, 0 blocking findings, and an estimated fixture parts cost of $45.168 for quantity 5. The Extended lines are the ESP32-S3-WROOM module, USB-C connector, and green indicator LED; this meets the run-2 target but still requires human review. Through-hole headers are generated DNP by default unless `params.assemble=true` is set in the spec. Rotation corrections for U1 and U2 are community/unverified and do not remove the visual orientation check.

