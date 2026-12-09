"""SPEC-022 Amendment A1 tests (FR-A1.1 … FR-A1.5), written before implementation.

Three properties are pinned:

* a 200 "news not found" template is not stored (FR-A1.1);
* migration 019 adds ``publications.status`` defaulting to ``active`` and a ``gone`` row leaves every
  denominator while staying present in the table (FR-A1.2, FR-A1.3);
* ``body_coverage_text_bearing`` is the companion figure the run publishes beside ``body_coverage``
  (FR-A1.5), computed without weakening the gate.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from gtaf.application.ingest_web import store_article
from gtaf.domain.agenda import body_coverage, body_coverage_text_bearing
from gtaf.domain.web import WebSource, imedi_article_absent
from gtaf.infrastructure.db import connect
from gtaf.infrastructure.repository import DuckDBRepository

MOMENT = datetime(2026, 12, 7, 12, 0)

# No publishedAt / <time> / datetime= stamp, and the absent marker in the title: the recogniser's shape.
ABSENT_PAGE = (
    "<html><head><title>სიახლე ვერ მოიძებნა</title></head>"
    "<body><p>გვერდი ვერ მოიძებნა.</p></body></html>"
)
# A real article: a JSON-LD date and one long prose paragraph the excerpt rules keep.
PRESENT_PAGE = (
    '<script type="application/ld+json">'
    '{"@type": "NewsArticle", "datePublished": "2026-11-10T15:40:00+04:00"}'
    '</script><div class="page__usercontent"><p>'
    "ეს არის სრულფასოვანი სტატიის ტექსტი, რომელიც საკმარისად გრძელია იმისთვის, რომ ამონაწერის "
    "წესები მას ნამდვილ ტექსტად აღიარებდეს და არა ნავიგაციად ან რეკლამად."
    "</p></div>"
)


class FakeStore:
    """Minimal store that records upserts (no database)."""

    def __init__(self) -> None:
        self.rows: list[tuple[object, ...]] = []

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        self.rows.append(row)
        return 1

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        return None

    def record_source_run(self, **_kwargs: object) -> None:  # pragma: no cover - unused here
        pass


def _imedi_source() -> WebSource:
    return WebSource(
        source_id="imedi",
        name_en="Imedi",
        leaning="pro-government",
        base_url="https://imedi.ge",
        access_mode="full",
        kind="listing",
        listing_url="https://imedi.ge/archive",
        active=True,
        feasibility_verdict="feasible",
        link_pattern="/ge/",
    )


def test_frA1_1_absent_template_is_not_stored() -> None:
    """A 200 not-found page writes no publication and reports a hole (stored 0)."""
    store = FakeStore()
    outcome = store_article(
        _imedi_source(),
        url="https://imedi.ge/ge/politika/482398/story",
        title="",
        page=ABSENT_PAGE,
        published_at=None,
        moment=MOMENT,
        store=store,
    )
    assert imedi_article_absent(ABSENT_PAGE) is True
    assert outcome.stored == 0
    assert outcome.with_text is False
    assert store.rows == []  # nothing upserted: a hole, not a publication


def test_frA1_1_body_bearing_article_is_stored() -> None:
    """The control: the same path still stores a genuine article."""
    store = FakeStore()
    outcome = store_article(
        _imedi_source(),
        url="https://imedi.ge/ge/politika/476280/story",
        title="რეალური სტატია",
        page=PRESENT_PAGE,
        published_at=None,
        moment=MOMENT,
        store=store,
    )
    assert imedi_article_absent(PRESENT_PAGE) is False
    assert outcome.stored == 1
    assert len(store.rows) == 1


def _insert_publication(conn, publication_id: str, *, status: str | None) -> None:
    """Insert one dated imedi publication, optionally forcing a status (else the column default)."""
    columns = "publication_id, source_id, url, title, published_at, body_chars, fetched_at"
    values: list[object] = [
        publication_id,
        "imedi",
        f"https://imedi.ge/ge/politika/{publication_id}/story",
        "სათაური",
        "2026-11-10 12:00:00",
        0,
        "2026-12-01 00:00:00",
    ]
    if status is None:
        conn.execute(f"INSERT INTO publications ({columns}) VALUES (?, ?, ?, ?, ?, ?, ?)", values)
    else:
        conn.execute(
            f"INSERT INTO publications ({columns}, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [*values, status],
        )


def test_frA1_2_3_gone_row_leaves_denominators_but_stays(initialized_db: Path) -> None:
    """A 'gone' row is excluded from the agenda input and coverage counts, yet remains in the table."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _insert_publication(conn, "imedi-active-1", status=None)  # default must be 'active'
        _insert_publication(conn, "imedi-gone-1", status="gone")

        default_status = conn.execute(
            "SELECT status FROM publications WHERE publication_id = 'imedi-active-1'"
        ).fetchone()[0]
        assert default_status == "active"

        window = repo.list_window_publications(
            start=datetime(2026, 10, 1).date(), end=datetime(2026, 11, 30).date()
        )
        ids = {publication.publication_id for publication in window}
        assert ids == {"imedi-active-1"}  # the gone row is not in the agenda fit input

        stats = {row[0]: row[2] for row in repo.publication_stats()}
        assert stats.get("imedi") == 1  # the coverage population counts only the active row

        total_rows = conn.execute("SELECT count(*) FROM publications").fetchone()[0]
        assert total_rows == 2  # retired, never deleted
    finally:
        conn.close()


