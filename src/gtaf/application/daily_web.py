"""Daily web collection: the six outlets, once a day, with bodies and a written record (SPEC-024).

Three things separate this from ``gtaf ingest-web`` by hand, and all three exist because a *schedule*
makes them matter:

1. the bodies are cached as each article is stored (FR-1), so what the run discovers is fittable
   without a second pass — for Imedi this means following each card to its article page once (FR-9);
2. a database held by another writer is a normal outcome, not an error (FR-2): the run logs
   ``collect.skipped_locked`` and exits 0, because the next day's run is the retry;
3. the days between an outlet's newest stored publication and yesterday are chased (FR-3) — by the
   listing where it reaches, by the outlet's own walk where it does not — and a day that cannot be
   reached is reported as a shortfall rather than assumed away.

The whole run shares one request budget (FR-4): ``800``, derived from the pilot window's busiest day
(677 publications on 2026-11-11) plus listing pages, robots and headroom. The budget is a guard against
a runaway crawl, never a target, and a run that spends it logs ``collect.paused`` and leaves the
remainder to the next run.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from gtaf.application.backfill import BackfillResult, backfill_source, cursor_file, cursor_name
from gtaf.application.ingest_web import BodyCache, Fetcher, IngestResult, ingest_source
from gtaf.application.robots_gate import RobotsState, read_robots_once
from gtaf.domain.invariants import local_date_of
from gtaf.domain.web import ROBOTS_UNREADABLE, RobotsRead, WebSource
from gtaf.infrastructure.logging_setup import log_event

DEFAULT_MAX_REQUESTS_PER_RUN = 800
"""FR-4's cap: 677 publications (the pilot window's busiest day) + ~30 listing pages + 6 robots + headroom."""

BUSIEST_MEASURED_DAY = 677
"""Six-outlet publications on 2026-11-11, the busiest day of the pilot window (COVERAGE-REPORT-PILOT.md)."""

DAILY_LISTING_LIMIT = 100
"""Items read from one outlet's listing per run; no listing page measured here carries more than 52."""

MIN_DAILY_DELAY = 2.0
"""SPEC-020 FR-5's floor. A schedule is never a reason to hurry an outlet (SPEC-024 §2)."""

DAILY_CURSOR_DIR = Path("data/backfill/daily")
"""Cursors for the catch-up walks; separate from SPEC-023's because those are complete and must stay so."""

OUTCOME_OK = "ok"
OUTCOME_BLOCKED = "blocked"
OUTCOME_REFUSED = "refused"
OUTCOME_ERROR = "error"
OUTCOME_PAUSED = "paused"
OUTCOME_NOT_RUN = "not_run"
OUTCOME_ROBOTS_UNREADABLE = "robots_unreadable"
"""SPEC-024 A1 FR-A1.3: the outlet was skipped because its robots.txt could not be read twice."""


class RequestBudgetExhausted(RuntimeError):
    """Raised when a request would exceed the run's cap (FR-4).

    Deliberately not a :class:`~gtaf.domain.web.WebFetchError`: the ingest treats a fetch error as one
    failed page and carries on, and a spent budget must end the run instead.
    """


@dataclass(slots=True)
class RequestBudget:
    """One request counter shared by every outlet in a run (FR-4).

    Attributes:
        limit: Requests the run may spend.
        spent: Requests spent so far.
    """

    limit: int = DEFAULT_MAX_REQUESTS_PER_RUN
    spent: int = 0

    @property
    def remaining(self) -> int:
        """Return how many requests are left."""
        return max(self.limit - self.spent, 0)

    @property
    def exhausted(self) -> bool:
        """Return True when the run has spent its whole cap."""
        return self.spent >= self.limit

    def spend(self) -> None:
        """Count one request, or refuse it.

        Raises:
            RequestBudgetExhausted: When the cap is already spent.
        """
        if self.spent >= self.limit:
            raise RequestBudgetExhausted(f"request budget of {self.limit} spent")
        self.spent += 1


