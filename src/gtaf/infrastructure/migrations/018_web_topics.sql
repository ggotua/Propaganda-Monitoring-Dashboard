-- 018: Web agenda tables (SPEC-022 §6).
--
-- `web_topics` holds one row per discovered topic; `web_topic_metrics` one row per run and
-- `web_topic_outlet_metrics` one row per outlet per run.
--
-- Why metrics live in their own tables rather than in `runs.params_json`: they are read by a gate
-- (`reportable`), and a gate that has to parse JSON is a gate that will one day be skipped (§6).
--
-- `publication_topics` (017) stays the *current assignment* table: one generation only, identified by
-- `method_version` plus the `runs` row. It gains no `run_id` here.
--
-- Outliers are counted in these tables and never written to `publication_topics` (§3 Never), so a reader
-- cannot mistake an unclassified publication for a topic member.

CREATE TABLE IF NOT EXISTS web_topics (
    run_id          TEXT NOT NULL REFERENCES runs(run_id),
    topic_id        INTEGER NOT NULL,
    label_ka        TEXT,
    label_en        TEXT,
    keywords        TEXT[] NOT NULL DEFAULT [],
    n_publications  INTEGER NOT NULL CHECK (n_publications >= 0),
    method_version  TEXT NOT NULL,
    PRIMARY KEY (run_id, topic_id)
);

CREATE TABLE IF NOT EXISTS web_topic_metrics (
    run_id                 TEXT PRIMARY KEY REFERENCES runs(run_id),
    window_start           DATE NOT NULL,
    window_end             DATE NOT NULL,
    n_stored               INTEGER NOT NULL CHECK (n_stored >= 0),
    n_with_body            INTEGER NOT NULL CHECK (n_with_body >= 0),
    n_modelled             INTEGER NOT NULL CHECK (n_modelled >= 0),
    n_outliers             INTEGER NOT NULL CHECK (n_outliers >= 0),
    outlier_rate           REAL NOT NULL CHECK (outlier_rate >= 0 AND outlier_rate <= 1),
    body_coverage          REAL NOT NULL CHECK (body_coverage >= 0 AND body_coverage <= 1),
    duplicate_rate         REAL NOT NULL CHECK (duplicate_rate >= 0 AND duplicate_rate <= 1),
    embedding_window       INTEGER NOT NULL CHECK (embedding_window >= 0),
    truncation_share       REAL CHECK (truncation_share >= 0 AND truncation_share <= 1),
    reportable             BOOLEAN NOT NULL,
    coherence_sample       INTEGER NOT NULL CHECK (coherence_sample >= 0),
    label_agreement        REAL CHECK (label_agreement >= 0 AND label_agreement <= 1),
    label_validator_model  TEXT
);

CREATE TABLE IF NOT EXISTS web_topic_outlet_metrics (
    run_id         TEXT NOT NULL REFERENCES runs(run_id),
    source_id      TEXT NOT NULL REFERENCES sources(source_id),
    n_stored       INTEGER NOT NULL CHECK (n_stored >= 0),
    n_with_body    INTEGER NOT NULL CHECK (n_with_body >= 0),
    n_modelled     INTEGER NOT NULL CHECK (n_modelled >= 0),
    n_outliers     INTEGER NOT NULL CHECK (n_outliers >= 0),
    outlier_rate   REAL NOT NULL CHECK (outlier_rate >= 0 AND outlier_rate <= 1),
    PRIMARY KEY (run_id, source_id)
);

CREATE INDEX IF NOT EXISTS idx_web_topics_label
    ON web_topics(method_version, topic_id);

UPDATE schema_meta SET value = '18' WHERE key = 'schema_version';
