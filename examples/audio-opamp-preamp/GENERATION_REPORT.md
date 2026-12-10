# Generation report

Project: `audio-opamp-preamp`
Generated deterministically by PCBai. This is design-generation evidence, not proof that the board works or was accepted by a fab.

## Quality metrics

- Routed copper segments: 69
- Vias: 7
- Total track length: 125.907 mm
- Longest routed net: amp_fb_a (34.667 mm)
- Nets using both copper layers: 1
- Unrouted logical nets reported by generation: 0

## Placement

| Ref | Value | Footprint | Block | X mm | Y mm | Rotation | Side | Placement reason |
|---|---|---|---|---:|---:|---:|---|---|
| J1 | Conn_01x02 | PinHeader_1x02_P2.54mm_Vertical | pwrin | 40.73 | 13.04 | 0 | Top | `edge_right` layout hint |
| U1 | NE5532DR | SOIC-8_3.9x4.9mm_P1.27mm | amp | 25.00 | 20.00 | 0 | Top | `center` layout hint |
| C1 | 1uF | C_0603_1608Metric | amp | 22.05 | 23.93 | 0 | Top | `free` layout hint |
| R1 | 100k | R_0603_1608Metric | amp | 25.16 | 23.88 | 0 | Top | `free` layout hint |
| R2 | 100k | R_0603_1608Metric | amp | 26.51 | 14.09 | 0 | Top | `free` layout hint |
| R3 | 100k | R_0603_1608Metric | amp | 23.34 | 14.24 | 0 | Top | `free` layout hint |
| C2 | 10uF | C_0603_1608Metric | amp | 23.51 | 12.48 | 0 | Top | `free` layout hint |
| R4 | 22k | R_0603_1608Metric | amp | 24.18 | 25.79 | 0 | Top | `free` layout hint |
| R5 | 10k | R_0603_1608Metric | amp | 26.54 | 12.09 | 0 | Top | `free` layout hint |
| C3 | 10uF | C_0603_1608Metric | amp | 27.80 | 25.66 | 0 | Top | `free` layout hint |
| C4 | 100nF | C_0603_1608Metric | amp | 27.48 | 16.09 | 0 | Top | `near_module` layout hint |
| C5 | 10uF | C_0603_1608Metric | amp | 24.48 | 16.09 | 180 | Top | `near_module` layout hint |
| J2 | Terminal_01x02 | TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal | input | 12.90 | 20.09 | 90 | Top | `edge_right` layout hint |
| J3 | Terminal_01x02 | TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal | output | 37.09 | 24.18 | 270 | Top | `edge_right` layout hint |

## Parts chosen

| Ref | Value | LCSC | MPN | DNP |
|---|---|---|---|---|
| J1 | Conn_01x02 |  |  | yes |
| U1 | NE5532DR | C7426 | NE5532DR | no |
| C1 | 1uF | C15849 | CL10A105KB8NNNC | no |
| R1 | 100k | C25803 | 0603WAF1003T5E | no |
| R2 | 100k | C25803 | 0603WAF1003T5E | no |
| R3 | 100k | C25803 | 0603WAF1003T5E | no |
| C2 | 10uF | C19702 | CL10A106KP8NNNC | no |
| R4 | 22k | C31850 | 0603WAF2202T5E | no |
| R5 | 10k | C25804 | 0603WAF1002T5E | no |
| C3 | 10uF | C19702 | CL10A106KP8NNNC | no |
| C4 | 100nF | C14663 | CC0603KRX7R9BB104 | no |
| C5 | 10uF | C19702 | CL10A106KP8NNNC | no |
| J2 | Terminal_01x02 | C5183929 | MKDS 1,5/ 2-5,08 | yes |
| J3 | Terminal_01x02 | C5183929 | MKDS 1,5/ 2-5,08 | yes |

## Warnings

- Audio preamp is a draft single-supply circuit using a decoupled VREF feedback reference so idle output stays near mid-rail; verify signal levels, capacitor polarity/type, gain, noise, and input protection
- Audio preamp is a draft single-supply circuit using a decoupled VREF feedback reference so idle output stays near mid-rail; verify signal levels, capacitor polarity/type, gain, noise, and input protection
- freerouting wrote 72 trace segments/vias
- Freerouting completed with 0 unrouted items; verify with KiCad DRC
- inserted 4 GND stitching vias
- copper zones refilled

## Human review required

Verify schematic intent, pinouts, supplier parts, polarities, high-current loops, RF/analog layout, creepage, thermal design, and fabrication outputs before ordering.
