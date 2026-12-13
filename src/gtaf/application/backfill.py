"""SPEC-020 FR-8 backfill вЂ” walk an outlet's discovery mechanism back to the coverage window.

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

import hashlib
import json
import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from gtaf.application.ingest_web import (
    DEFAULT_MAX_PAGES,
    BodyCache,
    Fetcher,
    PublicationStore,
    _cache_body,
    compute_yield,
    is_low_yield,
    store_article,
)
from gtaf.application.politeness import RATE_LIMIT_COOLDOWN
from gtaf.application.robots_gate import RobotsGateResult, run_robots_gate
from gtaf.domain.web import (
    ABSENT_PAGE_HTTP,
    DISCOVERY_SOURCE_ARCHIVE,
    FORMULA_BACKFILL_START_ROW,
    FORMULA_ROW_STEP,
    GPB_FEED_PAGE_SIZE,
    POSTV_BACKFILL_START_ID,
    POSTV_STOP_GRACE,
    HttpBlockedError,
    RateLimitError,
    RequestTimeoutError,
    SiteDownError,
    WebFetchError,
    WebSource,
    canonical_url,
    formula_load_more_url,
    gpb_feed_url,
    imedi_archive_url,
    imedi_article_absent,
    imedi_sitemap_url,
    looks_like_article,
    numbered_article_urls,
    parse_article_date,
    parse_cdx_article_urls,
    parse_formula_cards,
    parse_gpb_feed,
    parse_imedi_cards,
    parse_imedi_stamp,
    parse_sitemap,
    path_is_forbidden,
    postv_article_url,
    publication_id,
    rustavi2_article_url,
    rustavi2_head_id,
    rustavi2_news_url,
    tvpirveli_sitemap_url,
)
from gtaf.infrastructure.logging_setup import log_event

# FR-8 names 2026-10-01 as the coverage window start; it is a constant rather than a magic number in the walk.
DEFAULT_COVERAGE_START = date(2026, 10, 1)

# How many consecutive dated articles older than the window start end a walk (SPEC-023 FR-3). Five keeps one
# back-dated or pinned publication from stopping a walk a day early, without letting a genuinely exhausted
# archive spend hundreds of requests on pages that cannot help.
DEFAULT_GRACE_STOP = 5

# How many requests apart a walk checkpoints its cursor and reports where it is. A 400-request walk at the
# mandatory two-second delay runs for well over ten minutes, and a cursor written only at the end leaves that
# whole window with no evidence that anything is happening (measured 2026-12-06: 15 m 40 s of silence, and a
# killed run restarting from the same page). Twenty-five is about 50 s of work: often enough to see the walk
# move, rare enough that a run writes sixteen cursors instead of four hundred.
PROGRESS_EVERY = 25

# How many consecutive pages or ids may add no publication *and* move the oldest date not at all before a walk
# is declared stalled (SPEC-023 FR-15). Measured 2026-12-06: Imedi answers `/archive?page=N` with the same final
# page for every N past ~205 вЂ” 200 OK, twenty dated cards, nothing empty, nothing erroring вЂ” so a walk that only
# stops on an empty page or an old card read 1,250 pages and reached no further back than it already had. Five
# is shorter than any real stall a day's worth of pages produces (a day of 100+ articles spans five pages of
# new links and keeps resetting the count) and long enough that one repeated page is not mistaken for the end.
NO_PROGRESS_STOP = 5

# Which walk serves which outlet (FR-8's table, extended by SPEC-023 FR-1). GPB's row said "archive pages and
# category sections", which do not paginate; the outlet's own `/akhali-ambebi/` markup declares the
# `witv/posts` feed instead (see ``domain.web.GPB_FEED_PATH``), and that feed is the only mechanism measured to
# reach 2026-10-01.
MECHANISMS = {
    "postv": "postv-id",
    "formula": "formula-load-more",
    "gpb": "gpb-feed",
    "imedi": "imedi-archive-pages",
    "tvpirveli": "tvpirveli-id-walk",
    "rustavi2": "rustavi2-id-walk",
}

# A second mechanism for one outlet (SPEC-023 FR-16). Imedi's archive walk cannot pass page 199, so the outlet also
# has a route over its own `sitemap.xml` that reads each article page for the date and the body. It is never the
# default: an explicit request selects it, so the nightly chain keeps walking the archive and no existing cursor
# changes meaning.
#
# `imedi-archive-list` is route A (SPEC-023 FR-17, D-054): a *saved* Internet-Archive URL list, replayed against the
# live outlet. Also never a default — it is a finite one-off recovery of the ids no native mechanism can reach, and
# running it needs the list file to exist.
EXTRA_MECHANISMS = {"imedi-sitemap-route": "imedi", "imedi-archive-list": "imedi"}

# Where an Imedi sitemap snapshot is kept (SPEC-023 FR-16). Under `data/raw/`, which `.gitignore` excludes: the file
# is 1.6 MB of someone else's XML and the sidecar is the evidence that matters.
IMEDI_SITEMAP_SNAPSHOT_DIR = Path("data/raw/imedi-sitemap")

# Where route A's saved CDX list is kept (SPEC-023 FR-17). Also under `data/raw/`: it is a 730 KB response from
# someone else's index, saved once so the walk never queries that index again, with a sha256 sidecar beside it.
# The name is the fetch's own timestamp (2026-12-09 22:50 local); a walk that wants another saved list says so with
# `--archive-list`, and a machine that lacks this file stops before its first request rather than querying an index.
IMEDI_ARCHIVE_LIST_PATH = Path("data/raw/imedi-cdx/imedi-cdx-2026-12-09T2250Z.txt")

# The id band route A covers, measured 2026-12-09 (SPEC-023 §10.2.3): from the estimated 2026-10-01 ids up to the
# sitemap route's floor. Below it lie articles older than the coverage window; above it the corpus already has rows
# from its own mechanisms. It is a constant here rather than a flag because the walk's job is the hole, and a caller
# widening it by hand is how a recovery walk starts rewriting the corpus.
IMEDI_ARCHIVE_LIST_BAND = (475_600, 480_815)

# FR-17.4: before the first walk, five mid-band ids are replayed and their outcome recorded. The two October articles
# measured in §10.2.1 were both 2026-10-05 ids — the one October day the corpus already covers — so the middle of the
# band is the part that was untested.
ARCHIVE_PROBE_BAND = (477_000, 480_999)
ARCHIVE_PROBE_URLS = 5


# First position of each walk when no cursor exists yet. ``0`` is "not started" for the two id walks: neither
# has a known start id until it has read the site (the sitemap head, or the listing head).
START_POSITIONS = {
    "postv-id": POSTV_BACKFILL_START_ID,
    "formula-load-more": FORMULA_BACKFILL_START_ROW,
    "gpb-feed": 0,
    "imedi-archive-pages": 1,
    "imedi-sitemap-route": 0,
    "imedi-archive-list": 0,
    "tvpirveli-id-walk": 0,
    "rustavi2-id-walk": 0,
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
        stalled_reason: Why the walk stopped making progress, or None (FR-15). A stalled cursor is a measured
            shortfall, not a pause: re-running it reads the same pages and stalls again, so a runner must
            record the gap and move on instead of resuming forever.
        rate_limited_at: When the outlet last answered HTTP 429/503, or None (D-052). The chain rests the outlet
            for ``RATE_LIMIT_COOLDOWN`` from this instant and spends no request on it until the cooldown passes,
            keeping the block out of the walk and letting the chain move to its next step.
        retry_after: Seconds the rate-block response asked us to wait (``Retry-After``), or None when it named
            none вЂ” recorded for the human even though the cooldown is the floor we honour.
        updated_at: ISO timestamp of the last update, for a human reading the file.
    """

    source_id: str
    next_position: int
    requests_total: int = 0
    oldest_date: date | None = None
    complete: bool = False
    stalled_reason: str | None = None
    rate_limited_at: datetime | None = None
    retry_after: int | None = None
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
        stalled_reason=payload.get("stalled_reason"),
        rate_limited_at=_parse_optional_datetime(payload.get("rate_limited_at")),
        retry_after=_parse_optional_int(payload.get("retry_after")),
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
                "stalled_reason": cursor.stalled_reason,
                "rate_limited_at": (
                    cursor.rate_limited_at.isoformat() if cursor.rate_limited_at else None
                ),
                "retry_after": cursor.retry_after,
                "updated_at": cursor.updated_at,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _parse_optional_datetime(value: object) -> datetime | None:
    """Read a stored ISO timestamp back into a naive datetime, or None when absent/unreadable."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo is not None else parsed


def _parse_optional_int(value: object) -> int | None:
    """Read a stored integer back, or None when absent/unreadable."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _now(now: datetime | None) -> datetime:
    """Return the run's clock: the injected ``now`` for tests, else the naive UTC wall clock."""
    return now if now is not None else datetime.now(UTC).replace(tzinfo=None)


