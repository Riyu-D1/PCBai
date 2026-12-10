# Parts fixtures

Fixture part rows must be small, hand-reviewable, and provenance-bearing. Record the supplier/source URL and retrieval timestamp in every SQLite row. Fixture data is marked `fixture=True` by the provider and must never be represented as live stock, live pricing, or hardware validation.

`seed.sql` is the canonical text fixture used to build test SQLite databases. `fast-test-fixture-parts.sql` and `esp32s3-fixture-parts.sql` are the small deterministic example-gate fixtures used only by tests/CI.