def test_frA1_3_dated_backfill_list_skips_gone(initialized_db: Path) -> None:
    """A bodies pass never re-probes a retired page, while an active stub is still listed (FR-A1.3, §4.4).

    The dated candidate list feeds the body pass: it must skip ``gone`` rows, or every pass spends polite
    requests on pages that are still the not-found template, and the work list disagrees with the
    denominator the coverage report quotes. An active row with no body must remain in the list — the
    filter is ``status``, never "already has a body".
    """
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _insert_publication(conn, "imedi-active-2", status=None)
        _insert_publication(conn, "imedi-gone-2", status="gone")

        listed = repo.list_publication_urls(
            source_id="imedi",
            start=datetime(2026, 10, 1).date(),
            end=datetime(2026, 11, 30).date(),
        )
        assert [row[0] for row in listed] == ["imedi-active-2"]

        unbounded = repo.list_publication_urls(source_id="imedi")
        assert "imedi-gone-2" not in {row[0] for row in unbounded}
    finally:
        conn.close()


def test_frA1_3_undated_backfill_list_skips_gone(initialized_db: Path) -> None:
    """The undated work list (re-date and stale-body passes) skips retired rows too (FR-A1.3)."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        for publication_id, status in (
            ("imedi-undated-active", None),
            ("imedi-undated-gone", "gone"),
        ):
            conn.execute(
                "INSERT INTO publications (publication_id, source_id, url, title, published_at,"
                " body_chars, fetched_at, status) VALUES (?, 'imedi', ?, ?, NULL, 0, ?, ?)",
                [
                    publication_id,
                    f"https://imedi.ge/ge/politika/{publication_id}/story",
                    "სათაური",
                    "2026-12-01 00:00:00",
                    status or "active",
                ],
            )

        undated = repo.undated_publication_urls(source_id="imedi")
        assert [row[0] for row in undated] == ["imedi-undated-active"]
    finally:
        conn.close()


def test_frA1_5_text_bearing_coverage_is_companion_not_weaker() -> None:
    """The companion figure compares to a hand value and 0.0 when the denominator is not positive."""
    assert body_coverage_text_bearing(80, 100, 20) == 80 / 80
    assert body_coverage_text_bearing(50, 100, 20) == 50 / 80
    assert body_coverage_text_bearing(10, 20, 20) == 0.0  # no text-bearing population
    # The gate itself is unchanged: body_coverage still divides by the full active denominator.
    assert body_coverage(100, 80) == 0.8
