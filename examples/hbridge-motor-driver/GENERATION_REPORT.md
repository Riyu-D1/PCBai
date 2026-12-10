# Generation report

Project: `hbridge-motor-driver`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 35
- Vias: 8
- Total track length: 128.276 mm
- Longest routed net: drv_VM (32.182 mm)
- Nets using both copper layers: 3
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| U1 | DRV8871DDAR | Texas_HTSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.95x4.9mm_Mask2.4x3.1mm_ThermalVias | drv | 25.00 | 20.00 | 0 | Top | `center` layout hint |
| R1 | 10k | R_0603_1608Metric | drv | 24.58 | 14.35 | 0 | Top | `free` layout hint |
| C1 | 100nF | C_0603_1608Metric | drv | 27.16 | 16.16 | 0 | Top | `near_module` layout hint |
| C2 | 10uF | C_0603_1608Metric | drv | 24.12 | 16.16 | 0 | Top | `near_module` layout hint |
| J1 | Terminal_01x02 | TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal | power | 37.09 | 14.34 | -90 | Top | `edge_right` layout hint |
| J2 | Terminal_01x02 | TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal | motor | 12.90 | 20.09 | 90 | Top | `edge_right` layout hint |
| J3 | Conn_01x03 | PinHeader_1x03_P2.54mm_Vertical | ctrl | 40.73 | 26.73 | 0 | Top | `edge_right` layout hint |

## Parts chosen

| Ref | Value | LCSC | MPN | DNP |
|---|---|---|---|---|
| U1 | DRV8871DDAR | C75864 | DRV8871DDAR | no |
| R1 | 10k | C25804 | 0603WAF1002T5E | no |
| C1 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C2 | 10uF | C19702 | CL10A106KP8NNNC | no |
| J1 | Terminal_01x02 | C5183929 | MKDS 1,5/ 2-5,08 | yes |
| J2 | Terminal_01x02 | C5183929 | MKDS 1,5/ 2-5,08 | yes |
| J3 | Conn_01x03 |  |  | yes |

## Warnings

- DRV8871 draft uses 10k ILIM and minimal local capacitance; verify current limit, motor bulk capacitance, thermal copper, and flyback behavior
- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- copper zones refilled
- router wrote 39 trace segments/vias

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
