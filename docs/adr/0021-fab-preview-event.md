# ADR 0021: Separate fab-preview observations from hardware events

Status: Accepted, 2026-12-10.

## Context

The run-2 Definition of Done requires the owner to upload the ESP32 example's release zip, BOM, and CPL to JLCPCB's preview without paying, then record whether the preview accepts the files through `pcbai events add`. The existing event vocabulary only contained `ordered`, `received`, `powered`, and `working`. Using `ordered` for a successful preview would be false because no payment or order occurred; omitting the event would make the required human evidence impossible to represent.

## Decision

Add `dfm_preview_checked` as a distinct human-recorded project event. It means only that a human observed a fab DFM/preview outcome and wrote that observation in the note. It does not mean that files were ordered, production output was accepted, a board was fabricated, or hardware works.

The hardware/commercial event types remain exactly `ordered`, `received`, `powered`, and `working`. Those remain the only supported sources of hardware status claims. Agents must not record any event type unless the user explicitly confirms the real-world event or observation already happened.

## Consequences

- The owner can record the required no-payment JLCPCB preview result without making a false ordering claim.
- Reports must not treat `dfm_preview_checked` as trust evidence equivalent to a powered board. At most it is evidence that one human saw one preview outcome on one date.
- If JLCPCB later provides a machine-readable preview artifact, a future importer can reference it in the note, but PCBai still must not contact JLCPCB automatically.

## Alternatives considered

- **Reuse `ordered`:** rejected because it fabricates a commercial event.
- **Store the result only in Markdown:** rejected because it bypasses the structured project event log the brief explicitly requires.
