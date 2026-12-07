"""SPEC-023 FR-1 … FR-11 tests: the three core-outlet walks.

Every test is named from the requirement row it covers in SPEC-023 §4 and none touches the network: the
fetcher and the store are fakes, and the pages are inline strings. What these tests defend is the property a
walk is judged on — that it is *resumable*, *bounded*, and never reports success for a day it did not see.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from gtaf.application.backfill import (
    NO_PROGRESS_STOP,
    PROGRESS_EVERY,
    BackfillCursor,
    BackfillProgress,
    backfill_source,
    cursor_file,
    load_cursor,
    save_cursor,
)
from gtaf.application.politeness import RATE_LIMIT_COOLDOWN, delay_for
from gtaf.domain.web import (
    KA_MONTHS,
    HttpBlockedError,
    RateLimitError,
    WebFetchError,
    WebSource,
    imedi_article_absent,
    parse_imedi_stamp,
    path_is_forbidden,
    publication_id,
)
from gtaf.infrastructure.web_body_cache import WebBodyCache

START = date(2026, 10, 1)
MOMENT = datetime(2026, 12, 5, 12, 0)
PERMISSIVE_ROBOTS = "User-agent: *\nAllow: /\n"


def article_page(day: str, *, body: str | None = None) -> str:
    """Return an article page carrying a JSON-LD date and one prose paragraph."""
    text = body or (
        "ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის და "
        "საკმარისად გრძელია იმისთვის, რომ ამონაწერის წესები მას სრულ ტექსტად აღიარებდეს."
    )
    return (
        '<script type="application/ld+json">'
        f'{{"@type": "NewsArticle", "datePublished": "{day}T15:40:00+04:00"}}'
        f'</script><div class="page__usercontent"><p>{text}</p></div>'
    )


# Imedi stamps its cards in Georgian with a full month name, e.g. "უკან 05 ოქტომბერი 2026, 10:13".
IMEDI_MONTHS = {
    "09": "სექტემბერი",
    "10": "ოქტომბერი",
    "11": "ნოემბერი",
}


def imedi_card(
    article_id: int, stamp: str, *, headline: str = "იმედის სიახლე დღის განმავლობაში"
) -> str:
    """Return one Imedi archive card, with the stamp the listing shows."""
    return (
        f'<a href="/ge/politika/{article_id}/story"><h3>{headline}</h3>'
        f"<span>უკან {stamp}</span></a>"
    )


def imedi_page(day: str, count: int = 2, *, first_id: int = 476276) -> str:
    """Return an Imedi archive page whose cards all carry one day.

    ``first_id`` lets a test give consecutive pages distinct articles, which is what a real descending archive
    does; the clamp pages below reuse one id range on purpose.
    """
    stamp = f"{day[8:10]} {IMEDI_MONTHS[day[5:7]]} {day[0:4]}, 10:13"
    return "".join(imedi_card(first_id + index, stamp) for index in range(count))


def tvpirveli_sitemap(entries: tuple[tuple[int, str], ...]) -> str:
    """Return a CMS sitemap listing ``(id, path)`` pairs."""
    urls = "".join(
        f"<url><loc>https://tvpirveli.ge{path}</loc><lastmod>2026-12-05</lastmod></url>"
        for _identifier, path in entries
    )
    return f"<urlset>{urls}</urlset>"


def source(source_id: str, base_url: str, **overrides: object) -> WebSource:
    """Return a configured source for one of the three outlets."""
    values: dict[str, object] = {
        "source_id": source_id,
        "name_en": source_id.title(),
        "leaning": "pro-government",
        "base_url": base_url,
        "access_mode": "full",
        "kind": "listing",
        "listing_url": base_url,
        "active": True,
        "feasibility_verdict": "feasible",
        "link_pattern": "/ge/",
    }
    values.update(overrides)
    return WebSource(**values)  # type: ignore[arg-type]


class FakeFetcher:
    """Fetcher over canned pages, with robots rules and a record of every request."""

    def __init__(
        self,
        robots: str = PERMISSIVE_ROBOTS,
        pages: dict[str, str] | None = None,
        *,
        blocked_paths: tuple[str, ...] = (),
        raise_on: dict[str, Exception] | None = None,
    ) -> None:
        self._robots = robots
        self.pages = pages or {}
        self.blocked_paths = blocked_paths
        self.raise_on = raise_on or {}
        self.get_calls: list[str] = []

    def get(self, url: str, *, timeout: int = 30) -> str:
        self.get_calls.append(url)
        if url in self.raise_on:
            raise self.raise_on[url]
        if url not in self.pages:
            raise WebFetchError(f"no canned page for {url}", status=404)
        return self.pages[url]

    def allowed(self, url: str) -> bool:
        return not any(path in url for path in self.blocked_paths)

    def robots_text(self, url: str) -> str | None:
        return self._robots


class RecordingStore:
    """Store that records rows and the bookkeeping calls a walk makes."""

    def __init__(self, *, dedupe: bool = False) -> None:
        self.rows: list[tuple[object, ...]] = []
        self.run_calls: list[dict[str, object]] = []
        self._dedupe = dedupe
        self._seen: set[str] = set()

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        self.rows.append(row)
        return 1

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        if not self._dedupe:
            return None
        if body_hash in self._seen:
            return "an earlier publication"
        self._seen.add(body_hash)
        return None

    def record_source_run(self, **kwargs: object) -> None:
        self.run_calls.append(kwargs)

    def coverage_from(self) -> date | None:
        """Return the last coverage_from the walk recorded."""
        values = [call.get("coverage_from") for call in self.run_calls if call.get("coverage_from")]
        return values[-1] if values else None  # type: ignore[return-value]


def test_fr1_imedi_archive_mechanism(tmp_path: Path) -> None:
    """E1: Imedi is walked through `/archive?page=N` cards, and no article page is requested (A2)."""
    pages = {
        "https://imedi.ge/archive?page=1": imedi_page("2026-10-05"),
        "https://imedi.ge/archive?page=2": imedi_page("2026-10-04"),
        "https://imedi.ge/archive?page=3": imedi_page("2026-09-30"),
        "https://imedi.ge/archive?page=4": imedi_page("2026-09-29"),
        "https://imedi.ge/archive?page=5": imedi_page("2026-09-28"),
    }
    store = RecordingStore()
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        store,
        start=START,
        max_requests=10,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )

    assert result.mechanism == "imedi-archive-pages"
    assert fetcher.get_calls[0] == "https://imedi.ge/archive?page=1"
    # Cards only: an archive URL is requested, an article URL never is.
    assert all("/archive?page=" in url for url in fetcher.get_calls)
    assert result.stored == len(store.rows) > 0
    assert store.rows[0][4] is not None  # the card's own stamp is the stored date
    # No article page was read, so there is no yield to report — not a 0 % one.
    assert result.yield_pct is None


def test_fr1_tvpirveli_id_mechanism(tmp_path: Path) -> None:
    """E2: TV Pirveli's ids come from `_cmssitemap`, and each article page is requested for its date."""
    sitemap = tvpirveli_sitemap(((136300, "/ka/siaxleebi/politika/136300-a"),))
    pages = {
        "https://tvpirveli.ge/_cmssitemap": sitemap,
        "https://tvpirveli.ge/ka/siaxleebi/politika/136300-a": article_page("2026-10-05"),
    }
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("tvpirveli", "https://tvpirveli.ge", link_pattern="/ka/siaxleebi/"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=5,
        cursor_path=cursor_file(tmp_path, "tvpirveli"),
        now=MOMENT,
    )

    assert result.mechanism == "tvpirveli-id-walk"
    assert fetcher.get_calls == [
        "https://tvpirveli.ge/_cmssitemap",
        "https://tvpirveli.ge/ka/siaxleebi/politika/136300-a",
    ]
    assert result.earliest == date(2026, 10, 5)


