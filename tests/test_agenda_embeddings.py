"""The stored embedding cache and the staged-label writes (SPEC-022 amendment A3).

Both exist for one reason: a fit must not be repeated because its second half failed. The cache keeps
the vectors, the staged writes keep the clustering; these tests hold the database to that.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from gtaf.domain.agenda import EmbeddingKey, StoredEmbedding, WebTopicAssignment, WebTopicRow
from gtaf.infrastructure.db import connect
from gtaf.infrastructure.repository import DuckDBRepository

WINDOW_START = date(2026, 11, 1)
WINDOW_END = date(2026, 11, 30)
METHOD_VERSION = "webtopic-fake-chunk_mean-1"
RUN_ID = "run-staged"


def _key(
    publication_id: str = "p1", *, model_id: str = "mpnet", strategy: str = "chunk_mean"
) -> EmbeddingKey:
    """Return one cache key."""
    return EmbeddingKey(
        publication_id=publication_id,
        model_id=model_id,
        strategy=strategy,
        chunker_version=1,
    )


def _publication(repo: DuckDBRepository, publication_id: str) -> None:
    """Store one dated publication."""
    repo.upsert_publication(
        (
            publication_id,
            "imedi",
            f"https://imedi.ge/{publication_id}",
            "title",
            datetime(2026, 11, 2, 9, 0, 0),
            None,
            "excerpt",
            None,
            100,
            datetime(2026, 12, 1, 0, 0, 0),
            "native",
        )
    )


def test_embeddings_round_trip_and_are_keyed_by_model_strategy_and_chunker(
    initialized_db: Path,
) -> None:
    """A3: the cache returns exactly the vectors it stored, under exactly the key it stored them."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _publication(repo, "p1")
        written = repo.store_embeddings(
            [StoredEmbedding(key=_key(), vector=(0.5, -0.25, 1.0))],
            created_at=datetime(2026, 12, 1),
        )
        again = repo.store_embeddings(
            [StoredEmbedding(key=_key(), vector=(0.5, -0.25, 2.0))],
            created_at=datetime(2026, 12, 2),
        )
        found = repo.load_embeddings([_key()])
        other_model = repo.load_embeddings([_key(model_id="a-different-model")])
        other_strategy = repo.load_embeddings([_key(strategy="title_lead")])
        rows = conn.execute("SELECT count(*) FROM publication_embeddings").fetchone()
    finally:
        conn.close()

    assert written == 1 and again == 1, "a re-embed replaces the row instead of adding one"
    assert rows is not None and rows[0] == 1
    assert found == {"p1": (0.5, -0.25, 2.0)}, "the newer vector wins"
    assert other_model == {}, "a different model does not read another model's vectors"
    assert other_strategy == {}, "a different strategy neither"


def test_a_missing_publication_is_not_an_error_for_the_cache(initialized_db: Path) -> None:
    """A3: a cache that only knows some rows answers for those; the rest are embedded."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        assert repo.load_embeddings([_key("never-seen")]) == {}
        assert repo.store_embeddings([], created_at=datetime(2026, 12, 1)) == 0
    finally:
        conn.close()


def test_labels_are_written_after_the_staged_row_and_replace_its_placeholders(
    initialized_db: Path,
) -> None:
    """A3: a staged topic row starts unlabelled and is completed once the provider answers."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        conn.execute(
            "INSERT INTO runs (run_id, stage, status, started_at, finished_at, n_items, params_json)"
            " VALUES (?, 'web_topics', 'running', ?, NULL, 0, '{}')",
            [RUN_ID, datetime(2026, 12, 11, 9, 0, 0)],
        )
        _publication(repo, "p1")
        _publication(repo, "p2")
        repo.store_web_topics(
            [
                WebTopicRow(
                    topic_id=1,
                    label_ka=None,
                    label_en=None,
                    keywords=("k",),
                    n_publications=2,
                    n_fit_sample=2,
                    method_version=METHOD_VERSION,
                )
            ],
            run_id=RUN_ID,
        )
        repo.replace_publication_topics(
            [
                WebTopicAssignment(publication_id="p1", topic_id=1),
                WebTopicAssignment(publication_id="p2", topic_id=1),
            ],
            method_version=METHOD_VERSION,
            labels={},
        )
        staged = conn.execute(
            "SELECT w.label_ka, p.topic_label FROM web_topics w"
            " JOIN publication_topics p ON p.topic_id = w.topic_id LIMIT 1"
        ).fetchone()
        repo.update_web_topic_labels(RUN_ID, {1: ("თემა", "topic")})
        changed = repo.update_publication_topic_labels(METHOD_VERSION, {1: "თემა"})
        labels = repo.agenda_topic_labels(RUN_ID)
        stored_labels = conn.execute(
            "SELECT DISTINCT topic_label FROM publication_topics"
        ).fetchall()
    finally:
        conn.close()

    assert staged == (None, "topic 1"), "staged: an unlabelled topic and a placeholder label"
    assert changed == 1, "one topic label applied to both of its rows"
    assert labels == {1: "თემა"}
    assert [row[0] for row in stored_labels] == ["თემა"]