class BudgetedFetcher:
    """A fetcher that charges every network request to the run's shared budget (FR-4).

    Args:
        fetcher: The real fetcher (robots policy and delay live there).
        budget: Counter shared by all outlets in the run.

    Notes:
        ``allowed`` is not charged: it answers from the robots document already fetched for that origin,
        and counting it would spend an outlet's budget on a policy question that cost no request. The
        robots fetch itself is charged, once per outlet.
    """

    def __init__(self, fetcher: Fetcher, budget: RequestBudget) -> None:
        self._fetcher = fetcher
        self._budget = budget

    @property
    def budget(self) -> RequestBudget:
        """Return the counter this fetcher charges."""
        return self._budget

    def get(self, url: str, *, timeout: int = 30) -> str:
        """Fetch one URL, charging it to the budget."""
        self._budget.spend()
        return self._fetcher.get(url, timeout=timeout)

    def allowed(self, url: str) -> bool:
        """Return whether robots.txt permits the URL, without charging a request."""
        return self._fetcher.allowed(url)

    def robots_text(self, url: str) -> str | None:
        """Read robots.txt for an origin, charging it to the budget."""
        self._budget.spend()
        return self._fetcher.robots_text(url)

    def robots_read(self, url: str) -> RobotsRead:
        """Read robots.txt as a typed outcome, charging each attempt to the budget (FR-A1.1, FR-A1.2).

        Args:
            url: Any URL on the outlet's origin.

        Returns:
            The typed read from the wrapped fetcher.

        Notes:
            A retry is a second read through this method, so it spends a second request: FR-A1.2 charges
            the retry to the run's budget, at most six extra requests against its ~10 % headroom.
        """
        self._budget.spend()
        return read_robots_once(self._fetcher, url)


class DailyStore(Protocol):
    """The store the daily run reads: publication writes plus one date question (FR-3)."""

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        """Insert or update one publication; returns rows written."""
        ...

    def set_publication_date(self, publication_id: str, published_at: datetime) -> int:
        """Write a publication's timestamp; returns rows written."""
        ...

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        """Return ``(publication_id, url)`` for publications that carry no date."""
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

    def latest_publication_date(self, *, source_id: str) -> datetime | None:
        """Return the newest stored publication instant for a source, or None when it holds nothing."""
        ...


CatchUpWalk = Callable[..., BackfillResult]
"""The outlet's own discovery walk (SPEC-023 FR-1); injectable so a test needs no network."""


@dataclass(frozen=True, slots=True)
class SourceRun:
    """One outlet's share of a daily run (FR-5, FR-8).

    Attributes:
        source_id: Outlet processed.
        requests: Requests this outlet spent, robots and listings included.
        discovered: Publications the discovery step found.
        stored: Publications written.
        with_text: Discovered publications whose body text was retrieved.
        yield_pct: ``with_text / discovered``, or None when nothing was discovered.
        bodies_cached: Bodies written to the cache this run.
        holes: Discovered cards whose page was the "not found" template — counted, never stored.
        newest_before: Newest stored publication day before the run, or None.
        newest_after: Newest stored publication day after the run, or None.
        wanted_from: The day the run wanted coverage through (yesterday).
        coverage_from: Earliest publication day this outlet reached this run, or None.
        shortfall: True when ``newest_after`` never reached ``wanted_from`` (FR-3).
        paused: True when this outlet stopped because the run's budget was spent (FR-4).
        status: ``ok``, ``blocked``, ``refused``, ``robots_unreadable``, ``error``, ``paused`` or
            ``not_run``.
        detail: The one-line reason for a non-ok status.
        robots: What this run learned about the outlet's robots.txt, or None when the gate never ran
            (SPEC-024 A1 FR-A1.2 to FR-A1.8).
    """

    source_id: str
    requests: int = 0
    discovered: int = 0
    stored: int = 0
    with_text: int = 0
    yield_pct: float | None = None
    bodies_cached: int = 0
    holes: int = 0
    newest_before: date | None = None
    newest_after: date | None = None
    wanted_from: date | None = None
    coverage_from: date | None = None
    shortfall: bool = False
    paused: bool = False
    status: str = OUTCOME_OK
    detail: str | None = None
    robots: RobotsState | None = None


