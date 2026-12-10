# Generation report

Project: `rs485-can-interface`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 124
- Vias: 10
- Total track length: 343.003 mm
- Longest routed net: +3V3 (58.796 mm)
- Nets using both copper layers: 4
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| J1 | USB_C_Receptacle | USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal | usb | 27.57 | 40.53 | 0 | Top | `edge_bottom` layout hint |
| R1 | 5.1k | R_0603_1608Metric | usb | 26.60 | 34.97 | 0 | Top | `free` layout hint |
| R2 | 5.1k | R_0603_1608Metric | usb | 29.70 | 34.94 | 0 | Top | `free` layout hint |
| U1 | ESD_Array_4CH | SOT-23-6 | usb | 27.49 | 32.44 | 0 | Top | `free` layout hint |
| U2 | AMS1117-3.3 | SOT-223-3_TabPin2 | reg | 27.44 | 10.33 | 0 | Top | `free` layout hint |
| C1 | 10uF | C_0603_1608Metric | reg | 22.04 | 15.13 | 180 | Top | `free` layout hint |
| C2 | 10uF | C_0603_1608Metric | reg | 22.29 | 17.08 | 180 | Top | `free` layout hint |
| U3 | THVD1451DR | SOIC-8_3.9x4.9mm_P1.27mm | rs485 | 27.50 | 18.80 | 0 | Top | `center` layout hint |
| C3 | 100nF | C_0603_1608Metric | rs485 | 25.02 | 14.89 | 0 | Top | `near_module` layout hint |
| R3 | 120 | R_0603_1608Metric | rs485 | 32.95 | 15.00 | 0 | Top | `free` layout hint |
| R4 | 120 | R_0603_1608Metric | rs485 | 32.95 | 19.34 | 0 | Top | `free` layout hint |
| U4 | SN65HVD230DR | SOIC-8_3.9x4.9mm_P1.27mm | can | 27.50 | 26.20 | 0 | Top | `center` layout hint |
| C4 | 100nF | C_0603_1608Metric | can | 22.27 | 26.84 | 180 | Top | `near_module` layout hint |
| R5 | 120 | R_0603_1608Metric | can | 22.27 | 24.76 | 0 | Top | `free` layout hint |
| J2 | Terminal_01x04 | TerminalBlock_Phoenix_MKDS-1,5-4-5.08_1x04_P5.08mm_Horizontal | bus485 | 42.09 | 13.16 | -90 | Top | `edge_right` layout hint |
| J3 | Terminal_01x02 | TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal | buscan | 12.90 | 22.59 | 90 | Top | `edge_right` layout hint |
| J4 | Conn_01x06 | PinHeader_1x06_P2.54mm_Vertical | logic | 45.73 | 34.44 | 0 | Top | `edge_right` layout hint |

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
| U3 | THVD1451DR | C2671319 | THVD1451DR | no |
| C3 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| R3 | 120 | C22787 | 0603WAF1200T5E | no |
| R4 | 120 | C22787 | 0603WAF1200T5E | no |
| U4 | SN65HVD230DR | C12084 | SN65HVD230DR | no |
| C4 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| R5 | 120 | C22787 | 0603WAF1200T5E | no |
| J2 | Terminal_01x04 | C90087 | 1712805 | yes |
| J3 | Terminal_01x02 | C5183929 | MKDS 1,5/ 2-5,08 | yes |
| J4 | Conn_01x06 | C37208 | 2.54-1x6PStraight pin | yes |

## Warnings

- RS-485 draft omits fail-safe biasing and connector-specific protection; termination is optional because only one bus end should terminate
- CAN draft ties Rs to ground for high-speed mode and omits split termination/common-mode filtering; verify bus topology before ordering
- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- copper zones refilled
- router wrote 131 trace segments/vias

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
