# Test fixtures

Fixture files are inputs for automated tests. They must stay small, labelled, and provenance-bearing.

## Parts fixtures

Fixture part rows must be small, hand-reviewable, and provenance-bearing. Record the supplier/source URL and retrieval timestamp in every SQLite row. Fixture data is marked `fixture=True` by the provider and must never be represented as live stock, live pricing, or hardware validation.

`parts/seed.sql` is the canonical text fixture used to build test SQLite databases. `parts/fast-test-fixture-parts.sql` and `parts/esp32s3-fixture-parts.sql` are the small deterministic example-gate fixtures used only by tests/CI.

## Third-party KiCad import fixtures

The B1 import validation downloads public KiCad projects at pinned commits; the project files are **not committed** here. Licences permit downloading/evaluation, but several are copyleft or hardware-specific licences, so redistribution in this repository is deliberately avoided. `scripts/validate-third-party.py` fetches only the listed sparse paths into the machine cache, copies them to a temporary workspace, injects an empty labelled fixture provider, and verifies open/graph/check/BOM fit/gate/BOM/CPL/Gerber export behavior without claiming orderability or hardware validity.

| Project | URL | Licence | Pinned commit | KiCad | Coverage |
|---|---|---|---|---|---|
| Megadesk IKEA desk controller | https://github.com/gcormier/megadesk | GPL-3.0 | `7498ff71d7918e106af0005eae96b092529e20e7` | 8 | custom symbol/footprint libraries |
| WS2812 WiFi controller | https://github.com/klein0r/pcb-ws2812-wifi-controller | MIT | `becf48ba00bd2d265ff2fd53a1c020a8aa84677a` | 8 | legacy rescued symbol cache |
| DSOXLAN oscilloscope module | https://github.com/aewallin/DSOXLAN | CERN-OHL-P-2.0 | `a58133b316b3bfef859ecf491f91e7306a87efad` | 9 | custom footprints and teardrops |
| PMW3610 sensor breakout | https://github.com/siderakb/pmw3610-pcb | CERN-OHL-P-2.0 | `02658835a74cb683d0237ab21a1538de79452a9e` | 9 | custom footprints and teardrops |
| YAMMU control board | https://github.com/Zergie/YAMMU | GPL-3.0 | `bfe1ad666c296ac6e6123b5046c372f5deeb8f4e` | 9 | 19-sheet hierarchy, schematic rule area, dense teardrops |
| OOMWOO main/phone board | https://github.com/makerspet/oomwoo-pcb | Apache-2.0 | `5433e5b8bdd7083abd6a4aca84bfb1d54a93ecd5` | 10 | 17-sheet hierarchy, text boxes, 349 placements |
| Nest Mini drop-in PCB | https://github.com/iMike78/nest-mini-drop-in-pcb | CERN-OHL-S-2.0 | `17d3002eb7b9ac2bf42477575e9a5fc6d1d4bdc7` | 10 | 7-sheet hierarchy, variants, alternate pin functions, dense teardrops |

The machine-readable copy is `third-party-projects.json`; keep the table and JSON in sync.
`jlc-open-api/` contains two clearly separated Open API fixtures. `component-detail-live-shape.json` is synthetic shape-only test data derived from public live-probing field evidence; it is not captured supplier data. `permission-denied-403-recorded.json` is a small real error response reported by an independent public integration and contains no credentials or component data. Neither file proves live price, stock, currency, or API permission approval.
`fab-review/real-public-cases.json` contains short attributed quotations from public JLCPCB review/rejection reports. They exist only as parser regression fixtures and are not fab rules, supplier data, or evidence about any PCBai-generated board.