def test_fr1_rustavi2_id_mechanism(tmp_path: Path) -> None:
    """E3: Rustavi 2's head id is read from `/ka/news`, then the ids are walked downwards."""
    listing = (
        '<a href="/ka/news/373643"><h3>პირველი სიახლე დღის განმავლობაში</h3></a>'
        '<a href="/ka/news/373642"><h3>მეორე სიახლე დღის განმავლობაში</h3></a>'
    )
    pages = {
        "https://rustavi2.ge/ka/news": listing,
        "https://rustavi2.ge/ka/news/373643": article_page("2026-10-05"),
    }
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=2,
        cursor_path=cursor_file(tmp_path, "rustavi2"),
        now=MOMENT,
    )

    assert result.mechanism == "rustavi2-id-walk"
    assert fetcher.get_calls[0] == "https://rustavi2.ge/ka/news"
    assert fetcher.get_calls[1] == "https://rustavi2.ge/ka/news/373643"
    assert result.next_position == 373642


def test_fr2_reaches_window(tmp_path: Path) -> None:
    """E5: the walk stops at the window, and `coverage_from` records the earliest day it saw."""
    pages = {
        "https://imedi.ge/archive?page=1": imedi_page("2026-10-02"),
        "https://imedi.ge/archive?page=2": imedi_page("2026-10-01"),
    }
    store = RecordingStore()

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        FakeFetcher(pages=pages),
        store,
        start=START,
        max_requests=10,
        grace_stop=2,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )

    assert result.complete is True
    assert result.earliest == date(2026, 10, 1)
    assert store.coverage_from() == date(2026, 10, 1)


def test_fr2_gap_recorded_and_reported(tmp_path: Path) -> None:
    """E6: an exhausted archive records the earliest day actually reached, never the day it wanted."""
    pages = {
        "https://imedi.ge/archive?page=1": imedi_page("2026-10-04", count=1),
        "https://imedi.ge/archive?page=2": imedi_page("2026-10-03", count=1),
    }
    store = RecordingStore()

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        FakeFetcher(pages=pages),
        store,
        start=START,
        max_requests=10,
        grace_stop=2,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )

    assert result.complete is True
    assert result.earliest == date(2026, 10, 3)
    assert store.coverage_from() == date(2026, 10, 3)
    assert result.earliest > START  # the shortfall is stated, not estimated


def test_fr3_single_old_article_does_not_stop(tmp_path: Path) -> None:
    """E7: one back-dated card among newer ones does not end the walk."""
    pages = {
        "https://imedi.ge/archive?page=1": imedi_page("2026-10-05", count=1)
        + imedi_card(999, "20 სექტემბერი 2026, 10:13"),
        "https://imedi.ge/archive?page=2": imedi_page("2026-10-04", count=1),
    }
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=10,
        grace_stop=2,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )

    assert "https://imedi.ge/archive?page=2" in fetcher.get_calls
    assert result.earliest == date(2026, 9, 20)
    assert result.complete is True  # page 3 answers 404, which is the archive's end


def test_fr3_grace_stop_completes(tmp_path: Path) -> None:
    """E8: `grace_stop` consecutive old articles end the walk; the next page is never requested."""
    pages = {
        "https://imedi.ge/archive?page=1": imedi_page("2026-09-30"),
        "https://imedi.ge/archive?page=2": imedi_page("2026-09-29"),
    }
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=10,
        grace_stop=2,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )

    assert result.complete is True
    assert fetcher.get_calls == ["https://imedi.ge/archive?page=1"]


def test_fr1_source_without_mechanism_refused(tmp_path: Path) -> None:
    """E4: an outlet with no measured walk is refused before it spends a request."""
    fetcher = FakeFetcher()

    result = backfill_source(
        source("civil", "https://civil.ge"),
        fetcher,
        RecordingStore(),
        cursor_path=cursor_file(tmp_path, "civil"),
    )

    assert result.refused_reason == "no backfill mechanism"
    assert fetcher.get_calls == []


