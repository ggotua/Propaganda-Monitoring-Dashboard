"""SPEC-020 FR-8 backfill tests.

Every test is named from the requirement it covers (`test_fr8_<case>`), and none touches the network: the
fetcher and store are fakes, and the walk's dates come from inline article pages. The point of these tests is
that a walk is *resumable* and *bounded* — a run that quietly restarts from the top, or one that treats a hole
in an id space as the end of the archive, silently under-collects while reporting success.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from gtaf.application.backfill import (
    BackfillCursor,
    backfill_source,
    cursor_file,
    load_cursor,
    save_cursor,
)
from gtaf.domain.web import (
    FORMULA_ROW_STEP,
    POSTV_STOP_GRACE,
    WebFetchError,
    WebSource,
    gpb_feed_url,
    parse_gpb_feed,
    robots_content_hash,
)

START = date(2026, 10, 1)

POSTV_ROBOTS = "User-agent: *\nAllow: /\n"
FORMULA_ROBOTS = (
    "User-agent: *\n"
    "Disallow: /?m=46&kw\n"
    "Disallow: /index.php?m=46&kw\n"
    "Disallow: /tag\n"
    "Disallow: /news/%\n"
)


def article_page(day: str, *, headline: str) -> str:
    """Return an article page carrying a date and enough body text to be stored."""
    body = (
        "ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის და "
        "საკმარისად გრძელია იმისთვის, რომ ამონაწერის წესები მას სრულ ტექსტად აღიარებდეს."
    )
    return (
        f"<h1>{headline}</h1>"
        f'<time datetime="{day}T09:00:00">today</time>'
        f'<meta property="article:published_time" content="{day}T09:00:00+04:00">'
        f"<p>{body}</p>"
    )


def postv_url(post_id: int) -> str:
    """Return the POSTV article URL the walk will request for an id."""
    return f"https://postvmedia.ge/?p={post_id}"


def formula_block_url(row: int) -> str:
    """Return the Formula load-more URL the walk will request for a row offset."""
    return f"https://formulanews.ge/index.php?module=news_category&category=all&row={row}"


def formula_card(article_id: int, *, headline: str) -> str:
    """Return one listing card in the shape Formula's AJAX endpoint returns."""
    return f'<a href="/News/{article_id}"><h3>{headline}</h3></a>'


def formula_article_url(article_id: int) -> str:
    """Return the absolute article URL a Formula card resolves to."""
    return f"https://formulanews.ge/News/{article_id}"


def make_source(**overrides: object) -> WebSource:
    defaults: dict[str, object] = dict(
        source_id="postv",
        name_en="POSTV",
        leaning="pro-government",
        base_url="https://postvmedia.ge",
        access_mode="full",
        kind="listing",
        listing_url="https://postvmedia.ge/?cat=18",
        link_pattern=r"\?p=\d+",
        feasibility_verdict="feasible",
    )
    defaults.update(overrides)
    return WebSource(**defaults)  # type: ignore[arg-type]


class FakeStore:
    """Records what the walk stored."""

    def __init__(self) -> None:
        self.rows: list[tuple[object, ...]] = []
        self.run_calls: list[dict[str, object]] = []

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        self.rows.append(row)
        return 1

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        return None

    def record_source_run(self, **kwargs: object) -> None:
        self.run_calls.append(kwargs)


