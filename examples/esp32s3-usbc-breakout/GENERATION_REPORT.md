# Generation report

Project: `esp32s3-usbc-breakout`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 403
- Vias: 55
- Total track length: 1903.947 mm
- Longest routed net: +3V3 (146.545 mm)
- Nets using both copper layers: 20
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| J1 | USB_C_Receptacle | USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal | usb | 27.57 | 65.53 | 0 | Top | `edge_bottom` layout hint |
| R1 | 5.1k | R_0603_1608Metric | usb | 26.60 | 59.97 | 0 | Top | `free` layout hint |
| R2 | 5.1k | R_0603_1608Metric | usb | 29.70 | 59.94 | 0 | Top | `free` layout hint |
| U1 | ESD_Array_4CH | SOT-23-6 | usb | 28.57 | 57.41 | 0 | Top | `free` layout hint |
| U2 | AMS1117-3.3 | SOT-223-3_TabPin2 | reg | 35.14 | 46.02 | 0 | Top | `free` layout hint |
| C1 | 10uF | C_0603_1608Metric | reg | 31.99 | 50.81 | 0 | Top | `free` layout hint |
| C2 | 10uF | C_0603_1608Metric | reg | 28.99 | 46.02 | 180 | Top | `free` layout hint |
| U3 | ESP32-S3-WROOM-1 | ESP32-S3-WROOM-1 | mcu | 45.00 | 21.60 | 0 | Top | `center` layout hint |
| C3 | 100nF | C_0603_1608Metric | mcu | 33.50 | 24.76 | 180 | Top | `near_module` layout hint |
| C4 | 10uF | C_0603_1608Metric | mcu | 33.50 | 26.76 | 180 | Top | `near_module` layout hint |
| R3 | 10k | R_0603_1608Metric | mcu | 41.22 | 43.49 | 0 | Top | `near_module` layout hint |
| C5 | 1uF | C_0603_1608Metric | mcu | 44.28 | 43.28 | 0 | Top | `near_module` layout hint |
| J2 | Conn_01x15 | PinHeader_1x15_P2.54mm_Vertical | hdr1 | 80.73 | 35.06 | 0 | Top | `edge_right` layout hint |
| J3 | Conn_01x16 | PinHeader_1x16_P2.54mm_Vertical | hdr2 | 9.27 | 35.08 | 0 | Top | `edge_right` layout hint |
| R4 | 1k | R_0603_1608Metric | pwrled | 14.72 | 6.20 | 0 | Top | `free` layout hint |
| D1 | LED_red | LED_0603_1608Metric | pwrled | 15.54 | 8.20 | 0 | Top | `free` layout hint |
| R5 | 330 | R_0603_1608Metric | userled | 29.99 | 36.26 | 0 | Top | `free` layout hint |
| D2 | LED_red | LED_0603_1608Metric | userled | 30.82 | 34.26 | 0 | Top | `free` layout hint |
| SW1 | SW_Push | SW_Push_1P1T_NO_CK_KMR2 | boot | 38.19 | 63.20 | 0 | Top | `edge_bottom` layout hint |
| SW2 | SW_Push | SW_Push_1P1T_NO_CK_KMR2 | reset | 46.29 | 63.20 | 0 | Top | `edge_bottom` layout hint |
| R6 | 4.7k | R_0603_1608Metric | i2c | 22.76 | 31.82 | 0 | Top | `free` layout hint |
| R7 | 4.7k | R_0603_1608Metric | i2c | 24.55 | 34.13 | 0 | Top | `free` layout hint |
| J4 | Conn_01x06 | PinHeader_1x06_P2.54mm_Vertical | uart | 59.71 | 63.23 | 90 | Top | `edge_bottom` layout hint |
| H1 | MountingHole | MountingHole_3.2mm_M3 | mh | 5.00 | 5.00 | 0 | Top | `corner` layout hint |
| H2 | MountingHole | MountingHole_3.2mm_M3 | mh | 85.00 | 5.00 | 0 | Top | `corner` layout hint |
| H3 | MountingHole | MountingHole_3.2mm_M3 | mh | 5.00 | 65.00 | 0 | Top | `corner` layout hint |
| H4 | MountingHole | MountingHole_3.2mm_M3 | mh | 85.00 | 65.00 | 0 | Top | `corner` layout hint |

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
| U3 | ESP32-S3-WROOM-1 | C2913201 | ESP32-S3-WROOM-1-N8R8 | no |
| C3 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C4 | 10uF | C19702 | CL10A106KP8NNNC | no |
| R3 | 10k | C25804 | 0603WAF1002T5E | no |
| C5 | 1uF | C15849 | CL10A105KB8NNNC | no |
| J2 | Conn_01x15 | C725947 | X6511WV-15H-C60D30 | yes |
| J3 | Conn_01x16 | C725948 | X6511WV-16H-C60D30 | yes |
| R4 | 1k | C21190 | 0603WAF1001T5E | no |
| D1 | LED_red | C2286 | KT-0603R | no |
| R5 | 330 | C23138 | 0603WAF3300T5E | no |
| D2 | LED_red | C2286 | KT-0603R | no |
| SW1 | SW_Push | C99271 | KMR231GLFS | no |
| SW2 | SW_Push | C99271 | KMR231GLFS | no |
| R6 | 4.7k | C23162 | 0603WAF4701T5E | no |
| R7 | 4.7k | C23162 | 0603WAF4701T5E | no |
| J4 | Conn_01x06 | C37208 | 2.54-1x6PStraight pin | yes |
| H1 | MountingHole |  |  | no |
| H2 | MountingHole |  |  | no |
| H3 | MountingHole |  |  | no |
| H4 | MountingHole |  |  | no |

## Warnings

- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- copper zones refilled
- router wrote 403 trace segments/vias

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
