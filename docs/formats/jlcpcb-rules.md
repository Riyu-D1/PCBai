# JLCPCB KiCad design-rule files

Date recorded: 2026-12-10.

PCBai keeps JLCPCB-oriented KiCad custom-rule files in `rules/jlcpcb_2layer.kicad_dru` and `rules/jlcpcb_4layer.kicad_dru`. KiCad only loads a custom-rule file automatically when it is copied beside a board as `<board-name>.kicad_dru`; PCBai's generator performs that copy for generated projects.

## Source and date

The capability values were re-fetched on 2026-12-10 from:

- <https://jlcpcb.com/capabilities/pcb-capabilities>

JLCPCB capability data changes over time. These files are dated snapshots of published standard-service values, not a live capability API and not acceptance evidence for any particular order.

## Encoded values

The 2-layer file encodes, among the values shown in its header:

- 1 oz outer minimum track/clearance: 0.10/0.10 mm
- minimum plated round hole: 0.15 mm
- plated slot width: 0.5 mm
- non-plated hole: 0.50 mm
- non-plated slot width: 1.0 mm
- minimum via: 0.15 mm hole / 0.25 mm diameter
- via hole spacing: 0.2 mm
- pad hole spacing: 0.45 mm
- PTH annular-ring absolute minimum: 0.18 mm
- copper clearance from routed board edges: 0.2 mm
- pad-to-silkscreen: 0.15 mm
- silkscreen line width: 0.15 mm
- silkscreen text height: 1.0 mm

The 4-layer file uses the multilayer values shown in its header, including 0.09/0.09 mm minimum track/clearance, 0.35 mm plated slots, 0.15 mm PTH annular ring, and the conservative 0.3 mm PTH hole-to-copper rule described below.

## Interpretation choices

JLC's page presents some values as recommended/preferred and others as absolute minima. PCBai encodes manufacturability minima, not design targets. A board passing these rules is not guaranteed manufacturable, cheap, or accepted by JLCPCB.

KiCad 10 custom rules cannot express every wording distinction directly:

- Hole-size rules use separate via, round PTH pad, slotted PTH pad, round NPTH, and slotted NPTH conditions.
- Via-to-via and pad-involved hole spacing are separate rules because `hole_size` and `hole_to_hole` answer different questions.
- KiCad rule conditions are commutative, so exact directional via-vs-PTH hole-spacing selection is not expressible with simple type conditions.
- Fixed hole/copper geometry inside one footprint is excluded from board-level hole-to-copper spacing by comparing footprint parents where KiCad permits it; ADR 0012 records the USB-C shell exception.
- In the 4-layer file, the 0.3 mm inner-layer PTH hole-to-copper clearance is applied conservatively to all independent PTH holes because KiCad custom-rule layer matching cannot directly express “the inner copper layer being cleared”.
- Silk clearance is constrained between silkscreen and solder-mask openings rather than every graphical object, because an unconditioned KiCad rule is broader than JLC's pad-to-silkscreen capability.

The files are machine-checkable inputs to KiCad DRC. They do not replace a human review of JLCPCB's current order form, preview, or engineering questions.
