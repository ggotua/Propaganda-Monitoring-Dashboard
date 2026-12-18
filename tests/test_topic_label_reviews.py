"""The recorded verdicts on the pilot run's topic labels (D-062 §4, D-064).

The document is the input and the database is the record, so these tests hold three things: the
parser reads only what the document says (a topic with no verdict or a rename missing a language is
refused, never guessed), the store keeps every verdict append-only so a later review sits beside the
one it replaced, and the readers prefer the newest review over the labeller's proposal without
overwriting it.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from gtaf.application.topic_label_review import (
    ReviewDocumentError,
    parse_review_document,
    record_label_reviews,
)
from gtaf.domain.agenda import (
    StoredAgendaRun,
    StoredWebTopic,
    TopicLabelReview,
    recorded_g3_verdict,
)
from gtaf.infrastructure.db import connect
from gtaf.infrastructure.repository import DuckDBRepository

REPO_ROOT = Path(__file__).resolve().parents[1]
REVIEW_DOC = REPO_ROOT / "docs" / "WEB-TOPIC-LABELS-REVIEW.md"
RUN_ID = "8585f1fb18ae44a5b64c442bdea3a0e7"
METHOD_VERSION = "webtopic-fake-1"

DOC = """## topic 1 — 315 publication(s)

- label_ka: აფეთქება ფონიჭალაში
- label_en: Explosion in Ponichala
- verdict: ok

## topic 2 — 437 publication(s)

- label_ka: საქართველო-ევროკავშირის ურთიერთობები
- label_en: Georgia-EU relations
- verdict: rename to: EN "Georgia and the EU" | KA "საქართველო და ევროკავშირი"
"""


def test_the_document_yields_the_twenty_verdicts_it_states() -> None:
    """D-062 §1: nine accepted, eleven renamed, and the verdict line is where both live."""
    reviews = parse_review_document(REVIEW_DOC.read_text(encoding="utf-8"))

    assert len(reviews) == 20
    assert sum(1 for review in reviews if review.verdict == "ok") == 9
    renamed = {review.topic_id for review in reviews if review.verdict == "renamed"}
    assert renamed == {0, 3, 4, 15, 6, 8, 17, 12, 25, 11, 16}


def test_a_renamed_label_is_read_in_both_languages() -> None:
    """D-062 §1: the published name is the verdict's, and both languages are published."""
    by_id = {review.topic_id: review for review in parse_review_document(DOC)}

    assert by_id[2].label_en == "Georgia and the EU"
    assert by_id[2].label_ka == "საქართველო და ევროკავშირი"
    assert by_id[2].verdict == "renamed"


def test_an_ok_verdict_carries_the_documents_own_proposal() -> None:
    """A verdict of ``ok`` publishes the proposal that sits above it, copied and not re-typed."""
    by_id = {review.topic_id: review for review in parse_review_document(DOC)}

    assert by_id[1].verdict == "ok"
    assert by_id[1].label_ka == "აფეთქება ფონიჭალაში"
    assert by_id[1].label_en == "Explosion in Ponichala"


def test_an_escaped_quote_survives_the_parse() -> None:
    """Measured 2026-12-13: topic 11's English name carries quotes, written escaped in the document."""
    text = REVIEW_DOC.read_text(encoding="utf-8")
    by_id = {review.topic_id: review for review in parse_review_document(text)}

    assert by_id[11].label_en == '"USAID files" and colour-revolution allegations'
    assert by_id[11].label_ka == "„USAID-ის ფაილები“ და ფერადი რევოლუციების ბრალდებები"


def test_a_topic_without_a_verdict_is_refused() -> None:
    """FR-16 + D-062: a topic nobody judged has no name to publish, so nothing is invented for it."""
    text = DOC.replace("- verdict: ok\n", "")

    with pytest.raises(ReviewDocumentError, match="topic 1"):
        parse_review_document(text)


@pytest.mark.parametrize(
    "line",
    [
        'rename to: EN "Georgia and the EU"',
        'rename to: KA "საქართველო და ევროკავშირი"',
        'rename to: EN "" | KA "საქართველო და ევროკავშირი"',
    ],
)
def test_a_rename_without_both_languages_is_refused(line: str) -> None:
    """D-062 §4: a renamed label must be publishable in both languages, or it is not a verdict."""
    text = DOC.replace(
        'rename to: EN "Georgia and the EU" | KA "საქართველო და ევროკავშირი"', line
    )

    with pytest.raises(ReviewDocumentError, match="both languages"):
        parse_review_document(text)


def test_a_document_with_no_verdict_lines_is_refused() -> None:
    """An empty record must not be read as "nothing to record" and silently succeed."""
    with pytest.raises(ReviewDocumentError, match="no verdict"):
        parse_review_document("# nothing here\n")