@dataclass(frozen=True, slots=True)
class DailyRun:
    """One daily collection run (FR-5, FR-8, FR-10).

    Attributes:
        started_at: When the run began (naive UTC).
        sources: One entry per configured outlet.
        requests: Requests spent across the run.
        max_requests: The cap the run was given (FR-4).
        stored: Publications written across the run.
        bodies_cached: Bodies cached across the run.
        paused: True when the run spent its cap and left work for the next run.
        outcome: ``success``, ``partial``, ``error`` or ``blocked`` — the value the health record stores.
        zero_stored: Per outlet that answered, whether this run stored nothing (FR-10's third error).
        robots: What the run learned about each outlet's robots.txt (SPEC-024 A1).
    """

    started_at: datetime
    sources: tuple[SourceRun, ...] = ()
    requests: int = 0
    max_requests: int = DEFAULT_MAX_REQUESTS_PER_RUN
    stored: int = 0
    bodies_cached: int = 0
    paused: bool = False
    outcome: str = "success"
    zero_stored: dict[str, bool] = field(default_factory=dict)
    robots: tuple[RobotsState, ...] = ()


def _local_date(instant: datetime | None) -> date | None:
    """Return the Tbilisi local date of a stored instant, or None.

    Args:
        instant: Naive-UTC instant from the database, or None.

    Returns:
        The local date, or None when there is no instant.
    """
    return local_date_of(instant) if instant is not None else None


def _behind(newest: date | None, wanted_from: date) -> bool:
    """Return True when a source's coverage has not reached ``wanted_from`` (FR-3).

    Args:
        newest: Newest publication day held, or None when the outlet holds nothing.
        wanted_from: The day the run wants coverage through.

    Returns:
        True when the outlet is missing at least one day the run wanted.
    """
    return newest is None or newest < wanted_from


def _classify(result: IngestResult) -> tuple[str, str | None]:
    """Turn one outlet's ingest result into a run status (FR-10).

    Args:
        result: The outlet's ingest outcome.

    Returns:
        ``(status, detail)`` where status is ``ok``, ``blocked``, ``refused`` or ``robots_unreadable``.

    Notes:
        A stop or a skip is ``blocked``, not an error: an outlet answering 403/429 or not answering at
        all is the expected state D-052 describes, and counting it as a failure is exactly what FR-10
        forbids. A robots.txt change on Formula is ``refused``: it halts ingest until George looks, so
        treating it as routine would leave the outlet silently uncollected.

        ``robots_unreadable`` is its own status (FR-A1.3): the two reads failed, so the outlet was skipped
        and its last readable hash stands. Reporting it as ``blocked`` would merge "we could not read the
        file" into "the outlet refused us", and reporting it as ``refused`` would be the 2026-12-11 bug.
    """
    if result.refused:
        return OUTCOME_REFUSED, result.refused_reason
    if result.robots_unreadable:
        return OUTCOME_ROBOTS_UNREADABLE, _unreadable_detail(result)
    if result.robots_action == "halt":
        return OUTCOME_REFUSED, "robots changed - ask George"
    if result.stopped:
        return OUTCOME_BLOCKED, result.stopped_reason
    if result.skipped:
        return OUTCOME_BLOCKED, result.skipped_reason
    return OUTCOME_OK, None


def _unreadable_detail(result: IngestResult) -> str:
    """Return the one-line detail for an outlet skipped as ``robots_unreadable`` (FR-A1.4).

    Args:
        result: The outlet's ingest result.

    Returns:
        ``"<failure class> (HTTP <status>), <n> attempts"`` with the status omitted when the origin never
        answered — the same facts the banner and the ALERT log carry.
    """
    reason = result.robots_unreadable_reason or "unreadable"
    if result.robots_status is not None:
        reason = f"{reason} (HTTP {result.robots_status})"
    attempts = result.robots_attempts or 1
    noun = "attempt" if attempts == 1 else "attempts"
    return f"{reason}, {attempts} {noun}"


def _robots_state(result: IngestResult) -> RobotsState | None:
    """Return the robots state this run records for the outlet, or None when the gate never ran.

    Args:
        result: The outlet's ingest result.

    Returns:
        The state the health record folds in (FR-A1.4, FR-A1.5), or None for an outlet refused before the
        gate — an outlet that was never checked must not have its streak reset.
    """
    if result.robots_state is None:
        return None
    return RobotsState(
        source_id=result.source_id,
        state=result.robots_state,
        attempts=result.robots_attempts or 1,
        reason=result.robots_unreadable_reason,
        status=result.robots_status,
        held_file=result.robots_no_rules_lost,
    )


