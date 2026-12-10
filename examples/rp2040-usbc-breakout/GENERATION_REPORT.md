# Generation report

Project: `rp2040-usbc-breakout`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 303
- Vias: 31
- Total track length: 731.639 mm
- Longest routed net: +3V3 (97.24 mm)
- Nets using both copper layers: 15
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| J1 | USB_C_Receptacle | USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal | usb | 15.32 | 40.53 | 0 | Top | `edge_bottom` layout hint |
| R1 | 5.1k | R_0603_1608Metric | usb | 14.35 | 34.97 | 0 | Top | `free` layout hint |
| R2 | 5.1k | R_0603_1608Metric | usb | 17.45 | 34.94 | 0 | Top | `free` layout hint |
| U1 | ESD_Array_4CH | SOT-23-6 | usb | 16.40 | 32.24 | 0 | Top | `free` layout hint |
| U2 | AMS1117-3.3 | SOT-223-3_TabPin2 | reg | 29.13 | 32.25 | 0 | Top | `free` layout hint |
| C1 | 10uF | C_0603_1608Metric | reg | 22.98 | 34.55 | 180 | Top | `free` layout hint |
| C2 | 10uF | C_0603_1608Metric | reg | 22.98 | 32.25 | 180 | Top | `free` layout hint |
| U3 | RP2040 | QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm | mcu | 23.48 | 22.50 | 0 | Top | `center` layout hint |
| U4 | W25Q32JVSSIQ | SOIC-8_5.3x5.3mm_P1.27mm | mcu | 23.20 | 15.44 | 0 | Top | `near_module` layout hint |
| Y1 | 12MHz | Crystal_SMD_3225-4Pin_3.2x2.5mm | mcu | 22.53 | 28.48 | 0 | Top | `near_module` layout hint |
| R3 | 10k | R_0603_1608Metric | mcu | 29.22 | 26.85 | 0 | Top | `free` layout hint |
| C3 | 18pF | C_0603_1608Metric | mcu | 18.82 | 27.74 | 0 | Top | `near_module` layout hint |
| C4 | 18pF | C_0603_1608Metric | mcu | 26.22 | 27.69 | 0 | Top | `near_module` layout hint |
| C5 | 1uF | C_0603_1608Metric | mcu | 17.73 | 23.65 | 0 | Top | `near_module` layout hint |
| C6 | 100nF | C_0603_1608Metric | mcu | 29.12 | 21.00 | 0 | Top | `near_module` layout hint |
| C7 | 100nF | C_0603_1608Metric | mcu | 29.12 | 23.00 | 0 | Top | `near_module` layout hint |
| C8 | 100nF | C_0603_1608Metric | mcu | 29.37 | 19.00 | 0 | Top | `near_module` layout hint |
| C9 | 10uF | C_0603_1608Metric | mcu | 29.12 | 25.00 | 0 | Top | `near_module` layout hint |
| J2 | Conn_01x12 | PinHeader_1x12_P2.54mm_Vertical | hdr | 45.73 | 20.49 | 0 | Top | `edge_right` layout hint |
| J3 | Conn_01x05 | PinHeader_1x05_P2.54mm_Vertical | swd | 29.99 | 38.23 | 90 | Top | `edge_bottom` layout hint |
| R4 | 330 | R_0603_1608Metric | led | 32.17 | 21.90 | 0 | Top | `free` layout hint |
| D1 | LED_red | LED_0603_1608Metric | led | 32.99 | 19.90 | 0 | Top | `free` layout hint |
| SW1 | SW_Push | SW_Push_1P1T_NO_CK_KMR2 | reset | 42.14 | 38.20 | 0 | Top | `edge_bottom` layout hint |

## Parts chosen

| Ref | Value | LCSC | MPN | DNP |
|---|---|---|---|---|
| J1 | USB_C_Receptacle | C5184243 | USB4105-GF-A-120 | no |
| R1 | 5.1k | C23186 | 0603WAF5101T5E | no |
| R2 | 5.1k | C23186 | 0603WAF5101T5E | no |
| U1 | ESD_Array_4CH | C7420376 | SRV05-4 | no |
| U2 | AMS1117-3.3 | C6186 | AMS1117-3.3 | no |
| C1 | 10uF | C19702 | CL10A106KP8NNNC | no |
| C2 | 10uF | C19702 | CL10A106KP8NNNC | no |
| U3 | RP2040 | C2040 | RP2040 | no |
| U4 | W25Q32JVSSIQ | C82344 | W25Q32JVSSIQ | no |
| Y1 | 12MHz | C9002 | X322512MSB4SI | no |
| R3 | 10k | C25804 | 0603WAF1002T5E | no |
| C3 | 18pF | C1647 | CL10C180JB8NNNC | no |
| C4 | 18pF | C1647 | CL10C180JB8NNNC | no |
| C5 | 1uF | C15849 | CL10A105KB8NNNC | no |
| C6 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C7 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C8 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C9 | 10uF | C19702 | CL10A106KP8NNNC | no |
| J2 | Conn_01x12 |  |  | yes |
| J3 | Conn_01x05 |  |  | yes |
| R4 | 330 | C23138 | 0603WAF3300T5E | no |
| D1 | LED_red | C2286 | KT-0603R | no |
| SW1 | SW_Push | C99271 | KMR231GLFS | no |

## Warnings

- RP2040 core uses a minimal decoupling/reset implementation; verify against the Raspberry Pi hardware design guide before ordering
- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- copper zones refilled
- router wrote 329 trace segments/vias

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