def test_a_topic_reviewed_twice_is_refused() -> None:
    """Two verdicts for one topic in one document are ambiguous; the document says one thing."""
    with pytest.raises(ReviewDocumentError, match="more than once"):
        parse_review_document(DOC + "\n" + DOC.split("## topic 2")[0])


class FakeReviewStore:
    """Stand-in for the repository slice :func:`record_label_reviews` reads and writes through."""

    def __init__(
        self,
        topic_ids: tuple[int, ...] = (1, 2),
        *,
        inserted: int | None = None,
        info: StoredAgendaRun | None = None,
    ) -> None:
        """Configure the stored run, its topic ids and how many rows the insert accepts."""
        self.info = info or StoredAgendaRun(
            run_id=RUN_ID,
            method_version=METHOD_VERSION,
            window_start=date(2026, 11, 1),
            window_end=date(2026, 11, 30),
            n_topics=len(topic_ids),
        )
        self.topics = tuple(
            StoredWebTopic(
                topic_id=topic_id,
                label="proposal",
                keywords=("k",),
                n_assignments=1,
                n_fit_sample=None,
            )
            for topic_id in topic_ids
        )
        self.inserted = len(topic_ids) if inserted is None else inserted
        self.calls: list[tuple[str, tuple[TopicLabelReview, ...], date, str, str]] = []

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return the configured run, or None when another run was asked for."""
        if run_id is not None and run_id != self.info.run_id:
            return None
        return self.info

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return the run's stored topics."""
        return self.topics

    def insert_web_topic_label_reviews(
        self,
        run_id: str,
        reviews: tuple[TopicLabelReview, ...],
        *,
        reviewed_on: date,
        reviewer: str,
        source: str,
    ) -> int:
        """Record the call and report the configured number of new rows."""
        self.calls.append((run_id, tuple(reviews), reviewed_on, reviewer, source))
        return min(self.inserted, len(reviews))


def test_a_recorded_review_is_written_once_with_its_provenance() -> None:
    """D-062 §4: the write path copies the document's verdicts and records who judged them, when."""
    store = FakeReviewStore()

    result = record_label_reviews(
        store,
        run_id=RUN_ID,
        document=DOC,
        reviewer="george",
        reviewed_on=date(2026, 12, 13),
        source="docs/WEB-TOPIC-LABELS-REVIEW.md",
    )

    assert result.run_id == RUN_ID
    assert result.recorded == 2
    assert result.already_recorded == 0
    run_id, reviews, reviewed_on, reviewer, source = store.calls[0]
    assert run_id == RUN_ID
    assert [review.topic_id for review in reviews] == [1, 2]
    assert reviewed_on == date(2026, 12, 13)
    assert reviewer == "george"
    assert source == "docs/WEB-TOPIC-LABELS-REVIEW.md"


def test_a_topic_the_run_does_not_store_is_refused() -> None:
    """A verdict about a topic the run does not have is a mismatch, not a row."""
    store = FakeReviewStore(topic_ids=(1,))

    with pytest.raises(ValueError, match="topic 2"):
        record_label_reviews(
            store,
            run_id=RUN_ID,
            document=DOC,
            reviewer="george",
            reviewed_on=date(2026, 12, 13),
            source="doc",
        )
    assert store.calls == [], "nothing is written before the whole document is checked"


def test_an_unknown_run_is_refused() -> None:
    """Labelling a run that is not stored is a config error, and it writes nothing."""
    store = FakeReviewStore()

    with pytest.raises(LookupError, match="not a stored agenda run"):
        record_label_reviews(
            store,
            run_id="00000000000000000000000000000000",
            document=DOC,
            reviewer="george",
            reviewed_on=date(2026, 12, 13),
            source="doc",
        )
    assert store.calls == []


def test_a_second_pass_on_the_same_day_reports_what_was_already_recorded() -> None:
    """A re-run is idempotent: the same verdict on the same date is one row, and it says so."""
    store = FakeReviewStore(inserted=0)

    result = record_label_reviews(
        store,
        run_id=RUN_ID,
        document=DOC,
        reviewer="george",
        reviewed_on=date(2026, 12, 13),
        source="doc",
    )

    assert result.recorded == 0
    assert result.already_recorded == 2


def _store_topic(conn: duckdb.DuckDBPyConnection, topic_id: int, label_ka: str) -> None:
    """Store one run-topic row with the labeller's proposal, so a review can sit beside it."""
    conn.execute(
        "INSERT INTO web_topics (run_id, topic_id, label_ka, label_en, keywords, n_publications,"
        " method_version) VALUES (?, ?, ?, ?, [], 1, ?)",
        [RUN_ID, topic_id, label_ka, "proposal en", METHOD_VERSION],
    )


