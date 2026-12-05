"""SPEC-020 FR-8 backfill — walk an outlet's discovery mechanism back to the coverage window.

No outlet exposes a paginated archive that reaches 2026-10-01 (measured 2026-12-04), so each needs its own walk:

* **POSTV** is WordPress with ``?p=<id>`` article URLs. The id space is walked downwards one id at a time
  because the ids are dense and the only honest way to skip one is to know it holds no article.
* **Formula** exposes "load more" as ``index.php?module=news_category&category=all&row=<N>``, returning twelve
  listing cards per call; the article pages then supply the dates.
* **GPB** declares an offset-paginated JSON feed in its own ``/akhali-ambebi/`` markup
  (``wp-json/witv/posts``); twelve items per call, each carrying its publication timestamp.

Every walk is **resumable** (a cursor file records the next position), **bounded** (a hard cap on requests per
run, FR-10) and **polite** (the fetcher enforces a delay of at least two seconds and answers robots.txt before
every request, FR-5). An HTTP 403/429 ends the run for that outlet and is reported, never retried by another
route.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from gtaf.application.ingest_web import (
    DEFAULT_MAX_PAGES,
    Fetcher,
    PublicationStore,
    compute_yield,
    is_low_yield,
    store_article,
)
from gtaf.domain.web import (
    ABSENT_PAGE_HTTP,
    FORMULA_BACKFILL_START_ROW,
    FORMULA_ROW_STEP,
    GPB_FEED_PAGE_SIZE,
    POSTV_BACKFILL_START_ID,
    POSTV_STOP_GRACE,
    ROBOTS_ABSENT_HASH,
    HttpBlockedError,
    RequestTimeoutError,
    SiteDownError,
    WebFetchError,
    WebSource,
    formula_load_more_url,
    gpb_feed_url,
    parse_article_date,
    parse_formula_cards,
    parse_gpb_feed,
    postv_article_url,
    robots_content_hash,
)

# FR-8 names 2026-10-01 as the coverage window start; it is a constant rather than a magic number in the walk.
DEFAULT_COVERAGE_START = date(2026, 10, 1)

# Which walk serves which outlet (FR-8's table). GPB's row said "archive pages and category sections", which do
# not paginate; the outlet's own `/akhali-ambebi/` markup declares the `witv/posts` feed instead (see
# ``domain.web.GPB_FEED_PATH``), and that feed is the only mechanism measured to reach 2026-10-01.
MECHANISMS = {
    "postv": "postv-id",
    "formula": "formula-load-more",
    "gpb": "gpb-feed",
}

# First position of each walk when no cursor exists yet.
START_POSITIONS = {
    "postv-id": POSTV_BACKFILL_START_ID,
    "formula-load-more": FORMULA_BACKFILL_START_ROW,
    "gpb-feed": 0,
}


@dataclass(frozen=True, slots=True)
class BackfillCursor:
    """Where a source's backfill walk stopped, so the next run resumes rather than restarts.

    Attributes:
        source_id: Source the cursor belongs to.
        next_position: Next POSTV post id, next Formula row offset, or next GPB feed offset.
        requests_total: Requests this source has spent across every run of the walk.
        oldest_date: Earliest article date the walk has reached, or None.
        complete: True once the walk reached the window start (or the end of the archive).
        updated_at: ISO timestamp of the last update, for a human reading the file.
    """

    source_id: str
    next_position: int
    requests_total: int = 0
    oldest_date: date | None = None
    complete: bool = False
    updated_at: str | None = None


def cursor_file(directory: Path, source_id: str) -> Path:
    """Return the cursor file path for a source.

    Args:
        directory: Directory holding backfill cursors.
        source_id: Source key.

    Returns:
        ``<directory>/<source_id>.json``.
    """
    return directory / f"{source_id}.json"


def load_cursor(path: Path, *, source_id: str, default_position: int) -> BackfillCursor:
    """Read a source's cursor, or start a fresh one.

    Args:
        path: Cursor file.
        source_id: Source key the cursor must belong to.
        default_position: Position to start from when no cursor exists.

    Returns:
        The stored cursor, or a fresh one at ``default_position``.

    Notes:
        A cursor for a different source is ignored rather than trusted: a copied file must not make the walk
        resume in the wrong id space.
    """
    if not path.exists():
        return BackfillCursor(source_id=source_id, next_position=default_position)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return BackfillCursor(source_id=source_id, next_position=default_position)
    if payload.get("source_id") != source_id:
        return BackfillCursor(source_id=source_id, next_position=default_position)
    oldest = payload.get("oldest_date")
    return BackfillCursor(
        source_id=source_id,
        next_position=int(payload["next_position"]),
        requests_total=int(payload.get("requests_total", 0)),
        oldest_date=date.fromisoformat(oldest) if oldest else None,
        complete=bool(payload.get("complete", False)),
        updated_at=payload.get("updated_at"),
    )


def save_cursor(path: Path, cursor: BackfillCursor) -> None:
    """Write a cursor so the next run resumes where this one stopped.

    Args:
        path: Cursor file; its parent directory is created when missing.
        cursor: Cursor to persist.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "source_id": cursor.source_id,
                "next_position": cursor.next_position,
                "requests_total": cursor.requests_total,
                "oldest_date": cursor.oldest_date.isoformat() if cursor.oldest_date else None,
                "complete": cursor.complete,
                "updated_at": cursor.updated_at,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


