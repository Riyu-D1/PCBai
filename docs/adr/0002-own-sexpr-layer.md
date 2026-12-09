# ADR 0002: Implement PCBai's own KiCad S-expression layer

Status: accepted

Date: 2026-12-09

## Context

KiCad schematic and PCB files are S-expression documents. PCBai must mutate them while preserving ordering, comments where representable, exact unknown subtrees, UUIDs, and formatting well enough for stable diffs and round trips. Importing KiCad internals is inappropriate because KiCad is a separate GPL-licensed program and its Python API is not a stable embedded library boundary for this project.

## Decision

Implement a small PCBai-owned parser/serializer for generic S-expressions, then layer KiCad-specific accessors above it. The syntax tree must retain unknown nodes and source-order information. Semantic edits should work through explicit operations rather than regexes.

## Consequences

Positive: no dependency on KiCad internals, testable round trips, and predictable mutation behavior.

Negative: PCBai owns parser edge cases. Oracle tests against real KiCad output are mandatory before trusting mutation operations.