def _store_run(conn: duckdb.DuckDBPyConnection) -> None:
    """Store the run row every web topic and review hangs off, with metrics so it reads as a run."""
    conn.execute(
        "INSERT INTO runs (run_id, stage, status, started_at, finished_at, n_items, params_json)"
        " VALUES (?, 'web_topics', 'ok', ?, NULL, 0, '{}')",
        [RUN_ID, datetime(2026, 12, 11, 9, 0, 0)],
    )
    conn.execute(
        "INSERT INTO web_topic_metrics VALUES"
        " (?, '2026-11-01', '2026-11-30', 2, 2, 100, 0, 0.0, 1.0, 0.0, 3, 0.0, TRUE, 1, NULL, NULL)",
        [RUN_ID],
    )


def test_migration_023_creates_the_append_only_review_table(initialized_db: Path) -> None:
    """D-062 §4: one row per verdict, a CHECK on the verdict, and a foreign key to the topic."""
    conn = connect(initialized_db)
    try:
        _store_run(conn)
        _store_topic(conn, 1, "პროპოზიცია")
        tables = {
            str(row[0])
            for row in conn.execute("SELECT table_name FROM information_schema.tables").fetchall()
        }
        conn.execute(
            "INSERT INTO web_topic_label_reviews VALUES"
            " (?, 1, '2026-12-13', 'george', 'renamed', 'სახელი', 'name', 'doc')",
            [RUN_ID],
        )
        with pytest.raises(duckdb.Error):
            conn.execute(
                "INSERT INTO web_topic_label_reviews VALUES"
                " (?, 1, '2026-12-14', 'george', 'guessed', 'სახელი', 'name', 'doc')",
                [RUN_ID],
            )
        with pytest.raises(duckdb.Error):
            conn.execute(
                "INSERT INTO web_topic_label_reviews VALUES"
                " (?, 99, '2026-12-13', 'george', 'ok', 'სახელი', 'name', 'doc')",
                [RUN_ID],
            )
    finally:
        conn.close()

    assert "web_topic_label_reviews" in tables


def test_the_newest_review_is_the_label_that_prints(initialized_db: Path) -> None:
    """D-062 §4: a reviewed name wins over the proposal, and a topic with no review keeps it."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _store_run(conn)
        _store_topic(conn, 1, "პროპოზიცია")
        _store_topic(conn, 2, "სხვა პროპოზიცია")
        repo.insert_web_topic_label_reviews(
            RUN_ID,
            (
                TopicLabelReview(1, "ok", "პროპოზიცია", "proposal en"),
                TopicLabelReview(2, "renamed", "გადარქმეული", "renamed en"),
            ),
            reviewed_on=date(2026, 12, 13),
            reviewer="george",
            source="docs/WEB-TOPIC-LABELS-REVIEW.md",
        )
        labels = repo.agenda_topic_labels(RUN_ID)
        stored = {topic.topic_id: topic.label for topic in repo.stored_web_topics(RUN_ID)}
        proposals = {
            int(row[0]): str(row[1])
            for row in conn.execute(
                "SELECT topic_id, label_ka FROM web_topics ORDER BY topic_id"
            ).fetchall()
        }
    finally:
        conn.close()

    assert labels == {1: "პროპოზიცია", 2: "გადარქმეული"}
    assert stored == {1: "პროპოზიცია", 2: "გადარქმეული"}
    assert proposals == {1: "პროპოზიცია", 2: "სხვა პროპოზიცია"}, "the proposal is never overwritten"


def test_a_later_review_replaces_the_printed_name_and_keeps_the_earlier_row(
    initialized_db: Path,
) -> None:
    """D-062 §4: a re-review is a new row; the verdict it replaced stays readable beside it."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _store_run(conn)
        _store_topic(conn, 1, "პროპოზიცია")
        first = repo.insert_web_topic_label_reviews(
            RUN_ID,
            (TopicLabelReview(1, "renamed", "პირველი", None),),
            reviewed_on=date(2026, 12, 13),
            reviewer="george",
            source="doc",
        )
        second = repo.insert_web_topic_label_reviews(
            RUN_ID,
            (TopicLabelReview(1, "renamed", "მეორე", None),),
            reviewed_on=date(2026, 12, 20),
            reviewer="george",
            source="doc",
        )
        again = repo.insert_web_topic_label_reviews(
            RUN_ID,
            (TopicLabelReview(1, "renamed", "მესამე", None),),
            reviewed_on=date(2026, 12, 20),
            reviewer="george",
            source="doc",
        )
        labels = repo.agenda_topic_labels(RUN_ID)
        rows = conn.execute(
            "SELECT reviewed_on, label_ka FROM web_topic_label_reviews"
            " WHERE run_id = ? ORDER BY reviewed_on",
            [RUN_ID],
        ).fetchall()
    finally:
        conn.close()

    assert (first, second, again) == (1, 1, 0), "an existing verdict for that date is not replaced"
    assert labels == {1: "მეორე"}, "the newest review wins"
    assert [str(row[0]) for row in rows] == ["2026-12-13", "2026-12-20"], "append-only"