class DedupingStore(FakeStore):
    """A store that recognises a body hash it has already seen, as the real one does."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: set[str] = set()

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        if body_hash in self.seen:
            return f"dup-{body_hash[:8]}"
        self.seen.add(body_hash)
        return None


class FakeFetcher:
    """Serves canned pages and fails the URLs it was told to fail."""

    def __init__(
        self,
        *,
        robots: str | None = None,
        pages: dict[str, str] | None = None,
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.robots = robots
        self.pages = pages or {}
        self.errors = errors or {}
        self.get_calls: list[str] = []

    def get(self, url: str, *, timeout: int = 30) -> str:
        self.get_calls.append(url)
        if url in self.errors:
            raise self.errors[url]
        return self.pages.get(url, "")

    def allowed(self, url: str) -> bool:
        return True

    def robots_text(self, url: str) -> str | None:
        return self.robots


def cursor_at(tmp_path: Path, source_id: str, position: int) -> Path:
    """Create a cursor file so a test can start the walk at a known position."""
    path = cursor_file(tmp_path, source_id)
    save_cursor(path, BackfillCursor(source_id=source_id, next_position=position))
    return path


# --- FR-6: the walk records its yield ------------------------------------------


def test_fr6_walk_records_yield_for_the_run(tmp_path: Path) -> None:
    """FR-6: a walk writes the run's yield next to its coverage, not coverage alone.

    The walk is the only ingest POSTV, GPB and Formula have had since 2026-12-04, and it recorded
    ``coverage_from`` and nothing else, so ``sources.yield_pct`` stayed NULL after every backfill. The
    denominator is what the walk discovered and read (``fetched``): a 404 id is not a publication, and a
    blocked or failed request leaves existence unknown, so neither can enter a discovered count.
    """
    pages = {
        postv_url(post_id): article_page("2026-10-05", headline=f"ამბავი ნომერი {post_id}")
        for post_id in (100, 99)
    }
    # Two ids answer, but with no prose: discovered and stored, no text — a video item, as POSTV writes them.
    pages.update({postv_url(post_id): "<h1>ვიდეო</h1>" for post_id in (98, 97)})
    store = FakeStore()

    result = backfill_source(
        make_source(),
        FakeFetcher(robots=POSTV_ROBOTS, pages=pages),
        store,
        start=START,
        max_requests=4,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.fetched == 4
    assert result.with_text == 2
    assert result.yield_pct == 50.0
    assert result.low_yield is False
    assert {
        "source_id": "postv",
        "coverage_from": date(2026, 10, 5),
        "yield_pct": 50.0,
    } in store.run_calls


def test_fr6_walk_that_discovered_nothing_records_no_yield(tmp_path: Path) -> None:
    """FR-6: an empty walk records no yield rather than 0 %.

    Every id answering 404 means nothing was discovered, which is "empty", not "0 % of what was found".
    Writing 0.0 would flag the outlet as low-yield on evidence that does not exist.
    """
    errors = {
        postv_url(post_id): WebFetchError(f"HTTP 404 for {postv_url(post_id)}", status=404)
        for post_id in (100, 99, 98, 97)
    }
    store = FakeStore()

    result = backfill_source(
        make_source(),
        FakeFetcher(robots=POSTV_ROBOTS, pages={}, errors=errors),
        store,
        start=START,
        max_requests=4,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.fetched == 0
    assert result.yield_pct is None
    assert result.low_yield is False
    assert store.run_calls[-1]["yield_pct"] is None


def test_fr6_walk_flags_a_low_yield(tmp_path: Path) -> None:
    """FR-6: a yield below ``min_yield_pct`` is flagged — Rustavi 2's 16-of-43 route is the example."""
    pages = {postv_url(100): article_page("2026-10-05", headline="ამბავი 100")}
    pages.update({postv_url(post_id): "<h1>ვიდეო</h1>" for post_id in (99, 98, 97)})
    store = FakeStore()

    result = backfill_source(
        make_source(),
        FakeFetcher(robots=POSTV_ROBOTS, pages=pages),
        store,
        start=START,
        max_requests=4,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.yield_pct == 25.0
    assert result.low_yield is True


def test_fr6_duplicate_article_still_counts_as_text_in_the_yield(tmp_path: Path) -> None:
    """FR-6: a republished article is not a text loss, so it stays in the yield numerator.

    A resumed walk re-reads ids it has already stored (the Formula block boundary re-reads a whole block),
    and each of those comes back as a duplicate. Counting them as a loss would report a 0 % yield for an
    outlet whose prose is all stored.
    """
    pages = {
        postv_url(post_id): article_page("2026-10-05", headline="ერთი და იგივე ამბავი")
        for post_id in (100, 99, 98, 97)
    }
    store = DedupingStore()

    result = backfill_source(
        make_source(),
        FakeFetcher(robots=POSTV_ROBOTS, pages=pages),
        store,
        start=START,
        max_requests=4,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.fetched == 4
    assert result.duplicates == 3
    assert result.stored == 1
    assert result.with_text == 4
    assert result.yield_pct == 100.0
    assert result.low_yield is False


# --- FR-8: the POSTV id walk ---------------------------------------------------


def test_fr8_postv_stops_after_grace_of_old_articles(tmp_path: Path) -> None:
    newer = list(range(100, 95, -1))
    older = list(range(95, 95 - POSTV_STOP_GRACE, -1))
    pages = {
        postv_url(post_id): article_page("2026-10-05", headline=f"ახალი ამბავი ნომერი {post_id}")
        for post_id in newer
    }
    pages.update(
        {
            postv_url(post_id): article_page(
                "2026-09-28", headline=f"ძველი ამბავი ნომერი {post_id}"
            )
            for post_id in older
        }
    )
    fetcher = FakeFetcher(robots=POSTV_ROBOTS, pages=pages)
    store = FakeStore()

    result = backfill_source(
        make_source(),
        fetcher,
        store,
        start=START,
        max_requests=200,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.complete is True
    assert result.stopped is False
    assert result.requests == len(newer) + len(older)
    assert result.next_position == older[-1] - 1
    assert result.stored == len(pages)
    assert result.earliest == date(2026, 9, 28)
    assert {
        "source_id": "postv",
        "coverage_from": date(2026, 9, 28),
        "yield_pct": 100.0,
    } in store.run_calls


def test_fr8_postv_gap_does_not_end_walk(tmp_path: Path) -> None:
    pages = {
        postv_url(post_id): article_page("2026-10-10", headline=f"სიახლე ნომერი {post_id}")
        for post_id in (100, 99, 97, 96)
    }
    fetcher = FakeFetcher(
        robots=POSTV_ROBOTS,
        pages=pages,
        errors={
            postv_url(98): WebFetchError("HTTP 404 for https://postvmedia.ge/?p=98", status=404)
        },
    )

    result = backfill_source(
        make_source(),
        fetcher,
        FakeStore(),
        start=START,
        max_requests=10,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.gaps == 1
    assert result.stopped is False
    assert result.complete is False
    assert postv_url(97) in fetcher.get_calls
    assert result.next_position == 90


def test_fr8_postv_server_error_stops_on_the_id_instead_of_stepping_over_it(
    tmp_path: Path,
) -> None:
    # A 500 says nothing about whether the id holds an article. Treating it as a gap would walk past a
    # publication and still report a finished backfill.
    pages = {postv_url(100): article_page("2026-10-10", headline="სიახლე ნომერი 100")}
    fetcher = FakeFetcher(
        robots=POSTV_ROBOTS,
        pages=pages,
        errors={
            postv_url(99): WebFetchError("HTTP 500 for https://postvmedia.ge/?p=99", status=500)
        },
    )
    cursor = cursor_at(tmp_path, "postv", 100)

    result = backfill_source(
        make_source(),
        fetcher,
        FakeStore(),
        start=START,
        max_requests=10,
        cursor_path=cursor,
    )

    assert result.stopped is True
    assert "HTTP 500" in (result.stopped_reason or "")
    assert result.gaps == 0
    assert result.failed == 1
    assert result.next_position == 99
    assert load_cursor(cursor, source_id="postv", default_position=0).next_position == 99


def test_fr8_postv_resumes_from_cursor(tmp_path: Path) -> None:
    pages = {
        postv_url(post_id): article_page("2026-10-12", headline=f"ამბავი ნომერი {post_id}")
        for post_id in range(100, 90, -1)
    }
    cursor = cursor_at(tmp_path, "postv", 100)

    first = backfill_source(
        make_source(),
        FakeFetcher(robots=POSTV_ROBOTS, pages=pages),
        FakeStore(),
        start=START,
        max_requests=3,
        cursor_path=cursor,
    )

    assert first.requests == 3
    assert first.complete is False
    assert first.next_position == 97
    assert load_cursor(cursor, source_id="postv", default_position=0).next_position == 97

    second_fetcher = FakeFetcher(robots=POSTV_ROBOTS, pages=pages)
    second = backfill_source(
        make_source(),
        second_fetcher,
        FakeStore(),
        start=START,
        max_requests=3,
        cursor_path=cursor,
    )

    assert second_fetcher.get_calls[0] == postv_url(97)
    assert second.next_position == 94


def test_fr8_postv_undated_article_is_counted_not_fatal(tmp_path: Path) -> None:
    fetcher = FakeFetcher(
        robots=POSTV_ROBOTS, pages={postv_url(100): "<h1>სათაური</h1><p>ტექსტი</p>"}
    )

    result = backfill_source(
        make_source(),
        fetcher,
        FakeStore(),
        start=START,
        max_requests=1,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.undated == 1
    assert result.stopped is False
    assert result.next_position == 99


def test_fr8_postv_republished_article_counts_as_duplicate_not_undated(tmp_path: Path) -> None:
    # The same article under two ids is one publication: it is a duplicate, and it is not undated — its date
    # still tells the walk where in the id space it has arrived.
    pages = {
        postv_url(100): article_page("2026-10-09", headline="ერთი და იგივე სტატია"),
        postv_url(99): article_page("2026-10-05", headline="ერთი და იგივე სტატია"),
    }
    store = DedupingStore()

    result = backfill_source(
        make_source(),
        FakeFetcher(robots=POSTV_ROBOTS, pages=pages),
        store,
        start=START,
        max_requests=2,
        cursor_path=cursor_at(tmp_path, "postv", 100),
    )

    assert result.stored == 1
    assert result.duplicates == 1
    assert result.undated == 0
    assert result.earliest == date(2026, 10, 5)
    assert len(store.rows) == 1


# --- FR-8: the Formula load-more walk ------------------------------------------


def formula_source(**overrides: object) -> WebSource:
    """Return a Formula source; ``make_source`` supplies the rest."""
    defaults: dict[str, object] = dict(
        source_id="formula",
        name_en="Formula",
        leaning="pro-government",
        base_url="https://formulanews.ge",
        access_mode="full",
        kind="listing",
        listing_url="https://formulanews.ge/Category/All",
        link_pattern=r"News/\d+",
        feasibility_verdict="feasible",
    )
    defaults.update(overrides)
    return make_source(**defaults)


def formula_pages(first_day: str, second_day: str) -> dict[str, str]:
    """Return one block of two Formula cards plus the two article pages they point at."""
    return {
        formula_block_url(16): (
            formula_card(135593, headline="პარლამენტმა მიიღო ახალი კანონი")
            + formula_card(135592, headline="მთავრობის სხდომა გაიმართა დღეს")
        ),
        formula_article_url(135593): article_page(
            first_day, headline="პარლამენტმა მიიღო ახალი კანონი"
        ),
        formula_article_url(135592): article_page(
            second_day, headline="მთავრობის სხდომა გაიმართა დღეს"
        ),
    }


def test_fr8_formula_stops_when_block_is_older_than_start(tmp_path: Path) -> None:
    result = backfill_source(
        formula_source(),
        FakeFetcher(robots=FORMULA_ROBOTS, pages=formula_pages("2026-09-29", "2026-09-30")),
        FakeStore(),
        start=START,
        max_requests=10,
        cursor_path=cursor_at(tmp_path, "formula", 16),
    )

    assert result.complete is True
    assert result.requests == 3
    assert result.stored == 2
    assert result.earliest == date(2026, 9, 29)
    assert result.next_position == 16 + FORMULA_ROW_STEP


def test_fr8_formula_resumes_on_block_boundary(tmp_path: Path) -> None:
    cursor = cursor_at(tmp_path, "formula", 16)

    result = backfill_source(
        formula_source(),
        FakeFetcher(robots=FORMULA_ROBOTS, pages=formula_pages("2026-10-20", "2026-10-19")),
        FakeStore(),
        start=START,
        max_requests=2,
        cursor_path=cursor,
    )

    # The budget ran out inside the block, so the cursor must not advance: the next run re-reads the block
    # instead of silently skipping the articles this run never fetched.
    assert result.requests == 2
    assert result.stored == 1
    assert result.complete is False
    assert result.next_position == 16
    assert load_cursor(cursor, source_id="formula", default_position=0).next_position == 16


def test_fr8_formula_robots_change_halts_before_any_request(tmp_path: Path) -> None:
    store = FakeStore()
    fetcher = FakeFetcher(robots=FORMULA_ROBOTS)

    result = backfill_source(
        formula_source(robots_hash="stale"),
        fetcher,
        store,
        start=START,
        max_requests=10,
        cursor_path=cursor_at(tmp_path, "formula", 16),
    )

    assert result.robots_changed is True
    assert result.robots_action == "halt"
    assert fetcher.get_calls == []
    # The new hash is deliberately not written: it is the evidence George has to be asked about (FR-12).
    assert store.run_calls == []


def test_fr8_formula_robots_unchanged_proceeds(tmp_path: Path) -> None:
    store = FakeStore()
    current = robots_content_hash(FORMULA_ROBOTS)
    pages = {formula_block_url(16): formula_card(135593, headline="პარლამენტმა მიიღო ახალი კანონი")}
    fetcher = FakeFetcher(robots=FORMULA_ROBOTS, pages=pages)

    result = backfill_source(
        formula_source(robots_hash=current),
        fetcher,
        store,
        start=START,
        max_requests=10,
        cursor_path=cursor_at(tmp_path, "formula", 16),
    )

    assert result.robots_changed is False
    assert result.stopped is False
    assert store.run_calls[0] == {"source_id": "formula", "robots_hash": current}
    assert formula_block_url(16) in fetcher.get_calls


# --- FR-8: the GPB feed walk ----------------------------------------------------


def gpb_source(**overrides: object) -> WebSource:
    """Return a GPB source; ``make_source`` supplies the rest."""
    defaults: dict[str, object] = dict(
        source_id="gpb",
        name_en="GPB",
        leaning="pro-government",
        base_url="https://1tv.ge",
        access_mode="full",
        kind="listing",
        listing_url="https://1tv.ge/akhali-ambebi/",
        link_pattern=r"/news/[^/]+/",
        feasibility_verdict="feasible",
    )
    defaults.update(overrides)
    return make_source(**defaults)


def gpb_block_url(offset: int) -> str:
    """Return the feed URL the walk will request for an item offset."""
    return gpb_feed_url("https://1tv.ge", offset)


def gpb_item(post_id: int, *, published: str, headline: str) -> dict[str, object]:
    """Return one item in the shape the ``witv/posts`` feed returns."""
    slug = f"article-{post_id}"
    day, clock = published[:10], published[11:16]
    local = f"{clock}, {day[8:10]}.{day[5:7]}.{day[0:4]}"
    return {
        "ID": post_id,
        "post_type": "news",
        "post_title": headline,
        "post_slug": slug,
        "post_permalink": f"https://1tv.ge/news/{slug}",
        "post_date_gmt": published,
        "post_date": local,
    }


def gpb_block(*items: dict[str, object]) -> str:
    """Return one feed page body carrying ``items`` in the order given."""
    return json.dumps({"success": True, "data": list(items)}, ensure_ascii=False)


def test_fr8_gpb_stops_when_block_is_older_than_start(tmp_path: Path) -> None:
    fresh = [
        gpb_item(2439751, published="2026-10-02 07:18:56", headline="ახალი ამბავი დღეს"),
        gpb_item(2439750, published="2026-10-01 06:00:00", headline="სხვა ახალი ამბავი"),
    ]
    stale = [gpb_item(2439749, published="2026-09-30 20:00:00", headline="გუშინდელი ამბავი")]
    pages = {gpb_block_url(0): gpb_block(*fresh), gpb_block_url(12): gpb_block(*stale)}
    for item in (*fresh, *stale):
        pages[str(item["post_permalink"])] = article_page(
            str(item["post_date_gmt"])[:10], headline=str(item["post_title"])
        )

    result = backfill_source(
        gpb_source(),
        FakeFetcher(robots="User-agent: *\nAllow: /\n", pages=pages),
        FakeStore(),
        start=START,
        max_requests=20,
        cursor_path=cursor_at(tmp_path, "gpb", 0),
    )

    assert result.mechanism == "gpb-feed"
    assert result.complete is True
    assert result.requests == 5
    assert result.stored == 3
    assert result.earliest == date(2026, 9, 30)
    assert result.next_position == 24


def test_fr8_gpb_resumes_on_feed_block_boundary(tmp_path: Path) -> None:
    cursor = cursor_at(tmp_path, "gpb", 0)
    items = [
        gpb_item(2439751, published="2026-10-20 07:00:00", headline="პირველი ამბავი"),
        gpb_item(2439750, published="2026-10-19 07:00:00", headline="მეორე ამბავი"),
    ]
    pages = {gpb_block_url(0): gpb_block(*items)}
    for item in items:
        pages[str(item["post_permalink"])] = article_page(
            str(item["post_date_gmt"])[:10], headline=str(item["post_title"])
        )
    fetcher = FakeFetcher(robots="User-agent: *\nAllow: /\n", pages=pages)

    result = backfill_source(
        gpb_source(),
        fetcher,
        FakeStore(),
        start=START,
        max_requests=2,
        cursor_path=cursor,
    )

    # One budget unit went on the feed page itself, so only one article fitted: the cursor must stay on the
    # block rather than step to offset 12 and drop the article this run never fetched.
    assert result.requests == 2
    assert result.stored == 1
    assert result.complete is False
    assert result.next_position == 0
    assert load_cursor(cursor, source_id="gpb", default_position=0).next_position == 0


def test_fr8_gpb_feed_date_is_stored_when_page_has_none(tmp_path: Path) -> None:
    # FR-9 gives the article page's meta tag priority, but a GPB page without one must not become "undated"
    # while the feed already carries the publication timestamp.
    item = gpb_item(2439751, published="2026-10-11 05:30:00", headline="ამბავი თარიღის გარეშე")
    pages = {
        gpb_block_url(0): gpb_block(item),
        str(item["post_permalink"]): (
            "<h1>ამბავი თარიღის გარეშე</h1><p>ტექსტი საკმარისად გრძელია იმისთვის, რომ ამონაწერი შეიქმნას.</p>"
        ),
    }
    store = FakeStore()

    result = backfill_source(
        gpb_source(),
        FakeFetcher(robots="User-agent: *\nAllow: /\n", pages=pages),
        store,
        start=START,
        max_requests=5,
        cursor_path=cursor_at(tmp_path, "gpb", 0),
    )

    assert result.stored == 1
    assert result.undated == 0
    assert result.earliest == date(2026, 10, 11)
    assert store.rows[0][4] == datetime(2026, 10, 11, 5, 30)


def test_fr8_gpb_empty_feed_page_completes(tmp_path: Path) -> None:
    pages = {gpb_block_url(0): gpb_block()}

    result = backfill_source(
        gpb_source(),
        FakeFetcher(robots="User-agent: *\nAllow: /\n", pages=pages),
        FakeStore(),
        start=START,
        max_requests=5,
        cursor_path=cursor_at(tmp_path, "gpb", 0),
    )

    assert result.complete is True
    assert result.requests == 1
    assert result.stored == 0


def test_gpb_feed_item_without_gmt_falls_back_to_local_date() -> None:
    body = json.dumps(
        {
            "success": True,
            "data": [
                {
                    "post_title": "ადგილობრივი დროის ამბავი",
                    "post_permalink": "https://1tv.ge/news/local-time/",
                    "post_date_gmt": "0000-00-00 00:00:00",
                    "post_date": "11:18, 04.12.2026",
                }
            ],
        },
        ensure_ascii=False,
    )

    cards = parse_gpb_feed(body)

    assert len(cards) == 1
    # Tbilisi is a fixed UTC+4, so 11:18 local is 07:18 UTC.
    assert cards[0].published_at == datetime(2026, 12, 4, 7, 18)
    assert cards[0].url == "https://1tv.ge/news/local-time/"
    assert cards[0].title == "ადგილობრივი დროის ამბავი"


def test_gpb_feed_garbage_body_yields_no_cards() -> None:
    assert parse_gpb_feed("<html>not the feed</html>") == ()
    assert parse_gpb_feed('{"success": false, "data": null}') == ()


# --- FR-8: guards ---------------------------------------------------------------


def test_fr8_source_without_mechanism_refused(tmp_path: Path) -> None:
    """SPEC-023 E4: a source with no measured mechanism is refused before any request.

    ``publika`` is the example since SPEC-023 gave ``imedi`` a mechanism (``imedi-archive-pages``).
    """
    fetcher = FakeFetcher(robots="User-agent: *\nAllow: /\n")

    result = backfill_source(
        make_source(source_id="publika", name_en="Publika", base_url="https://publika.ge"),
        fetcher,
        FakeStore(),
        cursor_path=cursor_file(tmp_path, "publika"),
    )

    assert result.refused_reason == "no backfill mechanism"
    assert fetcher.get_calls == []


def test_fr8_cursor_from_another_source_is_ignored(tmp_path: Path) -> None:
    path = cursor_file(tmp_path, "formula")
    save_cursor(path, BackfillCursor(source_id="postv", next_position=1234))

    cursor = load_cursor(path, source_id="formula", default_position=16)

    assert cursor.next_position == 16
    assert cursor.source_id == "formula"
