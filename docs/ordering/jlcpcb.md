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

The owner-only next validation step is to use the newest generated ESP32-S3 example package. Do not pay and do not place an order:

```bash
RELEASE=$(ls -d examples/esp32s3-usbc-breakout/order/v* | sort | tail -1)
pcbai release "$RELEASE" --check --json
ls "$RELEASE/esp32s3-usbc-breakout-gerbers.zip" "$RELEASE/BOM.csv" "$RELEASE/CPL.csv"
```

Upload exactly those three files to JLCPCB's order form in a private browser session. Stop before payment. Record only what the human observed in JLCPCB's DFM/preview; never infer acceptance from the local validator:

```bash
pcbai events add dfm_preview_checked examples/esp32s3-usbc-breakout \
  --note "JLCPCB preview accepted or rejected <date>; exact human observation; no payment/order" \
  --json
```

If any file was actually ordered later, record that separate physical/commercial event with `ordered` only after it happened. A positive `dfm_preview_checked` note is not an order, not fabrication acceptance of production intent, and not hardware evidence; ADR 0021 records this event-type decision.

Event records are board-specific evidence. They are refused in directories containing multiple independent KiCad projects because the project metadata file is directory-scoped; move each board into its own directory before recording preview/hardware events.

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
