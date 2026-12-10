# JLCPCB BOM and CPL formats

This is the narrow interchange format PCBai emits for JLCPCB assembly review. It is based on JLCPCB's public KiCad export guide and cross-checked against the documented behavior of Fabrication Toolkit. URLs were fetched on 2026-12-09:

- <https://jlcpcb.com/help/article/how-to-generate-the-bom-and-centroid-file-from-kicad>
- <https://github.com/bennymeg/Fabrication-Toolkit>

## BOM CSV

Required header:

```csv
Comment,Designator,Footprint,LCSC Part #
```

Rules:

- `Comment`: component value or descriptive comment, for example `10k` or `100nF`.
- `Designator`: comma- or space-joined reference designators covered by the line, consistently ordered. PCBai must preserve enough information to trace each designator back to the schematic component.
- `Footprint`: footprint or package text as intended for assembly review.
- `LCSC Part #`: LCSC/JLCPCB part number when explicitly assigned. Leave blank when unknown; never invent a part number.
- UTF-8 CSV with RFC-style quoting. A field containing a comma, quote, or newline must be quoted.
- DNP components are excluded by default. If an operator deliberately exports them, the output filename and accompanying report must say so.

Example shape only; values are illustrative and are not part recommendations:

```csv
Comment,Designator,Footprint,LCSC Part #
10k,"R1,R2",0603,
100nF,C1,0603,
```

## CPL / centroid / pick-and-place CSV

Required header:

```csv
Designator,Mid X,Mid Y,Rotation,Layer
```

Rules:

- `Designator`: one component reference per row.
- `Mid X`, `Mid Y`: component placement midpoint in millimetres. PCBai must not silently convert units.
- `Rotation`: degrees in the orientation expected by the assembler after applying documented per-footprint corrections.
- `Layer`: `Top` or `Bottom` in PCBai's normalized output. If a downstream importer requires `T`/`B`, conversion must happen in one tested adapter, not ad hoc.
- Coordinates must come from actual PCB placement data. Missing coordinates are an error, not zero.
- Rotation corrections and centroid offsets are rules data with provenance. Unverified corrections must be reported as low-confidence or absent, not treated as validated.

Example shape only; coordinates are illustrative:

```csv
Designator,Mid X,Mid Y,Rotation,Layer
R1,12.5000,8.2500,0,Top
U1,31.7500,22.1000,90,Top
```

## Validation expectations

PCBai export validation should check at least:

1. Required headers exactly match the documented columns.
2. Every BOM designator resolves to exactly one component.
3. Quantity implied by grouped designators matches the BOM line quantity.
4. Every fitted SMD assembly component intended for placement appears in CPL exactly once.
5. CPL units are millimetres and layer values are recognized.
6. LCSC identifiers, stock, prices, and lifecycle fields are never fabricated when source data is missing.

Passing these checks means only that the files are internally consistent and shaped as documented. It does not prove assembler acceptance, correct rotation, availability, or board correctness.
