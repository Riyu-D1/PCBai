# Generation report

Project: `lipo-3v3-power`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 151
- Vias: 10
- Total track length: 220.42 mm
- Longest routed net: +5V (54.782 mm)
- Nets using both copper layers: 2
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| J1 | USB_C_Receptacle | USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal | usb | 20.07 | 35.53 | 0 | Top | `edge_bottom` layout hint |
| R1 | 5.1k | R_0603_1608Metric | usb | 19.10 | 29.97 | 0 | Top | `free` layout hint |
| R2 | 5.1k | R_0603_1608Metric | usb | 22.20 | 29.94 | 0 | Top | `free` layout hint |
| U1 | ESD_Array_4CH | SOT-23-6 | usb | 19.99 | 27.44 | 0 | Top | `free` layout hint |
| D1 | SMBJ5.0CA | D_SMB | tvs | 31.54 | 32.75 | 0 | Top | `edge_bottom` layout hint |
| U2 | TP4056-42-ESOP8 | SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm_ThermalVias | chg | 17.34 | 17.30 | 0 | Top | `center` layout hint |
| U3 | DW01A | SOT-23-6 | chg | 27.29 | 13.62 | 0 | Top | `near_module` layout hint |
| Q1 | FS8205A | SOT-23-6 | chg | 23.16 | 14.88 | 0 | Top | `near_module` layout hint |
| R3 | 2k | R_0603_1608Metric | chg | 16.31 | 13.49 | 0 | Top | `free` layout hint |
| R4 | 1k | R_0603_1608Metric | chg | 19.39 | 13.41 | 0 | Top | `free` layout hint |
| R5 | 470 | R_0603_1608Metric | chg | 25.95 | 18.32 | 0 | Top | `free` layout hint |
| C1 | 10uF | C_0603_1608Metric | chg | 12.10 | 17.30 | 180 | Top | `free` layout hint |
| C2 | 100nF | C_0603_1608Metric | chg | 28.00 | 16.45 | 0 | Top | `near_module` layout hint |
| U4 | SY8088AAC | SOT-23-5 | buck | 17.34 | 23.70 | 0 | Top | `center` layout hint |
| L1 | 2.2uH | L_Sunlord_SWPA6045S | buck | 11.71 | 24.65 | 0 | Top | `near_module` layout hint |
| C3 | 4.7uF | C_0603_1608Metric | buck | 22.86 | 20.65 | 0 | Top | `free` layout hint |
| C4 | 10uF | C_0603_1608Metric | buck | 21.09 | 23.70 | 0 | Top | `free` layout hint |
| R6 | 100k | R_0603_1608Metric | buck | 16.06 | 28.96 | 0 | Top | `free` layout hint |
| R7 | 22k | R_0603_1608Metric | buck | 23.66 | 25.70 | 0 | Top | `free` layout hint |
| J2 | Terminal_01x02 | TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal | batt | 37.09 | 11.09 | 270 | Top | `edge_right` layout hint |
| J3 | Terminal_01x02 | TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal | out | 37.09 | 24.75 | 270 | Top | `edge_right` layout hint |

## Parts chosen

| Ref | Value | LCSC | MPN | DNP |
|---|---|---|---|---|
| J1 | USB_C_Receptacle | C5184243 | USB4105-GF-A-120 | no |
| R1 | 5.1k | C23186 | 0603WAF5101T5E | no |
| R2 | 5.1k | C23186 | 0603WAF5101T5E | no |
| U1 | ESD_Array_4CH | C7420376 | SRV05-4 | no |
| D1 | SMBJ5.0CA | C78424 | SMBJ5.0CA/TR13 | no |
| U2 | TP4056-42-ESOP8 | C16581 | TP4056-42-ESOP8 | no |
| U3 | DW01A | C351410 | DW01A | no |
| Q1 | FS8205A | C908265 | FS8205A | no |
| R3 | 2k | C22975 | 0603WAF2001T5E | no |
| R4 | 1k | C21190 | 0603WAF1001T5E | no |
| R5 | 470 |  |  | no |
| C1 | 10uF | C19702 | CL10A106KP8NNNC | no |
| C2 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| U4 | SY8088AAC | C79313 | SY8088AAC | no |
| L1 | 2.2uH | C83455 | SWPA6045S2R2MT | no |
| C3 | 4.7uF | C19666 | CL10A475KO8NNNC | no |
| C4 | 10uF | C19702 | CL10A106KP8NNNC | no |
| R6 | 100k | C25803 | 0603WAF1003T5E | no |
| R7 | 22k | C31850 | 0603WAF2202T5E | no |
| J2 | Terminal_01x02 | C5183929 | MKDS 1,5/ 2-5,08 | yes |
| J3 | Terminal_01x02 | C5183929 | MKDS 1,5/ 2-5,08 | yes |

## Warnings

- TVS input protection is a single bidirectional SMB part; verify standoff voltage, surge path, connector pinout, and whether series impedance is required
- Li-ion charger/protection draft: B- is the cell-side pack negative and OUT- is the protected system negative; verify cell chemistry, charge current, thermistor use, DW01A/FS8205A pinout, current-sense orientation, and protection wiring against the selected datasheets before use
- SY8088 power stage is a draft: verify feedback values, inductor saturation current, input/output capacitance, dropout behavior near an empty Li-ion cell, and switch-node layout before ordering
- TVS input protection is a single bidirectional SMB part; verify standoff voltage, surge path, connector pinout, and whether series impedance is required
- Li-ion charger/protection draft: B- is the cell-side pack negative and OUT- is the protected system negative; verify cell chemistry, charge current, thermistor use, DW01A/FS8205A pinout, current-sense orientation, and protection wiring against the selected datasheets before use
- SY8088 power stage is a draft: verify feedback values, inductor saturation current, input/output capacitance, dropout behavior near an empty Li-ion cell, and switch-node layout before ordering
- freerouting wrote 159 trace segments/vias
- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- inserted 2 GND stitching vias
- copper zones refilled

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
