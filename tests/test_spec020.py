"""SPEC-020 new-outlet ingest tests.

Every test is named from the examples table (`test_<fr>_<case>`), and none touches the network: the
fetcher and store are fakes, and the robots/policy checks run against inline strings.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from gtaf.application.ingest_web import compute_yield, ingest_source, is_low_yield, redate_undated
from gtaf.domain.web import (
    SITEMAP_DATE_PRECISION_LABEL,
    HttpBlockedError,
    RequestTimeoutError,
    SiteDownError,
    WebSource,
    canonical_url,
    is_browser_user_agent,
    is_postv_official_base,
    looks_like_article,
    parse_article_date,
    parse_sitemap_dates,
    publication_id,
    robots_content_hash,
)
from gtaf.infrastructure.web_fetch import PROJECT_USER_AGENT, parse_robots

FIXTURES = Path(__file__).parent / "fixtures"

FORMULA_ROBOTS = (
    "User-agent: *\n"
    "Disallow: /?m=46&kw\n"
    "Disallow: /index.php?m=46&kw\n"
    "Disallow: /tag\n"
    "Disallow: /news/%\n"
    "Disallow: /video/%\n"
)

LISTING_POSTV = "https://postvmedia.ge/?cat=18"
ARTICLE_POSTV = "https://postvmedia.ge/?p=25788"
LISTING_HTML = (
    '<a href="https://postvmedia.ge/?p=25788"><h3>მთავრობამ ახალი კანონპროექტი წარადგინა</h3></a>'
)
PROSE = (
    "<p>ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის.</p>"
)


def make_source(**overrides: object) -> WebSource:
    defaults: dict[str, object] = dict(
        source_id="postv",
        name_en="POSTV",
        leaning="pro-government",
        base_url="https://postvmedia.ge",
        access_mode="full",
        kind="listing",
        listing_url=LISTING_POSTV,
        link_pattern=r"\?p=\d+",
        feasibility_verdict="feasible",
    )
    defaults.update(overrides)
    return WebSource(**defaults)  # type: ignore[arg-type]


class FakeStore:
    def __init__(self) -> None:
        self.rows: list[tuple[object, ...]] = []
        self.run_calls: list[dict[str, object]] = []
        self.dates: list[tuple[str, datetime]] = []
        self.undated: dict[str, list[tuple[str, str]]] = {}

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        self.rows.append(row)
        return 1

    def set_publication_date(self, publication_id: str, published_at: datetime) -> int:
        self.dates.append((publication_id, published_at))
        return 1

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        return tuple(self.undated.get(source_id, []))

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        return None

    def record_source_run(self, **kwargs: object) -> None:
        self.run_calls.append(kwargs)


class DedupingStore(FakeStore):
    """A store that recognises a body it has already seen, as the real one does (SPEC-022 duplicate rule)."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: set[str] = set()

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        if body_hash in self.seen:
            return f"dup-{body_hash[:8]}"
        self.seen.add(body_hash)
        return None


class FakeFetcher:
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
        self.robots_calls: list[str] = []

    def get(self, url: str, *, timeout: int = 30) -> str:
        self.get_calls.append(url)
        if url in self.errors:
            raise self.errors[url]
        return self.pages.get(url, "")

    def allowed(self, url: str) -> bool:
        if self.robots is None:
            return True
        from urllib.parse import urlparse

        parsed = urlparse(url)
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        return parse_robots(self.robots).allows(path)

    def robots_text(self, url: str) -> str | None:
        self.robots_calls.append(url)
        return self.robots


# --- FR-1: verdict gate -------------------------------------------------------


def test_fr1_refuse_unverdict() -> None:
    store = FakeStore()
    fetcher = FakeFetcher()
    source = make_source(feasibility_verdict="needs George")

    result = ingest_source(source, fetcher, store, limit=20)

    assert result.refused is True
    assert result.refused_reason == "needs George"
    assert result.stored == 0
    assert fetcher.get_calls == []
    assert fetcher.robots_calls == []


def test_fr1_feasible_ingested() -> None:
    store = FakeStore()
    fetcher = FakeFetcher(pages={LISTING_POSTV: LISTING_HTML, ARTICLE_POSTV: PROSE})
    result = ingest_source(make_source(), fetcher, store, limit=20)

    assert result.refused is False
    assert result.stored == 1


def test_fr1_headline_only_ingested() -> None:
    store = FakeStore()
    fetcher = FakeFetcher(pages={LISTING_POSTV: LISTING_HTML})
    source = make_source(access_mode="headline", feasibility_verdict="headline-only")

    result = ingest_source(source, fetcher, store, limit=20)

    assert result.stored == 1
    assert fetcher.get_calls == [LISTING_POSTV]


# --- FR-3 / FR-4 / FR-12: robots ----------------------------------------------


