"""One robots.txt gate: read, retry once, classify, record (SPEC-024 Amendment A1).

Before this module there were two gates with the same defect: each called ``robots_text()`` and turned a
``None`` into :data:`~gtaf.domain.web.ROBOTS_ABSENT_HASH`. A failed read therefore became the hash of a
*different document* and was reported as a rule change — on Formula, a halt nobody could reproduce (D-061
§3, D-063). This is now the single application-level path used by ``ingest_source``, the daily loop and
every SPEC-023 walk, so the record cannot disagree with itself about what happened.

Two rules carry the whole amendment:

1. a failure is never a change — :func:`classify_robots_read` never returns a hash for one (FR-A1.3);
2. exactly one retry, through the same fetcher, so the politeness floor applies and the retry is charged
   to the run's budget (FR-A1.2). A 4xx is an answer, so it is never retried.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from gtaf.domain.web import (
    FAILURE_TRANSPORT,
    ROBOTS_CHANGED,
    RobotsOutcome,
    RobotsRead,
    WebFetchError,
    WebSource,
    classify_robots_read,
    stored_robots_hash,
)
from gtaf.infrastructure.logging_setup import log_event

ROBOTS_ATTEMPTS = 2
"""FR-A1.2: one attempt and exactly one retry. Three attempts against a failing origin is a crawl."""

HALTING_SOURCE = "formula"
"""The one outlet whose robots.txt change halts ingest and asks George (SPEC-020 FR-12, SPEC-024 FR-10)."""


@dataclass(frozen=True, slots=True)
class RobotsState:
    """What this run learned about one outlet's robots.txt (FR-A1.2 to FR-A1.8).

    Attributes:
        source_id: The outlet.
        state: ``unchanged``, ``changed``, ``no_rules`` or ``unreadable``.
        attempts: How many reads this run spent on the file.
        reason: The failure class, when the read was ``unreadable``.
        status: The HTTP status, when the origin answered with one.
        held_file: True when a hash was stored before this read (used to alert on a lost file only).
    """

    source_id: str
    state: str
    attempts: int = 1
    reason: str | None = None
    status: int | None = None
    held_file: bool = False


@dataclass(frozen=True, slots=True)
class RobotsGateResult:
    """The gate's decision for one outlet.

    Attributes:
        outcome: The classified read.
        attempts: Reads spent (1, or 2 when the first one was unreadable).
        action: ``halt`` for Formula on a readable change, ``honour`` for another outlet's change, else
            None.
        skipped: True when both attempts were unreadable — the outlet is skipped for the rest of the run.
        held_file_lost: True when the origin answered 4xx although a file's hash was stored.
        robots: The :class:`RobotsState` this run records for the outlet.
    """

    outcome: RobotsOutcome
    attempts: int
    action: str | None = None
    skipped: bool = False
    held_file_lost: bool = False
    robots: RobotsState | None = None

    @property
    def state(self) -> str:
        """Return the classified state."""
        return self.outcome.state

    @property
    def changed(self) -> bool:
        """Return True when a readable body changed the stored hash."""
        return self.outcome.state == ROBOTS_CHANGED


def read_robots_once(fetcher: object, url: str) -> RobotsRead:
    """Make one robots.txt attempt, through ``robots_read`` when the fetcher offers it.

    Args:
        fetcher: Page fetcher; the real adapter knows four outcomes, a test double may only know the body.
        url: Any URL on the outlet's origin.

    Returns:
        The attempt's typed read.

    Notes:
        The fallback keeps older fakes working: ``robots_text()`` answering a body is a read; answering
        None is the fake stating the origin has no file (4xx), which is no rules, not a failure.
    """
    reader = getattr(fetcher, "robots_read", None)
    if reader is not None:
        return reader(url)  # type: ignore[no-any-return]
    try:
        body = fetcher.robots_text(url)  # type: ignore[attr-defined]
    except WebFetchError:
        return RobotsRead(failure=FAILURE_TRANSPORT)
    if body is None:
        return RobotsRead(status=404)
    return RobotsRead(body=body, status=200)


def run_robots_gate(
    source: WebSource,
    fetcher: object,
    store: object,
    *,
    logger: logging.Logger | None = None,
    event_prefix: str = "ingest",
) -> RobotsGateResult:
    """Read the outlet's robots.txt, retry once on a failure, classify it and record what happened.

    Args:
        source: The outlet; ``robots_hash`` is the last readable hash.
        fetcher: Page fetcher. A retry goes through the same fetcher, which owns the politeness floor and
            the run's request budget.
        store: Publication persistence; ``record_source_run`` writes ``sources.robots_hash``.
        logger: Structured logger; None logs nothing.
        event_prefix: ``collect`` for the daily job, ``ingest`` for a manual ingest or a walk (FR-A1.3).

    Returns:
        The classified outcome, the attempts spent, the action and the outlet's recorded state.

    Notes:
        ``sources.robots_hash`` is written only from a body: on ``unchanged`` (including first contact) and
        on a ``changed`` body for every outlet but Formula. An ``unreadable`` read writes nothing, so the
        last readable hash stands; a ``no_rules`` answer writes nothing either, because there is no body to
        hash and ``absent`` would make the file's return read as a change (FR-A1.2, FR-A1.6).
    """
    url = source.listing_url or source.base_url
    stored_hash = stored_robots_hash(source.robots_hash)
    read = read_robots_once(fetcher, url)
    attempts = 1
    outcome = classify_robots_read(read, stored_hash=stored_hash)
    if outcome.unreadable:
        read = read_robots_once(fetcher, url)
        attempts = ROBOTS_ATTEMPTS
        outcome = classify_robots_read(read, stored_hash=stored_hash)

    held_file = stored_hash is not None
    state = RobotsState(
        source_id=source.source_id,
        state=outcome.state,
        attempts=attempts,
        reason=outcome.failure,
        status=outcome.status,
        held_file=held_file,
    )

    if outcome.unreadable:
        if logger is not None:
            log_event(
                logger,
                logging.WARNING,
                f"{event_prefix}.robots_unreadable",
                source_id=source.source_id,
                reason=outcome.failure,
                status=outcome.status,
                attempts=attempts,
            )
        return RobotsGateResult(outcome, attempts, skipped=True, robots=state)

    if outcome.no_rules:
        if logger is not None:
            log_event(
                logger,
                logging.INFO,
                f"{event_prefix}.robots_no_rules",
                source_id=source.source_id,
                status=outcome.status,
                held_file=held_file,
            )
        return RobotsGateResult(outcome, attempts, held_file_lost=held_file, robots=state)

    if outcome.changed:
        action = "halt" if source.source_id == HALTING_SOURCE else "honour"
        if logger is not None:
            log_event(
                logger,
                logging.WARNING,
                f"{event_prefix}.robots_changed",
                source_id=source.source_id,
                action=action,
            )
        if action == "honour":
            store.record_source_run(  # type: ignore[attr-defined]
                source_id=source.source_id, robots_hash=outcome.hash
            )
        return RobotsGateResult(outcome, attempts, action=action, robots=state)

    store.record_source_run(  # type: ignore[attr-defined]
        source_id=source.source_id, robots_hash=outcome.hash
    )
    return RobotsGateResult(outcome, attempts, robots=state)