def test_a_staged_topic_without_labels_still_rebuilds_the_sample(initialized_db: Path) -> None:
    """A3 + A2: the sample can be rebuilt from a run whose labelling never finished (FR-16 stands)."""
    from gtaf.application.agenda import coherence_from_store

    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        conn.execute(
            "INSERT INTO runs (run_id, stage, status, started_at, finished_at, n_items, params_json)"
            " VALUES (?, 'web_topics', 'failed', ?, ?, 0, '{}')",
            [RUN_ID, datetime(2026, 12, 11, 9, 0, 0), datetime(2026, 12, 11, 9, 30, 0)],
        )
        conn.execute(
            "INSERT INTO web_topic_metrics (run_id, window_start, window_end, n_stored, n_with_body,"
            " n_modelled, n_outliers, outlier_rate, body_coverage, duplicate_rate, embedding_window,"
            " truncation_share, reportable, coherence_sample, label_agreement, label_validator_model)"
            " VALUES (?, ?, ?, 2, 2, 2, 0, 0.0, 1.0, 0.0, 128, 0.0, true, 1, NULL, NULL)",
            [RUN_ID, WINDOW_START, WINDOW_END],
        )
        _publication(repo, "p1")
        _publication(repo, "p2")
        repo.store_web_topics(
            [
                WebTopicRow(
                    topic_id=1,
                    label_ka=None,
                    label_en=None,
                    keywords=("k",),
                    n_publications=2,
                    n_fit_sample=2,
                    method_version=METHOD_VERSION,
                )
            ],
            run_id=RUN_ID,
        )
        repo.replace_publication_topics(
            [
                WebTopicAssignment(publication_id="p1", topic_id=1),
                WebTopicAssignment(publication_id="p2", topic_id=1),
            ],
            method_version=METHOD_VERSION,
            labels={},
        )
        sample = coherence_from_store(repo, run_id=RUN_ID)
    finally:
        conn.close()

    assert sample.entries[0].n_assignments == 2
    assert sample.entries[0].label is None, "no label was invented for a run that never got one"


def test_the_engine_judges_representatives_with_the_shared_domain_function() -> None:
    """One definition of 'typical': the engine delegates to the function a rebuild calls (FR-A4.6).

    If these two ever disagreed, a refit and a rebuild would print different representatives for the
    same corpus, which is exactly what the rebuild exists to prevent.
    """
    from gtaf.domain.agenda import representatives_from_vectors
    from gtaf.infrastructure.web_topics import WebTopicsEngine

    engine = WebTopicsEngine(
        model_name="sentence-transformers/fake", min_topic_size=2, strategy="chunk_mean", cache=None
    )
    # The vectors the embedder computed during a fit, injected directly: no model is loaded here.
    engine._vectors = {
        "a": (1.0, 0.0),
        "b": (0.9, 0.1),
        "c": (0.0, 1.0),
    }
    assignments = [
        WebTopicAssignment(publication_id="a", topic_id=1),
        WebTopicAssignment(publication_id="b", topic_id=1),
        WebTopicAssignment(publication_id="c", topic_id=1),
        WebTopicAssignment(publication_id="z", topic_id=1),
        WebTopicAssignment(publication_id="a", topic_id=-1),
    ]
    expected = representatives_from_vectors(
        {1: {"a": (1.0, 0.0), "b": (0.9, 0.1), "c": (0.0, 1.0)}}, per_topic=2
    )
    assert engine.representatives(assignments, per_topic=2) == expected