def _run_outcome(runs: Sequence[SourceRun]) -> str:
    """Return the run's outcome for the health record.

    Args:
        runs: One entry per configured outlet.

    Returns:
        ``error`` when an outlet failed or refused, ``partial`` when at least one outlet was skipped as
        ``robots_unreadable`` and no outlet hit a real error, ``blocked`` when nothing could be collected,
        else ``success``.

    Notes:
        Precedence is ``error``, then ``partial``, then ``success``/``blocked`` (FR-A1.4): a transient
        robots.txt read failure costs the run its outlet, not the whole record.
    """
    statuses = {run.status for run in runs}
    if statuses & {OUTCOME_ERROR, OUTCOME_REFUSED}:
        return "error"
    if OUTCOME_ROBOTS_UNREADABLE in statuses:
        return "partial"
    if statuses & {OUTCOME_OK, OUTCOME_PAUSED, OUTCOME_NOT_RUN}:
        return "success"
    return "blocked"


def _log_source(logger: logging.Logger | None, run: SourceRun) -> None:
    """Emit one ``collect.source`` event (FR-5).

    Args:
        logger: Structured logger; None logs nothing.
        run: The outlet's result. No headline, body or full URL is ever part of the event.
    """
    if logger is None:
        return
    log_event(
        logger,
        logging.INFO if run.status == OUTCOME_OK else logging.WARNING,
        "collect.source",
        source_id=run.source_id,
        discovered=run.discovered,
        stored=run.stored,
        with_text=run.with_text,
        yield_pct=run.yield_pct,
        bodies_cached=run.bodies_cached,
        holes=run.holes,
        requests=run.requests,
        coverage_from=run.coverage_from.isoformat() if run.coverage_from else None,
        status=run.status,
    )