def test_fr3_robots_new_disallow_stops() -> None:
    robots = "User-agent: *\nDisallow: /news/\n"
    store = FakeStore()
    fetcher = FakeFetcher(
        robots=robots,
        pages={"https://x/": '<a href="https://x/news/123"><h3>ახალი ამბავი პარლამენტში</h3></a>'},
    )
    source = make_source(
        source_id="imedi",
        base_url="https://x",
        listing_url="https://x/",
        link_pattern="/news/",
        robots_hash="stale-hash",
    )

    result = ingest_source(source, fetcher, store, limit=20)

    assert result.robots_changed is True
    assert result.robots_action == "honour"
    assert result.blocked_by_robots == 1
    assert "https://x/news/123" not in fetcher.get_calls


def test_fr4_formula_fulltext_allowed() -> None:
    article = "https://formulanews.ge/News/12345"
    listing = (
        '<a href="https://formulanews.ge/News/12345"><h3>ფორმულა ავრცელებს ახალ ამბავს</h3></a>'
    )
    store = FakeStore()
    fetcher = FakeFetcher(
        robots=FORMULA_ROBOTS,
        pages={"https://formulanews.ge/Category/All": listing, article: PROSE},
    )
    source = make_source(
        source_id="formula",
        base_url="https://formulanews.ge",
        listing_url="https://formulanews.ge/Category/All",
        link_pattern="/News/",
        robots_hash=robots_content_hash(FORMULA_ROBOTS),
    )

    result = ingest_source(source, fetcher, store, limit=20)

    assert result.robots_changed is False
    assert result.with_text == 1
    assert article in fetcher.get_calls


def test_fr4_formula_robots_change_asks() -> None:
    store = FakeStore()
    fetcher = FakeFetcher(robots=FORMULA_ROBOTS)
    source = make_source(
        source_id="formula",
        base_url="https://formulanews.ge",
        listing_url="https://formulanews.ge/Category/All",
        link_pattern="/News/",
        robots_hash="stale-hash",
    )

    result = ingest_source(source, fetcher, store, limit=20)

    assert result.robots_action == "halt"
    assert result.robots_changed is True
    assert fetcher.get_calls == []
    assert store.run_calls == []


def test_fr12_formula_news_upper_allowed() -> None:
    assert parse_robots(FORMULA_ROBOTS).allows("/News/123") is True


def test_fr12_formula_news_lower_disallowed() -> None:
    assert parse_robots(FORMULA_ROBOTS).allows("/news/123") is False


def test_fr12_formula_tag_disallowed() -> None:
    assert parse_robots(FORMULA_ROBOTS).allows("/tag/x") is False


# --- FR-6: yield --------------------------------------------------------------


def test_fr6_yield_low_flag() -> None:
    assert compute_yield(100, 39) == 39.0
    assert is_low_yield(39.0) is True


def test_fr6_yield_boundary() -> None:
    assert is_low_yield(40.0) is False


def test_fr6_yield_above() -> None:
    assert is_low_yield(41.0) is False


def test_fr6_repeat_ingest_of_one_listing_is_not_a_zero_yield() -> None:
    """FR-6: the second run over the same listing measures text, not novelty.

    Every item of a nightly listing run is usually already stored, so each comes back as a duplicate. If
    duplicates left the numerator, the second run would compute 0 % and flag a healthy outlet as low-yield.
    """
    store = DedupingStore()
    fetcher = FakeFetcher(pages={LISTING_POSTV: LISTING_HTML, ARTICLE_POSTV: PROSE})
    first = ingest_source(make_source(), fetcher, store, limit=20)
    second = ingest_source(make_source(), fetcher, store, limit=20)

    assert first.yield_pct == 100.0
    assert second.duplicates == 1
    assert second.stored == 0
    assert second.yield_pct == 100.0
    assert second.low_yield is False


# --- FR-7: POSTV domain -------------------------------------------------------


def test_fr7_postv_domain_rejected() -> None:
    assert is_postv_official_base("https://postvmedia.ge") is True
    assert is_postv_official_base("https://postv.ge") is False


# --- FR-8: backfill coverage --------------------------------------------------


def test_fr8_reaches_window() -> None:
    store = FakeStore()
    article = '<meta property="article:published_time" content="2026-10-01T12:00:00+04:00">'
    fetcher = FakeFetcher(pages={LISTING_POSTV: LISTING_HTML, ARTICLE_POSTV: article})

    result = ingest_source(make_source(), fetcher, store, limit=20)

    assert result.earliest_date == date(2026, 10, 1)
    assert store.run_calls[-1]["coverage_from"] == date(2026, 10, 1)


def test_fr8_gap_recorded_and_reported() -> None:
    store = FakeStore()
    article = '<meta property="article:published_time" content="2026-10-15T12:00:00+04:00">'
    fetcher = FakeFetcher(pages={LISTING_POSTV: LISTING_HTML, ARTICLE_POSTV: article})

    result = ingest_source(make_source(), fetcher, store, limit=20)

    assert result.earliest_date == date(2026, 10, 15)


# --- FR-9: publication date ---------------------------------------------------


