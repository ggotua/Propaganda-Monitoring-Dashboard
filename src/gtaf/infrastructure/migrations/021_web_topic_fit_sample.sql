-- 021: web_topics gains n_fit_sample (SPEC-022 A1, approved 2026-12-11).
--
-- A `balanced` fit clusters a sample of the window and then assigns every publication to the fitted
-- topics. `n_publications` therefore has to count the *assignments* (E10/E35), not the sample the
-- cluster was fitted on. The pilot run wrote the sample: its largest topic held 4,263 assignments in
-- the window and was stored as 909.
--
-- The sampled size is kept beside the window size, because the two answer different questions: how
-- big is the subject, and how much of it did the clustering actually see.
--
-- The column is nullable and carries no CHECK: DuckDB cannot add a constraint to an existing table,
-- and NULL means "the fit did not record it", which is not zero.

ALTER TABLE web_topics ADD COLUMN IF NOT EXISTS n_fit_sample INTEGER;

-- Rows written before this migration stored the fit-sample size in n_publications, so preserve that
-- value where it belongs. A row that already carries a sampled size is never overwritten.
UPDATE web_topics SET n_fit_sample = n_publications WHERE n_fit_sample IS NULL;

UPDATE schema_meta SET value = '21' WHERE key = 'schema_version';
