"""Web ingestion use case (SPEC-018).

Turns a configured source into stored publications: discover, respect robots, fetch, extract, persist. The
discovery mechanism varies by source (RSS, sitemap, listing), which is why the source row carries both a kind
and a listing URL.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from typing import Protocol

from gtaf.application.robots_gate import RobotsGateResult, run_robots_gate
from gtaf.domain.web import (
    DISCOVERY_SOURCE_NATIVE,
    EXTRACTOR_VERSION,
    FEASIBILITY_INGESTIBLE,
    ROBOTS_UNREADABLE,
    HttpBlockedError,
    RawItem,
    RequestTimeoutError,
    RobotsRead,
    SiteDownError,
    WebFetchError,
    WebSource,
    body_fingerprint,
    canonical_url,
    dedupe_by_title,
    dedupe_key,
    extract_body,
    extract_excerpt,
    imedi_article_absent,
    looks_like_article,
    newest_first,
    parse_article_date,
    parse_listing,
    parse_rss,
    parse_sitemap,
    parse_sitemap_dates,
    publication_id,
)
from gtaf.infrastructure.logging_setup import log_event

# SPEC-020 Defaults: these are proposals George may change at approval, recorded here so the flag and the cap
# are one named value rather than a magic number in the loop.
MIN_YIELD_PCT = 40.0
DEFAULT_MAX_PAGES = 200


class Source(Protocol):
    """A configured web source."""

    source_id: str
    leaning: str
    base_url: str
    access_mode: str
    kind: str
    listing_url: str


class Fetcher(Protocol):
    """Page fetcher with a robots policy."""

    def get(self, url: str, *, timeout: int = 30) -> str:
        """Fetch a URL."""
        ...

    def allowed(self, url: str) -> bool:
        """Return whether robots.txt permits the URL."""
        ...

    def robots_text(self, url: str) -> str | None:
        """Return the raw robots.txt body for a URL's origin, or None when absent."""
        ...

    def robots_read(self, url: str) -> RobotsRead:
        """Read robots.txt and report which of four things happened (SPEC-024 A1 FR-A1.1)."""
        ...


class PublicationStore(Protocol):
    """Persistence for publications."""

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        """Insert or update one publication; returns rows written."""
        ...

    def set_publication_date(self, publication_id: str, published_at: datetime) -> int:
        """Write a publication's timestamp; returns rows written."""
        ...

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        """Return ``(publication_id, url)`` for stored publications that have no date."""
        ...

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        """Return an existing publication with the same body text, if any."""
        ...

    def record_source_run(
        self,
        *,
        source_id: str,
        robots_hash: str | None = None,
        coverage_from: date | None = None,
        yield_pct: float | None = None,
    ) -> None:
        """Update a source's ingest bookkeeping columns."""
        ...


class PublicationUrlStore(Protocol):
    """The slice of the store the body backfill and the version re-fetch read (SPEC-022 §4.4, SPEC-023)."""

    def list_publication_urls(
        self, *, source_id: str, start: date | None = None, end: date | None = None
    ) -> tuple[tuple[str, str, date], ...]:
        """Return ``(publication_id, url, published_on)`` for a source's stored publications."""
        ...

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        """Return ``(publication_id, url)`` for a source's publications that carry no date."""
        ...

    def list_publication_topics(self) -> tuple[tuple[str, int], ...]:
        """Return ``(publication_id, topic_id)`` for every publication a fit has already assigned."""
        ...


class BodyCache(Protocol):
    """The slice of the body cache the ingest and the backfill write (SPEC-022 §4.4, SPEC-023 FR-13)."""

    def read(self, publication_id: str) -> str | None:
        """Return the cached body, or None when the publication was never cached."""
        ...

    def write_once(self, publication_id: str, text: str) -> bool:
        """Create the body file if it does not exist; False when it was already there."""
        ...

    def replace(self, publication_id: str, text: str) -> bool:
        """Replace an existing body — the single path FR-13.2 allows to overwrite one."""
        ...

    def is_current(self, publication_id: str) -> bool:
        """Return True when the cached body came from the current extractor version."""
        ...

    def versions(self) -> dict[str, int]:
        """Return how many cached bodies carry each extractor version."""
        ...