@dataclass
class _Counters:
    """Mutable per-run counters.

    A mutable holder keeps the two walks readable: every branch increments one field instead of rebuilding a
    result object.
    """

    requests: int = 0
    fetched: int = 0
    stored: int = 0
    with_text: int = 0
    duplicates: int = 0
    undated: int = 0
    gaps: int = 0
    failed: int = 0
    robots_blocked: int = 0
    earliest: date | None = None
    stopped: bool = False
    stopped_reason: str | None = None


@dataclass(frozen=True, slots=True)
class BackfillResult:
    """Outcome of one bounded backfill run.

    Attributes:
        source_id: Source walked.
        mechanism: ``postv-id``, ``formula-load-more`` or ``gpb-feed``.
        requests: Requests spent this run (every GET counts, including a 404).
        fetched: Article pages that answered with content.
        stored: Publications written (new or updated).
        with_text: Articles whose body text was extracted — a duplicate counts, since its prose is already
            stored under the URL that carried it first (FR-6).
        duplicates: Articles skipped because their body already existed under another URL.
        undated: Articles stored with no reliable date (FR-9).
        gaps: Ids that answered 404/410 — a hole in the id space, not a stop.
        failed: Pages that failed for another HTTP reason.
        robots_blocked: URLs the robots policy forbade (never requested).
        earliest: Earliest publication date reached this run.
        next_position: Cursor position for the next run.
        complete: True when the walk reached the coverage start.
        stopped: True when a 403/429, timeout or dead host ended the run (FR-10).
        stopped_reason: The block that ended the run.
        robots_changed: True when robots.txt differs from the stored hash (FR-12).
        robots_action: ``halt`` for Formula, ``honour`` for any other outlet.
        refused_reason: Set when no backfill mechanism exists for the source.
        yield_pct: ``with_text / fetched``, or None when the walk discovered nothing (FR-6).
        low_yield: True when the yield is below ``min_yield_pct``.
    """

    source_id: str
    mechanism: str | None = None
    requests: int = 0
    fetched: int = 0
    stored: int = 0
    with_text: int = 0
    duplicates: int = 0
    undated: int = 0
    gaps: int = 0
    failed: int = 0
    robots_blocked: int = 0
    earliest: date | None = None
    next_position: int = 0
    complete: bool = False
    stopped: bool = False
    stopped_reason: str | None = None
    robots_changed: bool = False
    robots_action: str | None = None
    refused_reason: str | None = None
    yield_pct: float | None = None
    low_yield: bool = False


