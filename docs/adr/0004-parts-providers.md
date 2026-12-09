# ADR 0004: Separate fixture, snapshot, and live parts providers

Status: accepted

Date: 2026-12-09

## Context

JLCPCB/LCSC stock, prices, lifecycle, and assembly classifications change over time. Tests need deterministic data; offline work needs dated snapshots; ordering decisions need current data. Treating any one source as universally authoritative would fabricate certainty.

## Decision

Implement one provider interface with three explicit implementations: fixture, snapshot, and live/Open API. Every returned part carries provider, fetch time, fixture flag, optional snapshot date, and source URL where available. Missing values remain unknown (`None` or empty), never zero or invented.

## Consequences

Positive: reproducible tests, honest offline behavior, traceable evidence, and safe degradation when credentials or network access are unavailable.

Negative: users must understand fixture/snapshot labels. Cost reports must show data age and cannot claim live orderability unless a live provider actually succeeded.