def run_daily(
    sources: Sequence[WebSource],
    fetcher: Fetcher,
    store: DailyStore,
    cache: BodyCache,
    *,
    now: datetime | None = None,
    max_requests: int = DEFAULT_MAX_REQUESTS_PER_RUN,
    listing_limit: int = DAILY_LISTING_LIMIT,
    cursor_dir: Path = DAILY_CURSOR_DIR,
    logger: logging.Logger | None = None,
    walk: CatchUpWalk | None = None,
) -> DailyRun:
    """Collect every active outlet once, with bodies, within one request budget (FR-1 to FR-5, FR-9).

    Args:
        sources: Outlets to collect, in the order the composition root lists them.
        fetcher: Page fetcher (robots policy and delay live there).
        store: Publication persistence, plus the newest-stored-publication question FR-3 asks.
        cache: Body cache every retrieved article's prose is written to (SPEC-022 §4.4).
        now: When the run began; injectable for tests.
        max_requests: The run's whole budget (FR-4); 800 by default.
        listing_limit: Items read from one outlet's listing per run.
        cursor_dir: Directory for the catch-up walks' cursors — separate from SPEC-023's.
        logger: Structured logger; None logs nothing.
        walk: The outlet's own walk, for a gap the listing cannot reach (default
            :func:`~gtaf.application.backfill.backfill_source`).

    Returns:
        The run's per-outlet results, totals and outcome.

    Notes:
        Each outlet runs in turn against a shared counter, so the cap bounds the *run* and not the
        outlet. A spent budget ends the run and leaves the remainder — including the days not reached —
        to the next one, which is why the source entry says ``paused`` and the cursor stays where it is.

        The catch-up walk starts at ``wanted_from`` rather than at the newest stored publication: a walk
        can only cover a contiguous stretch ending at the outlet's head, so walking back to yesterday
        covers every missing day in one pass, and re-requesting a page already stored costs one request,
        not a duplicate row (the upsert is idempotent and the body cache is write-once).
    """
    moment = now or datetime.now(UTC).replace(tzinfo=None)
    wanted_from = local_date_of(moment) - timedelta(days=1)
    budget = RequestBudget(limit=max_requests)
    walker: CatchUpWalk = walk or backfill_source
    runs: list[SourceRun] = []
    zero_stored: dict[str, bool] = {}
    paused = False

    for index, source in enumerate(sources):
        started = budget.spent
        newest_before = _local_date(store.latest_publication_date(source_id=source.source_id))
        try:
            result = ingest_source(
                source,
                BudgetedFetcher(fetcher, budget),
                store,
                limit=listing_limit,
                body_cache=cache,
                logger=logger,
                event_prefix="collect",
            )
        except RequestBudgetExhausted:
            paused = True
            runs.append(
                SourceRun(
                    source_id=source.source_id,
                    requests=budget.spent - started,
                    newest_before=newest_before,
                    newest_after=newest_before,
                    wanted_from=wanted_from,
                    paused=True,
                    status=OUTCOME_PAUSED,
                    detail="request budget spent",
                )
            )
            runs.extend(
                SourceRun(source_id=rest.source_id, status=OUTCOME_NOT_RUN)
                for rest in sources[index + 1 :]
            )
            break
        except Exception as exc:  # noqa: BLE001 - FR-10 records an unexpected exception as a real error
            # A parse failure that drops a whole outlet is a failure the health record must see; letting
            # it escape would crash the scheduled task before anything was written, and the alert would
            # never fire (FR-10).
            failed = SourceRun(
                source_id=source.source_id,
                requests=budget.spent - started,
                newest_before=newest_before,
                newest_after=newest_before,
                wanted_from=wanted_from,
                status=OUTCOME_ERROR,
                detail=type(exc).__name__,
            )
            runs.append(failed)
            _log_source(logger, failed)
            continue

        status, detail = _classify(result)
        robots = _robots_state(result)
        newest_after = _local_date(store.latest_publication_date(source_id=source.source_id))
        shortfall = False

        if status == OUTCOME_OK and _behind(newest_after, wanted_from):
            newest_after, walk_status, walk_detail, walk_robots = _catch_up(
                source,
                fetcher,
                store,
                cache,
                budget=budget,
                wanted_from=wanted_from,
                moment=moment,
                cursor_dir=cursor_dir,
                walker=walker,
                logger=logger,
            )
            if walk_status is not None and walk_status != OUTCOME_OK:
                status, detail = walk_status, walk_detail
            if walk_robots is not None:
                robots = walk_robots
            if _behind(newest_after, wanted_from):
                shortfall = True
                if logger is not None:
                    log_event(
                        logger,
                        logging.WARNING,
                        "collect.coverage_gap",
                        source_id=source.source_id,
                        coverage_from=newest_after.isoformat() if newest_after else "none",
                        wanted_from=wanted_from.isoformat(),
                    )

        entry = SourceRun(
            source_id=source.source_id,
            requests=budget.spent - started,
            discovered=result.discovered,
            stored=result.stored,
            with_text=result.with_text,
            yield_pct=result.yield_pct,
            bodies_cached=result.bodies_cached,
            holes=result.holes,
            newest_before=newest_before,
            newest_after=newest_after,
            wanted_from=wanted_from,
            coverage_from=result.earliest_date,
            shortfall=shortfall,
            paused=budget.exhausted,
            status=status,
            detail=detail,
            robots=robots,
        )
        runs.append(entry)
        _log_source(logger, entry)
        if status == OUTCOME_OK:
            zero_stored[source.source_id] = result.stored == 0

        if budget.exhausted:
            paused = True
            runs.extend(
                SourceRun(source_id=rest.source_id, status=OUTCOME_NOT_RUN)
                for rest in sources[index + 1 :]
            )
            break

    run = DailyRun(
        started_at=moment,
        sources=tuple(runs),
        requests=budget.spent,
        max_requests=max_requests,
        stored=sum(entry.stored for entry in runs),
        bodies_cached=sum(entry.bodies_cached for entry in runs),
        paused=paused,
        outcome=_run_outcome(runs),
        zero_stored=zero_stored,
        robots=tuple(entry.robots for entry in runs if entry.robots is not None),
    )
    if logger is not None:
        log_event(
            logger,
            logging.INFO,
            "collect.run",
            started_at=moment.isoformat(),
            sources=len(sources),
            requests=run.requests,
            stored=run.stored,
            bodies_cached=run.bodies_cached,
            paused=run.paused,
            outcome=run.outcome,
        )
        if run.paused:
            log_event(
                logger,
                logging.WARNING,
                "collect.paused",
                requests=run.requests,
                next_cursor=wanted_from.isoformat(),
            )
    return run


