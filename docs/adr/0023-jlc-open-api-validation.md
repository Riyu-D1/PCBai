# ADR 0023: JLC Open API validation and response redistribution

## Status

Accepted — run 3, 2026-12-11.

## Context

The JLC Open Platform component endpoint is authenticated. Public unauthenticated access does not expose complete first-party REST documentation, and no credentials were supplied for this repository validation. Independent public integrations and live-probing writeups converge on the component-detail endpoint, JOP/HMAC-SHA256 signing scheme, bare-list live response shape, batch limit, and field names.

The JLC developer agreement summarized by those integrations restricts redistribution of API response data without written permission. Committing a successful response containing live commercial component data would therefore be legally and operationally different from committing a small synthetic fixture. PCBai also must not pretend that fixture values are live supplier facts.

## Decision

Implement the direct signed Open API client without storing credentials. Tests use two distinct kinds of evidence:

1. `tests/fixtures/jlc-open-api/component-detail-live-shape.json`, a synthetic successful-response fixture whose field names and envelope shape come from public live-probing/integration evidence. It is explicitly labelled as shape-only, not captured supplier data.
2. `tests/fixtures/jlc-open-api/permission-denied-403-recorded.json`, a small recorded real error response reported by an independent public integration. It contains no credentials or component data.

An optional pytest test performs one real `C25804` detail lookup only when `JLCPCB_APP_ID`, `JLCPCB_ACCESS_KEY`, and `JLCPCB_SECRET_KEY` are present in the environment. It is skipped by default. CI must never contain these credentials unless the maintainer deliberately configures them outside the repository.

PCBai continues to treat `unitPrice` as USD because the existing cost model is USD and multiple independent Open API integrations present these tiers as USD. That inference is not first-party-confirmed in the public evidence available here, so live price behavior remains marked unverified until a credentialed live test or official account documentation confirms it.

## Consequences

Positive: the client now parses the live-probed response shape, including bare-list data, wrapped list variants, `unitPrice` tiers, type names, and solder-joint counts. Business errors such as permission denial become explicit API errors instead of being mistaken for empty results. Users with their own approved credentials can run the optional live test without writing keys to files.

Negative: no successful live response was committed or validated in this repository. The synthetic fixture proves parser behavior, not supplier correctness, live stock, live prices, currency, or permission approval. Snapshot data remains the default supplier source.