def _cache_body(body_cache: BodyCache | None, publication_id_value: str, page: str) -> int:
    """Extract and cache one article body.

    Args:
        body_cache: Cache to write to, or None when the caller does not keep bodies.
        publication_id_value: Publication identity, the cache key.
        page: The article page HTML.

    Returns:
        1 when a body was written, 0 when the cache is absent, the page had no prose, or the body was
        already cached.

    Notes:
        ``write_once`` is the invariant that makes a published figure reproducible: a second fetch of an
        edited page must not change the text the fit used (§4.4).
    """
    if body_cache is None:
        return 0
    body = extract_body(page)
    if not body:
        return 0
    return 1 if body_cache.write_once(publication_id_value, body) else 0


def compute_yield(discovered: int, with_text: int) -> float | None:
    """Return the per-run yield as a percentage, or None when nothing was discovered (SPEC-020 FR-6).

    Args:
        discovered: Publications the discovery step found.
        with_text: Of those, how many had retrievable body text.

    Returns:
        ``with_text / discovered * 100``, or None when ``discovered`` is zero.
    """
    if discovered <= 0:
        return None
    return with_text / discovered * 100.0


def is_low_yield(yield_pct: float | None, *, min_pct: float = MIN_YIELD_PCT) -> bool:
    """Return True when a yield is below the low-yield threshold (SPEC-020 FR-6).

    Args:
        yield_pct: Computed yield, or None when nothing was discovered.
        min_pct: Threshold; a yield strictly below it is "low".

    Returns:
        True only for a measured yield below the threshold — a source with nothing to measure is not
        "low", it is "empty", and is reported differently.
    """
    return yield_pct is not None and yield_pct < min_pct


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Outcome of one source's ingest.

    Attributes:
        source_id: Source processed.
        discovered: Items found by the discovery step.
        stored: Publications written (new or updated).
        blocked_by_robots: URLs skipped because robots.txt disallowed them.
        failed: Pages that could not be fetched.
        with_text: Publications whose body text was retrieved — a duplicate counts, since its prose is stored
            under the URL that carried it first (FR-6).
        duplicates: Publications skipped because their body already existed under another URL.
        refused: True when the DL-3 verdict forbids ingest (FR-1).
        refused_reason: The stored verdict, when refused.
        robots_changed: True when the robots.txt hash differs from the stored one (FR-12).
        robots_action: ``halt`` for Formula (ask George), ``honour`` for every other outlet.
        robots_state: What the read produced — ``unchanged``, ``changed``, ``no_rules`` or
            ``unreadable`` (SPEC-024 A1, FR-A1.1).
        robots_unreadable_reason: The failure class when the read was ``unreadable``, else None.
        robots_status: The HTTP status the origin answered, or None.
        robots_attempts: Reads spent on robots.txt this run (1, or 2 after one retry).
        robots_no_rules_lost: True when the origin answered 4xx although a file's hash was held
            (FR-A1.6 — the one 4xx case that is news).
        stopped: True when an HTTP block or timeout ended this source's run (FR-10).
        stopped_reason: The block that ended the run.
        skipped: True when the site could not be reached (FR-10).
        skipped_reason: The transport reason.
        undated: Publications stored with no reliable date (FR-9).
        earliest_date: Earliest publication date reached this run (FR-8).
        yield_pct: ``with_text / discovered``, or None when nothing was discovered (FR-6).
        low_yield: True when the yield is below ``min_yield_pct``.
        bodies_cached: Bodies written to the cache this run (SPEC-022 §4.4).
        holes: Discovered cards whose page was the outlet's "not found" template (SPEC-024 FR-9).
    """

    source_id: str
    discovered: int
    stored: int
    blocked_by_robots: int
    failed: int
    with_text: int
    duplicates: int = 0
    refused: bool = False
    refused_reason: str | None = None
    robots_changed: bool = False
    robots_action: str | None = None
    robots_state: str | None = None
    robots_unreadable_reason: str | None = None
    robots_status: int | None = None
    robots_attempts: int = 0
    robots_no_rules_lost: bool = False
    stopped: bool = False
    stopped_reason: str | None = None
    skipped: bool = False
    skipped_reason: str | None = None
    undated: int = 0
    earliest_date: date | None = None
    yield_pct: float | None = None
    low_yield: bool = False
    bodies_cached: int = 0
    holes: int = 0

    @property
    def robots_unreadable(self) -> bool:
        """Return True when both robots.txt reads failed and the outlet was skipped (FR-A1.2)."""
        return self.robots_state == ROBOTS_UNREADABLE


def backfill_dates(source: WebSource, fetcher: Fetcher, store: PublicationStore) -> int:
    """Fill missing publication dates from the source sitemap.

    Args:
        source: Configured source with a sitemap.
        fetcher: Page fetcher.
        store: Publication persistence.

    Returns:
        Number of dates written.

    Notes:
        One request per source. The alternative — re-fetching every article — is what a sitemap exists to
        avoid.
    """
    if not source.sitemap_url or not fetcher.allowed(source.sitemap_url):
        return 0
    body = fetcher.get(source.sitemap_url, timeout=60)
    dates = parse_sitemap_dates(body)
    written = 0
    for url, published_at in dates.items():
        if published_at is None or not looks_like_article(url):
            continue
        written += store.set_publication_date(publication_id(source.source_id, url), published_at)
    return written


def redate_undated(source: WebSource, fetcher: Fetcher, store: PublicationStore) -> int:
    """Fill missing publication dates by re-fetching each undated article page (SPEC-020 FR-9 repair).

    Args:
        source: Configured source.
        fetcher: Page fetcher, honouring robots and the caller's rate limit.
        store: Publication persistence.

    Returns:
        Number of dates written.

    Notes:
        The article date lives in the page's metadata or visible byline, not in the stored excerpt, so a row
        ingested before the date parsers existed must be re-fetched once. Only rows whose ``published_at`` is
        still NULL are touched, and a disallowed URL is never requested.
    """
    undated = store.undated_publication_urls(source_id=source.source_id)
    written = 0
    for pub_id, url in undated:
        if not fetcher.allowed(url):
            continue
        try:
            page = fetcher.get(url)
        except WebFetchError:
            continue
        published_at = parse_article_date(page)
        if published_at is not None:
            written += store.set_publication_date(pub_id, published_at)
    return written


def discover(
    source: WebSource,
    fetcher: Fetcher,
    *,
    limit: int,
    sitemap: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> tuple[RawItem, ...]:
    """Find candidate publications for a source.

    Args:
        source: Configured source.
        fetcher: Page fetcher.
        limit: Maximum items.
        sitemap: Use the source's sitemap for a backfill instead of its listing page.
        start: First day to include, when filtering a sitemap backfill by ``lastmod``.
        end: Last day to include.

    Returns:
        Items, de-duplicated by title.

    Notes:
        The window filter exists because a concordance needs articles from the same days as the broadcast
        corpus: measured 2026-11-26, the newest 400 Imedi articles were all from 24 to 26 November, leaving the
        3 to 13 November broadcast window with zero web publications to compare against.
    """
    if sitemap and source.sitemap_url:
        if not fetcher.allowed(source.sitemap_url):
            return ()
        body = fetcher.get(source.sitemap_url, timeout=60)
        dates = parse_sitemap_dates(body)
        wanted = [
            url
            for url, published_at in dates.items()
            if looks_like_article(url)
            and (
                start is None
                or end is None
                or (published_at is not None and start <= published_at.date() <= end)
            )
        ]
        chosen = newest_first(wanted, limit=limit)
        return tuple(RawItem(url=url, title="", published_at=dates.get(url)) for url in chosen)

    if not fetcher.allowed(source.listing_url):
        return ()

    body = fetcher.get(source.listing_url)
    if source.kind == "rss":
        items = parse_rss(body)
    elif source.kind == "sitemap":
        pattern = r"/ka/siaxleebi/"
        urls = parse_sitemap(body, base_url=source.base_url, pattern=pattern)
        items = tuple(RawItem(url=url, title="") for url in urls)
    else:
        items = parse_listing(body, base_url=source.base_url, link_pattern=source.link_pattern)
    # A listing also links to sibling sections; only article URLs are publications.
    items = tuple(item for item in items if looks_like_article(item.url))
    return dedupe_by_title(items)[:limit]


@dataclass(frozen=True, slots=True)
class StoredArticle:
    """What storing one fetched article produced.

    Attributes:
        stored: Rows inserted or updated.
        with_text: True when body text was extracted.
        duplicate: True when the article's body already exists under another URL.
        published_at: The article date — from the listing, else from the page — or None when neither gave one.
        absent: True when the page was the outlet's "not found" template, so nothing was stored.
    """

    stored: int
    with_text: bool
    duplicate: bool
    published_at: datetime | None
    absent: bool = False


def store_article(
    source: WebSource,
    *,
    url: str,
    title: str,
    page: str,
    published_at: datetime | None,
    moment: datetime,
    store: PublicationStore,
    programme: str | None = None,
    discovery_source: str = DISCOVERY_SOURCE_NATIVE,
) -> StoredArticle:
    """Extract and persist one fetched article page.

    Args:
        source: Configured source (the leaning is stored with the row by the repository).
        url: Article URL as discovered; it is canonicalised before it becomes an identity.
        title: Headline from the listing, or an empty string.
        page: Article HTML.
        published_at: Date the listing supplied, if any.
        moment: Fetch timestamp written on the row.
        store: Publication persistence.
        programme: Programme label when the site exposes one.
        discovery_source: How the URL was found — the outlet's own mechanism (``native``) or the saved
            Internet-Archive list (``archive``, SPEC-023 FR-17). It is recorded, never inferred.

    Returns:
        The outcome, including the date the page supplied when the listing had none.

    Notes:
        One function because three callers now fetch an article — the nightly listing ingest, the redate repair
        and the FR-8 backfill walks — and three copies of the extract/dedupe/upsert sequence is how the excerpt
        rules end up drifting between them.

        Provenance travels with the row rather than with the catalogue, because the pilot's denominators are
        native-only (D-053) and the recovered rows are reported beside them, never inside them (D-054).
    """

    canonical = canonical_url(url)
    if imedi_article_absent(page):
        # FR-A1.1: a 200 "news not found" template is not a publication. Store nothing; the walk counts
        # it as a hole in the id space (FR-16.2), exactly as it counts a 404 on the other id walks.
        return StoredArticle(
            stored=0, with_text=False, duplicate=False, published_at=published_at, absent=True
        )
    excerpt = extract_excerpt(page)
    digest: str | None = None
    chars = 0
    with_text = False

    # Resolved before the duplicate check: a duplicate article still carries a date, and the backfill walks use
    # that date to decide where in the id space they have arrived.
    if published_at is None:
        published_at = parse_article_date(page)

    if excerpt:
        # Title plus the opening 200 characters: Imedi republishes the same article under a new id, and a
        # full-body hash did not catch it when the tail differed (measured 2026-11-28).
        digest = body_fingerprint(dedupe_key(title, excerpt))
        chars = len(excerpt)
        with_text = True
        duplicate = store.duplicate_by_body(
            source_id=source.source_id, body_hash=digest, url=canonical
        )
        if duplicate:
            # Republished under a second URL: storing it twice would double one opinion's weight
            # (measured 2026-11-28 on an Imedi article that appeared as two publications).
            return StoredArticle(0, True, True, published_at)

    if not title:
        title = _title_from_page(page, fallback=canonical)

    created = store.upsert_publication(
        (
            publication_id(source.source_id, canonical),
            source.source_id,
            canonical,
            title,
            published_at,
            programme,
            excerpt,
            digest,
            chars,
            moment,
            discovery_source,
        )
    )
    return StoredArticle(created, with_text, False, published_at)


def _with_robots(result: IngestResult, gate: RobotsGateResult) -> IngestResult:
    """Carry the gate's robots facts onto a result that ended before the walk had finished.

    Args:
        result: The outcome as built by the caller.
        gate: The robots gate's decision for this outlet.

    Returns:
        The result with ``robots_state``, ``robots_attempts`` and ``robots_no_rules_lost`` filled in, and
        the change/action fields folded in when the caller left them unset.

    Notes:
        One helper rather than five copies: the five early returns exist because an outlet can stop at five
        different points, and a robots fact that lands on only some of them is a record that disagrees with
        itself (FR-A1.3).
    """
    return replace(
        result,
        robots_changed=result.robots_changed or gate.changed,
        robots_action=result.robots_action or gate.action,
        robots_state=gate.state,
        robots_unreadable_reason=gate.outcome.failure,
        robots_status=gate.outcome.status,
        robots_attempts=gate.attempts,
        robots_no_rules_lost=gate.held_file_lost,
    )


def ingest_source(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    limit: int = 20,
    now: datetime | None = None,
    sitemap: bool = False,
    start: date | None = None,
    end: date | None = None,
    max_pages: int = DEFAULT_MAX_PAGES,
    body_cache: BodyCache | None = None,
    logger: logging.Logger | None = None,
    event_prefix: str = "ingest",
) -> IngestResult:
    """Ingest one source.

    Args:
        source: Configured source.
        fetcher: Page fetcher.
        store: Publication persistence.
        limit: Maximum publications to process.
        now: Fetch timestamp, injectable for tests.
        sitemap: Backfill from the source sitemap instead of its listing page.
        start: First day to include, for a windowed sitemap backfill.
        end: Last day to include.
        max_pages: Hard cap on pages fetched per source per run (FR-10).
        body_cache: Cache that keeps each retrieved article's prose (SPEC-022 §4.4); None keeps nothing.
        logger: Structured logger; None logs nothing.
        event_prefix: ``collect`` for the daily job, ``ingest`` for a manual ingest (FR-A1.3).

    Returns:
        Counts and status for the run.

    Notes:
        A source whose ``feasibility_verdict`` is not ``feasible`` or ``headline-only`` is refused before any
        request (FR-1). A ``headline`` source never has its article pages requested (D-034 §6), so it also
        writes no bodies — the agenda refuses to fit a title, and caching one would pretend otherwise.
    """
    moment = now or datetime.now(UTC).replace(tzinfo=None)

    if source.feasibility_verdict not in FEASIBILITY_INGESTIBLE:
        return IngestResult(
            source_id=source.source_id,
            discovered=0,
            stored=0,
            blocked_by_robots=0,
            failed=0,
            with_text=0,
            refused=True,
            refused_reason=source.feasibility_verdict,
        )

    robots_changed = False
    robots_action: str | None = None
    gate = run_robots_gate(source, fetcher, store, logger=logger, event_prefix=event_prefix)
    if gate.skipped:
        # FR-A1.2/A1.3: both reads failed, so the outlet is skipped for the rest of the run and the last
        # readable hash stands. This is not a rule change and must never be recorded as one.
        return IngestResult(
            source_id=source.source_id,
            discovered=0,
            stored=0,
            blocked_by_robots=0,
            failed=0,
            with_text=0,
            robots_state=gate.state,
            robots_unreadable_reason=gate.outcome.failure,
            robots_status=gate.outcome.status,
            robots_attempts=gate.attempts,
        )
    robots_changed = gate.changed
    robots_action = gate.action
    if robots_action == "halt":
        # FR-12: a Formula robots change halts ingest and asks George; the new hash is not recorded yet.
        return IngestResult(
            source_id=source.source_id,
            discovered=0,
            stored=0,
            blocked_by_robots=0,
            failed=0,
            with_text=0,
            robots_changed=True,
            robots_action="halt",
            robots_state=gate.state,
            robots_attempts=gate.attempts,
        )

    try:
        items = discover(source, fetcher, limit=limit, sitemap=sitemap, start=start, end=end)
    except (HttpBlockedError, RequestTimeoutError) as exc:
        return _with_robots(
            IngestResult(
                source_id=source.source_id,
                discovered=0,
                stored=0,
                blocked_by_robots=0,
                failed=0,
                with_text=0,
                stopped=True,
                stopped_reason=str(exc),
            ),
            gate,
        )
    except (SiteDownError, WebFetchError) as exc:
        return _with_robots(
            IngestResult(
                source_id=source.source_id,
                discovered=0,
                stored=0,
                blocked_by_robots=0,
                failed=0,
                with_text=0,
                skipped=True,
                skipped_reason=str(exc),
            ),
            gate,
        )

    stored = 0
    blocked = 0
    failed = 0
    with_text = 0
    bodies_cached = 0
    duplicates = 0
    undated = 0
    holes = 0
    pages = 1  # the discovery request already happened
    earliest: date | None = None
    stopped = False
    stopped_reason: str | None = None
    skipped = False
    skipped_reason: str | None = None

    for item in items:
        if pages >= max_pages:
            break
        canonical = canonical_url(item.url)
        title = item.title
        published_at = item.published_at
        page: str | None = None

        if source.access_mode == "headline":
            # D-034 §6: a headline source never has its article page requested, so there is no excerpt and no
            # page-supplied date.
            if published_at is None:
                undated += 1
            elif earliest is None or published_at.date() < earliest:
                earliest = published_at.date()
            stored += store.upsert_publication(
                (
                    publication_id(source.source_id, canonical),
                    source.source_id,
                    canonical,
                    title,
                    published_at,
                    item.programme,
                    "",
                    None,
                    0,
                    moment,
                )
            )
            continue

        if not fetcher.allowed(item.url):
            blocked += 1
            continue
        try:
            page = fetcher.get(item.url)
            pages += 1
        except HttpBlockedError as exc:
            stopped, stopped_reason = True, str(exc)
            break
        except RequestTimeoutError as exc:
            stopped, stopped_reason = True, str(exc)
            break
        except SiteDownError as exc:
            skipped, skipped_reason = True, str(exc)
            break
        except WebFetchError:
            failed += 1
            continue

        outcome = store_article(
            source,
            url=item.url,
            title=title,
            page=page,
            published_at=published_at,
            programme=item.programme,
            moment=moment,
            store=store,
        )
        if outcome.duplicate:
            # Republished under a second URL: it carries the same body as the row already stored, so main's
            # cache rule (cache what was stored) leaves it alone. The prose was still retrieved, so it stays
            # in the yield numerator — a nightly run that re-reads the same listing would otherwise compute
            # 0 % and flag every outlet as low-yield (FR-6).
            duplicates += 1
            with_text += 1
            continue
        if outcome.absent:
            # The card pointed at the outlet's "not found" template: a hole in the id space, not a
            # publication and not a body (SPEC-024 FR-9, E12).
            holes += 1
            continue
        if page is not None:
            bodies_cached += _cache_body(
                body_cache, publication_id(source.source_id, canonical), page
            )
        if outcome.with_text:
            with_text += 1
        stored += outcome.stored

        if outcome.published_at is None:
            undated += 1
        elif earliest is None or outcome.published_at.date() < earliest:
            earliest = outcome.published_at.date()

    yield_pct = compute_yield(len(items), with_text)
    store.record_source_run(source_id=source.source_id, coverage_from=earliest, yield_pct=yield_pct)

    return _with_robots(
        IngestResult(
            source_id=source.source_id,
            discovered=len(items),
            stored=stored,
            blocked_by_robots=blocked,
            failed=failed,
            with_text=with_text,
            duplicates=duplicates,
            robots_changed=robots_changed,
            robots_action=robots_action,
            stopped=stopped,
            stopped_reason=stopped_reason,
            skipped=skipped,
            skipped_reason=skipped_reason,
            undated=undated,
            earliest_date=earliest,
            yield_pct=yield_pct,
            low_yield=is_low_yield(yield_pct),
            bodies_cached=bodies_cached,
            holes=holes,
        ),
        gate,
    )


def _title_from_page(page: str, *, fallback: str) -> str:
    """Extract a headline from a page that had no listing title.

    Args:
        page: Article HTML.
        fallback: Value used when nothing better is found.

    Returns:
        A headline, or the fallback URL.
    """
    import re

    for pattern in (r"<h1[^>]*>(.*?)</h1>", r"<title[^>]*>(.*?)</title>"):
        match = re.search(pattern, page, re.DOTALL)
        if match:
            text = " ".join(re.sub(r"<[^>]+>", " ", match.group(1)).split())
            if text:
                return text[:300]
    return fallback


@dataclass(frozen=True, slots=True)
class BackfillResult:
    """Outcome of one source's body backfill (SPEC-022 §4.4).

    Attributes:
        source_id: Source processed.
        attempted: Stored publications this run actually asked for.
        recovered: Bodies recovered and written to the cache.
        no_body: Pages that answered but yielded no prose.
        blocked: URLs robots.txt forbade.
        failed: Pages that could not be fetched.
        already_cached: Publications whose body was already in the cache.
        stale: Cached bodies whose extractor version is not the current one (SPEC-023 FR-13).
        mixed_versions: True when the cache holds more than one extractor version, which refuses the pass.
        versions: The version distribution the run read, as ``{version: bodies}``.

    Notes:
        ``no_body`` and ``failed`` are reported separately because they mean different things: a page that
        answered with no prose is a change to the site, while a fetch failure is a change to the network. Only
        the first is evidence that a publication can never enter the corpus.
    """

    source_id: str
    attempted: int
    recovered: int
    no_body: int
    blocked: int
    failed: int
    already_cached: int
    stale: int = 0
    mixed_versions: bool = False
    versions: dict[str, int] = field(default_factory=dict)


def backfill_bodies(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationUrlStore,
    cache: BodyCache,
    *,
    limit: int = 200,
    pause: float = 2.0,
    start: date | None = None,
    end: date | None = None,
) -> BackfillResult:
    """Retrieve stored publications' bodies into the cache (SPEC-022 §4.4).

    Args:
        source: Configured source whose publications are re-read.
        fetcher: Page fetcher, honouring robots and the caller's rate limit.
        store: Publication reads.
        cache: Body cache to fill.
        limit: Maximum publications to *request* this run. Rows already in the cache do not spend the
            limit, so a second run continues where the first stopped instead of re-reading the same
            oldest rows and caching nothing.
        pause: Seconds to wait between requests, so a backfill is not a burst (SPEC-020 FR-5 is per source,
            and the backfill is the one operation that re-requests old pages in volume).
        start: First publication day to include.
        end: Last publication day to include.

    Returns:
        Counts for the run.

    Notes:
        Only publications with no cached body are requested, and a disallowed URL never is. Bodies are
        write-once: a second backfill over the same corpus costs nothing and cannot change a published
        figure.

        FR-13.4 gates the pass: if any cached body carries a version other than the current one, this returns
        with ``mixed_versions=True`` and writes nothing. A corpus half-read by one extractor and half by
        another is a corpus neither one describes, so the pass refuses rather than produces it.
    """
    import time

    distribution = cache.versions()
    stale = sum(
        count for version, count in distribution.items() if version != str(EXTRACTOR_VERSION)
    )
    if stale:
        return BackfillResult(
            source_id=source.source_id,
            attempted=0,
            recovered=0,
            no_body=0,
            blocked=0,
            failed=0,
            already_cached=0,
            stale=stale,
            mixed_versions=True,
            versions=distribution,
        )

    rows = store.list_publication_urls(source_id=source.source_id, start=start, end=end)
    attempted = 0
    recovered = 0
    no_body = 0
    blocked = 0
    failed = 0
    already_cached = 0
    requested = 0

    for publication, url, _day in rows:
        if attempted >= limit:
            # The cap bounds requests, not rows scanned. Bounding rows (`rows[:limit]`) made every run repeat
            # the same oldest N publications, find them cached and cache nothing, so a corpus larger than the
            # cap could never be finished (measured 2026-12-05, before the first backfill ran).
            break
        body = cache.read(publication)
        if body is not None:
            already_cached += 1
            continue
        attempted += 1
        if not fetcher.allowed(url):
            blocked += 1
            continue
        if requested and pause > 0:
            time.sleep(pause)
        requested += 1
        try:
            page = fetcher.get(url)
        except WebFetchError:
            failed += 1
            continue
        text = extract_body(page)
        if not text:
            no_body += 1
            continue
        if cache.write_once(publication, text):
            recovered += 1
        else:
            already_cached += 1

    return BackfillResult(
        source_id=source.source_id,
        attempted=attempted,
        recovered=recovered,
        no_body=no_body,
        blocked=blocked,
        failed=failed,
        already_cached=already_cached,
        versions=distribution,
    )


@dataclass(frozen=True, slots=True)
class BodyRefetchResult:
    """Outcome of one source's extractor-version re-fetch (SPEC-023 FR-13.2).

    Attributes:
        source_id: Source processed.
        cached: Cached bodies this source has.
        stale: Of those, the ones whose recorded version is not the current one.
        refetched: Bodies replaced with text from the current extractor.
        no_body: Pages the current extractor could not read — the old body is left in place and reported.
        blocked: URLs robots.txt forbade.
        failed: Pages that could not be fetched.
        refused: Bodies a fit has used (a ``publication_topics`` row), which are never replaced (FR-13.3).
        remaining_stale: How many cached bodies are still not at the current version after this run.
        versions: The cache's version distribution after the run, as ``{version: bodies}``.
    """

    source_id: str
    cached: int
    stale: int
    refetched: int
    no_body: int
    blocked: int
    failed: int
    refused: int
    remaining_stale: int
    versions: dict[str, int]


def refetch_bodies(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationUrlStore,
    cache: BodyCache,
    *,
    limit: int = 400,
    pause: float = 2.0,
    logger: logging.Logger | None = None,
) -> BodyRefetchResult:
    """Replace cached bodies whose extractor version is not the current one (SPEC-023 FR-13.2).

    Args:
        source: Configured source whose cached bodies are re-read.
        fetcher: Page fetcher, honouring robots and the caller's rate limit.
        store: Publication reads, including the ``publication_topics`` lookup FR-13.3 needs.
        cache: Body cache to re-fetch into.
        limit: Maximum pages to *request* this run; a body left over is reported and picked up next run.
        pause: Seconds to wait between requests — the 2 s floor of SPEC-020 FR-5.
        logger: Structured logger; None logs nothing.

    Returns:
        Counts for the run, and the cache's version distribution afterwards.

    Notes:
        This is the only path that overwrites a cached body, and it exists for one reason: the teaser rule of
        FR-7 changed the text `extract_body` produces for every outlet, so leaving the 333 bodies cached on
        2026-12-05 in place would give the corpus two extraction rules at once.

        Three things it will not do. It never replaces a body that a fit has used — `publication_topics`
        holding a row for the publication is that evidence, whatever version the body carries. It never writes
        an empty body: a page the current extractor cannot read keeps its old text and is counted as
        `no_body`, which leaves it stale and visible in `remaining_stale`. And it never requests a
        robots-disallowed URL, not even to refresh text already held.
    """
    import time

    fitted = {row[0] for row in store.list_publication_topics()}
    rows: list[tuple[str, str]] = [
        (publication, url)
        for publication, url, _day in store.list_publication_urls(source_id=source.source_id)
    ]
    # Undated publications have no body pass of their own (`list_publication_urls` skips them), so they are
    # added here: a stale body behind an undated row would otherwise keep the whole cache mixed for ever.
    rows.extend(store.undated_publication_urls(source_id=source.source_id))

    cached = 0
    stale = 0
    refetched = 0
    no_body = 0
    blocked = 0
    failed = 0
    refused = 0
    requested = 0

    for publication, url in rows:
        if cache.read(publication) is None:
            continue
        cached += 1
        if cache.is_current(publication):
            continue
        stale += 1
        if requested >= limit:
            continue  # left for the next run; it stays counted as stale
        if publication in fitted:
            refused += 1
            if logger is not None:
                log_event(
                    logger,
                    logging.WARNING,
                    "ingest.body_refetch_refused",
                    source_id=source.source_id,
                    publication_id=publication,
                    reason="publication_topics row (a fit has used this body)",
                )
            continue
        if not fetcher.allowed(url):
            blocked += 1
            continue
        if requested and pause > 0:
            time.sleep(pause)
        requested += 1
        try:
            page = fetcher.get(url)
        except WebFetchError:
            failed += 1
            continue
        text = extract_body(page)
        if not text:
            no_body += 1
            continue
        if cache.replace(publication, text):
            refetched += 1
            if logger is not None:
                log_event(
                    logger,
                    logging.INFO,
                    "ingest.body_refetch",
                    source_id=source.source_id,
                    publication_id=publication,
                    to_version=EXTRACTOR_VERSION,
                )

    return BodyRefetchResult(
        source_id=source.source_id,
        cached=cached,
        stale=stale,
        refetched=refetched,
        no_body=no_body,
        blocked=blocked,
        failed=failed,
        refused=refused,
        remaining_stale=stale - refetched,
        versions=cache.versions(),
    )


def ingest_all(
    sources: Sequence[WebSource],
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    limit: int = 20,
    sitemap: bool = False,
    start: date | None = None,
    end: date | None = None,
    max_pages: int = DEFAULT_MAX_PAGES,
    body_cache: BodyCache | None = None,
) -> tuple[IngestResult, ...]:
    """Ingest every active source.

    Args:
        sources: Sources to process.
        fetcher: Page fetcher.
        store: Publication persistence.
        limit: Maximum publications per source.
        sitemap: Backfill from each source's sitemap.
        start: First day to include, for a windowed sitemap backfill.
        end: Last day to include.
        max_pages: Hard cap on pages fetched per source per run (FR-10).
        body_cache: Cache that keeps each retrieved article's prose (SPEC-022 §4.4).

    Returns:
        One result per source.
    """
    return tuple(
        ingest_source(
            source,
            fetcher,
            store,
            limit=limit,
            sitemap=sitemap,
            start=start,
            end=end,
            max_pages=max_pages,
            body_cache=body_cache,
        )
        for source in sources
    )
