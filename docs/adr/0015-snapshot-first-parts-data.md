# ADR 0015: Snapshot-first parts data with explicit first-run download

## Status

Accepted on 2026-12-10.

## Context

Run 1 made the small fixture database the default in examples and new projects. That made demos deterministic but trained users to accept frozen example rows as if they were normal supplier data. Run 2 requires real, dated parts data by default while keeping tests deterministic and avoiding accounts or paid services.

## Decision

The default parts provider is the public Bouni/z2amiller `current-parts` SQLite snapshot cached under the user cache directory. `pcbai parts update` downloads and validates it explicitly. CLI `bom fit` and `gate run` may download it on first use when no supplier database is configured; `--no-download-parts` disables that network access. MCP `bom_fit` and `gate_run` expose the same boolean option. Core `run_gate` does not download implicitly unless a caller opts in, preserving library/test determinism.

Fixture providers are for tests and explicitly configured demos only. Example projects do not configure fixture databases. CI may still use labelled fixture data because it must remain deterministic and cannot rely on a moving multi-hundred-megabyte network download.

The upstream snapshot is moving and does not publish a stable checksum. PCBai therefore validates the zip/SQLite structure and row counts, records the byte size and sha256 of the exact bytes downloaded, and records the upstream chunk `Last-Modified` timestamp as the best available publish date. This is integrity/provenance evidence, not proof that upstream rows are correct. Snapshot age is measured from that publish date when available; data older than seven days creates a warning and can be refreshed with `pcbai parts update --force` or the web order-gate refresh button.

The JLC Open API client remains optional. API keys do not silently replace the snapshot default; users must also select `parts.provider: jlc-open-api` in project configuration. Doctor reports key presence only and never claims live access was tested.

## Consequences

Positive: user-facing prices/stock are real snapshot rows with a visible date; fixture data cannot silently become the product default; stale data is visible and refreshable.

Negative: first use can download hundreds of megabytes and the snapshot is still not live. The moving upstream artifact cannot be pinned to a stable upstream checksum, and publish-date accuracy depends on static-file `Last-Modified` metadata.
