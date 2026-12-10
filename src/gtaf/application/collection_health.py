"""Collection health record and the consecutive-failure alert (SPEC-024 FR-10, FR-10.1).

The daily job's failure state is a small JSON file, not a dashboard: ``data/collection-health.json``
holds ``last_run_at``, ``last_success_at``, ``consecutive_failures`` and ``last_outcome`` — counters and
instants, never a headline, a body or a URL.

Two outcomes are deliberately *not* failures: ``locked`` (another writer held the database) and
``blocked`` (an outlet answered 403/429 or did not answer at all). Both are expected states of a polite
crawler, so counting them would turn normal operation into an alarm — and an alarm people learn to
ignore is worse than none.

FR-10.1 (George, 2026-12-09) makes the alert *delivered*, not merely recorded: besides the marker file
``data/COLLECTION-ALERT.txt`` and the non-zero exit, the alert is appended to ``ALERTS.md`` at the
repository root and a banner line is put at the top of ``docs/STATUS.md``, so a human opening the
repository sees it. The next clean run clears the banner and the marker and appends a ``cleared`` block,
because a stale banner is a lie about the current state.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from gtaf.infrastructure.logging_setup import log_event

# Three real errors in a row, or three days of runs without one success (FR-10).
ALERT_FAILURE_THRESHOLD = 3
ALERT_DAYS_WITHOUT_SUCCESS = 3

OUTCOME_SUCCESS = "success"
OUTCOME_ERROR = "error"
OUTCOME_LOCKED = "locked"
OUTCOME_BLOCKED = "blocked"

# Outcomes that may not touch the failure counter: both are expected (FR-2, D-052, FR-10).
EXPECTED_OUTCOMES = frozenset({OUTCOME_LOCKED, OUTCOME_BLOCKED})

ALERT_LINE_PREFIX = "> **COLLECTION ALERT**"
"""First characters of the banner FR-10.1 puts at the top of ``docs/STATUS.md``."""

REASON_CONSECUTIVE_FAILURES = "consecutive_failures"
REASON_NO_SUCCESS = "no_success_3d"


@dataclass(frozen=True, slots=True)
class HealthRecord:
    """The daily job's failure state, as stored between runs.

    Attributes:
        last_run_at: When the last run fired, whatever its outcome.
        last_success_at: When the last run completed a clean collection, or None.
        consecutive_failures: Real errors since the last clean run; never raised by a locked or
            blocked run.
        last_outcome: ``success``, ``error``, ``locked`` or ``blocked``.
        zero_stored_streak: Per-source count of consecutive runs that answered 200 and stored nothing
            — FR-10's third kind of real error.
        alerted_since: When the current alert was raised, or None when no alert stands. Its presence is
            what makes an alert raised once instead of once per run.
        first_run_at: When this record's first run fired; the reference for the no-success threshold
            while no run has ever succeeded.
    """

    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    consecutive_failures: int = 0
    last_outcome: str | None = None
    zero_stored_streak: dict[str, int] = field(default_factory=dict)
    alerted_since: datetime | None = None
    first_run_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Conclusion:
    """What one run's health bookkeeping produced.

    Attributes:
        record: The state written back to the health file.
        alert_reason: ``consecutive_failures`` or ``no_success_3d`` when this run raised an alert,
            else None. A non-None reason is what makes the run exit non-zero (FR-10).
        cleared: True when this run cleared a standing alert.
    """

    record: HealthRecord
    alert_reason: str | None = None
    cleared: bool = False


def _parse_instant(value: object) -> datetime | None:
    """Read a stored ISO instant back into a naive-UTC datetime, or None.

    Args:
        value: Value read from the JSON document.

    Returns:
        The parsed instant, or None when absent or unreadable.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def read_health(path: Path) -> HealthRecord:
    """Read the health record, falling back to a fresh one.

    Args:
        path: Health file, normally ``data/collection-health.json``.

    Returns:
        The stored record, or a default record when the file is absent or unreadable.

    Notes:
        An unreadable file is treated as a fresh one rather than an error: the record exists to make a
        failure visible, and refusing to run because its own bookkeeping is damaged would hide the
        failure instead.
    """
    if not path.is_file():
        return HealthRecord()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return HealthRecord()
    if not isinstance(payload, dict):
        return HealthRecord()
    streaks = payload.get("zero_stored_streak")
    return HealthRecord(
        last_run_at=_parse_instant(payload.get("last_run_at")),
        last_success_at=_parse_instant(payload.get("last_success_at")),
        consecutive_failures=int(payload.get("consecutive_failures", 0) or 0),
        last_outcome=payload.get("last_outcome"),
        zero_stored_streak=(
            {str(key): int(value) for key, value in streaks.items()}
            if isinstance(streaks, dict)
            else {}
        ),
        alerted_since=_parse_instant(payload.get("alerted_since")),
        first_run_at=_parse_instant(payload.get("first_run_at")),
    )


