# Parts fixtures

Fixture part rows must be small, hand-reviewable, and provenance-bearing. Record the supplier/source URL and retrieval timestamp in every SQLite row. Fixture data is marked `fixture=True` by the provider and must never be represented as live stock, live pricing, or hardware validation.

`seed.sql` is the canonical text fixture used to build test SQLite databases. `fast-test-fixture-parts.sql` and `esp32s3-fixture-parts.sql` are the small deterministic example-gate fixtures used only by tests/CI.

`empty-parts-fts5-recorded.zip` (606 bytes, recorded 2026-12-10) is a deliberately tiny split-zip download fixture. It contains one SQLite row with `https://example.invalid` provenance and exists only so `test_bouni_snapshot_download_uses_recorded_small_archive` can exercise chunk reassembly, extraction, hashing, row counting, and provenance without network access. It is not supplier data.
