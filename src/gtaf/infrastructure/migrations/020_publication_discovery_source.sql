-- 020: publications.discovery_source (SPEC-023 FR-17, D-054).
-- A publication's identity is its URL within its source, but its provenance is a separate fact: a row
-- discovered from the outlet's own listing, sitemap or feed ('native') and a row recovered from the
-- saved Internet-Archive URL list ('archive') are two different kinds of evidence. D-053 keeps the pilot
-- window's denominators native-only, so the filter must be a plain equality on a NOT NULL column rather
-- than a three-valued NULL test (the same discipline as `status` in A1/019).
-- Default 'native' means every existing row is correct without a backfill, and a walk that forgets to
-- say otherwise records the outlet's own mechanism, not an invented one.
-- DuckDB 2.0 refuses ALTER TABLE on a table an object depends on, and the secondary index on
-- publications counts as such an object (measured in 019). Dropping it, adding the column and rebuilding
-- the identical index is the minimal change that satisfies the dependency rule.
-- A CHECK constraint is not available here: DuckDB reports "Adding columns with CHECK constraints is not
-- supported yet" (probed 2026-12-10), so the two values live in one shared constant in `domain/web.py`.
DROP INDEX IF EXISTS idx_publications_source_date;

ALTER TABLE publications ADD COLUMN discovery_source TEXT NOT NULL DEFAULT 'native';

CREATE INDEX IF NOT EXISTS idx_publications_source_date
    ON publications(source_id, published_at DESC);

UPDATE schema_meta SET value = '20' WHERE key = 'schema_version';