def _catch_up(
    source: WebSource,
    fetcher: Fetcher,
    store: DailyStore,
    cache: BodyCache,
    *,
    budget: RequestBudget,
    wanted_from: date,
    moment: datetime,
    cursor_dir: Path,
    walker: CatchUpWalk,
    logger: logging.Logger | None,
) -> tuple[date | None, str | None, str | None, RobotsState | None]:
    """Walk one outlet back to ``wanted_from`` when its listing could not reach that far (FR-3).

    Args:
        source: Outlet whose coverage is short.
        fetcher: Page fetcher the walk reads through (charged to the shared budget).
        store: Publication persistence.
        cache: Body cache the walk writes each article's prose to (SPEC-023 FR-8).
        budget: The run's shared request counter.
        wanted_from: The day the walk must reach.
        moment: The run's instant.
        cursor_dir: Directory holding the catch-up cursors.
        walker: The outlet's own walk.
        logger: Structured logger; None logs nothing.

    Returns:
        ``(newest stored day afterwards, status or None, detail or None, robots state or None)``. A status
        is returned only when the walk itself ended the outlet's run (a block, a robots halt, or a
        robots.txt the walk could not read twice — FR-A1.1).

    Notes:
        The cursor is deleted once the walk reports ``complete`` or ``stalled_reason``: a complete
        cursor would make tomorrow's catch-up a no-op, and a stalled one would repeat the same pages
        forever (SPEC-023 FR-15). A cursor left by a run that spent its budget is kept, which is what
        makes the next run resume rather than restart (FR-4).
    """
    path = cursor_file(cursor_dir, cursor_name(source.source_id))
    remaining = budget.remaining
    if remaining <= 0:
        return _local_date(store.latest_publication_date(source_id=source.source_id)), None, None, None

    try:
        walked = walker(
            source,
            BudgetedFetcher(fetcher, budget),
            store,
            start=wanted_from,
            max_requests=remaining,
            cursor_path=path,
            now=moment,
            body_cache=cache,
            logger=logger,
        )
    except RequestBudgetExhausted:
        return _local_date(store.latest_publication_date(source_id=source.source_id)), None, None, None

    if walked.complete or walked.stalled_reason:
        path.unlink(missing_ok=True)

    status: str | None = None
    detail: str | None = None
    robots: RobotsState | None = None
    if walked.stopped:
        status, detail = OUTCOME_BLOCKED, walked.stopped_reason
    elif walked.robots_unreadable:
        status = OUTCOME_ROBOTS_UNREADABLE
        detail = _walk_unreadable_detail(walked)
        robots = RobotsState(
            source_id=source.source_id,
            state=ROBOTS_UNREADABLE,
            attempts=walked.robots_attempts or 1,
            reason=walked.robots_unreadable_reason,
            status=walked.robots_status,
        )
    elif walked.robots_action == "halt":
        status, detail = OUTCOME_REFUSED, "robots changed - ask George"
    return (
        _local_date(store.latest_publication_date(source_id=source.source_id)),
        status,
        detail,
        robots,
    )


def _walk_unreadable_detail(walked: BackfillResult) -> str:
    """Return the one-line detail for a walk whose robots.txt could not be read (FR-A1.1).

    Args:
        walked: The walk's result.

    Returns:
        The same shape :func:`_unreadable_detail` produces, so the summary reads the same whichever
        attempt failed.
    """
    reason = walked.robots_unreadable_reason or "unreadable"
    if walked.robots_status is not None:
        reason = f"{reason} (HTTP {walked.robots_status})"
    attempts = walked.robots_attempts or 1
    noun = "attempt" if attempts == 1 else "attempts"
    return f"{reason}, {attempts} {noun}"


def daily_exit_code(outcome: str, alert_reason: str | None) -> int:
    """Map a finished run to the exit code the scheduler reads (FR-6, FR-10).

    Args:
        outcome: ``success``, ``partial``, ``error``, ``locked`` or ``blocked``.
        alert_reason: The reason this run raised an alert, or None.

    Returns:
        ``0`` for every expected outcome — including a lock, a resting outlet and a ``partial`` run whose
        only casualty was an unreadable robots.txt (SPEC-024 A1 FR-A1.4) — and ``1`` for a real error or a
        standing alert, so Task Scheduler's *Last Run Result* is not ``0x0`` for a broken week.

    Notes:
        This is the contract ``scripts/run_daily_web_collection.ps1`` maps onto the task; the script does
        not invent a second mapping, it passes this code through.
    """
    if alert_reason is not None:
        return 1
    if outcome == "error":
        return 1
    return 0