def test_fr5_imedi_api_not_requested(tmp_path: Path) -> None:
    """E12: a card pointing at a robots-disallowed path is counted, never requested.

    The source is given a broad ``link_pattern`` here on purpose: the guard is what must hold when a listing
    offers a URL the outlet's own robots.txt forbids, not the pattern that happens to exclude it today.
    """
    page = (
        '<a href="/api/getnews/1"><h3>აპის გვერდი, რომელიც არ უნდა იქნას მოთხოვნილი</h3></a>'
        + imedi_page("2026-10-05", count=1)
    )
    fetcher = FakeFetcher(pages={"https://imedi.ge/archive?page=1": page}, blocked_paths=("/api/",))

    result = backfill_source(
        source("imedi", "https://imedi.ge", link_pattern="/"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=1,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )

    assert result.robots_blocked == 1
    assert result.stored == 1
    assert not any("/api/" in url for url in fetcher.get_calls)


def test_fr5_rustavi2_date_path_honoured_without_star_group(tmp_path: Path) -> None:
    """E13: `*/date/*` is honoured although no robots group names this agent (A1)."""
    sitemap = tvpirveli_sitemap(
        ((136400, "/ka/date/136400-x"), (136300, "/ka/siaxleebi/politika/136300-a"))
    )
    pages = {
        "https://tvpirveli.ge/_cmssitemap": sitemap,
        "https://tvpirveli.ge/ka/siaxleebi/politika/136300-a": article_page("2026-10-05"),
    }
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("tvpirveli", "https://tvpirveli.ge", link_pattern="/ka/siaxleebi/"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=5,
        cursor_path=cursor_file(tmp_path, "tvpirveli"),
        now=MOMENT,
    )

    assert path_is_forbidden("https://rustavi2.ge/date/2026-12-05") is True
    assert path_is_forbidden("https://rustavi2.ge/ka/news/373643") is False
    assert not any("/ka/date/" in url for url in fetcher.get_calls)
    assert result.robots_blocked == 1


def test_fr6_cap_pauses_and_resumes(tmp_path: Path) -> None:
    """E14: a run that spends its cap pauses, and the next run resumes at the next page."""
    pages = {
        "https://imedi.ge/archive?page=1": imedi_page("2026-10-05"),
        "https://imedi.ge/archive?page=2": imedi_page("2026-10-04"),
    }
    path = cursor_file(tmp_path, "imedi")

    first = backfill_source(
        source("imedi", "https://imedi.ge"),
        FakeFetcher(pages=pages),
        RecordingStore(),
        start=START,
        max_requests=1,
        grace_stop=2,
        cursor_path=path,
        now=MOMENT,
    )
    fetcher = FakeFetcher(pages=pages)
    cursor_after_first = load_cursor(path, source_id="imedi", default_position=1)
    second = backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=1,
        grace_stop=2,
        cursor_path=path,
        now=MOMENT,
    )

    assert first.complete is False
    assert first.next_position == 2
    assert cursor_after_first.next_position == 2
    assert fetcher.get_calls == ["https://imedi.ge/archive?page=2"]
    assert second.requests == 1


def test_fr8_walk_caches_body_once(tmp_path: Path) -> None:
    """E18: the walk caches the article it read, and a second walk never rewrites that text."""
    url = "https://rustavi2.ge/ka/news/373643"
    pages = {
        "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე დღის განმავლობაში</h3></a>',
        url: article_page("2026-10-05"),
    }
    cache = WebBodyCache(tmp_path / "web-body")
    identifier = publication_id("rustavi2", url)

    backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        FakeFetcher(pages=pages),
        RecordingStore(),
        start=START,
        max_requests=2,
        cursor_path=cursor_file(tmp_path, "run1"),
        now=MOMENT,
        body_cache=cache,
    )
    first = cache.read(identifier)
    assert first is not None and "სტატიის ტექსტი" in first

    edited = dict(pages)
    edited[url] = article_page(
        "2026-10-05", body="სრულიად სხვა ტექსტი, რომელიც გვიან შეიცვალა და აღარ უნდა ჩაიწეროს."
    )
    backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        FakeFetcher(pages=edited),
        RecordingStore(),
        start=START,
        max_requests=2,
        cursor_path=cursor_file(tmp_path, "run2"),
        now=MOMENT,
        body_cache=cache,
    )

    assert cache.read(identifier) == first


def test_fr9_block_stops_and_keeps_cursor(tmp_path: Path) -> None:
    """E19: an HTTP block ends the run for that outlet, and the cursor stays over the blocked id."""
    path = cursor_file(tmp_path, "rustavi2")
    pages = {
        "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე დღის განმავლობაში</h3></a>',
        "https://rustavi2.ge/ka/news/373643": article_page("2026-10-05"),
    }
    fetcher = FakeFetcher(
        pages=pages,
        raise_on={"https://rustavi2.ge/ka/news/373642": HttpBlockedError("429 from rustavi2.ge")},
    )

    result = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=10,
        cursor_path=path,
        now=MOMENT,
    )

    assert result.stopped is True
    assert result.stopped_reason is not None and "429" in result.stopped_reason
    assert result.complete is False
    # The id that was blocked is not stepped over: a publication may hide behind it.
    assert load_cursor(path, source_id="rustavi2", default_position=0).next_position == 373642


def test_fr10_second_pass_adds_no_row(tmp_path: Path) -> None:
    """E20: walking the same id twice stores one publication, and the second read still counts as text."""
    url = "https://rustavi2.ge/ka/news/373643"
    pages = {
        "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე დღის განმავლობაში</h3></a>',
        url: article_page("2026-10-05"),
    }
    store = RecordingStore(dedupe=True)

    def walk(run: str) -> object:
        return backfill_source(
            source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
            FakeFetcher(pages=pages),
            store,
            start=START,
            max_requests=2,
            cursor_path=cursor_file(tmp_path, run),
            now=MOMENT,
        )

    first = walk("run1")
    second = walk("run2")

    assert len(store.rows) == 1
    assert first.stored == 1  # type: ignore[attr-defined]
    assert second.duplicates == 1  # type: ignore[attr-defined]
    assert second.with_text == 1  # type: ignore[attr-defined]
    assert second.stored == 0  # type: ignore[attr-defined]


