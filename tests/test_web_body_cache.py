"""Body cache tests (SPEC-022 §4.4, §18 task 1).

The cache is the agenda's dependency, not a convenience: §4.3 and D-042 refuse a fit on titles alone, so a
publication whose body was never written cannot enter the model. Every test here is offline — the cache is
a directory, and the ingest path is driven by a fake fetcher.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from gtaf.application.ingest_web import BackfillResult, backfill_bodies, ingest_source
from gtaf.domain.web import WebSource, extract_body, publication_id
from gtaf.infrastructure.web_body_cache import WebBodyCache

ARTICLE = (
    '<div class="page__usercontent">'
    "<p>პარლამენტმა დღეს მიიღო კანონპროექტი, რომელიც ცვლის საარჩევნო სისტემას და "
    "ძალაში შედის 2027 წლის იანვრიდან, განაცხადა დეპუტატმა სხდომაზე.</p>"
    "<p>ოპოზიცია ამბობს, რომ ცვლილება ვერ უზრუნველყოფს თავისუფალ არჩევნებს და "
    "მოითხოვს კენჭისყრის გადავადებას.</p>"
    "<p>მსგავსი სიახლე</p>"
    "</div>"
)


def _source(**overrides: object) -> WebSource:
    """Return a minimal configured source for the ingest tests."""
    values: dict[str, object] = {
        "source_id": "imedi",
        "name_en": "Imedi",
        "leaning": "pro-government",
        "base_url": "https://imedi.ge",
        "access_mode": "full",
        "kind": "rss",
        "listing_url": "https://imedi.ge/feed",
        "active": True,
        "feasibility_verdict": "feasible",
        "link_pattern": r"/news/",
    }
    values.update(overrides)
    return WebSource(**values)  # type: ignore[arg-type]


class FakeFetcher:
    """Fetcher returning canned pages, with every URL allowed unless overridden."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    def get(self, url: str, *, timeout: int = 30) -> str:
        self.requested.append(url)
        return self.pages[url]

    def allowed(self, url: str) -> bool:
        return True

    def robots_text(self, url: str) -> str | None:
        return None


class FakeStore:
    """Minimal publication store that records what was written."""

    def __init__(self, published: tuple[tuple[str, str, str], ...] = ()) -> None:
        self.rows: list[tuple[object, ...]] = []
        self._published = published

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        self.rows.append(row)
        return 1

    def set_publication_date(self, publication_id: str, published_at: datetime) -> int:
        return 0

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        return ()

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        return None

    def record_source_run(self, **kwargs: object) -> None:
        return None

    def list_publication_urls(
        self, *, source_id: str, start: date | None = None, end: date | None = None
    ) -> tuple[tuple[str, str, date], ...]:
        return tuple(self._published)


def test_body_cache_writes_once_and_reads_back(tmp_path: Path) -> None:
    """A cached body is written once; a second write leaves the first file untouched."""
    cache = WebBodyCache(tmp_path / "web-body")
    identifier = publication_id("imedi", "https://imedi.ge/news/1")

    assert cache.read(identifier) is None
    assert cache.write_once(identifier, "first body") is True
    assert cache.read(identifier) == "first body"
    assert cache.write_once(identifier, "second body") is False
    assert cache.read(identifier) == "first body"


def test_body_cache_reports_which_publications_are_missing(tmp_path: Path) -> None:
    """The agenda asks the cache which ids it cannot supply: one question, one answer."""
    cache = WebBodyCache(tmp_path / "web-body")
    cache.write_once("a", "body a")

    assert cache.missing(("a", "b", "c")) == ("b", "c")
    assert cache.missing(()) == ()


