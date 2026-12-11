# Generation report

Project: `stm32g0-sensor-node`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 110
- Vias: 13
- Total track length: 284.404 mm
- Longest routed net: +3V3 (68.552 mm)
- Nets using both copper layers: 5
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| J1 | Conn_01x02 | PinHeader_1x02_P2.54mm_Vertical | pwrin | 40.73 | 8.04 | 0 | Top | `edge_right` layout hint |
| U1 | AMS1117-3.3 | SOT-223-3_TabPin2 | reg | 25.89 | 11.16 | 0 | Top | `free` layout hint |
| C1 | 10uF | C_0603_1608Metric | reg | 19.74 | 13.46 | 180 | Top | `free` layout hint |
| C2 | 10uF | C_0603_1608Metric | reg | 19.74 | 11.16 | 180 | Top | `free` layout hint |
| U2 | STM32G070CBT6 | LQFP-48_7x7mm_P0.5mm | mcu | 26.51 | 20.00 | 0 | Top | `center` layout hint |
| R1 | 10k | R_0603_1608Metric | mcu | 19.68 | 25.05 | 0 | Top | `free` layout hint |
| C3 | 100nF | C_0603_1608Metric | mcu | 19.85 | 19.25 | 180 | Top | `near_module` layout hint |
| C4 | 100nF | C_0603_1608Metric | mcu | 19.85 | 17.25 | 180 | Top | `near_module` layout hint |
| C5 | 4.7uF | C_0603_1608Metric | mcu | 19.85 | 21.25 | 180 | Top | `near_module` layout hint |
| C6 | 100nF | C_0603_1608Metric | mcu | 19.85 | 15.25 | 180 | Top | `near_module` layout hint |
| C7 | 100nF | C_0603_1608Metric | mcu | 19.71 | 23.12 | 0 | Top | `near_module` layout hint |
| J2 | Qwiic_SH_1x04 | JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal | qwiic | 10.78 | 19.90 | 90 | Top | `edge_right` layout hint |
| R2 | 4.7k | R_0603_1608Metric | i2c | 17.77 | 9.37 | 0 | Top | `free` layout hint |
| R3 | 4.7k | R_0603_1608Metric | i2c | 17.95 | 7.50 | 0 | Top | `free` layout hint |
| J3 | Conn_01x08 | PinHeader_1x08_P2.54mm_Vertical | hdr | 40.73 | 24.25 | 0 | Top | `edge_right` layout hint |
| R4 | 330 | R_0603_1608Metric | led | 33.24 | 26.11 | 0 | Top | `free` layout hint |
| D1 | LED_red | LED_0603_1608Metric | led | 34.07 | 24.11 | 0 | Top | `free` layout hint |

## Parts chosen

| Ref | Value | LCSC | MPN | DNP |
|---|---|---|---|---|
| J1 | Conn_01x02 |  |  | yes |
| U1 | AMS1117-3.3 | C6186 | AMS1117-3.3 | no |
| C1 | 10uF | C19702 | CL10A106KP8NNNC | no |
| C2 | 10uF | C19702 | CL10A106KP8NNNC | no |
| U2 | STM32G070CBT6 | C529338 | STM32G070CBT6 | no |
| R1 | 10k | C25804 | 0603WAF1002T5E | no |
| C3 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C4 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C5 | 4.7uF | C19666 | CL10A475KO8NNNC | no |
| C6 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C7 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| J2 | Qwiic_SH_1x04 | C160404 | SM04B-SRSS-TB(LF)(SN) | no |
| R2 | 4.7k | C23162 | 0603WAF4701T5E | no |
| R3 | 4.7k | C23162 | 0603WAF4701T5E | no |
| J3 | Conn_01x08 |  |  | yes |
| R4 | 330 | C23138 | 0603WAF3300T5E | no |
| D1 | LED_red | C2286 | KT-0603R | no |

## Warnings

- STM32G0 core draft has no crystal or boot-mode jumper; verify boot configuration, reset, and decoupling before ordering
- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- copper zones refilled
- router wrote 121 trace segments/vias

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