def test_fr11_ingest_source_logged(tmp_path: Path, caplog: object) -> None:
    """E21: a completed walk emits `ingest.source` with its counts, and never an article body."""
    url = "https://rustavi2.ge/ka/news/373643"
    pages = {
        "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე დღის განმავლობაში</h3></a>',
        url: article_page("2026-10-05"),
    }
    logger = logging.getLogger("gtaf.test.walk")

    with caplog.at_level(logging.INFO, logger="gtaf.test.walk"):  # type: ignore[attr-defined]
        backfill_source(
            source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
            FakeFetcher(pages=pages),
            RecordingStore(),
            start=START,
            max_requests=2,
            cursor_path=cursor_file(tmp_path, "rustavi2"),
            now=MOMENT,
            logger=logger,
        )

    events = [record for record in caplog.records if record.getMessage() == "ingest.source"]  # type: ignore[attr-defined]
    assert len(events) == 1
    fields = events[0].fields  # type: ignore[attr-defined]
    assert fields["source_id"] == "rustavi2"
    assert fields["requests"] == 2
    assert fields["discovered"] == 1
    assert fields["yield_pct"] == 100.0
    assert not any("ტექსტი" in str(value) for value in fields.values())


def long_imedi_archive(pages: int = 60) -> dict[str, str]:
    """Return an archive whose every page is inside the window, so a walk only ends at its cap.

    Each page carries its own article ids: a real listing page holds different articles from the next one even
    when both are inside the same day, and a page that repeats the previous one is what FR-15 calls a stall.
    """
    return {
        f"https://imedi.ge/archive?page={page}": imedi_page("2026-11-05", first_id=page * 1000)
        for page in range(1, pages)
    }


def test_fr6_cursor_advances_during_the_walk(tmp_path: Path) -> None:
    """E22 (FR-6): a running walk persists its cursor and reports where it is, not only when it ends.

    Measured 2026-12-06: a 400-request Imedi run wrote nothing for 15 m 40 s, so neither the chain log nor the
    cursor said whether the walk was alive, and a kill lost everything the run had stored.
    """
    path = cursor_file(tmp_path, "imedi")
    seen: list[tuple[int, int]] = []

    def watch(progress: BackfillProgress) -> None:
        # The file must already carry the position the report names: a report is a promise a kill has to keep.
        snapshot = load_cursor(path, source_id="imedi", default_position=1)
        seen.append((progress.requests, snapshot.next_position))

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        FakeFetcher(pages=long_imedi_archive()),
        RecordingStore(),
        start=START,
        max_requests=PROGRESS_EVERY * 2 + 5,
        cursor_path=path,
        now=MOMENT,
        on_progress=watch,
    )

    assert [requests for requests, _ in seen] == [PROGRESS_EVERY, PROGRESS_EVERY * 2]
    # One request per page, so the checkpoint is the page the walk was about to read — never one it skipped.
    assert [position for _, position in seen] == [PROGRESS_EVERY + 1, PROGRESS_EVERY * 2 + 1]
    assert result.complete is False
    assert result.next_position == PROGRESS_EVERY * 2 + 6


def test_fr6_kill_between_reports_resumes_at_the_checkpoint(tmp_path: Path) -> None:
    """E23 (FR-6): a run killed mid-walk resumes at its last checkpoint, and nothing it stored is lost.

    The cursor is written after a page's cards are stored, so the position never claims a page that was read
    but not persisted.
    """
    path = cursor_file(tmp_path, "imedi")
    store = RecordingStore()

    def kill(progress: BackfillProgress) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        backfill_source(
            source("imedi", "https://imedi.ge"),
            FakeFetcher(pages=long_imedi_archive()),
            store,
            start=START,
            max_requests=PROGRESS_EVERY * 2 + 5,
            cursor_path=path,
            now=MOMENT,
            on_progress=kill,
        )

    resumed = load_cursor(path, source_id="imedi", default_position=1)
    assert resumed.next_position == PROGRESS_EVERY + 1
    assert resumed.requests_total == PROGRESS_EVERY
    assert resumed.complete is False
    # Every card the cursor claims to have walked past is in the store, so the resume repeats nothing blind.
    assert len(store.rows) == PROGRESS_EVERY * 2


# --- FR-15: a walk must stop when the outlet stops giving it anything new ------------------------------
# Measured 2026-12-06 (.tmp/imedi_probe.py, seven pages at the 2 s delay): Imedi answers `/archive?page=N`
# for N = 300, 350, 400, 500, 1000, 1600 with the same final page — 21 cards, 20 of them dated 2026-11-08,
# and a pager window ending at 205. Nothing errored and nothing emptied, so the walk read 1,250 more pages
# and moved `oldest_date` not one day. These tests hold the stop rule that ends such a walk instead of
# spending the cap on the same page.

CLAMP_DAY = "2026-11-08"


def clamped_imedi_archive() -> tuple[dict[str, str], int]:
    """Return Imedi's measured behaviour as canned pages: it descends, then serves its last page forever.

    Pages 1-3 descend through November with distinct articles; every page from 4 on is one and the same
    page, dated later than the oldest day already reached — exactly what the real site does past page ~205.

    Returns:
        ``(pages, real_pages)`` where ``real_pages`` is how many pages hold real listings.
    """
    pages = {
        "https://imedi.ge/archive?page=1": imedi_page("2026-11-09", 21, first_id=1000),
        "https://imedi.ge/archive?page=2": imedi_page(CLAMP_DAY, 21, first_id=2000),
        "https://imedi.ge/archive?page=3": imedi_page("2026-11-07", 12, first_id=3000),
    }
    clamp = imedi_page(CLAMP_DAY, 21, first_id=2000)
    for page in range(4, 80):
        pages[f"https://imedi.ge/archive?page={page}"] = clamp
    return pages, 3


