# ADR 0024: Fab-review public evidence corpus

## Status

Accepted — run 3, 2026-12-11.

## Context

The original fab-review parser was validated against one invented sentence. That did not test the real ways fabrication feedback is phrased: dimensional minima, drill compensation questions, solder-mask mismatch questions, surface-finish risk explanations, and multiple independent concerns in one message. Successful supplier correspondence is not redistributable as a general data set, but short attributed quotations in public forum posts are visible evidence of real review language.

PCBai must not turn those examples into fabricated fab capability data. It also must not treat parser output as proof that the fab is correct.

## Decision

Use `tests/fixtures/fab-review/real-public-cases.json` as a test-only corpus of short attributed public quotations from four public JLCPCB review/rejection reports. The fixture records source URLs, access date, and context. It is not a rules file, not supplier data, and not evidence about any PCBai-generated board.

The parser is deterministic and may extract multiple independent rules from one message. It is not a general natural-language classifier: coverage is limited to explicit grammatical forms represented in tests, including locative copula violations ("trace width at U1 is a violation"), explicit acceptability rejection ("not acceptable at only ..."), dimensional comparisons, and imperative constraints. Explicit oversize/maximum or controlled-impedance width rejections are emitted as generic `trace-width-requirement` findings rather than minimum-width DFM violations. Imperative instructions such as "ensure trace width ..." are constraints, not existing violations, unless a later clause in the same sentence carries explicit violation evidence. Arbitrary paraphrases outside those forms may remain informational rather than being guessed. When a project board file is available, the CLI and API attach relevant deterministic board-DFM observations as additional evidence. That evidence is advisory measurement/heuristic output, not confirmation of the fab's claim, and the generated reply remains a human-reviewed draft.

Non-plated through holes do not receive annular-ring findings because they have no plated copper barrel/ring requirement; drill-size findings still apply.

## Consequences

Positive: parser coverage now exercises real public wording for trace/clearance minima, drill compensation, solder-mask mismatch, HASL/ENIG solder-bridging risk, and multiple findings per message. CLI/API output can connect those findings to measured board evidence where a relevant deterministic check exists.

Negative: four public cases are a regression corpus, not statistical coverage of JLCPCB review language. The DFM evidence remains heuristic and can only support rules PCBai already measures; it does not prove manufacturability, correctness of the fab message, or acceptance of fabrication files.
