# Authoring project-local blocks

PCBai's built-in blocks live in this repository's `blocks/` catalog and expand
through tested Python generators. A project can add simple fixed blocks without
editing PCBai by creating:

```text
<project>/blocks/<block-type>/block.yaml
```

For generation, `<project>` is the output directory passed to `pcbai generate
--out`. For rerouting, it is the generated project directory. Built-in block
names win over project-local files with the same name; do not shadow them.

## Declarative schema

A project-local block is a fixed circuit. It cannot run Python or call an LLM.
Use one YAML mapping like this:

```yaml
block: led_resistor
spec_version: 1
description: One 0603 LED with a 330 ohm series resistor.
components:
  - key: r1
    prefix: R
    lib_id: pcbai:R
    value: 330
    footprint: R_0603_1608Metric
    placement: free
    fields:
      LCSC: C23138
      MPN: 0603WAF3300T5E
  - key: d1
    prefix: D
    lib_id: pcbai:LED
    value: LED_red
    footprint: LED_0603_1608Metric
    placement: free
    fields:
      LCSC: C2286
      MPN: KT-0603R
connections:
  - {component: r1, pin: "1", endpoint: port:a}
  - {component: r1, pin: "2", endpoint: net:led_a}
  - {component: d1, pin: "2", endpoint: net:led_a}
  - {component: d1, pin: "1", endpoint: port:k}
```

Required component keys are `key`, `prefix`, `lib_id`, `value`, and
`footprint`. `placement`, `dnp`, and supplier `fields` are optional. `lib_id`
and `footprint` must already exist in PCBai's vendored library.

Every connection names a component key, a pin number, and one endpoint:

- `power:GND`, `power:+3V3`, or `power:+5V` binds to a global generated rail.
- `port:name` exposes a spec-connectable block port.
- `net:name` creates an internal net local to the block instance.

Expose at least one `port:` endpoint. Use the block in a spec exactly like a
built-in block:

```yaml
blocks:
  - type: led_resistor
    id: status
connections:
  - from: mcu.IO4
    to: status.a
```

## Limits and review duty

This format is intentionally small: no loops, expressions, parameter
substitution, dynamic pin counts, or custom routing behavior. If you need
those, add a tested Python generator upstream instead. PCBai reports
project-local blocks as user-authored drafts. A human must verify symbol
pinouts, footprints, electrical correctness, supplier data, creepage, and
layout before ordering.