def test_fr15_clamped_archive_stalls_instead_of_walking_forever(tmp_path: Path) -> None:
    """E28 (FR-15): an archive serving its last page again stalls the walk, and never calls it complete."""
    pages, real_pages = clamped_imedi_archive()
    path = cursor_file(tmp_path, "imedi")
    store = RecordingStore()
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        store,
        start=START,
        max_requests=50,
        cursor_path=path,
        now=MOMENT,
    )

    # The three real pages plus exactly K pages that added nothing new: no more of the cap.
    assert len(fetcher.get_calls) == real_pages + NO_PROGRESS_STOP
    assert result.stalled_reason is not None
    assert "no progress" in result.stalled_reason
    # The shortfall is stated as the day actually reached, not guessed at.
    assert "2026-11-07" in result.stalled_reason
    assert result.earliest == date(2026, 11, 7)
    assert store.coverage_from() == date(2026, 11, 7)
    # Never "complete": the window start was not reached, and saying so would be a lie.
    assert result.complete is False
    cursor = load_cursor(path, source_id="imedi", default_position=1)
    assert cursor.complete is False
    assert cursor.stalled_reason is not None
    assert cursor.oldest_date == date(2026, 11, 7)


def test_fr15_restart_at_the_clamp_costs_k_pages_not_a_run(tmp_path: Path) -> None:
    """E29 (FR-15): a run resumed at a clamped position recognises the clamp in K pages, not 400."""
    pages, real_pages = clamped_imedi_archive()
    path = cursor_file(tmp_path, "imedi")
    first = backfill_source(
        source("imedi", "https://imedi.ge"),
        FakeFetcher(pages=pages),
        RecordingStore(),
        start=START,
        max_requests=50,
        cursor_path=path,
        now=MOMENT,
    )
    assert first.stalled_reason is not None
    fetcher = FakeFetcher(pages=pages)

    second = backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=50,
        cursor_path=path,
        now=MOMENT,
    )

    # The first page of the resume is "new" only because this run had not seen it; the clamp shows at once.
    assert first.next_position == real_pages + NO_PROGRESS_STOP
    assert len(fetcher.get_calls) == NO_PROGRESS_STOP + 1
    assert second.stalled_reason is not None
    assert second.complete is False
    # This run reached no earlier than 2026-11-08, and the cursor keeps the day the walk did reach — the reason
    # names that day, so the shortfall is not understated by a resume.
    assert second.earliest == date(2026, 11, 8)
    assert "2026-11-07" in second.stalled_reason
    assert load_cursor(path, source_id="imedi", default_position=1).oldest_date == date(2026, 11, 7)


def test_fr15_a_long_day_is_not_a_stall(tmp_path: Path) -> None:
    """E30 (FR-15): pages that keep adding publications are progress even when the day never changes."""
    pages = {
        f"https://imedi.ge/archive?page={page}": imedi_page(CLAMP_DAY, 21, first_id=page * 1000)
        for page in range(1, 40)
    }
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=NO_PROGRESS_STOP * 3,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )

    # Nothing is earlier than 2026-11-08 on any page, so only the new articles keep this walk alive — which is
    # the whole point of judging progress by publications and not by the date alone.
    assert result.stalled_reason is None
    assert result.complete is False
    assert len(fetcher.get_calls) == NO_PROGRESS_STOP * 3
    assert result.earliest == date(2026, 11, 8)


def test_fr15_id_holes_are_not_a_stall(tmp_path: Path) -> None:
    """E31 (FR-15): six 404 ids in a row are a hole in the id space, not a walk going nowhere (FR-10)."""
    listing = '<a href="/ka/news/373643"><h3>პირველი სიახლე დღის განმავლობაში</h3></a>'
    absent = {
        f"https://rustavi2.ge/ka/news/{identifier}": WebFetchError("gone", status=404)
        for identifier in range(373642, 373636, -1)
    }
    pages = {
        "https://rustavi2.ge/ka/news": listing,
        "https://rustavi2.ge/ka/news/373643": article_page("2026-12-01"),
        "https://rustavi2.ge/ka/news/373636": article_page("2026-11-30"),
    }
    path = cursor_file(tmp_path, "rustavi2")
    first = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        FakeFetcher(pages=pages),
        RecordingStore(),
        start=START,
        max_requests=2,
        cursor_path=path,
        now=MOMENT,
    )
    assert first.next_position == 373642
    fetcher = FakeFetcher(pages=pages, raise_on=absent)

    second = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=7,
        cursor_path=path,
        now=MOMENT,
    )

    # Six holes outnumber K: had a 404 counted as stagnation, the walk would have stopped inside the hole.
    assert second.gaps == 6
    assert second.fetched == 1
    assert second.stalled_reason is None
    assert second.earliest == date(2026, 11, 30)
    assert fetcher.get_calls[-1] == "https://rustavi2.ge/ka/news/373636"


def test_fr15_undated_article_is_progress_not_stagnation(tmp_path: Path) -> None:
    """E32 (FR-15): an article with no parseable date is a publication we now hold, not stagnation."""
    entries = tuple(
        (136300 - index, f"/ka/siaxleebi/politika/{136300 - index}-a") for index in range(8)
    )
    pages: dict[str, str] = {"https://tvpirveli.ge/_cmssitemap": tvpirveli_sitemap(entries)}
    for _, path_part in entries:
        pages[f"https://tvpirveli.ge{path_part}"] = (
            '<div class="page__usercontent"><p>'
            "ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის და "
            "საკმარისად გრძელია იმისთვის, რომ ამონაწერის წესები მას სრულ ტექსტად აღიარებდეს."
            "</p></div>"
        )

    result = backfill_source(
        source("tvpirveli", "https://tvpirveli.ge", link_pattern="/ka/siaxleebi/"),
        FakeFetcher(pages=pages),
        RecordingStore(),
        start=START,
        max_requests=20,
        cursor_path=cursor_file(tmp_path, "tvpirveli"),
        now=MOMENT,
    )

    assert result.undated == len(entries)


# ---------------------------------------------------------- SPEC-023 §10.1 FR-16: the Imedi sitemap route
#
# E33-E41. The pages these tests feed the walk are the trimmed real ones under
# `tests/fixtures/web/imedi-article/` (D-034 §6) plus generated pages that carry only the two things the
# requirement is about: the byline span and the payload's publishedAt.

IMEDI_SITEMAP_URL = "https://imedi.ge/sitemap.xml"
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "web" / "imedi-article"
MONTH_BY_NUMBER = {number: name for name, number in KA_MONTHS.items()}
SITEMAP_PROSE = (
    "ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის და საკმარისად "
    "გრძელია იმისთვის, რომ ამონაწერის წესები მას სრულ ტექსტად აღიარებდეს."
)


