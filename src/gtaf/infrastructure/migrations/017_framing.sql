-- 017: Entman framing tables (SPEC-014).
--
-- Five tables, one per claim the stage makes. `res_framing` holds the four functions for a publication,
-- `frame_clusters` the inductive frames and `frame_cluster_members` which publication sits in which frame.
-- `framing_topic_status` exists so "not measured" (below the prevalence floor) is a stored row rather than
-- an absence — a reader must be able to tell "we did not look" from "we looked and found nothing".
--
-- `publication_topics` is the input the stage needs and the pipeline does not yet write: no stage assigns a
-- topic to a web publication (the agenda stage is unwritten). It is created here, empty, so the framing run
-- refuses with a named error instead of inventing a topic from a title.
--
-- publication_id carries no foreign key, following 012: DuckDB refuses to UPDATE a row another table
-- references, and a re-ingested publication refreshes its title and excerpt. Integrity is kept by the
-- reading path, which only writes a frame for an id it read from the publications table.

CREATE TABLE IF NOT EXISTS publication_topics (
    publication_id TEXT NOT NULL,
    topic_id       INTEGER NOT NULL,
    topic_label    TEXT NOT NULL,
    method_version TEXT NOT NULL,
    assigned_at    TIMESTAMP NOT NULL,
    PRIMARY KEY (publication_id, topic_id)
);

CREATE INDEX IF NOT EXISTS idx_publication_topics_topic
    ON publication_topics(topic_id);

CREATE TABLE IF NOT EXISTS res_framing (
    run_id            TEXT NOT NULL REFERENCES runs(run_id),
    publication_id    TEXT NOT NULL,
    topic_id          INTEGER NOT NULL,
    source_id         TEXT NOT NULL,
    published_on      DATE NOT NULL,
    problem           TEXT,
    cause             TEXT,
    moral_judgement   TEXT,
    remedy            TEXT,
    n_functions       INTEGER NOT NULL CHECK (n_functions >= 0 AND n_functions <= 4),
    partial           BOOLEAN NOT NULL,
    model             TEXT NOT NULL,
    prompt_version    TEXT NOT NULL,
    created_at        TIMESTAMP NOT NULL,
    PRIMARY KEY (publication_id, prompt_version)
);

CREATE INDEX IF NOT EXISTS idx_res_framing_run
    ON res_framing(run_id, topic_id);

CREATE TABLE IF NOT EXISTS framing_topic_status (
    run_id         TEXT NOT NULL REFERENCES runs(run_id),
    topic_id       INTEGER NOT NULL,
    week_start     DATE NOT NULL,
    source_id      TEXT NOT NULL,
    n_publications INTEGER NOT NULL CHECK (n_publications >= 0),
    status         TEXT NOT NULL,
    PRIMARY KEY (run_id, topic_id, week_start, source_id)
);

CREATE TABLE IF NOT EXISTS frame_clusters (
    run_id             TEXT NOT NULL REFERENCES runs(run_id),
    cluster_id         INTEGER NOT NULL,
    size               INTEGER NOT NULL CHECK (size >= 0),
    label_en           TEXT,
    label_ka           TEXT,
    functions_present  TEXT[] NOT NULL DEFAULT [],
    partial            BOOLEAN NOT NULL,
    method_version     TEXT NOT NULL,
    prompt_version     TEXT NOT NULL,
    validation_sample  INTEGER,
    agreement          REAL CHECK (agreement >= 0 AND agreement <= 1),
    validator_model    TEXT,
    validated          BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (run_id, cluster_id)
);

CREATE TABLE IF NOT EXISTS frame_cluster_members (
    run_id         TEXT NOT NULL REFERENCES runs(run_id),
    publication_id TEXT NOT NULL,
    cluster_id     INTEGER NOT NULL,
    PRIMARY KEY (run_id, publication_id)
);

CREATE INDEX IF NOT EXISTS idx_frame_cluster_members_cluster
    ON frame_cluster_members(run_id, cluster_id);

CREATE TABLE IF NOT EXISTS frame_validation (
    run_id               TEXT NOT NULL REFERENCES runs(run_id),
    publication_id       TEXT NOT NULL,
    validator_cluster_id INTEGER,
    agreed               BOOLEAN NOT NULL,
    validator_model      TEXT NOT NULL,
    created_at           TIMESTAMP NOT NULL,
    PRIMARY KEY (run_id, publication_id, validator_model)
);

UPDATE schema_meta SET value = '17' WHERE key = 'schema_version';