def _rate_limit_resume_at(cursor: BackfillCursor) -> datetime | None:
    """Return when a rate-limited cursor may be walked again, or None when it is not resting (D-052)."""
    if cursor.rate_limited_at is None:
        return None
    return cursor.rate_limited_at + RATE_LIMIT_COOLDOWN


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
    # Route A only (FR-17.1): a listed URL whose page is now the absent template. Counted apart from `gaps`, because
    # an archived URL that has since died and a 404 on a synthesized id are different facts about the id space.
    absent_pages: int = 0
    # Route A only (FR-17.4): what the five pre-walk probe ids answered, one line each, recorded as evidence.
    archive_probe: list[str] = field(default_factory=list)
    earliest: date | None = None
    stopped: bool = False

    stopped_reason: str | None = None
    stalled_reason: str | None = None
    rate_limited: bool = False
    rate_limit_status: int | None = None
    retry_after: int | None = None

    def record_stop(self, exc: Exception) -> None:
        """Record that a request ended the walk, and whether it did so by rate-limiting us.

        Every ``except`` branch that ends a walk calls this instead of setting the two stop fields by hand,
        so no exit path can forget to notice a rate block (D-052).

        Args:
            exc: The exception the fetcher raised.

        Notes:
            A :class:`RateLimitError` is a 429/503 вЂ” politeness, not a permission block вЂ” so it arms the
            cooldown and keeps ``Retry-After``. Any other error stops the walk exactly as before; it does not
            arm a cooldown, because a timeout or a dead host is not the outlet asking us to rest.
        """
        self.stopped = True
        self.stopped_reason = str(exc)
        if isinstance(exc, RateLimitError):
            self.rate_limited = True
            self.rate_limit_status = exc.status
            self.retry_after = exc.retry_after


class _ProgressGuard:
    """Decide whether a walk is still learning anything, page after page (SPEC-023 FR-15).

    A descending walk makes progress when a page hands it a publication it did not have, or a day earlier than
    any it has already reached. When neither happens for ``limit`` consecutive pages, the outlet is serving the
    same page again and every further request is wasted вЂ” which is exactly what Imedi does past its last page.

    Attributes:
        best_oldest: Earliest day reached, seeded with the cursor's so a resume cannot claim a day it did not
            see this run.
        seen: Canonical urls this run has already stored; the second sighting of one is not news.
        stagnant: Consecutive pages that added nothing.
        limit: ``stagnant`` at which the walk stops.
    """

    def __init__(self, *, oldest: date | None, limit: int = NO_PROGRESS_STOP) -> None:
        self.best_oldest = oldest
        self.seen: set[str] = set()
        self.stagnant = 0
        self.limit = limit
        self._added = False
        self._moved = False

    def note(self, key: str | None, day: date | None) -> None:
        """Record one publication a page or an id produced.

        Args:
            key: Identity of the publication for the purpose of "new", or None when the corpus already holds it
                (an article whose prose is stored under another url is not something this walk learned).
            day: The publication's day, or None when it carries no reliable one.
        """
        if key is not None and key not in self.seen:
            self.seen.add(key)
            self._added = True
        if day is not None and (self.best_oldest is None or day < self.best_oldest):
            self.best_oldest = day
            self._moved = True

    def settle(self) -> bool:
        """End one page or id and report whether the walk has stalled.

        Returns:
            True when ``limit`` consecutive pages or ids added nothing and moved the oldest date not at all.
        """
        self.stagnant = 0 if (self._added or self._moved) else self.stagnant + 1
        self._added = self._moved = False
        return self.stagnant >= self.limit

    def observe(self, cards: Iterable[tuple[str, date | None]]) -> bool:
        """Record a whole page's publications and settle it.

        Args:
            cards: ``(identity, day or None)`` for each publication the page produced.

        Returns:
            True when the walk has now gone ``limit`` pages without progress and should stop.
        """
        for key, day in cards:
            self.note(key, day)
        return self.settle()

    def step(self, key: str | None, day: date | None) -> bool:
        """Record the one publication an id produced and settle that id.

        Args:
            key: Identity of the publication, or None when the corpus already holds it.
            day: The publication's day, or None.

        Returns:
            True when the walk should stop for lack of progress.
        """
        self.note(key, day)
        return self.settle()

    def reason(self) -> str:
        """Return the one-line cause a caller records and a human reads."""
        reached = self.best_oldest.isoformat() if self.best_oldest else "no dated publication"
        return (
            f"no progress: {self.stagnant} consecutive pages added no new publication and did not move the "
            f"oldest date ({reached})"
        )


