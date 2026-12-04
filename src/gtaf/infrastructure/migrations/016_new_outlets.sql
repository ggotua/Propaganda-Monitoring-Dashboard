-- 016: new outlets — POSTV, GPB, Formula full text — with recorded leanings (SPEC-020, D-048).
--
-- Adds the three outlets measured in SPEC-021 DL-3, records George's leanings (D-048), and moves Formula from
-- headline-only to full text. The DL-3 verdict becomes a stored field so FR-1 checks the schema, not a markdown
-- file.

ALTER TABLE sources ADD COLUMN IF NOT EXISTS feasibility_verdict TEXT;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS robots_hash TEXT;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS coverage_from DATE;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS yield_pct REAL;

-- Rustavi 2's leaning is recorded by George (D-048).
UPDATE sources
SET leaning = 'pro-government',
    leaning_assigned = TRUE,
    leaning_note = 'Leaning recorded by George (D-048, 2026-12-03): pro-government.'
WHERE source_id = 'rustavi2';

-- POSTV and GPB join as full-text sources with George's leanings.
INSERT INTO sources (source_id, name_en, leaning, base_url, access_mode, kind, listing_url, leaning_note, leaning_assigned, link_pattern)
VALUES
    ('postv', 'POSTV', 'pro-government', 'https://postvmedia.ge', 'full', 'listing',
     'https://postvmedia.ge/?cat=18',
     'Leaning recorded by George (D-048, 2026-12-03): pro-government.', TRUE, '\?p=\d+'),
    ('gpb', 'GPB (First Channel)', 'pro-government', 'https://1tv.ge', 'full', 'listing',
     'https://1tv.ge/akhali-ambebi/',
     'Leaning recorded by George (D-048, 2026-12-03): pro-government.', TRUE, '/news/');

-- Formula moves from headline-only to full text (D-048): /news/% does not cover /News/<id>.
UPDATE sources
SET access_mode = 'full',
    leaning_note = 'Opposition channel. Full text at /News/<id> permitted by George (D-048, 2026-12-03).'
WHERE source_id = 'formula';

-- The DL-3 verdict lives in the schema (SPEC-020 FR-1), not in SOURCE-FEASIBILITY.md.
UPDATE sources SET feasibility_verdict = 'feasible';

UPDATE schema_meta SET value = '16' WHERE key = 'schema_version';
