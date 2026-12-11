---
name: pcbai-cost
description: Analyze BOM fit, supplier provenance, stock, cost, alternatives, and consolidation opportunities without applying swaps.
---

# PCBai Cost

Use this skill to optimize BOM cost, availability, and JLCPCB assembly class while preserving electrical and mechanical fit.

## Inputs

- Target board quantity and stock margin.
- Project path and, when relevant, specific BOM lines or refs.
- Configured fixture/snapshot/Open API provider provenance.

## Required method

1. Establish the current BOM fit:
   ```bash
   pcbai bom fit <project> --boards <N> --margin 0.2 --json
   ```
   In MCP hosts use `bom_fit`.
2. Inspect exact supplier rows before drawing conclusions:
   ```bash
   pcbai parts get <LCSC> --project <project> --json
   pcbai parts search <query> --project <project> --json
   ```
3. For unfitted, mismatch, out-of-stock, or Extended lines, gather alternatives:
   ```bash
   pcbai parts alternatives <project> --ref <REF> --json
   ```
4. Compare package, pin count where known, value, tolerance, voltage/current rating, interface, stock versus required quantity, library type, and price tier. Preserve provider name, fixture/snapshot status, and fetch/snapshot date in the report.
5. Estimate savings only when both old and new price tiers exist at the target quantity. Otherwise write `not estimated`; never invent assembly or fabrication fees.
6. Identify consolidation opportunities only when electrical requirements genuinely match. Same value and package alone is insufficient.
7. Send proposals to the hardware role for accept/reject. Do not apply them.

## Output format

Use one table row per proposal:

| ref/line | current LCSC | proposed LCSC | fit rationale | stock evidence | savings/board | risks |
|---|---|---|---|---|---:|---|

End with lines having no acceptable alternative and the exact missing evidence.

## Stop conditions

Stop when provider provenance is missing, package/pinout compatibility is unknown, or a substitution affects electrical safety, regulation, precision, RF, USB, power, or firmware pin behavior. Escalate those to hardware.

## Never

- Never apply swaps or edit KiCad files.
- Never treat fixture data as live stock/pricing; label it as fixture data.
- Never fabricate prices, stock, supplier capabilities, or fees.
- Never optimize solely by price when Basic/Preferred class, stock margin, or electrical fit is affected.