def imedi_fixture(name: str) -> str:
    """Return one trimmed real Imedi page (D-034 §6)."""
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


def imedi_article_page(stamp: str, *, byline: str | None = None, prose: str | None = None) -> str:
    """Return a page carrying the byline span and the payload stamp, and nothing else worth reading."""
    visible = stamp if byline is None else byline
    text = SITEMAP_PROSE if prose is None else prose
    return (
        "<title>იმედის სიახლე</title>"
        f"<div><button>უკან</button>"
        f'<span class="text-xs leading-4 font-semibold text-ink-200">{visible}</span></div>'
        f'<div class="article-content"><p>{text}</p></div>'
        '<script>self.__next_f.push([1,"{\\"publishedAt\\":\\"'
        + stamp
        + '\\",\\"locale\\":\\"ka\\"}"])</script>'
    )


def imedi_sitemap(*identifiers: int, lastmod: str = "2017-01-01") -> str:
    """Return an Imedi-shaped sitemap listing ``/ge/politika/<id>/story`` urls."""
    urls = "".join(
        f"<url><loc>https://imedi.ge/ge/politika/{identifier}/story</loc>"
        f"<lastmod>{lastmod}</lastmod></url>"
        for identifier in identifiers
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset>{urls}</urlset>'


def imedi_article_url(identifier: int) -> str:
    """Return the article URL the sitemap above lists."""
    return f"https://imedi.ge/ge/politika/{identifier}/story"


def run_sitemap_route(
    tmp_path: Path,
    fetcher: FakeFetcher,
    store: RecordingStore,
    *,
    max_requests: int = 30,
    body_cache: WebBodyCache | None = None,
) -> object:
    """Run the Imedi sitemap route over canned pages.

    The cursor and the snapshot directory are both under ``tmp_path``, so a test can read either back.
    """
    return backfill_source(
        source("imedi", "https://imedi.ge"),
        fetcher,
        store,
        start=START,
        max_requests=max_requests,
        cursor_path=cursor_file(tmp_path, "imedi-sitemap-route"),
        now=MOMENT,
        body_cache=body_cache,
        mechanism="imedi-sitemap-route",
        snapshot_dir=tmp_path / "raw",
    )


def test_fr16_visible_stamp_parsed_for_every_georgian_month() -> None:
    """E33 (FR-16.1): the page's own stamp parses for all twelve months, at minute precision, Tbilisi local."""
    for number, name in MONTH_BY_NUMBER.items():
        page = imedi_article_page(f"05 {name} 2026, 21:26")
        assert parse_imedi_stamp(page) == datetime(2026, number, 5, 17, 26), name

    october = imedi_fixture("imedi-article-2026-10-05.html")
    assert parse_imedi_stamp(october) == datetime(2026, 10, 5, 17, 26)
    november = imedi_fixture("imedi-article-2026-11-08.html")
    assert parse_imedi_stamp(november) == datetime(2026, 11, 8, 17, 47)
    december = imedi_fixture("imedi-article-2026-12-06.html")
    assert parse_imedi_stamp(december) == datetime(2026, 12, 6, 13, 24)


def test_fr16_not_found_template_has_no_stamp_and_is_recognised() -> None:
    """E35's premise: the 200 "news not found" page carries no stamp and is named as absent."""
    absent = imedi_fixture("imedi-not-found.html")
    assert parse_imedi_stamp(absent) is None
    assert imedi_article_absent(absent) is True
    assert imedi_article_absent(imedi_fixture("imedi-article-2026-10-05.html")) is False


def test_fr16_one_request_stores_date_and_body(tmp_path: Path) -> None:
    """E36 (FR-16.3): one request per article stores its date, its excerpt and its full body."""
    cache = WebBodyCache(tmp_path / "web-body")
    pages = {
        IMEDI_SITEMAP_URL: imedi_sitemap(5003, 5004),
        imedi_article_url(5004): imedi_fixture("imedi-article-2026-11-08.html"),
        imedi_article_url(5003): imedi_fixture("imedi-article-2026-10-05.html"),
    }
    fetcher = FakeFetcher(pages=pages)
    store = RecordingStore()

    result = run_sitemap_route(tmp_path, fetcher, store, body_cache=cache)

    # One snapshot request, then exactly one request per publication — no second fetch for the body.
    assert fetcher.get_calls == [
        IMEDI_SITEMAP_URL,
        imedi_article_url(5004),
        imedi_article_url(5003),
    ]
    assert [row[4] for row in store.rows] == [
        datetime(2026, 11, 8, 17, 47),
        datetime(2026, 10, 5, 17, 26),
    ]
    assert result.stored == 2
    assert result.with_text == 2
    assert result.earliest == date(2026, 10, 5)
    assert result.complete is True
    assert store.coverage_from() == date(2026, 10, 5)
    for identifier in (5004, 5003):
        cached = cache.read(publication_id("imedi", imedi_article_url(identifier)))
        assert cached is not None and "სტატიის ტექსტი" in cached


def test_fr16_lastmod_is_never_the_date(tmp_path: Path) -> None:
    """E39 (FR-16.1, FR-16.6): a stale sitemap lastmod does not become a publication date."""
    pages = {
        IMEDI_SITEMAP_URL: imedi_sitemap(5005, lastmod="2017-05-04"),
        imedi_article_url(5005): imedi_fixture("imedi-article-2026-12-06.html"),
    }
    store = RecordingStore()

    result = run_sitemap_route(tmp_path, FakeFetcher(pages=pages), store)

    assert store.rows[0][4] == datetime(2026, 12, 6, 13, 24)
    assert result.earliest == date(2026, 12, 6)
    assert result.complete is True


def test_fr16_disagreeing_stamp_is_undated_never_a_choice(tmp_path: Path) -> None:
    """E34 (FR-16.1): payload and visible byline disagreeing leaves the date NULL and counts it undated."""
    page = imedi_article_page("08 ნოემბერი 2026, 21:26", byline="08 ნოემბერი 2026, 22:26")
    pages = {IMEDI_SITEMAP_URL: imedi_sitemap(5006), imedi_article_url(5006): page}
    store = RecordingStore()

    result = run_sitemap_route(tmp_path, FakeFetcher(pages=pages), store)

    assert parse_imedi_stamp(page) is None
    assert len(store.rows) == 1  # the publication is stored
    assert store.rows[0][4] is None  # with no date, rather than one of the two
    assert result.undated == 1
    assert result.earliest is None


def test_fr16_not_found_id_is_a_gap_and_stores_no_row(tmp_path: Path) -> None:
    """E35 (FR-16.2): an id serving the 200 "news not found" template is a hole, not an undated article."""
    pages = {
        IMEDI_SITEMAP_URL: imedi_sitemap(5007, 5008),
        imedi_article_url(5008): imedi_fixture("imedi-not-found.html"),
        imedi_article_url(5007): imedi_fixture("imedi-article-2026-10-05.html"),
    }
    store = RecordingStore()

    result = run_sitemap_route(tmp_path, FakeFetcher(pages=pages), store)

    assert result.gaps == 1
    assert result.undated == 0
    assert len(store.rows) == 1
    assert store.rows[0][2] == imedi_article_url(5007)
    assert result.complete is True


def test_fr16_snapshot_written_once_and_resumed_by_id(tmp_path: Path) -> None:
    """E37 (FR-16): the snapshot is saved once with its evidence, and a second run resumes by id, not by page."""
    pages = {
        IMEDI_SITEMAP_URL: imedi_sitemap(5010, 5011, 5012),
        imedi_article_url(5010): imedi_article_page("10 ნოემბერი 2026, 10:00"),
        imedi_article_url(5011): imedi_article_page("11 ნოემბერი 2026, 10:00"),
        imedi_article_url(5012): imedi_article_page("12 ნოემბერი 2026, 10:00"),
    }
    fetcher = FakeFetcher(pages=pages)
    store = RecordingStore()

    first = run_sitemap_route(tmp_path, fetcher, store, max_requests=2)
    assert first.complete is False
    snapshots = sorted((tmp_path / "raw").glob("*.xml"))
    assert len(snapshots) == 1
    # The snapshot is the evidence: its bytes are the fetched body, not this machine's line endings.
    assert snapshots[0].read_bytes() == imedi_sitemap(5010, 5011, 5012).encode("utf-8")
    sidecar = json.loads(snapshots[0].with_suffix(".json").read_text(encoding="utf-8"))
    assert sidecar["article_ids"] == 3
    assert sidecar["id_min"] == 5010 and sidecar["id_max"] == 5012
    assert sidecar["sha256"] and sidecar["fetched_at_utc"]

    second = run_sitemap_route(tmp_path, fetcher, store, max_requests=2)
    # Same bytes: the file is reused rather than written a second time, and the walk resumes at the next id.
    assert len(sorted((tmp_path / "raw").glob("*.xml"))) == 1
    assert fetcher.get_calls.count(IMEDI_SITEMAP_URL) == 2  # one snapshot read per run
    assert imedi_article_url(5011) in fetcher.get_calls
    assert second.complete is False

    third = run_sitemap_route(tmp_path, fetcher, store)
    assert third.complete is True
    assert third.earliest == date(2026, 11, 10)


def test_fr16_sitemap_walk_stalls_instead_of_walking_forever(tmp_path: Path) -> None:
    """E38 (FR-16.5): ids that keep producing prose this corpus already holds stall the walk, not 'complete'."""
    identifiers = list(range(5100, 5140))
    pages = {IMEDI_SITEMAP_URL: imedi_sitemap(*identifiers)}
    for identifier in identifiers:
        pages[imedi_article_url(identifier)] = imedi_article_page("08 ნოემბერი 2026, 10:00")
    store = RecordingStore(dedupe=True)

    result = run_sitemap_route(tmp_path, FakeFetcher(pages=pages), store, max_requests=40)

    assert result.stalled_reason is not None
    assert "no progress" in result.stalled_reason
    assert result.complete is False
    # One snapshot, one publication, then K repeats: the cap was never reached.
    assert result.requests == 1 + 1 + NO_PROGRESS_STOP
    assert result.next_position == 5100 + len(identifiers) - 1 - (1 + NO_PROGRESS_STOP)


def test_fr16_route_is_selected_explicitly_and_refused_for_another_outlet(tmp_path: Path) -> None:
    """E37 (FR-16.5): the two Imedi routes keep separate cursors, and the new one is never another outlet's."""
    pages = {
        IMEDI_SITEMAP_URL: imedi_sitemap(5020),
        imedi_article_url(5020): imedi_article_page("01 დეკემბერი 2026, 09:00"),
    }

    sitemap_run = run_sitemap_route(tmp_path, FakeFetcher(pages=pages), RecordingStore())
    assert sitemap_run.mechanism == "imedi-sitemap-route"
    assert cursor_file(tmp_path, "imedi-sitemap-route").exists()
    assert not cursor_file(tmp_path, "imedi").exists()

    default_run = backfill_source(
        source("imedi", "https://imedi.ge"),
        FakeFetcher(pages={}),
        RecordingStore(),
        start=START,
        max_requests=1,
        cursor_path=cursor_file(tmp_path, "imedi"),
        now=MOMENT,
    )
    assert default_run.mechanism == "imedi-archive-pages"
    assert cursor_file(tmp_path, "imedi").exists()

    refused = backfill_source(
        source("tvpirveli", "https://tvpirveli.ge", link_pattern=r"/ka/"),
        FakeFetcher(pages={}),
        RecordingStore(),
        start=START,
        max_requests=1,
        cursor_path=cursor_file(tmp_path, "tvpirveli"),
        now=MOMENT,
        mechanism="imedi-sitemap-route",
    )
    assert refused.refused_reason is not None
    assert refused.requests == 0


def test_fr16_block_stops_the_walk_and_keeps_the_cursor(tmp_path: Path) -> None:
    """E36's block case (FR-10, FR-16.4): a 403 ends the run over the id that was blocked."""
    pages = {
        IMEDI_SITEMAP_URL: imedi_sitemap(5030, 5031),
        imedi_article_url(5031): imedi_article_page("05 დეკემბერი 2026, 12:00"),
    }
    fetcher = FakeFetcher(
        pages=pages,
        raise_on={imedi_article_url(5030): HttpBlockedError("HTTP 403", status=403)},
    )

    result = run_sitemap_route(tmp_path, fetcher, RecordingStore())

    assert result.stopped is True
    assert result.complete is False
    assert result.next_position == 5030
    assert (
        load_cursor(
            cursor_file(tmp_path, "imedi-sitemap-route"),
            source_id="imedi-sitemap-route",
            default_position=0,
        ).next_position
        == 5030
    )

    assert result.stalled_reason is None


# --- D-052: a rate block (HTTP 429/503) rests the outlet for the whole chain session ------------------


def test_d052_429_stops_outlet_and_records_cooldown(tmp_path: Path) -> None:
    """A 429 ends the outlet's run, keeps Retry-After, and marks the cursor so the chain can rest it (D-052).

    Measured 2026-12-06: Rustavi 2 answered HTTP 429 for ~60 consecutive runs because nothing turned a single
    block into a session-wide pause. The marker on the cursor is what lets the chain skip the outlet instead of
    walking it into the wall again.
    """
    path = cursor_file(tmp_path, "rustavi2")
    pages = {
        "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე დღის განმავლობაში</h3></a>',
        "https://rustavi2.ge/ka/news/373643": article_page("2026-10-05"),
    }
    fetcher = FakeFetcher(
        pages=pages,
        raise_on={
            "https://rustavi2.ge/ka/news/373642": RateLimitError(
                "HTTP 429 for https://rustavi2.ge/ka/news/373642", status=429, retry_after=120
            )
        },
    )

    result = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=10,
        cursor_path=path,
        now=MOMENT,
    )

    assert result.stopped is True
    assert result.stopped_reason is not None and "429" in result.stopped_reason
    assert result.retry_after == 120
    assert result.rate_limited_until == MOMENT + RATE_LIMIT_COOLDOWN
    # The block is written to the cursor, keyed to the run's instant, so a later process can read it.
    stored = load_cursor(path, source_id="rustavi2", default_position=0)
    assert stored.rate_limited_at == MOMENT
    assert stored.retry_after == 120