def backfill_source(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date = DEFAULT_COVERAGE_START,
    max_requests: int = DEFAULT_MAX_PAGES,
    cursor_path: Path,
    now: datetime | None = None,
) -> BackfillResult:
    """Walk one source back to ``start`` with a hard cap on requests (FR-8, FR-10).

    Args:
        source: Configured source; its ``source_id`` selects the mechanism.
        fetcher: Page fetcher (enforces robots and the request delay).
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        cursor_path: Where the resumable cursor lives.
        now: Fetch timestamp, injectable for tests.

    Returns:
        Counts and status for the run.

    Notes:
        A source with no measured mechanism is refused before any request, so a typo cannot start a crawl of the
        wrong outlet. A Formula robots.txt change halts the walk and asks George (FR-12); another outlet's change
        is honoured and logged.
    """
    mechanism = MECHANISMS.get(source.source_id)
    if mechanism is None:
        return BackfillResult(source_id=source.source_id, refused_reason="no backfill mechanism")

    robots_changed, robots_action = _robots_gate(source, fetcher, store)
    if robots_action == "halt":
        return BackfillResult(
            source_id=source.source_id,
            mechanism=mechanism,
            robots_changed=robots_changed,
            robots_action="halt",
        )

    default_position = START_POSITIONS[mechanism]
    cursor = load_cursor(cursor_path, source_id=source.source_id, default_position=default_position)
    if cursor.complete:
        return BackfillResult(
            source_id=source.source_id,
            mechanism=mechanism,
            next_position=cursor.next_position,
            complete=True,
            robots_changed=robots_changed,
            robots_action=robots_action,
        )

    moment = now or datetime.now(UTC).replace(tzinfo=None)
    counters = _Counters()
    walk = {
        "postv-id": _walk_postv,
        "formula-load-more": _walk_formula,
        "gpb-feed": _walk_gpb,
    }[mechanism]
    next_position, complete = walk(
        source,
        fetcher,
        store,
        start=start,
        max_requests=max_requests,
        position=cursor.next_position,
        moment=moment,
        counters=counters,
    )

    oldest = cursor.oldest_date
    if counters.earliest is not None and (oldest is None or counters.earliest < oldest):
        oldest = counters.earliest
    updated = BackfillCursor(
        source_id=source.source_id,
        next_position=next_position,
        requests_total=cursor.requests_total + counters.requests,
        oldest_date=oldest,
        complete=complete,
        updated_at=moment.isoformat(),
    )
    save_cursor(cursor_path, updated)
    # FR-6: the walk is an ingest path, so it records its own yield. The denominator is what the walk
    # discovered and read (``fetched``): an id answering 404 is a hole in the id space, not a publication, and
    # a robots-blocked or failed request leaves existence unknown — neither can enter a discovered count.
    yield_pct = compute_yield(counters.fetched, counters.with_text)
    store.record_source_run(source_id=source.source_id, coverage_from=oldest, yield_pct=yield_pct)

    return BackfillResult(
        source_id=source.source_id,
        mechanism=mechanism,
        requests=counters.requests,
        fetched=counters.fetched,
        stored=counters.stored,
        with_text=counters.with_text,
        duplicates=counters.duplicates,
        undated=counters.undated,
        gaps=counters.gaps,
        failed=counters.failed,
        robots_blocked=counters.robots_blocked,
        earliest=counters.earliest,
        next_position=next_position,
        complete=complete,
        stopped=counters.stopped,
        stopped_reason=counters.stopped_reason,
        robots_changed=robots_changed,
        robots_action=robots_action,
        yield_pct=yield_pct,
        low_yield=is_low_yield(yield_pct),
    )


def _robots_gate(
    source: WebSource, fetcher: Fetcher, store: PublicationStore
) -> tuple[bool, str | None]:
    """Re-read robots.txt and compare it with the stored hash (FR-3, FR-12).

    Args:
        source: Configured source.
        fetcher: Page fetcher.
        store: Publication persistence.

    Returns:
        ``(changed, action)`` where ``action`` is ``halt`` (Formula, ask George) or ``honour``.

    Notes:
        The hash is recorded only when the walk may proceed: writing a Formula hash the walk then refused to
        follow would erase the evidence that George has to be asked.
    """
    try:
        raw = fetcher.robots_text(source.listing_url or source.base_url)
    except WebFetchError:
        raw = None
    current = robots_content_hash(raw) if raw is not None else ROBOTS_ABSENT_HASH
    if source.robots_hash is None or source.robots_hash == current:
        store.record_source_run(source_id=source.source_id, robots_hash=current)
        return False, None
    action = "halt" if source.source_id == "formula" else "honour"
    if action == "honour":
        store.record_source_run(source_id=source.source_id, robots_hash=current)
    return True, action


