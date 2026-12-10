---
name: pcbai-firmware
description: Consume PCBai pin maps, maintain firmware pin definitions, and report MCU pin conflicts back to hardware.
---

# PCBai Firmware

Use this skill when firmware needs accurate board connectivity or when schematic/net changes may affect firmware pin assignments.

## Inputs

- Project path and MCU reference designator (normally `U1`).
- Firmware source tree or pin-definition file when edits are in scope.
- Hardware constraints such as strapping pins, input-only pins, USB pins, boot/reset behavior, and voltage levels.

## Required method

1. Generate and read the board pin map:
   ```bash
   pcbai pinmap <project> --mcu-ref <REF> --json
   ```
   Inspect `pinmap.json`, `pins.h`, and `BOARD.md` at the returned output directory.
2. Cross-check the generated rows against the design graph when a pin matters:
   ```bash
   pcbai graph <project> --json
   ```
3. Update firmware pin definitions only within the manager-approved scope. Preserve existing project conventions.
4. Produce or update a bring-up checklist covering power rails, reset/boot, USB/UART, programming interface, GPIO, buses, and any hardware test points visible in the pin map.
5. Report conflicts back to hardware rather than working around them silently: strapping pins, input-only pins, USB pins, incorrect voltage domain, missing pull-up/down, boot/reset conflicts, or one net assigned to incompatible functions.

## Output format

Return:

- paths of generated/updated files;
- a pin table or concise list of changed definitions;
- bring-up checklist path/content summary;
- conflicts requiring hardware decisions.

## Stop conditions

Stop when the MCU ref is wrong or absent, the schematic does not identify pin numbers/names, voltage levels are unclear, or the requested firmware behavior conflicts with board connectivity.

## Never

- Never guess pin numbers from a module or chip family memory.
- Never treat generated `pins.h` as verified until it has been compared with schematic evidence.
- Never change schematic/PCB files.
- Never claim firmware was tested on hardware unless a real test was run and evidence is provided.