def write_health(path: Path, record: HealthRecord) -> None:
    """Write the health record as one JSON object.

    Args:
        path: Health file; its directory is created when missing.
        record: State to store.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "last_run_at": record.last_run_at.isoformat() if record.last_run_at else None,
        "last_success_at": record.last_success_at.isoformat() if record.last_success_at else None,
        "consecutive_failures": record.consecutive_failures,
        "last_outcome": record.last_outcome,
        "zero_stored_streak": record.zero_stored_streak,
        "alerted_since": record.alerted_since.isoformat() if record.alerted_since else None,
        "first_run_at": record.first_run_at.isoformat() if record.first_run_at else None,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def update_health(
    previous: HealthRecord,
    *,
    outcome: str,
    now: datetime,
    zero_stored: Mapping[str, bool] | None = None,
) -> HealthRecord:
    """Fold one run's outcome into the health record (FR-10).

    Args:
        previous: The record as read before the run.
        outcome: ``success``, ``error``, ``locked`` or ``blocked``.
        now: When the run fired (naive UTC).
        zero_stored: For each outlet that answered with a readable listing, whether it stored nothing
            this run. Two consecutive zero-stored runs are a fact; the third is FR-10's real error.

    Returns:
        The updated record, with the outcome escalated to ``error`` when a zero-stored streak reaches
        the threshold.

    Notes:
        ``locked`` and ``blocked`` leave ``consecutive_failures`` exactly as it was: they neither
        increment nor reset it, because a lock and a resting outlet are not measurements of the job's
        health. Only a clean run resets the counter.
    """
    streaks = dict(previous.zero_stored_streak)
    for source_id, stored_nothing in (zero_stored or {}).items():
        streaks[source_id] = streaks.get(source_id, 0) + 1 if stored_nothing else 0

    effective = outcome
    if max(streaks.values(), default=0) >= ALERT_FAILURE_THRESHOLD:
        effective = OUTCOME_ERROR

    failures = previous.consecutive_failures
    last_success = previous.last_success_at
    if effective == OUTCOME_ERROR:
        failures += 1
        if outcome != OUTCOME_ERROR:
            # The error is not this run's outcome but a zero-stored streak that reached the threshold:
            # that streak *is* the measure of consecutive failures, so the counter must show it rather
            # than a single increment (FR-10's "three runs running" is three failures).
            failures = max(failures, max(streaks.values(), default=0))
    elif effective == OUTCOME_SUCCESS:
        failures = 0
        last_success = now

    return replace(
        previous,
        last_run_at=now,
        last_success_at=last_success,
        consecutive_failures=failures,
        last_outcome=effective,
        zero_stored_streak=streaks,
        first_run_at=previous.first_run_at or now,
    )


def alert_reason_for(record: HealthRecord, *, now: datetime) -> str | None:
    """Return why this run should raise an alert, or None (FR-10).

    Args:
        record: The health record after this run.
        now: When the run fired.

    Returns:
        ``consecutive_failures`` when three real errors have stacked up, ``no_success_3d`` when runs
        keep firing but nothing has succeeded for three days, else None.

    Notes:
        An alert already standing is not raised again — the marker and the banner are the state, and
        rewriting them every run would bury the moment it started.
    """
    if record.alerted_since is not None:
        return None
    if record.consecutive_failures >= ALERT_FAILURE_THRESHOLD:
        return REASON_CONSECUTIVE_FAILURES
    reference = record.last_success_at or record.first_run_at
    if reference is None or record.last_outcome == OUTCOME_SUCCESS:
        return None
    if now - reference >= timedelta(days=ALERT_DAYS_WITHOUT_SUCCESS):
        return REASON_NO_SUCCESS
    return None


def _write_marker(marker_path: Path, reason: str, record: HealthRecord, now: datetime) -> None:
    """Write the marker file that makes the alert's presence checkable (FR-10).

    Args:
        marker_path: ``data/COLLECTION-ALERT.txt``.
        reason: Why the alert was raised.
        record: Health state at the moment it was raised.
        now: When it was raised.
    """
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    last_success = record.last_success_at.isoformat() if record.last_success_at else "never"
    marker_path.write_text(
        f"{reason}\n"
        f"consecutive_failures={record.consecutive_failures}\n"
        f"last_success_at={last_success}\n"
        f"raised_at={now.isoformat()}\n",
        encoding="utf-8",
    )


def _append_alerts_block(alerts_md: Path, heading: str, lines: tuple[str, ...]) -> None:
    """Append one block to ``ALERTS.md``, keeping the file's history intact.

    Args:
        alerts_md: The alert log at the repository root.
        heading: Heading text for the block, without the leading ``##``.
        lines: Bullet lines for the block.
    """
    existing = alerts_md.read_text(encoding="utf-8") if alerts_md.is_file() else "# Alerts\n"
    if not existing.endswith("\n"):
        existing += "\n"
    block = f"\n## {heading}\n" + "".join(f"- {line}\n" for line in lines)
    alerts_md.write_text(existing + block, encoding="utf-8")


def _banner_line(reason: str, record: HealthRecord, now: datetime) -> str:
    """Return the banner FR-10.1 puts at the top of ``docs/STATUS.md``.

    Args:
        reason: Why the alert was raised.
        record: Health state at the moment it was raised.
        now: When it was raised.

    Returns:
        A single Markdown line starting with :data:`ALERT_LINE_PREFIX`.
    """
    last_success = record.last_success_at.isoformat() if record.last_success_at else "never"
    return (
        f"{ALERT_LINE_PREFIX} - {reason}; consecutive failures {record.consecutive_failures}; "
        f"last success {last_success}; raised {now.isoformat()}. "
        "Daily web collection needs a human; see ALERTS.md."
    )


def _prepend_status_banner(status_doc: Path, line: str) -> None:
    """Put the alert banner at the top of the status document, once.

    Args:
        status_doc: ``docs/STATUS.md``.
        line: Banner line from :func:`_banner_line`.
    """
    existing = status_doc.read_text(encoding="utf-8") if status_doc.is_file() else ""
    if any(existing_line.startswith(ALERT_LINE_PREFIX) for existing_line in existing.splitlines()):
        return
    status_doc.parent.mkdir(parents=True, exist_ok=True)
    status_doc.write_text(f"{line}\n\n{existing}", encoding="utf-8")


def _remove_status_banner(status_doc: Path) -> None:
    """Remove the alert banner from the status document, leaving the rest byte-for-byte.

    Args:
        status_doc: ``docs/STATUS.md``.
    """
    if not status_doc.is_file():
        return
    lines = status_doc.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].startswith(ALERT_LINE_PREFIX):
        return
    lines = lines[1:]
    while lines and not lines[0].strip():
        lines = lines[1:]
    status_doc.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def conclude_run(
    *,
    outcome: str,
    now: datetime,
    health_path: Path,
    marker_path: Path,
    alerts_md: Path,
    status_doc: Path,
    zero_stored: Mapping[str, bool] | None = None,
    logger: logging.Logger | None = None,
) -> Conclusion:
    """Record one run's health, raise or clear the alert, and return the conclusion (FR-10, FR-10.1).

    Args:
        outcome: ``success``, ``error``, ``locked`` or ``blocked``.
        now: When the run fired (naive UTC).
        health_path: ``data/collection-health.json``.
        marker_path: ``data/COLLECTION-ALERT.txt``.
        alerts_md: ``ALERTS.md`` at the repository root.
        status_doc: ``docs/STATUS.md``.
        zero_stored: Per outlet, whether this run answered with a readable listing and stored nothing.
        logger: Structured logger; None logs nothing.

    Returns:
        The state written, the reason when this run raised an alert, and whether it cleared one.

    Notes:
        Clearing happens only on a clean run: a locked run after an alert leaves the alert standing,
        because "the database was busy" is not evidence that the failure is over.

        The health file is written even when the alert is raised: the next run reads this record to
        decide whether the alert still stands, and a file that stopped updating would make a three-day
        streak of locks invisible.
    """
    previous = read_health(health_path)
    record = update_health(previous, outcome=outcome, now=now, zero_stored=zero_stored)

    reason: str | None = None
    cleared = False
    alerted_before = previous.alerted_since

    if record.last_outcome == OUTCOME_SUCCESS and alerted_before is not None:
        cleared = True
        record = replace(record, alerted_since=None)
        if marker_path.is_file():
            marker_path.unlink()
        _remove_status_banner(status_doc)
        _append_alerts_block(
            alerts_md,
            f"{now.isoformat()} - cleared",
            (
                f"alerted_since: {alerted_before.isoformat()}",
                f"cleared_by: success at {now.isoformat()}",
                f"consecutive_failures: {record.consecutive_failures}",
            ),
        )
        if logger is not None:
            log_event(
                logger,
                logging.INFO,
                "collect.alert_cleared",
                consecutive_failures=record.consecutive_failures,
                alerted_since=alerted_before.isoformat(),
            )
    else:
        reason = alert_reason_for(record, now=now)
        if reason is not None:
            record = replace(record, alerted_since=now)
            _write_marker(marker_path, reason, record, now)
            _prepend_status_banner(status_doc, _banner_line(reason, record, now))
            last_success = record.last_success_at.isoformat() if record.last_success_at else "none"
            _append_alerts_block(
                alerts_md,
                f"{now.isoformat()} - alert: {reason}",
                (
                    f"reason: {reason}",
                    f"consecutive_failures: {record.consecutive_failures}",
                    f"last_success_at: {last_success}",
                    f"last_outcome: {record.last_outcome}",
                ),
            )
            if logger is not None:
                log_event(
                    logger,
                    logging.ERROR,
                    "collect.alert",
                    reason=reason,
                    consecutive_failures=record.consecutive_failures,
                    last_success_at=record.last_success_at.isoformat()
                    if record.last_success_at
                    else None,
                )

    write_health(health_path, record)
    return Conclusion(record=record, alert_reason=reason, cleared=cleared)


def record_locked_run(
    *,
    now: datetime,
    health_path: Path,
    marker_path: Path,
    alerts_md: Path,
    status_doc: Path,
    logger: logging.Logger | None = None,
) -> Conclusion:
    """Record a run that could not take the write lock (FR-2, FR-10).

    Args:
        now: When the run fired.
        health_path: ``data/collection-health.json``.
        marker_path: ``data/COLLECTION-ALERT.txt``.
        alerts_md: ``ALERTS.md`` at the repository root.
        status_doc: ``docs/STATUS.md``.
        logger: Structured logger; None logs nothing.

    Returns:
        The conclusion; ``alert_reason`` is None unless the day threshold already tripped.

    Notes:
        The lock does not say who holds it, so the event carries no holder — the honest field value is
        absent, not a guess.
    """
    if logger is not None:
        log_event(logger, logging.WARNING, "collect.skipped_locked", reason="write lock held")
    return conclude_run(
        outcome=OUTCOME_LOCKED,
        now=now,
        health_path=health_path,
        marker_path=marker_path,
        alerts_md=alerts_md,
        status_doc=status_doc,
        logger=logger,
    )
