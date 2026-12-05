"""Single-version body cache tests (SPEC-023 FR-13).

The cache decides what a fit can be computed from, so it must be able to answer *which extractor produced
this text* — otherwise a corpus half-read by the old rules and half by the new ones belongs to neither
extractor, and no figure computed from it means anything.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from gtaf.application.ingest_web import backfill_bodies, refetch_bodies
from gtaf.domain.web import EXTRACTOR_VERSION, WebSource, extract_body, publication_id
from gtaf.infrastructure.web_body_cache import WebBodyCache

ARTICLE = (
    '<div class="page__usercontent">'
    "<p>პარლამენტმა დღეს მიიღო კანონპროექტი, რომელიც ცვლის საარჩევნო სისტემას და "
    "ძალაში შედის 2027 წლის იანვრიდან, განაცხადა დეპუტატმა სხდომაზე.</p>"
    "</div>"
)


def _source(**overrides: object) -> WebSource:
    """Return a minimal configured source for the cache tests."""
    values: dict[str, object] = {
        "source_id": "imedi",
        "name_en": "Imedi",
        "leaning": "pro-government",
        "base_url": "https://imedi.ge",
        "access_mode": "full",
        "kind": "listing",
        "listing_url": "https://imedi.ge/archive",
        "active": True,
        "feasibility_verdict": "feasible",
        "link_pattern": "/ge/",
    }
    values.update(overrides)
    return WebSource(**values)  # type: ignore[arg-type]


class FakeFetcher:
    """Fetcher returning canned pages, with every URL allowed."""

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
    """Minimal publication store, with the body-backfill and topic lookups FR-13 needs."""

    def __init__(
        self,
        published: tuple[tuple[str, str, date], ...] = (),
        topics: tuple[tuple[str, int], ...] = (),
    ) -> None:
        self._published = published
        self._topics = topics

    def list_publication_urls(
        self, *, source_id: str, start: date | None = None, end: date | None = None
    ) -> tuple[tuple[str, str, date], ...]:
        return self._published

    def list_publication_topics(self) -> tuple[tuple[str, int], ...]:
        return self._topics

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        return ()


def test_fr13_unversioned_body_reads_as_unknown(tmp_path: Path) -> None:
    """E22: the 333 bodies cached on 2026-12-05 carry no sidecar, so they read as `unknown`, never current."""
    cache = WebBodyCache(tmp_path / "web-body")
    cache.root.mkdir(parents=True)
    (cache.root / "abc.txt").write_text("body written before the change", encoding="utf-8")

    assert cache.read_version("abc") == "unknown"
    assert cache.versions() == {"unknown": 1}


def test_fr13_write_once_records_the_current_version(tmp_path: Path) -> None:
    """A new body is written with the version of the extractor that produced it."""
    cache = WebBodyCache(tmp_path / "web-body")

    assert cache.write_once("abc", "a body") is True

    assert cache.read_version("abc") == str(EXTRACTOR_VERSION)


def test_fr13_stale_body_refetched_and_versioned(tmp_path: Path) -> None:
    """E23: a body at version 1 is replaced by the current extractor, and its sidecar records the version."""
    url = "https://imedi.ge/ge/politika/1-story"
    identifier = publication_id("imedi", url)
    published = ((identifier, url, date(2026, 11, 26)),)
    cache = WebBodyCache(tmp_path / "web-body")
    cache.write_once(identifier, "old extractor text", version=1)

    result = refetch_bodies(
        _source(),
        FakeFetcher({url: f"<html><body>{ARTICLE}</body></html>"}),
        FakeStore(published),
        cache,
        limit=10,
        pause=0.0,
    )

    assert result.stale == 1
    assert result.refetched == 1
    assert result.remaining_stale == 0
    assert cache.read(identifier) == extract_body(ARTICLE)
    assert cache.read_version(identifier) == str(EXTRACTOR_VERSION)


def test_fr13_refuses_to_replace_a_fitted_body(tmp_path: Path) -> None:
    """E24: a publication that carries a `publication_topics` row is evidence a fit used — never rewritten."""
    url = "https://imedi.ge/ge/politika/2-fitted"
    identifier = publication_id("imedi", url)
    published = ((identifier, url, date(2026, 11, 25)),)
    cache = WebBodyCache(tmp_path / "web-body")
    cache.write_once(identifier, "the body the fit used", version=1)

    result = refetch_bodies(
        _source(),
        FakeFetcher({url: f"<html><body>{ARTICLE}</body></html>"}),
        FakeStore(published, topics=((identifier, 7),)),
        cache,
        limit=10,
        pause=0.0,
    )

    assert result.refused == 1
    assert result.refetched == 0
    assert result.remaining_stale == 1
    assert cache.read(identifier) == "the body the fit used"
    assert cache.read_version(identifier) == "1"


def test_fr13_refetch_leaves_a_page_without_prose_alone(tmp_path: Path) -> None:
    """A re-fetch that extracts nothing is reported, not written: the cache never holds an empty file."""
    url = "https://imedi.ge/ge/politika/3-empty"
    identifier = publication_id("imedi", url)
    published = ((identifier, url, date(2026, 11, 24)),)
    cache = WebBodyCache(tmp_path / "web-body")
    cache.write_once(identifier, "old text", version=1)

    result = refetch_bodies(
        _source(),
        FakeFetcher({url: "<html><body><p>short</p></body></html>"}),
        FakeStore(published),
        cache,
        limit=10,
        pause=0.0,
    )

    assert result.no_body == 1
    assert result.remaining_stale == 1
    assert cache.read(identifier) == "old text"


def test_fr13_pass_refuses_mixed_versions(tmp_path: Path) -> None:
    """E25: the full `--bodies` pass does not start on a mixed cache; it reports the mix and writes nothing."""
    current_url = "https://imedi.ge/ge/politika/4-current"
    stale_url = "https://imedi.ge/ge/politika/5-stale"
    current_id = publication_id("imedi", current_url)
    stale_id = publication_id("imedi", stale_url)
    published = (
        (current_id, current_url, date(2026, 11, 26)),
        (stale_id, stale_url, date(2026, 11, 25)),
    )
    cache = WebBodyCache(tmp_path / "web-body")
    cache.write_once(current_id, "current text")
    cache.write_once(stale_id, "old text", version=1)
    fetcher = FakeFetcher({current_url: ARTICLE, stale_url: ARTICLE})

    result = backfill_bodies(_source(), fetcher, FakeStore(published), cache, limit=10, pause=0.0)

    assert result.mixed_versions is True
    assert result.attempted == 0
    assert result.versions == {str(EXTRACTOR_VERSION): 1, "1": 1}
    assert fetcher.requested == []


def test_fr13_single_version_pass_reports_the_distribution(tmp_path: Path) -> None:
    """FR-13.4: a consistent cache lets the pass run, and the run still says which versions it read."""
    url = "https://imedi.ge/ge/politika/6-single"
    identifier = publication_id("imedi", url)
    published = ((identifier, url, date(2026, 11, 26)),)
    cache = WebBodyCache(tmp_path / "web-body")
    cache.write_once(identifier, "current text")

    result = backfill_bodies(
        _source(), FakeFetcher({}), FakeStore(published), cache, limit=10, pause=0.0
    )

    assert result.mixed_versions is False
    assert result.versions == {str(EXTRACTOR_VERSION): 1}
    assert result.already_cached == 1
