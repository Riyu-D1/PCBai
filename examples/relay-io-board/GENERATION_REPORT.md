# Generation report

Project: `relay-io-board`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 63
- Vias: 8
- Total track length: 263.41 mm
- Longest routed net: +5V (58.906 mm)
- Nets using both copper layers: 2
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| J1 | Conn_01x04 | PinHeader_1x04_P2.54mm_Vertical | ctrl | 50.73 | 15.58 | 0 | Top | `edge_right` layout hint |
| K1 | G5V-1-DC5 | Relay_SPDT_Omron_G5V-1 | r1 | 30.00 | 17.60 | 0 | Top | `center` layout hint |
| Q1 | 2N7002 | SOT-23 | r1 | 36.08 | 15.09 | 0 | Top | `near_module` layout hint |
| D1 | SS14 | D_SMA | r1 | 32.09 | 9.34 | 0 | Top | `near_module` layout hint |
| R1 | 1k | R_0603_1608Metric | r1 | 37.82 | 17.84 | 0 | Top | `free` layout hint |
| R2 | 100k | R_0603_1608Metric | r1 | 36.49 | 12.25 | 0 | Top | `free` layout hint |
| K2 | G5V-1-DC5 | Relay_SPDT_Omron_G5V-1 | r2 | 30.00 | 32.40 | 0 | Top | `center` layout hint |
| Q2 | 2N7002 | SOT-23 | r2 | 36.08 | 29.89 | 0 | Top | `near_module` layout hint |
| D2 | SS14 | D_SMA | r2 | 32.09 | 40.64 | 0 | Top | `near_module` layout hint |
| R3 | 1k | R_0603_1608Metric | r2 | 37.82 | 24.70 | 0 | Top | `free` layout hint |
| R4 | 100k | R_0603_1608Metric | r2 | 36.49 | 27.00 | 0 | Top | `free` layout hint |
| J2 | Terminal_01x03 | TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal | out1 | 12.90 | 24.88 | 90 | Top | `edge_right` layout hint |
| J3 | Terminal_01x03 | TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal | out2 | 47.09 | 31.79 | -90 | Top | `edge_right` layout hint |

## Parts chosen

| Ref | Value | LCSC | MPN | DNP |
|---|---|---|---|---|
| J1 | Conn_01x04 | C124378 | B-2100S04P-A110 | yes |
| K1 | G5V-1-DC5 | C28695 | G5V-1 DC5 | no |
| Q1 | 2N7002 | C8545 | 2N7002 | no |
| D1 | SS14 | C2480 | SS14 | no |
| R1 | 1k | C21190 | 0603WAF1001T5E | no |
| R2 | 100k | C25803 | 0603WAF1003T5E | no |
| K2 | G5V-1-DC5 | C28695 | G5V-1 DC5 | no |
| Q2 | 2N7002 | C8545 | 2N7002 | no |
| D2 | SS14 | C2480 | SS14 | no |
| R3 | 1k | C21190 | 0603WAF1001T5E | no |
| R4 | 100k | C25803 | 0603WAF1003T5E | no |
| J2 | Terminal_01x03 | C91154 | 1729131 | yes |
| J3 | Terminal_01x03 | C91154 | 1729131 | yes |

## Warnings

- Relay draft assumes G5V-1 5V coil and the datasheet bottom-view pinout; verify NO/NC orientation, contact rating, isolation/creepage, and coil supply before use
- Relay draft assumes G5V-1 5V coil and the datasheet bottom-view pinout; verify NO/NC orientation, contact rating, isolation/creepage, and coil supply before use
- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- copper zones refilled
- router wrote 63 trace segments/vias

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
