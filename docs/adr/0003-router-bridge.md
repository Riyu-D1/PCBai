# ADR 0003: Isolate autorouters behind a JSON process bridge

Status: accepted

Date: 2026-12-09

## Context

Candidate routers have incompatible languages, licenses, maturity, and data models. Freerouting is GPL-licensed and may only be invoked externally. The tscircuit autorouter is MIT-licensed TypeScript; its round-trip behavior was unproven when this boundary was chosen.

## Decision

Define a narrow router job/result protocol exchanged over stdio or files. `packages/router-bridge` adapts TypeScript routers; GPL executables remain outside the bridge package and are invoked as external programs. Router output is a proposal and must be re-imported, checked by KiCad DRC, and reviewed before release.

## Consequences

Positive: license isolation, replaceable implementations, deterministic tests using fixture routing results, and no hidden network or GUI dependency.

Negative: the protocol constrains advanced router features. Every router adapter must explicitly report unsupported constraints rather than silently dropping them.