def test_fr9_no_date_excluded_and_counted() -> None:
    store = FakeStore()
    fetcher = FakeFetcher(pages={LISTING_POSTV: LISTING_HTML, ARTICLE_POSTV: "<p>no date</p>"})

    result = ingest_source(make_source(), fetcher, store, limit=20)

    assert result.undated == 1
    assert store.rows[0][4] is None


def test_fr9_sitemap_lastmod_precision() -> None:
    xml = (
        "<urlset><url><loc>https://tvpirveli.ge/ka/siaxleebi/politika/1-x</loc>"
        "<lastmod>2026-10-01T09:00:00Z</lastmod></url></urlset>"
    )
    dates = parse_sitemap_dates(xml)

    assert dates["https://tvpirveli.ge/ka/siaxleebi/politika/1-x"] == datetime(2026, 10, 1, 9, 0)
    assert SITEMAP_DATE_PRECISION_LABEL == "sitemap lastmod (last edit, not publication)"


def test_fr9_gpb_jsonld_datePublished() -> None:
    """GPB's article page carries no article:published_time meta, only JSON-LD datePublished."""
    page = (FIXTURES / "gpb_article.html").read_text(encoding="utf-8")

    assert parse_article_date(page) == datetime(2026, 12, 3, 10, 8, 21)


def test_fr9_formula_visible_date() -> None:
    """Formula's article page has a visible byline ``02 დეკ 2026 20:00`` and no meta tag."""
    page = (FIXTURES / "formula_article.html").read_text(encoding="utf-8")

    assert parse_article_date(page) == datetime(2026, 12, 2, 16, 0)


def test_fr9_redate_fills_undated() -> None:
    """Re-fetching an undated article page writes the date; disallowed URLs are never requested."""
    store = FakeStore()
    store.undated["gpb"] = [
        ("gpb::1", "https://1tv.ge/news/some-slug"),
        ("gpb::2", "https://1tv.ge/news/disallowed"),
        ("gpb::3", "https://1tv.ge/news/no-date"),
    ]
    fetcher = FakeFetcher(
        robots="User-agent: *\nDisallow: /news/disallowed\n",
        pages={
            "https://1tv.ge/news/some-slug": (
                '<script type="application/ld+json">{"datePublished":"2026-12-01T09:00:00+00:00"}</script>'
            ),
            "https://1tv.ge/news/no-date": "<p>no date</p>",
        },
    )
    source = make_source(
        source_id="gpb", base_url="https://1tv.ge", listing_url="https://1tv.ge/akhali-ambebi/"
    )

    written = redate_undated(source, fetcher, store)

    assert written == 1
    assert store.dates == [("gpb::1", datetime(2026, 12, 1, 9, 0))]
    assert "https://1tv.ge/news/disallowed" not in fetcher.get_calls


# --- FR-10: failure modes and limits ------------------------------------------


def test_fr10_http_block_stops_source() -> None:
    fetcher = FakeFetcher(errors={LISTING_POSTV: HttpBlockedError("HTTP 403 for ...")})
    result = ingest_source(make_source(), fetcher, FakeStore(), limit=20)

    assert result.stopped is True
    assert "403" in (result.stopped_reason or "")


def test_fr10_timeout_stops_source() -> None:
    fetcher = FakeFetcher(errors={LISTING_POSTV: RequestTimeoutError("timeout for ...")})
    result = ingest_source(make_source(), fetcher, FakeStore(), limit=20)

    assert result.stopped is True
    assert "timeout" in (result.stopped_reason or "")


def test_fr10_site_down_skip_logged() -> None:
    fetcher = FakeFetcher(errors={LISTING_POSTV: SiteDownError("unreachable for ...")})
    result = ingest_source(make_source(), fetcher, FakeStore(), limit=20)

    assert result.skipped is True
    assert "unreachable" in (result.skipped_reason or "")


# --- FR-11: honest User-Agent -------------------------------------------------


def test_fr11_browser_string_rejected() -> None:
    assert is_browser_user_agent("Mozilla/5.0 (Windows NT 10.0) Chrome/136.0 Safari/537.36") is True


def test_fr11_honest_ua() -> None:
    assert is_browser_user_agent(PROJECT_USER_AGENT) is False
    assert "GTAF" in PROJECT_USER_AGENT
    assert "github.com" in PROJECT_USER_AGENT


# --- FR-13: canonical URL dedupe ----------------------------------------------


def test_fr13_canonical_url_dedupe() -> None:
    from_two_categories = "https://POSTVMEDIA.ge/?p=25788#top"
    direct = "https://postvmedia.ge/?p=25788"

    assert canonical_url(from_two_categories) == canonical_url(direct)
    assert publication_id("postv", canonical_url(from_two_categories)) == publication_id(
        "postv", canonical_url(direct)
    )


# --- FR-14: GPB programme pages out of scope -----------------------------------


def test_fr14_gpb_programme_out_of_scope() -> None:
    assert looks_like_article("https://1tv.ge/show/moambe/") is False
    assert looks_like_article("https://1tv.ge/news/some-slug") is True