def test_cli_records_the_document_and_the_reader_prints_the_reviewed_name(
    initialized_db: Path, tmp_path: Path, capsys
) -> None:
    """D-062 §4 end to end: `agenda-labels review` writes, and the reader prefers the review."""
    from gtaf.cli import main

    conn = connect(initialized_db)
    try:
        _store_run(conn)
        _store_topic(conn, 1, "პროპოზიცია")
        _store_topic(conn, 2, "სხვა პროპოზიცია")
    finally:
        conn.close()
    document = tmp_path / "review.md"
    document.write_text(DOC, encoding="utf-8")

    code = main(
        [
            "agenda-labels",
            "review",
            "--db",
            str(initialized_db),
            "--run",
            RUN_ID,
            "--from",
            str(document),
            "--reviewer",
            "george",
            "--reviewed-on",
            "2026-12-13",
        ]
    )
    printed = capsys.readouterr().out
    conn = connect(initialized_db, read_only=True)
    try:
        labels = DuckDBRepository(conn).agenda_topic_labels(RUN_ID)
        rows = conn.execute("SELECT count(*) FROM web_topic_label_reviews").fetchone()
    finally:
        conn.close()

    assert code == 0
    assert "2 verdict(s) recorded" in printed
    assert "0 already recorded" in printed
    assert labels == {1: "აფეთქება ფონიჭალაში", 2: "საქართველო და ევროკავშირი"}
    assert rows is not None and rows[0] == 2


def test_cli_refuses_a_run_that_is_not_stored(initialized_db: Path, tmp_path: Path, capsys) -> None:
    """A typo in the run id is a config refusal (exit 2), not a traceback."""
    from gtaf.cli import EXIT_CONFIG, main

    document = tmp_path / "review.md"
    document.write_text(DOC, encoding="utf-8")

    code = main(
        [
            "agenda-labels",
            "review",
            "--db",
            str(initialized_db),
            "--run",
            "00000000000000000000000000000000",
            "--from",
            str(document),
            "--reviewer",
            "george",
            "--reviewed-on",
            "2026-12-13",
        ]
    )
    assert code == EXIT_CONFIG
    assert "not a stored agenda run" in capsys.readouterr().err


def test_the_pilot_verdict_carries_the_four_limits_d059_recorded() -> None:
    """FR-19 + D-059: a recorded pass prints with every limit it was recorded with."""
    verdict = recorded_g3_verdict(RUN_ID)

    assert verdict is not None
    assert verdict.startswith("PASS")
    for limit in ("20 largest topics", "33.7 %", "no label", "rebuilt, not re-fitted"):
        assert limit in verdict


def _shares_result(run_id: str):
    """Return one empty week of shares for the fixed run, as the printer receives it."""
    from datetime import date as _date

    from gtaf.application.agenda import SharesResult

    return SharesResult(
        run_id=run_id,
        method_version=METHOD_VERSION,
        week=_date(2026, 11, 23),
        reportable=True,
        rows=(),
        unlabelled_topics=(),
    )


def test_agenda_shares_prints_the_recorded_verdict_instead_of_pending(
    initialized_db: Path, monkeypatch, capsys
) -> None:
    """FR-19 + D-059: the printer reads the recorded verdict through the same path as the markdown."""
    from gtaf.cli import main

    monkeypatch.setattr(
        "gtaf.cli.agenda_shares", lambda reader, repo, *, week, run_id=None: _shares_result(run_id)
    )
    code = main(
        ["agenda-shares", "--db", str(initialized_db), "--week", "2026-11-23", "--run", RUN_ID]
    )
    printed = capsys.readouterr().out

    assert code == 0
    assert "G3 status: RECORDED" in printed
    assert "D-059" in printed
    assert "33.7 %" in printed, "the recorded limits travel with the verdict"
    assert "G3 is pending" not in printed


def test_agenda_shares_keeps_g3_pending_for_a_run_without_a_verdict(
    initialized_db: Path, monkeypatch, capsys
) -> None:
    """FR-19: a fit George has not judged still prints the pending statement, never a pass."""
    from gtaf.cli import main

    monkeypatch.setattr(
        "gtaf.cli.agenda_shares",
        lambda reader, repo, *, week, run_id=None: _shares_result(
            "00000000000000000000000000000000"
        ),
    )
    code = main(["agenda-shares", "--db", str(initialized_db), "--week", "2026-11-23"])
    printed = capsys.readouterr().out

    assert code == 0
    assert "G3 status: PENDING" in printed
    assert "FR-19" in printed
    assert "D-059" not in printed
