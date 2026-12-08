-- 019: publications.status (SPEC-022 Amendment A1, FR-A1.2).
-- A 200 response that is Imedi's "news not found" template is stored as a publication at discovery
-- time, but it is not a publication. Retire such rows, never delete them: status separates a live
-- publication ('active') from one whose page now answers the absent template ('gone').
-- Every denominator filters status = 'active' through one shared constant (FR-A1.3), the same
-- discipline as the seg_method filter on segments, so no query can silently count a retired row.
-- DuckDB 2.0 refuses ALTER TABLE on a table an object depends on, and the secondary index on
-- publications counts as such an object. Dropping it, adding the column and rebuilding the identical
-- index is the minimal change that satisfies the dependency rule.
DROP INDEX IF EXISTS idx_publications_source_date;

ALTER TABLE publications ADD COLUMN status TEXT NOT NULL DEFAULT 'active';

CREATE INDEX IF NOT EXISTS idx_publications_source_date
    ON publications(source_id, published_at DESC);

UPDATE schema_meta SET value = '19' WHERE key = 'schema_version';
