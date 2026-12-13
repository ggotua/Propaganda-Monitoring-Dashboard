-- 023: web_topic_label_reviews — a person's verdict on a web topic's label (D-062 §4, D-064).
--
-- `web_topics` keeps exactly one label pair per topic: what the labeller proposed. A reviewed name is
-- a separate fact about the same topic, so it is stored beside the proposal rather than over it —
-- the proposal is the audit trail D-062 §3 measures (2 of 20 factually wrong, both named).
--
-- One row per verdict. A re-review is a new row on a new date, never an update, so the verdict that
-- was replaced stays readable beside the one that replaced it. The primary key carries the date for
-- exactly that reason: the same topic may be judged again without erasing the earlier judgement.
--
-- `verdict` is gated by CHECK because it is read: 'ok' publishes the document's own proposal,
-- 'renamed' publishes the pair the person wrote. A third value would be a state no reader knows.
--
-- `label_en` may be NULL (an older proposal without an English name), `label_ka` may not: it is what
-- `agenda-shares` prints.
--
-- `review_source` names the document the verdict was copied from, so a reader can check the row
-- against the file it came from instead of trusting the row.

CREATE TABLE IF NOT EXISTS web_topic_label_reviews (
    run_id        TEXT NOT NULL,
    topic_id      INTEGER NOT NULL,
    reviewed_on   DATE NOT NULL,
    reviewer      TEXT NOT NULL,
    verdict       TEXT NOT NULL CHECK (verdict IN ('ok', 'renamed')),
    label_ka      TEXT NOT NULL,
    label_en      TEXT,
    review_source TEXT NOT NULL,
    PRIMARY KEY (run_id, topic_id, reviewed_on),
    FOREIGN KEY (run_id, topic_id) REFERENCES web_topics(run_id, topic_id)
);

CREATE INDEX IF NOT EXISTS idx_web_topic_label_reviews_topic
    ON web_topic_label_reviews(run_id, topic_id, reviewed_on);

UPDATE schema_meta SET value = '23' WHERE key = 'schema_version';