def test_d052_503_also_arms_the_cooldown(tmp_path: Path) -> None:
    """A 503 is a rate block too: it arms the cooldown even when the response names no Retry-After (D-052)."""
    path = cursor_file(tmp_path, "rustavi2")
    pages = {
        "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე დღის განმავლობაში</h3></a>',
        "https://rustavi2.ge/ka/news/373643": article_page("2026-10-05"),
    }
    fetcher = FakeFetcher(
        pages=pages,
        raise_on={
            "https://rustavi2.ge/ka/news/373642": RateLimitError(
                "HTTP 503 for https://rustavi2.ge/ka/news/373642", status=503
            )
        },
    )

    result = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=10,
        cursor_path=path,
        now=MOMENT,
    )

    assert result.stopped is True
    assert result.retry_after is None
    assert result.rate_limited_until == MOMENT + RATE_LIMIT_COOLDOWN
    assert load_cursor(path, source_id="rustavi2", default_position=0).rate_limited_at == MOMENT


def test_d052_deferred_inside_cooldown_spends_no_request(tmp_path: Path) -> None:
    """A run inside the cooldown spends no request and reports when the outlet may resume (D-052)."""
    path = cursor_file(tmp_path, "rustavi2")
    save_cursor(
        path,
        BackfillCursor(
            source_id="rustavi2",
            next_position=373642,
            requests_total=500,
            rate_limited_at=MOMENT,
            retry_after=120,
        ),
    )
    fetcher = FakeFetcher(
        pages={
            "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე</h3></a>',
            "https://rustavi2.ge/ka/news/373643": article_page("2026-10-05"),
        }
    )

    result = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=10,
        cursor_path=path,
        now=MOMENT + timedelta(hours=1),
    )

    assert result.requests == 0
    assert fetcher.get_calls == []  # not a single GET, not even the listing head
    assert result.rate_limited_until == MOMENT + RATE_LIMIT_COOLDOWN
    assert result.retry_after == 120
    # The marker is preserved, so the next process keeps waiting out the same cooldown.
    assert load_cursor(path, source_id="rustavi2", default_position=0).rate_limited_at == MOMENT