def test_body_cache_directory_is_git_ignored(repo_root: Path) -> None:
    """D-034 §6: the body text is a local cache, never redistributed."""
    ignored = (repo_root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert any(line.strip().rstrip("/") == "data/web-body" for line in ignored)


def test_extract_body_keeps_every_prose_paragraph_and_drops_the_teaser() -> None:
    """The cache holds the article, not the 1,500-character excerpt."""
    body = extract_body(ARTICLE)

    assert "საარჩევნო სისტემას" in body
    assert "თავისუფალ არჩევნებს" in body
    assert "მსგავსი" not in body


def _listing(article_url: str) -> str:
    """Return an RSS listing that offers exactly one article."""
    return (
        "<rss><channel><item><title>პარლამენტმა კანონპროექტი მიიღო</title>"
        f"<link>{article_url}</link>"
        "<pubDate>Wed, 26 Nov 2026 10:30:00 +0000</pubDate></item></channel></rss>"
    )


def test_ingest_web_writes_the_body_to_the_cache(tmp_path: Path) -> None:
    """§4.4: every retrieved body is cached under its publication id."""
    article_url = "https://imedi.ge/news/42"
    fetcher = FakeFetcher(
        {
            "https://imedi.ge/feed": _listing(article_url),
            article_url: f"<html><body>{ARTICLE}</body></html>",
        }
    )
    cache = WebBodyCache(tmp_path / "web-body")

    result = ingest_source(_source(), fetcher, FakeStore(), limit=5, body_cache=cache)

    assert result.bodies_cached == 1
    cached = cache.read(publication_id("imedi", article_url))
    assert cached is not None
    assert "საარჩევნო სისტემას" in cached


def test_ingest_web_does_not_rewrite_an_existing_cached_body(tmp_path: Path) -> None:
    """A cached body is reproducible evidence: re-ingest must not overwrite it."""
    article_url = "https://imedi.ge/news/43"
    fetcher = FakeFetcher(
        {
            "https://imedi.ge/feed": _listing(article_url),
            article_url: f"<html><body>{ARTICLE}</body></html>",
        }
    )
    cache = WebBodyCache(tmp_path / "web-body")
    identifier = publication_id("imedi", article_url)
    cache.write_once(identifier, "the body the fit used")

    result = ingest_source(_source(), fetcher, FakeStore(), limit=5, body_cache=cache)

    assert result.bodies_cached == 0
    assert cache.read(identifier) == "the body the fit used"


def test_ingest_web_writes_no_body_for_a_headline_only_source(tmp_path: Path) -> None:
    """D-034 §6: a headline source never has its article page requested, so nothing is cached."""
    article_url = "https://imedi.ge/news/44"
    fetcher = FakeFetcher({"https://imedi.ge/feed": _listing(article_url)})
    cache = WebBodyCache(tmp_path / "web-body")

    result = ingest_source(
        _source(access_mode="headline"), fetcher, FakeStore(), limit=5, body_cache=cache
    )

    assert result.bodies_cached == 0
    assert fetcher.requested == ["https://imedi.ge/feed"]
    identifier = publication_id("imedi", article_url)
    assert cache.missing((identifier,)) == (identifier,)


def test_backfill_reports_the_bodies_it_could_not_recover(tmp_path: Path) -> None:
    """§4.4: a page that is gone is counted, not silently skipped."""
    gone_url = "https://imedi.ge/news/2"
    present_url = "https://imedi.ge/news/3"
    published = (
        (publication_id("imedi", present_url), present_url, date(2026, 11, 26)),
        (publication_id("imedi", gone_url), gone_url, date(2026, 11, 25)),
    )
    fetcher = FakeFetcher({present_url: f"<html><body>{ARTICLE}</body></html>", gone_url: ""})
    cache = WebBodyCache(tmp_path / "web-body")

    result = backfill_bodies(_source(), fetcher, FakeStore(published), cache, limit=10, pause=0.0)

    assert isinstance(result, BackfillResult)
    assert result.source_id == "imedi"
    assert result.attempted == 2
    assert result.recovered == 1
    assert result.no_body == 1
    missing = publication_id("imedi", gone_url)
    assert cache.missing((missing,)) == (missing,)


def test_backfill_limit_bounds_requests_not_cached_rows(tmp_path: Path) -> None:
    """§4.4: a second run with the same limit advances, because a cached row does not spend the limit.

    The first version applied `rows[:limit]` *before* consulting the cache, so every run re-read the same
    oldest N rows, found them cached and cached nothing — a corpus larger than the limit could never be
    backfilled, and the "resumable" claim was false.
    """
    urls = [f"https://imedi.ge/news/{n}" for n in range(10, 15)]
    published = tuple(
        (publication_id("imedi", url), url, date(2026, 11, 20 + index))
        for index, url in enumerate(urls)
    )
    pages = {url: f"<html><body>{ARTICLE}</body></html>" for url in urls}
    cache = WebBodyCache(tmp_path / "web-body")

    first = backfill_bodies(
        _source(), FakeFetcher(pages), FakeStore(published), cache, limit=2, pause=0.0
    )
    second = backfill_bodies(
        _source(), FakeFetcher(pages), FakeStore(published), cache, limit=2, pause=0.0
    )

    assert first.recovered == 2
    assert second.attempted == 2
    assert second.recovered == 2
    still_missing = cache.missing(tuple(publication_id("imedi", url) for url in urls))
    assert len(still_missing) == 1


def test_backfill_never_requests_a_disallowed_url(tmp_path: Path) -> None:
    """SPEC-020 FR-5: the backfill re-requests pages under robots.txt, one source at a time."""

    class BlockingFetcher(FakeFetcher):
        def allowed(self, url: str) -> bool:
            return False

    url = "https://imedi.ge/news/4"
    published = ((publication_id("imedi", url), url, date(2026, 11, 26)),)
    fetcher = BlockingFetcher({})

    result = backfill_bodies(
        _source(),
        fetcher,
        FakeStore(published),
        WebBodyCache(tmp_path / "web-body"),
        limit=10,
        pause=0.0,
    )

    assert fetcher.requested == []
    assert result.attempted == 1
    assert result.blocked == 1
    assert result.recovered == 0