def _walk_postv(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
) -> tuple[int, bool]:
    """Walk POSTV's ``?p=<id>`` space downwards.

    Args:
        source: Configured POSTV source.
        fetcher: Page fetcher.
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: First post id to try.
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.

    Returns:
        ``(next_position, complete)``.

    Notes:
        A 404 is a hole in the id space (measured 2026-12-04: `?p=25500` is empty while `?p=25200` is not), so it
        counts against the request cap and advances the cursor — it never ends the walk. The walk ends after
        ``POSTV_STOP_GRACE`` consecutive dated articles older than ``start``, so a single back-dated publication
        cannot stop it early.
    """
    consecutive_old = 0
    complete = False
    current = position

    while current > 0 and counters.requests < max_requests:
        url = postv_article_url(source.base_url, current)
        if not fetcher.allowed(url):
            counters.robots_blocked += 1
            current -= 1
            continue
        try:
            page = fetcher.get(url)
        except HttpBlockedError as exc:
            counters.stopped, counters.stopped_reason = True, str(exc)
            return current, False
        except (RequestTimeoutError, SiteDownError) as exc:
            counters.stopped, counters.stopped_reason = True, str(exc)
            return current, False
        except WebFetchError as exc:
            counters.requests += 1
            if exc.status in ABSENT_PAGE_HTTP:
                # A 404/410 is the expected hole in this id space; the id is spent and the walk goes on.
                counters.gaps += 1
                current -= 1
                continue
            # Any other status says nothing about whether the id holds an article, so the run stops on it and the
            # cursor stays over that id: stepping past it would drop a publication and report success.
            counters.failed += 1
            counters.stopped, counters.stopped_reason = True, str(exc)
            return current, False

        counters.requests += 1
        counters.fetched += 1
        current -= 1

        outcome = store_article(
            source,
            url=url,
            title="",
            page=page,
            published_at=None,
            moment=moment,
            store=store,
        )
        if outcome.duplicate:
            # A republished article is not a new publication and is not undated either: it has a date, the walk
            # just did not create a row for it. Its prose is stored under the URL that carried it first, so the
            # text was retrieved and counts in the yield numerator — otherwise a resumed walk that re-reads
            # ids it already stored would report a yield of 0 % for an outlet that lost nothing (FR-6).
            counters.duplicates += 1
            counters.with_text += 1
        else:
            counters.stored += outcome.stored
            if outcome.with_text:
                counters.with_text += 1

        published = outcome.published_at
        if published is None:
            # No reliable date is a real answer, not a failure (FR-9). It says nothing about the id's position in
            # time, so it neither resets nor extends the run of older articles.
            if not outcome.duplicate:
                counters.undated += 1
            continue
        day = published.date()
        if counters.earliest is None or day < counters.earliest:
            counters.earliest = day
        if day < start:
            consecutive_old += 1
            if consecutive_old >= POSTV_STOP_GRACE:
                complete = True
                break
        else:
            consecutive_old = 0

    return current, complete


def _walk_formula(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
) -> tuple[int, bool]:
    """Walk Formula's ``load more`` rows downwards.

    Args:
        source: Configured Formula source.
        fetcher: Page fetcher.
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: First row offset to read.
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.

    Returns:
        ``(next_position, complete)``.

    Notes:
        The cursor advances by one whole block only. A run that runs out of budget inside a block leaves the
        cursor at that block, so the next run re-reads it and the canonical-URL upsert makes the repeat harmless.
        A block whose *newest* article is older than ``start`` ends the walk: the listing is ordered newest
        first, so every later row is older still.
    """
    row = position
    complete = False

    while counters.requests < max_requests:
        block_url = formula_load_more_url(source.base_url, row)
        if not fetcher.allowed(block_url):
            counters.robots_blocked += 1
            counters.stopped, counters.stopped_reason = True, f"robots.txt disallows {block_url}"
            return row, False
        try:
            fragment = fetcher.get(block_url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError, WebFetchError) as exc:
            counters.stopped, counters.stopped_reason = True, str(exc)
            return row, False
        counters.requests += 1

        cards = [card for card in parse_formula_cards(fragment, base_url=source.base_url)]
        if not cards:
            # The listing returned no cards: the whole archive has been walked.
            complete = True
            break

        newest_in_block: date | None = None
        budget_exhausted = False
        for card in cards:
            if counters.requests >= max_requests:
                budget_exhausted = True
                break
            if not fetcher.allowed(card.url):
                counters.robots_blocked += 1
                continue
            try:
                page = fetcher.get(card.url)
            except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
                counters.stopped, counters.stopped_reason = True, str(exc)
                return row, False
            except WebFetchError as exc:
                counters.requests += 1
                if exc.status in ABSENT_PAGE_HTTP:
                    # A card that 404s is a deleted article: the block still tells us where we are in time.
                    counters.gaps += 1
                    continue
                counters.failed += 1
                counters.stopped, counters.stopped_reason = True, str(exc)
                return row, False
            counters.requests += 1
            counters.fetched += 1

            outcome = store_article(
                source,
                url=card.url,
                title=card.title,
                page=page,
                published_at=None,
                moment=moment,
                store=store,
            )
            if outcome.duplicate:
                counters.duplicates += 1
                counters.with_text += 1  # its prose is already stored under the first URL (FR-6)
            else:
                counters.stored += outcome.stored
                if outcome.with_text:
                    counters.with_text += 1

            published = outcome.published_at
            if published is None:
                if not outcome.duplicate:
                    counters.undated += 1
                continue
            day = published.date()
            if counters.earliest is None or day < counters.earliest:
                counters.earliest = day
            if newest_in_block is None or day > newest_in_block:
                newest_in_block = day

        if budget_exhausted:
            # Stop on a block boundary: this block is re-read next run rather than half-counted as advanced.
            break

        row += FORMULA_ROW_STEP
        if newest_in_block is not None and newest_in_block < start:
            complete = True
            break

    return row, complete