def test_d052_walk_resumes_after_cooldown_and_clears_marker(tmp_path: Path) -> None:
    """Once the cooldown has passed, the walk runs normally and a clean run clears the marker (D-052)."""
    path = cursor_file(tmp_path, "rustavi2")
    save_cursor(
        path,
        BackfillCursor(
            source_id="rustavi2",
            next_position=373644,
            requests_total=500,
            rate_limited_at=MOMENT,
            retry_after=120,
        ),
    )
    pages = {
        "https://rustavi2.ge/ka/news": '<a href="/ka/news/373643"><h3>სიახლე</h3></a>',
        "https://rustavi2.ge/ka/news/373643": article_page("2026-10-05"),
    }
    fetcher = FakeFetcher(pages=pages)

    result = backfill_source(
        source("rustavi2", "https://rustavi2.ge", link_pattern=r"/ka/news/\d"),
        fetcher,
        RecordingStore(),
        start=START,
        max_requests=2,
        cursor_path=path,
        now=MOMENT + RATE_LIMIT_COOLDOWN + timedelta(hours=1),
    )

    assert result.requests > 0
    assert result.rate_limited_until is None
    # A healthy run clears the stale marker so the outlet is walked normally next time.
    assert load_cursor(path, source_id="rustavi2", default_position=0).rate_limited_at is None


def test_d052_delay_for_lifts_rustavi2_only() -> None:
    """The per-outlet delay floor lifts Rustavi 2 to 6 s and leaves every other outlet at the caller's value."""
    assert delay_for("rustavi2", 2.0) == 6.0
    assert delay_for("rustavi2", 10.0) == 10.0  # an override can slow it further, never speed it up
    assert delay_for("imedi", 2.0) == 2.0
    assert delay_for("tvpirveli", 3.0) == 3.0