@dataclass(frozen=True, slots=True)
class BackfillResult:
    """Outcome of one bounded backfill run.

    Attributes:
        source_id: Source walked.
        mechanism: ``postv-id``, ``formula-load-more`` or ``gpb-feed``.
        requests: Requests spent this run (every GET counts, including a 404).
        fetched: Article pages that answered with content.
        stored: Publications written (new or updated).
        with_text: Articles whose body text was extracted вЂ” a duplicate counts, since its prose is already
            stored under the URL that carried it first (FR-6).
        duplicates: Articles skipped because their body already existed under another URL.
        undated: Articles stored with no reliable date (FR-9).
        gaps: Ids that answered 404/410 вЂ” a hole in the id space, not a stop.
        absent_pages: Listed URLs whose live page is now the outlet's absent-article template (route A, FR-17.1):
            a hole in the recovered set, counted apart from an unreached URL and never stored as an undated row.
        archive_probe: What the five pre-registered probe ids answered before route A's first walk (FR-17.4).
        failed: Pages that failed for another HTTP reason.
        robots_blocked: URLs the robots policy forbade (never requested).
        earliest: Earliest publication date reached this run.
        next_position: Cursor position for the next run.
        complete: True when the walk reached the coverage start.
        stopped: True when a 403/429, timeout or dead host ended the run (FR-10).
        stopped_reason: The block that ended the run.
        stalled_reason: Set when the walk stopped because K consecutive pages added nothing new and moved the
            oldest date not at all (FR-15) вЂ” the outlet cannot be walked further back by this mechanism, which is
            a shortfall to record, not a block to retry.
        robots_changed: True when robots.txt differs from the stored hash (FR-12).
        robots_action: ``halt`` for Formula, ``honour`` for any other outlet.
        robots_unreadable: True when both reads of robots.txt failed (SPEC-024 A1 FR-A1.2), so the walk
            stopped before its first request.
        robots_unreadable_reason: The failure class, when the read was unreadable.
        robots_status: The HTTP status the origin answered, or None.
        robots_attempts: Reads spent on robots.txt this run (1, or 2 after one retry).
        refused_reason: Set when no backfill mechanism exists for the source.
        yield_pct: ``with_text / fetched``, or None when the walk discovered nothing (FR-6).
        low_yield: True when the yield is below ``min_yield_pct``.
        rate_limited_until: When the outlet may be walked again after a 429/503 rate block, or None when it
            was not rate-limited this run (D-052). A caller reads this to rest the outlet and move on.
        retry_after: Seconds the rate-block response asked us to wait, or None (D-052).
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
    absent_pages: int = 0
    archive_probe: tuple[str, ...] = ()
    earliest: date | None = None

    next_position: int = 0
    complete: bool = False
    stopped: bool = False
    stopped_reason: str | None = None
    stalled_reason: str | None = None
    robots_changed: bool = False
    robots_action: str | None = None
    robots_unreadable: bool = False
    robots_unreadable_reason: str | None = None
    robots_status: int | None = None
    robots_attempts: int = 0
    refused_reason: str | None = None
    yield_pct: float | None = None
    low_yield: bool = False
    rate_limited_until: datetime | None = None
    retry_after: int | None = None


@dataclass(frozen=True, slots=True)
class BackfillProgress:
    """Where a walk is while it is still running (SPEC-023 FR-11).

    A run may spend its whole cap, so a caller that only hears from a finished run hears nothing for twenty
    minutes. This is the mid-run report: counts and a position, never an article, a title or a body.

    Attributes:
        source_id: Source being walked.
        requests: Requests spent so far in this run.
        max_requests: The run's cap (FR-6).
        next_position: Cursor position this run would resume from if it stopped now.
        oldest_date: Earliest publication date reached so far, or None.
    """

    source_id: str
    requests: int
    max_requests: int
    next_position: int
    oldest_date: date | None


def backfill_source(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date = DEFAULT_COVERAGE_START,
    max_requests: int = DEFAULT_MAX_PAGES,
    cursor_path: Path,
    now: datetime | None = None,
    body_cache: BodyCache | None = None,
    grace_stop: int = DEFAULT_GRACE_STOP,
    logger: logging.Logger | None = None,
    on_progress: Callable[[BackfillProgress], None] | None = None,
    mechanism: str | None = None,
    snapshot_dir: Path = IMEDI_SITEMAP_SNAPSHOT_DIR,
    list_path: Path | None = None,
    list_band: tuple[int, int] = IMEDI_ARCHIVE_LIST_BAND,
) -> BackfillResult:
    """Walk one source back to ``start`` with a hard cap on requests (FR-8, FR-10; SPEC-023 FR-1, FR-16).

    Args:
        source: Configured source; its ``source_id`` selects the mechanism.
        fetcher: Page fetcher (enforces robots and the request delay).
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        cursor_path: Where the resumable cursor lives.
        now: Fetch timestamp, injectable for tests.
        body_cache: Cache that keeps each walked article's prose (SPEC-023 FR-8); None keeps nothing.
        grace_stop: Consecutive dated articles older than ``start`` that end a walk (SPEC-023 FR-3).
        logger: Structured logger; None logs nothing (the walk still runs).
        on_progress: Called at each checkpoint with the run's position (SPEC-023 FR-11); None reports nothing.
        mechanism: An explicit walk to run instead of the outlet's default (SPEC-023 FR-16). Only a walk that is
            registered for this outlet is accepted, so a typo cannot crawl the wrong site.
        snapshot_dir: Where the Imedi sitemap route keeps its snapshots (FR-16); unused by the other walks.
        list_path: Route A's saved CDX list (FR-17). Required by ``imedi-archive-list``; absent stops the walk
            before its first request, because the whole point of the route is that the list is a saved file.
        list_band: Inclusive ``(lowest_id, highest_id)`` the list is filtered to (FR-17's id band).

    Returns:
        Counts and status for the run.

    Notes:
        A source with no measured mechanism is refused before any request, so a typo cannot start a crawl of the
        wrong outlet. A Formula robots.txt change halts the walk and asks George (FR-12); another outlet's change
        is honoured and logged.

        Imedi's archive walk requests **cards only** (SPEC-023 A2), so it discovers publications without reading a
        body: its ``fetched`` count stays 0, and therefore its yield is None. Recording 0 % there would read as
        "this outlet has no text", which is not what happened вЂ” the bodies arrive through the shared body pass.
        Its second route (FR-16) does read the article page, so it does produce text.

        Only the four SPEC-023 walks checkpoint mid-run: they are the ones still in flight, and the ones that
        spend a cap over more than ten minutes. The three SPEC-020 walks are complete and persist their cursor
        when the run ends, which is all FR-6 asks of them.
    """
    resolved = _resolve_mechanism(source.source_id, mechanism)
    if resolved is None:
        if logger is not None:
            log_event(
                logger,
                logging.WARNING,
                "ingest.refused",
                source_id=source.source_id,
                reason="no backfill mechanism",
            )
        return BackfillResult(
            source_id=source.source_id,
            refused_reason=(
                "no backfill mechanism"
                if mechanism is None
                else f"no such backfill mechanism for this source ({mechanism})"
            ),
        )
    mechanism = resolved

    gate = _robots_gate(source, fetcher, store, logger=logger)
    if gate.skipped:
        # FR-A1.2: both reads failed. The walk stops before its first request and the last readable hash
        # stands; this is recorded as unreadable, never as a rule change (FR-A1.3).
        return BackfillResult(
            source_id=source.source_id,
            mechanism=mechanism,
            robots_unreadable=True,
            robots_unreadable_reason=gate.outcome.failure,
            robots_status=gate.outcome.status,
            robots_attempts=gate.attempts,
        )
    robots_changed = gate.changed
    robots_action = gate.action
    if robots_action == "halt":
        return BackfillResult(
            source_id=source.source_id,
            mechanism=mechanism,
            robots_changed=robots_changed,
            robots_action="halt",
        )

    default_position = START_POSITIONS[mechanism]
    # A second route for one outlet keeps its own cursor (FR-16.5): the archive cursor records a page number and
    # the sitemap cursor an article id, so sharing one file would resume each walk in the other's position space.
    cursor_key = cursor_name(source.source_id, mechanism)
    cursor = load_cursor(cursor_path, source_id=cursor_key, default_position=default_position)
    if cursor.complete:
        return BackfillResult(
            source_id=source.source_id,
            mechanism=mechanism,
            next_position=cursor.next_position,
            complete=True,
            robots_changed=robots_changed,
            robots_action=robots_action,
        )

    # D-052: a rate block rests the outlet for the whole chain session and a cooldown beyond it. A run made
    # inside that window spends no request and reports when the outlet may resume, so the chain records the
    # pause and moves to its next step instead of retrying the wall.
    resume_at = _rate_limit_resume_at(cursor)
    if resume_at is not None and _now(now) < resume_at:
        if logger is not None:
            log_event(
                logger,
                logging.WARNING,
                "ingest.rate_limited_deferred",
                source_id=source.source_id,
                resume_after=resume_at.isoformat(),
                retry_after=cursor.retry_after,
            )
        return BackfillResult(
            source_id=source.source_id,
            mechanism=mechanism,
            next_position=cursor.next_position,
            robots_changed=robots_changed,
            robots_action=robots_action,
            rate_limited_until=resume_at,
            retry_after=cursor.retry_after,
        )

    moment = _now(now)
    counters = _Counters()

    def checkpoint(next_position: int) -> None:
        """Persist the cursor and report the run's position at a safe boundary (FR-6, SPEC-023 FR-11).

        Called once per page or id and acts on every ``PROGRESS_EVERY``-th request. ``next_position`` is the
        page or id the walk is *about* to read, and every earlier item is already stored, so the position never
        claims work that was not done. FR-6 asks for the cursor after every run; writing it mid-run as well is
        what caps what a kill costs at a handful of requests instead of the whole run.
        """
        if counters.requests == 0 or counters.requests % PROGRESS_EVERY != 0:
            return
        reported_oldest = cursor.oldest_date
        if counters.earliest is not None and (
            reported_oldest is None or counters.earliest < reported_oldest
        ):
            reported_oldest = counters.earliest
        save_cursor(
            cursor_path,
            BackfillCursor(
                source_id=cursor_key,
                next_position=next_position,
                requests_total=cursor.requests_total + counters.requests,
                oldest_date=reported_oldest,
                complete=False,
                updated_at=moment.isoformat(),
            ),
        )
        if on_progress is not None:
            on_progress(
                BackfillProgress(
                    source_id=source.source_id,
                    requests=counters.requests,
                    max_requests=max_requests,
                    next_position=next_position,
                    oldest_date=reported_oldest,
                )
            )

    if mechanism == "imedi-archive-list":
        # Route A (FR-17): a saved URL list, replayed against the live outlet. It needs no progress guard -- the
        # list is finite and every entry is a distinct article -- but it does need the list itself.
        next_position, complete = _walk_imedi_archive_list(
            source,
            fetcher,
            store,
            start=start,
            max_requests=max_requests,
            position=cursor.next_position,
            moment=moment,
            counters=counters,
            body_cache=body_cache,
            grace_stop=grace_stop,
            checkpoint=checkpoint,
            list_path=list_path,
            list_band=list_band,
            probe_first=cursor.requests_total == 0 and cursor.next_position == 0,
        )
    elif mechanism == "imedi-sitemap-route":
        # FR-16: the sitemap route reads an article page per id, so it also needs the snapshot directory.
        guard = _ProgressGuard(oldest=cursor.oldest_date)
        next_position, complete = _walk_imedi_sitemap(
            source,
            fetcher,
            store,
            start=start,
            max_requests=max_requests,
            position=cursor.next_position,
            moment=moment,
            counters=counters,
            body_cache=body_cache,
            grace_stop=grace_stop,
            logger=logger,
            checkpoint=checkpoint,
            guard=guard,
            snapshot_dir=snapshot_dir,
        )
    elif mechanism in ("imedi-archive-pages", "tvpirveli-id-walk", "rustavi2-id-walk"):
        new_walk = {
            "imedi-archive-pages": _walk_imedi,
            "tvpirveli-id-walk": _walk_tvpirveli,
            "rustavi2-id-walk": _walk_rustavi2,
        }[mechanism]
        # FR-15: these walks descend through a page or an id space the outlet controls, and can be served the same
        # page again for as long as the cap allows. The guard is seeded with the cursor's oldest day so a resume
        # cannot mistake the repeat for progress it made this run.
        guard = _ProgressGuard(oldest=cursor.oldest_date)
        next_position, complete = new_walk(
            source,
            fetcher,
            store,
            start=start,
            max_requests=max_requests,
            position=cursor.next_position,
            moment=moment,
            counters=counters,
            body_cache=body_cache,
            grace_stop=grace_stop,
            logger=logger,
            checkpoint=checkpoint,
            guard=guard,
        )
    else:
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
    # D-052: a 429/503 this run arms the cooldown; a clean run clears any earlier marker so a rested outlet is
    # walked normally next time. The marker is the block's instant, which the resume guard measures the cooldown
    # from, so the pause survives across processes — the chain reads it instead of the exception, which is gone.
    rate_limited_at = moment if counters.rate_limited else None
    rate_limited_until = (
        rate_limited_at + RATE_LIMIT_COOLDOWN if rate_limited_at is not None else None
    )
    updated = BackfillCursor(
        source_id=cursor_key,
        next_position=next_position,
        requests_total=cursor.requests_total + counters.requests,
        oldest_date=oldest,
        complete=complete,
        stalled_reason=counters.stalled_reason,
        rate_limited_at=rate_limited_at,
        retry_after=counters.retry_after if counters.rate_limited else None,
        updated_at=moment.isoformat(),
    )
    save_cursor(cursor_path, updated)
    # FR-6: the walk is an ingest path, so it records its own yield. The denominator is what the walk
    # discovered and read (``fetched``): an id answering 404 is a hole in the id space, not a publication, and
    # a robots-blocked or failed request leaves existence unknown вЂ” neither can enter a discovered count.
    yield_pct = compute_yield(counters.fetched, counters.with_text)
    store.record_source_run(source_id=source.source_id, coverage_from=oldest, yield_pct=yield_pct)
    if logger is not None:
        # FR-11: the walk path emitted nothing before this, so a run's only trace was the coverage report.
        # Never a body, never a title: counts, a position and a date.
        log_event(
            logger,
            logging.INFO,
            "ingest.source",
            source_id=source.source_id,
            mechanism=mechanism,
            requests=counters.requests,
            discovered=counters.fetched,
            stored=counters.stored,
            stored_with_text=counters.with_text,
            yield_pct=None if yield_pct is None else round(yield_pct, 1),
            robots_status="changed" if robots_changed else "unchanged",
            coverage_from=oldest.isoformat() if oldest else None,
        )
        if counters.stopped:
            log_event(
                logger,
                logging.WARNING,
                "ingest.source_stopped",
                source_id=source.source_id,
                reason=counters.stopped_reason,
            )
        if counters.rate_limited:
            # D-052: the outlet asked us to rest. Reported apart from a generic stop so a reader can see the
            # cooldown and the Retry-After, not just "stopped".
            log_event(
                logger,
                logging.WARNING,
                "ingest.source_rate_limited",
                source_id=source.source_id,
                status=counters.rate_limit_status,
                retry_after=counters.retry_after,
                resume_after=rate_limited_until.isoformat() if rate_limited_until else None,
            )
        if counters.stalled_reason is not None:
            # FR-15: not a block вЂ” the outlet answered every request and simply had nothing older to give.
            log_event(
                logger,
                logging.WARNING,
                "ingest.source_stalled",
                source_id=source.source_id,
                reason=counters.stalled_reason,
                next_position=next_position,
                coverage_from=oldest.isoformat() if oldest else None,
            )
        if (
            not complete
            and not counters.stopped
            and counters.stalled_reason is None
            and counters.requests >= max_requests
        ):
            log_event(
                logger,
                logging.INFO,
                "ingest.walk_paused",
                source_id=source.source_id,
                next_position=next_position,
                requests=counters.requests,
            )
        if not complete and oldest is not None and oldest > start:
            log_event(
                logger,
                logging.WARNING,
                "ingest.coverage_gap",
                source_id=source.source_id,
                coverage_from=oldest.isoformat(),
                wanted_from=start.isoformat(),
            )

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
        absent_pages=counters.absent_pages,
        archive_probe=tuple(counters.archive_probe),
        earliest=counters.earliest,
        next_position=next_position,
        complete=complete,
        stopped=counters.stopped,
        stopped_reason=counters.stopped_reason,
        stalled_reason=counters.stalled_reason,
        robots_changed=robots_changed,
        robots_action=robots_action,
        yield_pct=yield_pct,
        low_yield=is_low_yield(yield_pct),
        rate_limited_until=rate_limited_until,
        retry_after=counters.retry_after if counters.rate_limited else None,
    )


def _resolve_mechanism(source_id: str, requested: str | None) -> str | None:
    """Return the walk to run for a source, or None when the request names no walk this source has.

    Args:
        source_id: Configured source key.
        requested: An explicitly requested mechanism, or None for the outlet's default.

    Returns:
        The mechanism name, or None when it does not belong to this source.

    Notes:
        Two questions are separate: which outlet (``source_id``) and which of its measured mechanisms. Imedi has
        two (SPEC-023 FR-16) and only one of them is the default, so an explicit request is checked against both
        tables вЂ” a request for another outlet's walk must refuse before a single request is made.
    """
    default = MECHANISMS.get(source_id)
    if requested is None:
        return default
    if requested == default or EXTRA_MECHANISMS.get(requested) == source_id:
        return requested
    return None


def cursor_name(source_id: str, mechanism: str | None = None) -> str:
    """Return the name of the cursor a run uses (SPEC-023 FR-16.5).

    Args:
        source_id: Configured source key.
        mechanism: Explicitly requested mechanism, or None for the outlet's default.

    Returns:
        The source id for a default walk, or the mechanism's own name for a second route.

    Notes:
        The cursor's ``source_id`` field is what stops a copied file resuming a walk in the wrong position space,
        and the two Imedi routes count in different spaces вЂ” a page number against an article id. Naming the
        second route's file after the mechanism keeps one rule for both the walk and the caller that opens the
        file: ``data/backfill/imedi.json`` and ``data/backfill/imedi-sitemap-route.json``.
    """
    resolved = _resolve_mechanism(source_id, mechanism)
    if resolved is None or resolved == MECHANISMS.get(source_id):
        return source_id
    return resolved


def save_sitemap_snapshot(
    directory: Path,
    xml: str,
    *,
    fetched_at: datetime,
    details: dict[str, object] | None = None,
) -> tuple[Path, bool]:
    """Write a sitemap snapshot once, keyed by its sha256 (SPEC-023 FR-16).

    Args:
        directory: Snapshot directory; created when missing.
        xml: Sitemap body as fetched.
        fetched_at: When it was fetched, recorded in the sidecar.
        details: Counts and ranges parsed from the body, written beside it.

    Returns:
        ``(path, written)`` where ``path`` is the saved XML and ``written`` is False when identical bytes were
        already stored.

    Notes:
        The sitemap rolls daily, so each run's snapshot is evidence of what was reachable that day вЂ” but the file
        is 1.6 MB, and re-running a route on an unchanged sitemap must not fill the disk with copies of it. The
        sidecar is the part a reader uses: fetch time, byte count, sha256, url count and id range.
    """
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(xml.encode("utf-8")).hexdigest()
    for sidecar in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("sha256") == digest and sidecar.with_suffix(".xml").exists():
            return sidecar.with_suffix(".xml"), False
    stem = f"imedi-sitemap-{fetched_at.strftime('%Y-%m-%dT%H%MZ')}"
    path = directory / f"{stem}.xml"
    # `newline=""` keeps the file byte-identical to what was fetched: the default translation turns every `\n`
    # into `\r\n` on Windows, which grew one measured snapshot by 30,081 bytes and would make "the bytes we saved"
    # a statement about this machine's line endings rather than about the sitemap.
    path.write_text(xml, encoding="utf-8", newline="")
    payload = {
        "fetched_at_utc": fetched_at.isoformat(),
        "sha256": digest,
        "bytes": len(xml.encode("utf-8")),
        "url_entries": xml.count("<url>"),
        **(details or {}),
    }
    (directory / f"{stem}.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path, True


def _robots_gate(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    logger: logging.Logger | None = None,
) -> RobotsGateResult:
    """Re-read robots.txt through the one shared gate (SPEC-020 FR-3/FR-12, SPEC-024 A1).

    Args:
        source: Configured source.
        fetcher: Page fetcher.
        store: Publication persistence.
        logger: Structured logger; None logs nothing.

    Returns:
        The gate's decision: a typed outcome, the attempts spent, the action and whether the walk must stop.

    Notes:
        The recording rules live in :func:`~gtaf.application.robots_gate.run_robots_gate`, not here: the
        hash is written only from a body, and a Formula change is never written (writing a hash the walk then
        refused to follow would erase the evidence that George has to be asked).
    """
    return run_robots_gate(source, fetcher, store, logger=logger, event_prefix="ingest")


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
        counts against the request cap and advances the cursor вЂ” it never ends the walk. The walk ends after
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
            counters.record_stop(exc)
            return current, False
        except (RequestTimeoutError, SiteDownError) as exc:
            counters.record_stop(exc)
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
            counters.record_stop(exc)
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
            # text was retrieved and counts in the yield numerator вЂ” otherwise a resumed walk that re-reads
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
            counters.record_stop(exc)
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
                counters.record_stop(exc)
                return row, False
            except WebFetchError as exc:
                counters.requests += 1
                if exc.status in ABSENT_PAGE_HTTP:
                    # A card that 404s is a deleted article: the block still tells us where we are in time.
                    counters.gaps += 1
                    continue
                counters.failed += 1
                counters.record_stop(exc)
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
        than ``start`` вЂ” the feed is newest first, so every later offset is older still.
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
            counters.record_stop(exc)
            return offset, False
        except WebFetchError as exc:
            counters.requests += 1
            counters.failed += 1
            counters.record_stop(exc)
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
                counters.record_stop(exc)
                return offset, False
            except WebFetchError as exc:
                counters.requests += 1
                if exc.status in ABSENT_PAGE_HTTP:
                    # An item the feed still lists but the site no longer serves: a deleted article.
                    counters.gaps += 1
                    continue
                counters.failed += 1
                counters.record_stop(exc)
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


def _permitted(fetcher: Fetcher, url: str) -> bool:
    """Return True when a walk may request a URL (SPEC-023 FR-5).

    Args:
        fetcher: Page fetcher carrying the site's robots policy.
        url: URL about to be requested.

    Returns:
        True when robots.txt allows it and it does not match a rule the project honours without being named
        in it (Rustavi 2's ``*/date/*``, A1).
    """
    return fetcher.allowed(url) and not path_is_forbidden(url)


def _report_progress(checkpoint: Callable[[int], None] | None, position: int) -> None:
    """Tell the caller where the walk is, when it asked to be told (SPEC-023 FR-11).

    Args:
        checkpoint: The caller's checkpoint, or None when it wants no reports.
        position: Page or id the walk is about to read.
    """
    if checkpoint is not None:
        checkpoint(position)


def _walk_imedi(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
    body_cache: BodyCache | None = None,
    grace_stop: int = DEFAULT_GRACE_STOP,
    logger: logging.Logger | None = None,
    checkpoint: Callable[[int], None] | None = None,
    guard: _ProgressGuard | None = None,
) -> tuple[int, bool]:
    """Walk Imedi's ``/archive?page=N`` cards downwards (SPEC-023 FR-1, A2).

    Args:
        source: Configured Imedi source.
        fetcher: Page fetcher.
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: First archive page to read.
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.
        body_cache: Unused вЂ” a card-only walk reads no article page, so it has no body to cache (A2).
        grace_stop: Consecutive dated cards older than ``start`` that end the walk.
        logger: Unused here; the caller logs the run's outcome.
        checkpoint: Called with the next page to read at every page boundary.
        guard: Stops the walk when the archive stops giving it anything new (FR-15). The site answers a page
            number past its last one with the last page itself, so without this the walk spends its whole cap
            re-reading one page.

    Returns:
        ``(next_page, complete)``.

    Notes:
        Cards only: the page carries twenty dated cards and the article pages carry no machine-readable date at
        all, so the card stamp is both the discovery and the date. Article pages are not requested, which is
        what keeps this walk at в‰€ 695 requests instead of в‰€ 13,900 (A2).
    """
    del body_cache, logger  # a card-only walk has no article page to read
    page_number = max(position, 1)
    consecutive_old = 0
    complete = False

    while counters.requests < max_requests:
        # The page about to be read is the position a kill would resume from; every earlier page is stored.
        _report_progress(checkpoint, page_number)
        url = imedi_archive_url(source.base_url, page_number)
        if not _permitted(fetcher, url):
            counters.robots_blocked += 1
            counters.stopped, counters.stopped_reason = True, f"robots.txt disallows {url}"
            return page_number, False
        try:
            fragment = fetcher.get(url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
            counters.record_stop(exc)
            return page_number, False
        except WebFetchError as exc:
            counters.requests += 1
            if exc.status in ABSENT_PAGE_HTTP:
                # Past the last page: the archive has been walked to its end.
                complete = True
                break
            counters.failed += 1
            counters.record_stop(exc)
            return page_number, False
        counters.requests += 1

        cards = parse_imedi_cards(
            fragment, base_url=source.base_url, link_pattern=source.link_pattern
        )
        if not cards:
            # An empty page is the end of the archive, not a block.
            complete = True
            break

        produced: list[tuple[str, date | None]] = []
        for card in cards:
            if not _permitted(fetcher, card.url):
                counters.robots_blocked += 1
                continue
            canonical = canonical_url(card.url)
            counters.stored += store.upsert_publication(
                (
                    publication_id(source.source_id, canonical),
                    source.source_id,
                    canonical,
                    card.title,
                    card.published_at,
                    card.programme,
                    "",
                    None,
                    0,
                    moment,
                )
            )
            produced.append(
                (canonical, None if card.published_at is None else card.published_at.date())
            )
            if card.published_at is None:
                counters.undated += 1
                continue
            day = card.published_at.date()
            if counters.earliest is None or day < counters.earliest:
                counters.earliest = day
            if day < start:
                consecutive_old += 1
                if consecutive_old >= grace_stop:
                    complete = True
                    break
            else:
                consecutive_old = 0
        if complete:
            break
        if guard is not None and guard.observe(produced):
            # FR-15: the page held nothing this walk had not already stored, and no day earlier than the one it
            # had already reached вЂ” the archive is not descending any more.
            counters.stalled_reason = guard.reason()
            break
        page_number += 1

    return page_number, complete


def _walk_imedi_sitemap(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
    body_cache: BodyCache | None = None,
    grace_stop: int = DEFAULT_GRACE_STOP,
    logger: logging.Logger | None = None,
    checkpoint: Callable[[int], None] | None = None,
    guard: _ProgressGuard | None = None,
    snapshot_dir: Path = IMEDI_SITEMAP_SNAPSHOT_DIR,
) -> tuple[int, bool]:
    """Walk Imedi's sitemap ids downwards, dating each article from its own page (SPEC-023 FR-16).

    Args:
        source: Configured Imedi source.
        fetcher: Page fetcher.
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: Next article id to walk (``0`` = not started, read the head from the sitemap).
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.
        body_cache: Cache that keeps each article's prose (FR-8).
        grace_stop: Consecutive dated articles older than ``start`` that end the walk.
        logger: Unused here; the caller logs the run's outcome.
        checkpoint: Called with the next id to read at every id boundary.
        guard: Stops the walk when ids stop producing publications this corpus did not already hold (FR-15).
        snapshot_dir: Where the run's sitemap snapshot is kept (FR-16).

    Returns:
        ``(next_id, complete)``.

    Notes:
        The archive walk is spent -- it cannot pass page 199 (SPEC-023 section 10) -- while the sitemap still lists 5,000
        articles back to 2026-10-05. This route walks those ids, one request each, and takes the date from the
        article page's own stamp (FR-16.1); ``lastmod`` is a modification stamp and is never used.

        An id Imedi no longer serves answers 200 with its "news not found" template, so the status tells the walk
        nothing: only the page's content does. Such an id is a hole in the id space (FR-16.2), counted as a gap and
        never stored вЂ” the same treatment the other two id walks give a 404.

        The request also *is* the body (FR-16.3), so this is the first Imedi route that stores dated rows and their
        prose, and therefore the first whose yield is a real number rather than None.
    """
    del logger  # the caller logs the run's outcome
    sitemap_url = imedi_sitemap_url(source.base_url)
    if not _permitted(fetcher, sitemap_url):
        counters.robots_blocked += 1
        counters.stopped, counters.stopped_reason = True, f"robots.txt disallows {sitemap_url}"
        return position, False
    try:
        sitemap = fetcher.get(sitemap_url, timeout=60)
    except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
        counters.record_stop(exc)
        return position, False
    except WebFetchError as exc:
        counters.requests += 1
        counters.failed += 1
        counters.record_stop(exc)
        return position, False
    counters.requests += 1

    # `/ge/` is the sitemap's own article path prefix (measured: all 5,000 article urls), so it does not come from
    # the source's listing pattern вЂ” the two are different mechanisms and one changing must not silently filter the
    # other. `looks_like_article` then drops the section roots that carry no numeric id.
    pairs = numbered_article_urls(parse_sitemap(sitemap, base_url=source.base_url, pattern=r"/ge/"))
    pairs = tuple((identifier, url) for identifier, url in pairs if looks_like_article(url))
    if not pairs:
        counters.stopped, counters.stopped_reason = True, "the sitemap listed no article URLs"
        return position, False

    identifiers = [identifier for identifier, _url in pairs]
    save_sitemap_snapshot(
        snapshot_dir,
        sitemap,
        fetched_at=moment,
        details={
            "source": sitemap_url,
            "article_urls": len(pairs),
            "article_ids": len(pairs),
            "id_min": min(identifiers),
            "id_max": max(identifiers),
        },
    )

    current = position if position > 0 else pairs[0][0]
    consecutive_old = 0
    complete = False
    paused = False

    for identifier, url in pairs:
        if identifier > current:
            continue  # walked by an earlier run
        if counters.requests >= max_requests:
            paused = True
            break
        # The id about to be read is the position a kill would resume from; every higher id is stored.
        _report_progress(checkpoint, identifier)
        if not _permitted(fetcher, url):
            counters.robots_blocked += 1
            current = identifier - 1
            continue
        try:
            page = fetcher.get(url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
            counters.record_stop(exc)
            return current, False
        except WebFetchError as exc:
            counters.requests += 1
            if exc.status in ABSENT_PAGE_HTTP:
                counters.gaps += 1
                current = identifier - 1
                continue
            counters.failed += 1
            counters.record_stop(exc)
            return current, False
        counters.requests += 1
        counters.fetched += 1
        current = identifier - 1

        published = parse_imedi_stamp(page)
        if published is None and imedi_article_absent(page):
            # FR-16.2: a 200 that is not an article. Nothing is stored and the guard is not touched: this is the id
            # space's hole, not a page that failed to move the walk.
            counters.gaps += 1
            continue

        outcome = store_article(
            source, url=url, title="", page=page, published_at=published, moment=moment, store=store
        )
        if outcome.duplicate:
            counters.duplicates += 1
            counters.with_text += (
                1  # its prose is already stored under the URL that carried it first
            )
        else:
            counters.stored += outcome.stored
            if outcome.with_text:
                counters.with_text += 1
            _cache_body(body_cache, publication_id(source.source_id, canonical_url(url)), page)

        if guard is not None and guard.step(
            None if outcome.duplicate else canonical_url(url),
            None if outcome.published_at is None else outcome.published_at.date(),
        ):
            counters.stalled_reason = guard.reason()
            return current, False

        if outcome.published_at is None:
            if not outcome.duplicate:
                counters.undated += 1
            continue
        day = outcome.published_at.date()
        if counters.earliest is None or day < counters.earliest:
            counters.earliest = day
        if day < start:
            consecutive_old += 1
            if consecutive_old >= grace_stop:
                complete = True
                break
        else:
            consecutive_old = 0

    if not complete and not paused:
        # Every id the sitemap lists has been read: the snapshot is walked out, which FR-2 records as the earliest
        # date actually reached rather than as a shortfall.
        complete = True
    return current, complete


def _walk_tvpirveli(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
    body_cache: BodyCache | None = None,
    grace_stop: int = DEFAULT_GRACE_STOP,
    logger: logging.Logger | None = None,
    checkpoint: Callable[[int], None] | None = None,
    guard: _ProgressGuard | None = None,
) -> tuple[int, bool]:
    """Walk TV Pirveli's sitemap ids downwards, dating each article from its own page (SPEC-023 FR-1).

    Args:
        source: Configured TV Pirveli source.
        fetcher: Page fetcher.
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: Next id to walk (``0`` = not started, read the head from the sitemap).
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.
        body_cache: Cache that keeps each article's prose (FR-8).
        grace_stop: Consecutive dated articles older than ``start`` that end the walk.
        logger: Unused here; the caller logs the run's outcome.
        checkpoint: Called with the next id to read at every id boundary.
        guard: Stops the walk when ids stop producing publications this corpus did not already hold (FR-15).

    Returns:
        ``(next_id, complete)``.

    Notes:
        The sitemap is read first, once per run, because it is the only place the (id, slug) pairs exist and
        because a bare id answers 200 with *some* page: a wrong slug would be stored as a real publication. Its
        ``lastmod`` is worthless (one value for all 13,708 URLs, measured 2026-12-05), so every date comes from
        the article page вЂ” which is also its body for FR-8.

        A nonexistent id answers with a page rather than a 404, so the walk cannot use the status to decide
        anything; only the date and the grace rule can end it.
    """
    del logger  # the caller logs the run's outcome
    sitemap_url = tvpirveli_sitemap_url(source.base_url)
    if not _permitted(fetcher, sitemap_url):
        counters.robots_blocked += 1
        counters.stopped, counters.stopped_reason = True, f"robots.txt disallows {sitemap_url}"
        return position, False
    try:
        sitemap = fetcher.get(sitemap_url, timeout=60)
    except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
        counters.record_stop(exc)
        return position, False
    except WebFetchError as exc:
        counters.requests += 1
        counters.failed += 1
        counters.record_stop(exc)
        return position, False
    counters.requests += 1

    pairs = numbered_article_urls(parse_sitemap(sitemap, base_url=source.base_url, pattern=r"/ka/"))
    pairs = tuple((identifier, url) for identifier, url in pairs if looks_like_article(url))
    if not pairs:
        counters.stopped, counters.stopped_reason = True, "the sitemap listed no article URLs"
        return position, False

    current = position if position > 0 else pairs[0][0]
    consecutive_old = 0
    complete = False
    paused = False

    for identifier, url in pairs:
        if identifier > current:
            continue  # walked by an earlier run
        if counters.requests >= max_requests:
            paused = True
            break
        # The id about to be read is the position a kill would resume from; every higher id is stored.
        _report_progress(checkpoint, identifier)
        if not _permitted(fetcher, url):
            counters.robots_blocked += 1
            current = identifier - 1
            continue
        try:
            page = fetcher.get(url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
            counters.record_stop(exc)
            return current, False
        except WebFetchError as exc:
            counters.requests += 1
            if exc.status in ABSENT_PAGE_HTTP:
                counters.gaps += 1
                current = identifier - 1
                continue
            counters.failed += 1
            counters.record_stop(exc)
            return current, False
        counters.requests += 1
        counters.fetched += 1
        current = identifier - 1

        outcome = store_article(
            source, url=url, title="", page=page, published_at=None, moment=moment, store=store
        )
        if outcome.duplicate:
            counters.duplicates += 1
            counters.with_text += (
                1  # its prose is already stored under the URL that carried it first
            )
        else:
            counters.stored += outcome.stored
            if outcome.with_text:
                counters.with_text += 1
            _cache_body(body_cache, publication_id(source.source_id, canonical_url(url)), page)

        if guard is not None and guard.step(
            None if outcome.duplicate else canonical_url(url),
            None if outcome.published_at is None else outcome.published_at.date(),
        ):
            # FR-15: id after id carrying prose this corpus already holds, and no day earlier than the one
            # already reached. The ids are not leading anywhere new.
            counters.stalled_reason = guard.reason()
            return current, False

        if outcome.published_at is None:
            # No reliable date says nothing about where this id sits in time, so it neither resets nor
            # extends the run of older articles (FR-4).
            if not outcome.duplicate:
                counters.undated += 1
            continue
        day = outcome.published_at.date()
        if counters.earliest is None or day < counters.earliest:
            counters.earliest = day
        if day < start:
            consecutive_old += 1
            if consecutive_old >= grace_stop:
                complete = True
                break
        else:
            consecutive_old = 0

    if not complete and not paused:
        # Every id the sitemap lists has been read: the archive is exhausted, which FR-2 records as the
        # earliest date actually reached rather than as success.
        complete = True
    return current, complete


def _walk_rustavi2(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
    body_cache: BodyCache | None = None,
    grace_stop: int = DEFAULT_GRACE_STOP,
    logger: logging.Logger | None = None,
    checkpoint: Callable[[int], None] | None = None,
    guard: _ProgressGuard | None = None,
) -> tuple[int, bool]:
    """Walk Rustavi 2's ``/ka/news/<id>`` space downwards (SPEC-023 FR-1).

    Args:
        source: Configured Rustavi 2 source.
        fetcher: Page fetcher.
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: Next article id to read (``0`` = not started, read the head from the listing).
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.
        body_cache: Cache that keeps each article's prose (FR-8).
        grace_stop: Consecutive dated articles older than ``start`` that end the walk.
        logger: Unused here; the caller logs the run's outcome.
        checkpoint: Called with the next id to read at every id boundary.
        guard: Stops the walk when ids stop producing publications this corpus did not already hold (FR-15).

    Returns:
        ``(next_id, complete)``.

    Notes:
        The request *is* the article: ``/ka/news/<id>`` answers 200 with the full page and its JSON-LD date, so
        one request both discovers and reads a publication. Ids are dense but not contiguous (52 items across 60
        ids on 2026-12-05), so a 404 is a hole that costs one request and never ends the walk.

        The head id is read from the listing rather than assumed, because the id space moves ~105-121 ids a
        day and a stale constant would either skip publications or spend thousands of requests on nothing.
    """
    del logger  # the caller logs the run's outcome
    current = position

    if current <= 0:
        listing_url = rustavi2_news_url(source.base_url)
        if not _permitted(fetcher, listing_url):
            counters.robots_blocked += 1
            counters.stopped, counters.stopped_reason = True, f"robots.txt disallows {listing_url}"
            return position, False
        try:
            listing = fetcher.get(listing_url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
            counters.record_stop(exc)
            return position, False
        except WebFetchError as exc:
            counters.requests += 1
            counters.failed += 1
            counters.record_stop(exc)
            return position, False
        counters.requests += 1
        head = rustavi2_head_id(listing)
        if head is None:
            counters.stopped, counters.stopped_reason = True, "the listing carried no article links"
            return position, False
        current = head

    consecutive_old = 0
    complete = False

    while current > 0 and counters.requests < max_requests:
        # The id about to be read is the position a kill would resume from; every higher id is stored.
        _report_progress(checkpoint, current)
        url = rustavi2_article_url(source.base_url, current)
        if not _permitted(fetcher, url):
            counters.robots_blocked += 1
            current -= 1
            continue
        try:
            page = fetcher.get(url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
            counters.record_stop(exc)
            return current, False
        except WebFetchError as exc:
            counters.requests += 1
            if exc.status in ABSENT_PAGE_HTTP:
                counters.gaps += 1
                current -= 1
                continue
            counters.failed += 1
            counters.record_stop(exc)
            return current, False
        counters.requests += 1
        counters.fetched += 1
        current -= 1

        outcome = store_article(
            source, url=url, title="", page=page, published_at=None, moment=moment, store=store
        )
        if outcome.duplicate:
            counters.duplicates += 1
            counters.with_text += 1
        else:
            counters.stored += outcome.stored
            if outcome.with_text:
                counters.with_text += 1
            _cache_body(body_cache, publication_id(source.source_id, canonical_url(url)), page)

        if guard is not None and guard.step(
            None if outcome.duplicate else canonical_url(url),
            None if outcome.published_at is None else outcome.published_at.date(),
        ):
            # FR-15: id after id carrying prose this corpus already holds, and no day earlier than the one
            # already reached. The ids are not leading anywhere new.
            counters.stalled_reason = guard.reason()
            return current, False

        if outcome.published_at is None:
            if not outcome.duplicate:
                counters.undated += 1
            continue
        day = outcome.published_at.date()
        if counters.earliest is None or day < counters.earliest:
            counters.earliest = day
        if day < start:
            consecutive_old += 1
            if consecutive_old >= grace_stop:
                complete = True
                break
        else:
            consecutive_old = 0

    if current <= 0:
        # Ids are exhausted: there is nothing older to ask for.
        complete = True
    return current, complete


def save_archive_list(
    directory: Path,
    text: str,
    *,
    saved_at: datetime,
    details: dict[str, object] | None = None,
) -> tuple[Path, bool]:
    """Write route A's saved CDX list once, keyed by its sha256 (SPEC-023 FR-17).

    Args:
        directory: Directory for the list and its sidecar; created when missing.
        text: The CDX response body exactly as it was received.
        saved_at: When it was saved, recorded in the sidecar.
        details: Counts and ranges derived from the body, written beside it.

    Returns:
        ``(path, written)``, where ``written`` is False when identical bytes were already stored.

    Notes:
        FR-17 makes the list a **saved file**: the walk reads it, and never queries the archive's index again. That
        is both a politeness rule and a reproducibility one вЂ” an index answer is a moving target, and a walk whose
        input changes under it cannot be resumed or audited. The sidecar is the part a reader uses: when it was
        saved, its digest, its byte count and the id range it covers.
    """
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    for sidecar in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("sha256") == digest and sidecar.with_suffix(".txt").exists():
            return sidecar.with_suffix(".txt"), False
    stem = f"imedi-cdx-{saved_at.strftime('%Y-%m-%dT%H%MZ')}"
    path = directory / f"{stem}.txt"
    # `newline=""` keeps the file byte-identical to what was received: the default translation turns every `\n`
    # into `\r\n` on Windows, which would make "the bytes we saved" a statement about this machine.
    path.write_text(text, encoding="utf-8", newline="")
    payload = {
        "saved_at_utc": saved_at.isoformat(),
        "sha256": digest,
        "bytes": len(text.encode("utf-8")),
        "lines": text.count("\n"),
        **(details or {}),
    }
    (directory / f"{stem}.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path, True


def _probe_archive_ids(
    pairs: Sequence[tuple[int, str]],
    *,
    band: tuple[int, int] = ARCHIVE_PROBE_BAND,
    count: int = ARCHIVE_PROBE_URLS,
) -> tuple[tuple[int, str], ...]:
    """Return the ids FR-17.4's pre-walk probe replays, spread across the band.

    Args:
        pairs: The saved list's ``(id, url)`` pairs, newest first.
        band: Inclusive id band the probe draws from.
        count: How many ids to replay.

    Returns:
        Up to ``count`` pairs, evenly spaced through the band's ids, oldest last.

    Notes:
        Evenly spaced rather than the first five: the two October articles already measured are 2026-10-05 ids, so
        "the first five in the list" would test the one part of the hole whose behaviour is known. The spacing is
        computed from the list, so the same list always probes the same ids.
    """
    inside = [pair for pair in pairs if band[0] <= pair[0] <= band[1]]
    if not inside or count <= 0:
        return ()
    if count == 1:
        return (inside[len(inside) // 2],)
    last = len(inside) - 1
    picks = sorted({round(index * last / (count - 1)) for index in range(count)})
    return tuple(inside[index] for index in picks)


def _walk_imedi_archive_list(
    source: WebSource,
    fetcher: Fetcher,
    store: PublicationStore,
    *,
    start: date,
    max_requests: int,
    position: int,
    moment: datetime,
    counters: _Counters,
    body_cache: BodyCache | None = None,
    grace_stop: int = DEFAULT_GRACE_STOP,
    checkpoint: Callable[[int], None] | None = None,
    list_path: Path | None = IMEDI_ARCHIVE_LIST_PATH,
    list_band: tuple[int, int] = IMEDI_ARCHIVE_LIST_BAND,
    probe_first: bool = False,
) -> tuple[int, bool]:
    """Replay a saved Internet-Archive URL list against the live outlet (SPEC-023 FR-17, D-054).

    Args:
        source: Configured Imedi source.
        fetcher: Page fetcher (robots and the request delay are its job).
        store: Publication persistence.
        start: Earliest day the walk must reach.
        max_requests: Requests this run may spend.
        position: Index in the filtered list of the next URL to read (``0`` = not started).
        moment: Fetch timestamp written on stored rows.
        counters: Per-run counters, updated in place.
        body_cache: Cache that keeps each article's prose.
        grace_stop: Consecutive dated articles older than ``start`` that end the walk.
        checkpoint: Called with the next index at every list boundary.
        list_path: The saved list; absent means the walk cannot start.
        list_band: Inclusive id band the list is filtered to.
        probe_first: True on the first run of this cursor вЂ” replay FR-17.4's five probe ids before walking.

    Returns:
        ``(next_index, complete)``.

    Notes:
        The archive supplies the **list**, never the text: every request goes to the live outlet, through the same
        article-page read the sitemap route uses, so the date is the page's own stamp (FR-17.2) and the absent
        template is a hole rather than an undated row (FR-17.1). `web.archive.org` is never requested.

        A row stored here carries ``discovery_source = 'archive'``, which is what keeps it out of the pilot's
        denominators (FR-17.3, D-053). It is recorded, never inferred: a native walk that later re-fetches the same
        URL does not relabel it.

        The probe is a measurement, not a store: it reads five pages, records what each answered, and stores
        nothing, so a probe that finds dead pages cannot leave rows behind as the price of finding out.
    """
    if list_path is None or not list_path.exists():
        counters.stopped = True
        counters.stopped_reason = (
            f"no saved CDX list at {list_path} (FR-17 needs a file, not a query)"
        )
        return position, False
    text = list_path.read_text(encoding="utf-8")
    pairs = parse_cdx_article_urls(text, lowest_id=list_band[0], highest_id=list_band[1])
    if not pairs:
        counters.stopped = True
        counters.stopped_reason = (
            f"the saved list lists no article ids in {list_band[0]}..{list_band[1]}"
        )
        return position, False

    if probe_first:
        counters.archive_probe.extend(_replay_archive_probe(fetcher, counters, pairs))
        if counters.stopped:
            return position, False

    consecutive_old = 0
    complete = False
    paused = False
    index = max(0, position)

    while index < len(pairs):
        if counters.requests >= max_requests:
            paused = True
            break
        _identifier, url = pairs[index]
        # The index about to be read is what a kill would resume from; everything before it is already stored.
        _report_progress(checkpoint, index)
        if not _permitted(fetcher, url):
            counters.robots_blocked += 1
            index += 1
            continue
        try:
            page = fetcher.get(url)
        except (HttpBlockedError, RequestTimeoutError, SiteDownError) as exc:
            counters.record_stop(exc)
            return index, False
        except WebFetchError as exc:
            counters.requests += 1
            if exc.status in ABSENT_PAGE_HTTP:
                counters.gaps += 1
                index += 1
                continue
            counters.failed += 1
            counters.record_stop(exc)
            return index, False
        counters.requests += 1
        counters.fetched += 1
        index += 1

        published = parse_imedi_stamp(page)
        if published is None and imedi_article_absent(page):
            # FR-17.1: the listed page is now the absent template. A hole in the recovered set, never a row.
            counters.absent_pages += 1
            continue

        outcome = store_article(
            source,
            url=url,
            title="",
            page=page,
            published_at=published,
            moment=moment,
            store=store,
            discovery_source=DISCOVERY_SOURCE_ARCHIVE,
        )
        if outcome.duplicate:
            counters.duplicates += 1
            counters.with_text += (
                1  # its prose is already stored under the URL that carried it first
            )
            continue
        counters.stored += outcome.stored
        if outcome.with_text:
            counters.with_text += 1
        _cache_body(body_cache, publication_id(source.source_id, canonical_url(url)), page)

        if outcome.published_at is None:
            counters.undated += 1
            continue
        day = outcome.published_at.date()
        if counters.earliest is None or day < counters.earliest:
            counters.earliest = day
        if day < start:
            consecutive_old += 1
            if consecutive_old >= grace_stop:
                complete = True
                break
        else:
            consecutive_old = 0

    if not complete and not paused:
        # Every listed URL has been read: the saved list is walked out, and that is completeness for this route.
        complete = True
    return index, complete


def _replay_archive_probe(
    fetcher: Fetcher,
    counters: _Counters,
    pairs: Sequence[tuple[int, str]],
) -> tuple[str, ...]:
    """Read FR-17.4's probe ids and describe what each answered (never stores anything).

    Args:
        fetcher: Page fetcher.
        counters: Per-run counters, updated in place.
        pairs: The saved list's pairs.

    Returns:
        One line per probed id, e.g. ``"480123: dated 2026-10-12"``.

    Notes:
        A probe answer that is a *block* (403/429) stops the run exactly as it would mid-walk: the outlet asked us
        to stop, and spending the other four requests against a host that just said no is the behaviour D-052 exists
        to prevent. A timeout or an unreachable host is recorded and the next id is tried, because the probe's job is
        to learn whether the band is still served, and one dead request does not answer that.
    """
    lines: list[str] = []
    for identifier, url in _probe_archive_ids(pairs):
        if not _permitted(fetcher, url):
            counters.robots_blocked += 1
            lines.append(f"{identifier}: robots-blocked")
            continue
        try:
            page = fetcher.get(url)
        except HttpBlockedError as exc:
            # RateLimitError is a subclass, so a 429/503 lands here too and `record_stop` arms the cooldown.
            counters.requests += 1
            counters.record_stop(exc)
            lines.append(f"{identifier}: HTTP {exc.status}")
            return tuple(lines)
        except (RequestTimeoutError, SiteDownError) as exc:
            counters.requests += 1
            counters.failed += 1
            state = "timeout" if isinstance(exc, RequestTimeoutError) else "unreachable"
            lines.append(f"{identifier}: {state}")
            continue
        except WebFetchError as exc:
            counters.requests += 1
            counters.failed += 1
            lines.append(f"{identifier}: HTTP {exc.status}")
            continue
        counters.requests += 1
        counters.fetched += 1
        published = parse_imedi_stamp(page)
        if published is not None:
            lines.append(f"{identifier}: dated {published.date().isoformat()}")
        elif imedi_article_absent(page):
            lines.append(f"{identifier}: absent template (hole)")
        else:
            lines.append(f"{identifier}: served, no stamp (not the absent template)")
    return tuple(lines)