def _walk_gpb(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
) -> tuple[int, bool]:
    """Walk GPB's own news feed by offset.

    Args:
        source: Configured GPB source.
        fetcher: Page fetcher.
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: First feed offset to read.
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.

    Returns:
        ``(next_position, complete)``.

    Notes:
        The feed pages by offset and ignores a larger ``per_page`` (12 items per call, measured 2026-12-04), so
        the position is an item offset, not a page number, and a resumed run lands on the same twelve articles.

        Each item already carries the publication timestamp, but FR-9 gives the article page's own meta tag
        priority; the feed timestamp is the fallback when the page has none, which keeps a page without a date
        from being counted as undated. The walk ends at a block boundary when the block's *newest* item is older
        than ``start`` — the feed is newest first, so every later offset is older still.
    """
    offset = position
    complete = False

    while counters.requests < max_requests:
        feed_url = gpb_feed_url(source.base_url, offset)
        if not fetcher.allowed(feed_url):
            counters.robots_blocked += 1
            counters.stopped, counters.stopped_reason = True, f"robots.txt disallows {feed_url}"
            return offset, False
        try:
            body = fetcher.get(feed_url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
            counters.stopped, counters.stopped_reason = True, str(exc)
            return offset, False
        except WebFetchError as exc:
            counters.requests += 1
            counters.failed += 1
            counters.stopped, counters.stopped_reason = True, str(exc)
            return offset, False
        counters.requests += 1

        cards = parse_gpb_feed(body)
        if not cards:
            # An empty page is the end of the feed: nothing older is published on this route.
            complete = True
            break

        newest_in_block: date | None = None
        budget_exhausted = False
        for card in cards:
            if counters.requests >= max_requests:
                budget_exhausted = True
                break
            if not fetcher.allowed(card.url):
                counters.robots_blocked += 1
                continue
            try:
                page = fetcher.get(card.url)
            except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
                counters.stopped, counters.stopped_reason = True, str(exc)
                return offset, False
            except WebFetchError as exc:
                counters.requests += 1
                if exc.status in ABSENT_PAGE_HTTP:
                    # An item the feed still lists but the site no longer serves: a deleted article.
                    counters.gaps += 1
                    continue
                counters.failed += 1
                counters.stopped, counters.stopped_reason = True, str(exc)
                return offset, False
            counters.requests += 1
            counters.fetched += 1

            published = parse_article_date(page) or card.published_at
            outcome = store_article(
                source,
                url=card.url,
                title=card.title,
                page=page,
                published_at=published,
                moment=moment,
                store=store,
            )
            if outcome.duplicate:
                counters.duplicates += 1
                counters.with_text += 1  # its prose is already stored under the first URL (FR-6)
            else:
                counters.stored += outcome.stored
                if outcome.with_text:
                    counters.with_text += 1

            if outcome.published_at is None:
                if not outcome.duplicate:
                    counters.undated += 1
                continue
            day = outcome.published_at.date()
            if counters.earliest is None or day < counters.earliest:
                counters.earliest = day
            if newest_in_block is None or day > newest_in_block:
                newest_in_block = day

        if budget_exhausted:
            # Stop on a block boundary: this block is re-read next run rather than half-counted as advanced.
            break

        offset += GPB_FEED_PAGE_SIZE
        if newest_in_block is not None and newest_in_block < start:
            complete = True
            break

    return offset, complete
