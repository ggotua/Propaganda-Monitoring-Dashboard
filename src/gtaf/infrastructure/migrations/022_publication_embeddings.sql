-- 022: publication_embeddings — the chunk_mean vectors, kept between fits (SPEC-022 A3).
--
-- Two pilot fits died at the label call after 46 and 96 minutes of embedding work and nothing they had
-- computed survived. The vector for a publication depends only on the text, the model, the strategy
-- and the chunking rule, so it can outlive the fit that produced it.
--
-- The key is deliberately wider than the publication: a different model, a different §4.3 strategy or a
-- changed windowing rule produces a different vector, and a stale one must never be read as the current
-- method's. `chunker_version` is bumped by the code that owns the split (infrastructure/web_topics.py).
--
-- Vectors are stored as a REAL[] rather than a BLOB: a reader can then inspect one without decoding it,
-- and the dimension count is recorded beside the array so a truncated row is visible.

CREATE TABLE IF NOT EXISTS publication_embeddings (
    publication_id  TEXT NOT NULL REFERENCES publications(publication_id),
    model_id        TEXT NOT NULL,
    strategy        TEXT NOT NULL,
    chunker_version INTEGER NOT NULL CHECK (chunker_version > 0),
    dims            INTEGER NOT NULL CHECK (dims > 0),
    vector          REAL[] NOT NULL,
    created_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (publication_id, model_id, strategy, chunker_version)
);

CREATE INDEX IF NOT EXISTS idx_publication_embeddings_model
    ON publication_embeddings(model_id, strategy, chunker_version);

UPDATE schema_meta SET value = '22' WHERE key = 'schema_version';
