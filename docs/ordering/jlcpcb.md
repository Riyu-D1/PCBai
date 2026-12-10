# JLCPCB upload walkthrough

PCBai prepares the three files used by JLCPCB's PCB + assembly order flow:

1. the Gerber/drill zip (`*-gerbers.zip`),
2. `BOM.csv`,
3. `CPL.csv`.

Run the upload validator before opening JLCPCB:

```bash
pcbai release <release-directory-or-zip> --check --json
```

The validator checks that the zip has root-level Gerber/drill files only, front/back copper, solder mask, silkscreen, `Edge_Cuts`, a consecutive inner-copper set when inner layers exist, at least one Excellon drill file, no duplicate files, and no documentation/courtyard/job-file strays. It also checks the exact BOM and CPL headers produced by PCBai. Passing this check means only that the files are structurally ready to upload; it does **not** mean JLCPCB accepted them or that the board will work.

## Human upload checklist

In JLCPCB's own preview and assembly pages, compare these items before paying or ordering:

- **Board dimensions and outline:** dimensions match the KiCad `Edge.Cuts` rectangle and any cutouts/slots are visible.
- **Layer count:** JLCPCB detects the same copper count as the KiCad board (2-layer versus 4-layer).
- **Copper/mask/silkscreen previews:** copper is present on the correct sides; silkscreen reference designators are not mirrored or on the wrong side.
- **Drill preview:** holes line up with pads; plated and non-plated holes are not interchanged.
- **BOM rows:** each designator group, value, footprint, and LCSC part number matches the signed gate report.
- **CPL placement:** parts sit on the intended pads, on the intended side, and with the intended rotation.
- **Polarized parts:** compare pin-1 orientation in JLCPCB's viewer with every linked `pin1/pin1-<REF>.svg` card and with the datasheet/footprint marking.
- **Rotation corrections:** use only corrections marked `verified` in the gate report; treat `community` or `none` as requiring human inspection.
- **Price/availability:** re-check JLCPCB's live price and stock because PCBai snapshot rows are dated cache data, not live supplier data.

Do not record `ordered`, `received`, `powered`, or `working` in project documentation unless the corresponding real-world event actually happened. Record it explicitly with:

```bash
pcbai events add ordered <project> --note "JLCPCB order number …" --json
```

Use `received`, `powered`, or `working` only when that physical event has occurred. PCBai must never infer those events from a signed gate, upload, payment page, or generated files.
