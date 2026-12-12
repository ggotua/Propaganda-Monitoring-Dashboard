"""Regenerating the G3 coherence sample from a stored run, with no refit (SPEC-022 A1).

The pilot's fit took two hours and its labels cost a provider call. Rebuilding the sample must therefore
read what the run stored — topics, labels, assignments, publications — and never touch the model.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from gtaf.application.agenda import coherence_from_store
from gtaf.domain.agenda import COHERENCE_HEADLINES_PER_TOPIC, WebTopicAssignment
from gtaf.infrastructure.db import connect
from gtaf.infrastructure.repository import DuckDBRepository

WINDOW_START = date(2026, 11, 1)
WINDOW_END = date(2026, 11, 30)
METHOD_VERSION = "webtopic-fake-chunk_mean-1"
RUN_ID = "run-stored"


def _publication(
    repo: DuckDBRepository, publication_id: str, published_on: date, source_id: str = "imedi"
) -> None:
    """Store one dated publication with a title, as `ingest-web` would have."""
    repo.upsert_publication(
        (
            publication_id,
            source_id,
            f"https://imedi.ge/{publication_id}",
            f"headline {publication_id}",
            datetime.combine(published_on, datetime.min.time()),
            None,
            "excerpt",
            None,
            100,
            datetime(2026, 12, 1, 0, 0, 0),
            "native",
        )
    )


def _stored_run(conn, *, topics: int = 2, big_members: int = 12, small_members: int = 4) -> None:
    """Write a run's rows straight into the tables, bypassing the fit (its cost is the point)."""
    conn.execute(
        "INSERT INTO runs (run_id, stage, status, started_at, finished_at, n_items, params_json)"
        " VALUES (?, 'web_topics', 'ok', ?, ?, ?, '{}')",
        [RUN_ID, datetime(2026, 12, 11, 10, 0, 0), datetime(2026, 12, 11, 12, 0, 0), 16],
    )
    conn.execute(
        "INSERT INTO web_topic_metrics (run_id, window_start, window_end, n_stored, n_with_body,"
        " n_modelled, n_outliers, outlier_rate, body_coverage, duplicate_rate, embedding_window,"
        " truncation_share, reportable, coherence_sample, label_agreement, label_validator_model)"
        " VALUES (?, ?, ?, 20, 16, 16, 0, 0.0, 1.0, 0.0, 128, 0.0, true, 16, NULL, NULL)",
        [RUN_ID, WINDOW_START, WINDOW_END],
    )
    rows = [
        (RUN_ID, 1, "დიდი თემა", "big topic", ["a", "b"], big_members, big_members, METHOD_VERSION),
        (RUN_ID, 2, None, None, ["c"], small_members, 1, METHOD_VERSION),
    ]
    if topics < 2:
        rows = rows[:topics]
    conn.executemany(
        "INSERT INTO web_topics (run_id, topic_id, label_ka, label_en, keywords, n_publications,"
        " n_fit_sample, method_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )


def _assignment(publication_id: str) -> WebTopicAssignment:
    """Return one assignment row: `big-*` belongs to topic 1, `small-*` to topic 2."""
    return WebTopicAssignment(
        publication_id=publication_id, topic_id=1 if publication_id.startswith("big") else 2
    )


def _seed(conn, repo: DuckDBRepository, *, topics: int = 2) -> None:
    """Store a two-topic run whose sample saw far less than the window did."""
    _stored_run(conn, topics=topics)
    assigned = [f"big-{index:02d}" for index in range(12)]
    if topics == 2:
        assigned += [f"small-{index:02d}" for index in range(4)]
    for index, publication_id in enumerate(assigned):
        _publication(repo, publication_id, WINDOW_START + timedelta(days=index % 28))
    repo.replace_publication_topics(
        [_assignment(publication_id) for publication_id in assigned],
        method_version=METHOD_VERSION,
        labels={1: "დიდი თემა"},
    )


def test_rebuilt_sample_counts_the_window_and_the_sample_beside_each_other(
    initialized_db: Path,
) -> None:
    """A1: the rebuilt sample shows 12/12 for the big topic and 4/1 for the small one, no refit."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(conn, repo)
        sample = coherence_from_store(repo)
    finally:
        conn.close()

    assert sample.run_id == RUN_ID
    assert sample.method_version == METHOD_VERSION
    assert (sample.window_start, sample.window_end) == (WINDOW_START, WINDOW_END)
    assert sample.n_topics == 2
    big, small = sample.entries
    assert (big.topic_id, big.n_assignments, big.n_fit_sample) == (1, 12, 12)
    assert big.label == "დიდი თემა"
    assert (small.topic_id, small.n_assignments, small.n_fit_sample) == (2, 4, 1), (
        "the sample count is the stored one, even when it is smaller than the window's"
    )
    assert small.label is None, "a NULL label stays NULL, never a keyword guess (FR-16)"


def test_rebuilt_sample_caps_every_topic_at_seven_and_marks_newest(
    initialized_db: Path,
) -> None:
    """A4: a rebuild has no vectors, so every topic shows seven newest headlines marked *newest* (FR-A4.7)."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(conn, repo)
        sample = coherence_from_store(repo)
    finally:
        conn.close()

    big, small = sample.entries
    assert big.headline_cap == COHERENCE_HEADLINES_PER_TOPIC == 7
    assert len(big.headlines) == COHERENCE_HEADLINES_PER_TOPIC
    assert all(headline.kind == "newest" for headline in big.headlines), (
        "a rebuild cannot judge representativeness and must not pretend to"
    )
    assert big.headlines[0].published_on == WINDOW_START + timedelta(days=11), "newest first"
    assert big.headlines[0].source_id == "imedi"
    assert big.headlines[0].title == "headline big-11"
    assert big.outlet_mix == (("imedi", 12),), (
        "the rebuilt sample counts the outlet mix it can read, not leave it blank"
    )
    assert small.headline_cap == COHERENCE_HEADLINES_PER_TOPIC
    assert [h.title for h in small.headlines] == [
        "headline small-03",
        "headline small-02",
        "headline small-01",
        "headline small-00",
    ], "four members, four headlines: A4's cap is seven"


def test_rebuilt_sample_can_name_an_older_run(initialized_db: Path) -> None:
    """Two stored runs must not be confused: the named one is rebuilt from its own rows."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(conn, repo)
        conn.execute(
            "INSERT INTO runs (run_id, stage, status, started_at, finished_at, n_items, params_json)"
            " VALUES ('run-older', 'web_topics', 'ok', ?, ?, 3, '{}')",
            [datetime(2026, 11, 1, 9, 0, 0), datetime(2026, 11, 1, 10, 0, 0)],
        )
        conn.executemany(
            "INSERT INTO web_topics (run_id, topic_id, label_ka, label_en, keywords,"
            " n_publications, n_fit_sample, method_version) VALUES (?, ?, NULL, NULL, ?, 3, 3, ?)",
            [("run-older", 7, ["z"], METHOD_VERSION)],
        )
        conn.execute(
            "INSERT INTO web_topic_metrics (run_id, window_start, window_end, n_stored, n_with_body,"
            " n_modelled, n_outliers, outlier_rate, body_coverage, duplicate_rate, embedding_window,"
            " truncation_share, reportable, coherence_sample, label_agreement, label_validator_model)"
            " VALUES ('run-older', ?, ?, 3, 3, 3, 0, 0.0, 1.0, 0.0, 128, 0.0, true, 1, NULL, NULL)",
            [date(2026, 10, 1), date(2026, 10, 31)],
        )
        older = coherence_from_store(repo, run_id="run-older")
        latest = coherence_from_store(repo)
    finally:
        conn.close()

    assert older.run_id == "run-older"
    assert older.entries[0].topic_id == 7
    assert older.entries[0].n_assignments == 0, (
        "no assignment carries that topic, and none is guessed"
    )
    assert older.entries[0].n_fit_sample == 3
    assert latest.run_id == RUN_ID


def test_a_rebuilt_sample_carries_the_single_outlet_count(initialized_db: Path) -> None:
    """D-057: the count the G3 review reads must not need a refit, so a rebuild counts it too.

    The big topic stays inside one outlet; the small one is split, so it is not counted as single-outlet
    however much its headlines look alike.
    """
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _stored_run(conn)
        for index in range(12):
            _publication(repo, f"big-{index:02d}", WINDOW_START + timedelta(days=index % 28))
        for index in range(4):
            _publication(
                repo,
                f"small-{index:02d}",
                WINDOW_START + timedelta(days=index),
                source_id="imedi" if index < 2 else "rustavi2",
            )
        assigned = [f"big-{index:02d}" for index in range(12)] + [
            f"small-{index:02d}" for index in range(4)
        ]
        repo.replace_publication_topics(
            [_assignment(publication_id) for publication_id in assigned],
            method_version=METHOD_VERSION,
            labels={1: "დიდი თემა"},
        )
        sample = coherence_from_store(repo)
    finally:
        conn.close()

    big, small = sample.entries
    assert big.outlet_mix == (("imedi", 12),)
    assert small.outlet_mix == (("imedi", 2), ("rustavi2", 2)), (
        "a tie is broken by outlet name, so the file is deterministic"
    )
    (dominant,) = [row for row in sample.dominance if row.topic_id == 1]
    assert (dominant.outlet, dominant.n_outlet, dominant.n_assigned) == ("imedi", 12, 12)
    assert dominant.single_outlet, "12 of 12 imedi is the case D-057 asks the sample to show"
    (split,) = [row for row in sample.dominance if row.topic_id == 2]
    assert split.share == 0.5
    assert not split.single_outlet
    assert [row.topic_id for row in sample.dominance] == [1, 2], "largest share first"


def test_rebuilding_a_run_that_does_not_exist_is_refused(initialized_db: Path) -> None:
    """An unknown run id is an error the caller can report, not an empty sample."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        with pytest.raises(LookupError):
            coherence_from_store(repo, run_id="nope")
    finally:
        conn.close()
