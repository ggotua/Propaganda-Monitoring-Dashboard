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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from gtaf.application.robots_gate import RobotsState
from gtaf.domain.web import ROBOTS_CHANGED, ROBOTS_NO_RULES, ROBOTS_UNCHANGED, ROBOTS_UNREADABLE
from gtaf.infrastructure.logging_setup import log_event

# Three real errors in a row, or three days of runs without one success (FR-10).
ALERT_FAILURE_THRESHOLD = 3
ALERT_DAYS_WITHOUT_SUCCESS = 3

OUTCOME_SUCCESS = "success"
OUTCOME_ERROR = "error"
OUTCOME_LOCKED = "locked"
OUTCOME_BLOCKED = "blocked"
OUTCOME_PARTIAL = "partial"
"""SPEC-024 A1 FR-A1.4: an outlet was skipped because its robots.txt could not be read twice."""

# Outcomes that may not touch the failure counter: both are expected (FR-2, D-052, FR-10).
EXPECTED_OUTCOMES = frozenset({OUTCOME_LOCKED, OUTCOME_BLOCKED, OUTCOME_PARTIAL})

ALERT_LINE_PREFIX = "> **COLLECTION ALERT**"
"""First characters of the banner FR-10.1 puts at the top of ``docs/STATUS.md``."""

WARNING_LINE_PREFIX = "> **COLLECTION WARNING**"
"""First characters of the banner FR-A1.4 puts at the top of ``docs/STATUS.md`` for a robots.txt state."""

BANNER_PREFIXES = (ALERT_LINE_PREFIX, WARNING_LINE_PREFIX)

REASON_CONSECUTIVE_FAILURES = "consecutive_failures"
REASON_NO_SUCCESS = "no_success_3d"
REASON_ROBOTS_UNREADABLE = "robots_unreadable_3runs"
"""FR-A1.5: one outlet's robots.txt unreadable on three consecutive runs is no longer transient."""

REASON_ROBOTS_CHANGED = "robots_changed"
"""FR-A1.7: a readable robots.txt changed — a decision point, delivered at once."""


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
        robots_unreadable_streak: Per-outlet count of consecutive runs in which that outlet's robots.txt
            could not be read twice (FR-A1.5). Reset to 0 by any run in which the file reads.
        robots_unreadable_since: When the current unreadable warning began, or None when none stands.
            Its presence is what makes the ALERTS block written once instead of once per run (FR-A1.4).
        robots_no_rules_lost: Per outlet whose stored robots.txt stopped answering with a 4xx, the instant
            the loss began (FR-A1.6). Empty when every held file still answers.
    """

    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    consecutive_failures: int = 0
    last_outcome: str | None = None
    zero_stored_streak: dict[str, int] = field(default_factory=dict)
    alerted_since: datetime | None = None
    first_run_at: datetime | None = None
    robots_unreadable_streak: dict[str, int] = field(default_factory=dict)
    robots_unreadable_since: datetime | None = None
    robots_no_rules_lost: dict[str, str] = field(default_factory=dict)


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
    robots_streaks = payload.get("robots_unreadable_streak")
    robots_lost = payload.get("robots_no_rules_lost")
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
        robots_unreadable_streak=(
            {str(key): int(value) for key, value in robots_streaks.items()}
            if isinstance(robots_streaks, dict)
            else {}
        ),
        robots_unreadable_since=_parse_instant(payload.get("robots_unreadable_since")),
        robots_no_rules_lost=(
            {str(key): str(value) for key, value in robots_lost.items()}
            if isinstance(robots_lost, dict)
            else {}
        ),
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
        "robots_unreadable_streak": record.robots_unreadable_streak,
        "robots_unreadable_since": record.robots_unreadable_since.isoformat()
        if record.robots_unreadable_since
        else None,
        "robots_no_rules_lost": record.robots_no_rules_lost,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def update_health(
    previous: HealthRecord,
    *,
    outcome: str,
    now: datetime,
    zero_stored: Mapping[str, bool] | None = None,
    robots: Sequence[RobotsState] = (),
) -> HealthRecord:
    """Fold one run's outcome into the health record (FR-10, SPEC-024 A1 FR-A1.4 to FR-A1.8).

    Args:
        previous: The record as read before the run.
        outcome: ``success``, ``partial``, ``error``, ``locked`` or ``blocked``.
        now: When the run fired (naive UTC).
        zero_stored: For each outlet that answered with a readable listing, whether it stored nothing
            this run. Two consecutive zero-stored runs are a fact; the third is FR-10's real error.
        robots: What this run learned about each outlet's robots.txt.

    Returns:
        The updated record, with the outcome escalated to ``error`` when a zero-stored streak reaches
        the threshold.

    Notes:
        ``locked``, ``blocked`` and ``partial`` leave ``consecutive_failures`` exactly as it was: they
        neither increment nor reset it, because a lock, a resting outlet and a robots.txt we could not
        read are not measurements of the job's health (FR-A1.8). Only a clean run resets the counter.

        A ``partial`` run still records ``last_outcome = partial`` and resets nothing — including a
        standing alert, which only a clean run clears.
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

    unreadable, since, held_lost = _fold_robots(previous, robots=robots, now=now)

    return replace(
        previous,
        last_run_at=now,
        last_success_at=last_success,
        consecutive_failures=failures,
        last_outcome=effective,
        zero_stored_streak=streaks,
        first_run_at=previous.first_run_at or now,
        robots_unreadable_streak=unreadable,
        robots_unreadable_since=since,
        robots_no_rules_lost=held_lost,
    )


def _fold_robots(
    previous: HealthRecord, *, robots: Sequence[RobotsState], now: datetime
) -> tuple[dict[str, int], datetime | None, dict[str, str]]:
    """Fold this run's robots.txt states into the three per-outlet counters (FR-A1.4 to FR-A1.6).

    Args:
        previous: The record as read before the run.
        robots: What this run learned about each outlet's robots.txt.
        now: When the run fired.

    Returns:
        ``(unreadable_streak, unreadable_since, no_rules_lost)``.

    Notes:
        An outlet that did not run this time (a spent budget, a refused verdict) keeps its streak: the
        absence of a measurement is not evidence the file reads.
    """
    streak = dict(previous.robots_unreadable_streak)
    lost = dict(previous.robots_no_rules_lost)
    for state in robots:
        if state.state == ROBOTS_UNREADABLE:
            streak[state.source_id] = streak.get(state.source_id, 0) + 1
        elif state.state in {ROBOTS_UNCHANGED, ROBOTS_CHANGED}:
            streak[state.source_id] = 0
            # The file answers again: whatever a 4xx had to say is over.
            lost.pop(state.source_id, None)
        elif state.state == ROBOTS_NO_RULES:
            streak[state.source_id] = 0
            if state.held_file:
                lost.setdefault(state.source_id, now.isoformat())
            else:
                lost.pop(state.source_id, None)
    since = previous.robots_unreadable_since
    since = (since or now) if max(streak.values(), default=0) > 0 else None
    return streak, since, lost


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
    if max(record.robots_unreadable_streak.values(), default=0) >= ALERT_FAILURE_THRESHOLD:
        return REASON_ROBOTS_UNREADABLE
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


def _read_status_head(status_doc: Path) -> tuple[list[str], list[str]]:
    """Split the status document into its leading banner block and everything after it.

    Args:
        status_doc: ``docs/STATUS.md``.

    Returns:
        ``(head, rest)``: the leading banner lines (and blank lines between them) and the document's own
        content. An absent file is an empty head and an empty rest.
    """
    if not status_doc.is_file():
        return [], []
    lines = status_doc.read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines) and (
        lines[index].startswith(BANNER_PREFIXES) or not lines[index].strip()
    ):
        index += 1
    return lines[:index], lines[index:]


def _write_status_head(status_doc: Path, head: Sequence[str], rest: Sequence[str]) -> None:
    """Write the status document back with this banner block on top.

    Args:
        status_doc: ``docs/STATUS.md``.
        head: Banner lines to keep, in order.
        rest: The document's own content.
    """
    body = [line for line in head if line.strip()]
    lines = body + ([""] if body and rest else []) + list(rest)
    status_doc.parent.mkdir(parents=True, exist_ok=True)
    status_doc.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _prepend_status_banner(status_doc: Path, line: str) -> None:
    """Put the alert banner at the top of the status document, once.

    Args:
        status_doc: ``docs/STATUS.md``.
        line: Banner line from :func:`_banner_line`.
    """
    head, rest = _read_status_head(status_doc)
    if any(existing.startswith(ALERT_LINE_PREFIX) for existing in head):
        return
    _write_status_head(status_doc, [line, *head], rest)


def _remove_status_banner(status_doc: Path) -> None:
    """Remove the alert banner from the status document, leaving the rest byte-for-byte.

    Args:
        status_doc: ``docs/STATUS.md``.

    Notes:
        Only the ALERT line is dropped: a standing robots.txt warning is a different fact and stays until
        its own state ends (FR-A1.4).
    """
    head, rest = _read_status_head(status_doc)
    if not any(existing.startswith(ALERT_LINE_PREFIX) for existing in head):
        return
    kept = [line for line in head if not line.startswith(ALERT_LINE_PREFIX)]
    _write_status_head(status_doc, kept, rest)


def _sync_warning_banners(status_doc: Path, warnings: Sequence[str]) -> None:
    """Replace the robots.txt warning block at the top of the status document.

    Args:
        status_doc: ``docs/STATUS.md``.
        warnings: One :data:`WARNING_LINE_PREFIX` line per standing state, in the order to show them.

    Notes:
        Rebuilt rather than added to, so a state that ended cannot leave a stale line behind while another
        still stands — and the block cannot grow one duplicate per run. When the rebuilt block matches what
        is already there, the file is not rewritten at all.
    """
    head, rest = _read_status_head(status_doc)
    alert_lines = [line for line in head if line.startswith(ALERT_LINE_PREFIX)]
    desired = [*alert_lines, *warnings]
    if [line for line in head if line.strip()] == desired:
        return
    _write_status_head(status_doc, desired, rest)


def _attempts_text(attempts: int) -> str:
    """Return "1 attempt" / "2 attempts" for a banner or an ALERTS block (FR-A1.4's wording)."""
    noun = "attempt" if attempts == 1 else "attempts"
    return f"{attempts} {noun}"


def _robots_warning_lines(record: HealthRecord, robots: Sequence[RobotsState]) -> tuple[str, ...]:
    """Return the COLLECTION WARNING lines for every robots.txt state that still stands.

    Args:
        record: The health record after this run.
        robots: What this run learned about each outlet's robots.txt (the source of the failure class and
            the attempt count the banner must name, FR-A1.4).

    Returns:
        One line per standing state, ``robots_unreadable`` first, then a lost file.
    """
    by_source = {state.source_id: state for state in robots}
    lines: list[str] = []
    for source_id, streak in sorted(record.robots_unreadable_streak.items()):
        if streak <= 0:
            continue
        state = by_source.get(source_id)
        detail = ""
        if state is not None:
            reason = state.reason or "unreadable"
            if state.status is not None:
                reason = f"{reason} (HTTP {state.status})"
            detail = f"; {reason}, {_attempts_text(state.attempts or 1)}"
        since = (
            record.robots_unreadable_since.isoformat()
            if record.robots_unreadable_since
            else "this run"
        )
        lines.append(
            f"{WARNING_LINE_PREFIX} - robots_unreadable: {source_id}{detail}; streak {streak}, "
            f"since {since}; the outlet is skipped and its stored robots.txt hash is left as it was."
        )
    for source_id, since in sorted(record.robots_no_rules_lost.items()):
        lines.append(
            f"{WARNING_LINE_PREFIX} - robots_no_rules: {source_id}; answered 4xx although a robots.txt "
            f"was held (since {since}); treated as no restrictions under RFC 9309."
        )
    return tuple(lines)


def _deliver_robots(
    *,
    previous: HealthRecord,
    record: HealthRecord,
    robots: Sequence[RobotsState],
    now: datetime,
    alerts_md: Path,
    status_doc: Path,
    logger: logging.Logger | None,
) -> bool:
    """Deliver this run's robots.txt facts: the warning banner, the ALERTS blocks and a change alarm.

    Args:
        previous: The record as it stood before the run.
        record: The record after the run.
        robots: What this run learned about each outlet's robots.txt.
        now: When the run fired.
        alerts_md: ``ALERTS.md`` at the repository root.
        status_doc: ``docs/STATUS.md``.
        logger: Structured logger; None logs nothing.

    Returns:
        True when a readable robots.txt changed this run — a decision point FR-A1.7 delivers at once.

    Notes:
        A block is appended when a state *begins* (streak 0 → 1, or a held file's first 4xx), never once
        per run while it stands (FR-A1.4, FR-10.1's rule). A state that ends appends a ``cleared:`` block.
        The banner is rebuilt from the record every run, so it cannot go stale while another state stands.
    """
    for source_id, streak in sorted(record.robots_unreadable_streak.items()):
        began = streak == 1 and previous.robots_unreadable_streak.get(source_id, 0) == 0
        ended = streak == 0 and previous.robots_unreadable_streak.get(source_id, 0) > 0
        if began:
            state = _state_for(robots, source_id)
            _append_alerts_block(
                alerts_md,
                f"{now.isoformat()} - robots_unreadable: {source_id}",
                (
                    f"reason: {state.reason if state and state.reason else 'unreadable'}",
                    f"status: {state.status if state and state.status is not None else 'none'}",
                    f"attempts: {_attempts_text(state.attempts if state else 1)}",
                    "stored_robots_hash: unchanged (a failed read is not evidence about the file)",
                ),
            )
        elif ended:
            _append_alerts_block(
                alerts_md,
                f"{now.isoformat()} - robots_unreadable: cleared",
                (
                    f"source_id: {source_id}",
                    f"previous_streak: {previous.robots_unreadable_streak.get(source_id, 0)}",
                    f"cleared: robots.txt read again at {now.isoformat()}",
                ),
            )

    lost_before = set(previous.robots_no_rules_lost)
    lost_now = set(record.robots_no_rules_lost)
    for source_id in sorted(lost_before - lost_now):
        _append_alerts_block(
            alerts_md,
            f"{now.isoformat()} - robots_no_rules: cleared",
            (f"source_id: {source_id}", "cleared: the outlet answers robots.txt again"),
        )
    for source_id in sorted(lost_now - lost_before):
        state = _state_for(robots, source_id)
        _append_alerts_block(
            alerts_md,
            f"{now.isoformat()} - robots_no_rules: {source_id}",
            (
                "reason: a robots.txt we held has stopped answering",
                f"status: {state.status if state and state.status is not None else '4xx'}",
                "stored_robots_hash: unchanged (no body was read)",
            ),
        )

    changed = False
    for state in robots:
        if state.state != ROBOTS_CHANGED:
            continue
        changed = True
        action = "halt" if state.source_id == "formula" else "honour"
        _append_alerts_block(
            alerts_md,
            f"{now.isoformat()} - robots_changed: {state.source_id}",
            (
                "reason: a readable robots.txt differs from the stored one",
                f"action: {action}",
                "stored_robots_hash: "
                + ("not written (halted for George)" if action == "halt" else "updated"),
            ),
        )

    _sync_warning_banners(status_doc, _robots_warning_lines(record, robots))
    return changed


def _state_for(robots: Sequence[RobotsState], source_id: str) -> RobotsState | None:
    """Return this run's robots state for one outlet, or None when it has none."""
    return next((state for state in robots if state.source_id == source_id), None)


def conclude_run(
    *,
    outcome: str,
    now: datetime,
    health_path: Path,
    marker_path: Path,
    alerts_md: Path,
    status_doc: Path,
    zero_stored: Mapping[str, bool] | None = None,
    robots: Sequence[RobotsState] = (),
    logger: logging.Logger | None = None,
) -> Conclusion:
    """Record one run's health, raise or clear the alert, and return the conclusion (FR-10, FR-10.1, A1).

    Args:
        outcome: ``success``, ``partial``, ``error``, ``locked`` or ``blocked``.
        now: When the run fired (naive UTC).
        health_path: ``data/collection-health.json``.
        marker_path: ``data/COLLECTION-ALERT.txt``.
        alerts_md: ``ALERTS.md`` at the repository root.
        status_doc: ``docs/STATUS.md``.
        zero_stored: Per outlet, whether this run answered with a readable listing and stored nothing.
        robots: What this run learned about each outlet's robots.txt (SPEC-024 A1).
        logger: Structured logger; None logs nothing.

    Returns:
        The state written, the reason when this run raised an alert (or changed a robots.txt, FR-A1.7), and
        whether it cleared one.

    Notes:
        Clearing happens only on a clean run: a locked or partial run after an alert leaves the alert
        standing, because neither "the database was busy" nor "one robots.txt was unreadable" is evidence
        that the failure is over.

        The health file is written even when the alert is raised, and it is written before any banner or
        alert document is delivered: the next run reads this record to decide whether the alert still
        stands, and a file that stopped updating would make a three-day streak of locks invisible. A failed
        STATUS.md write after this point leaves the counters persisted and the run visibly failed.
    """
    previous = read_health(health_path)
    record = update_health(
        previous, outcome=outcome, now=now, zero_stored=zero_stored, robots=robots
    )

    alert_reason: str | None = None
    cleared = False
    cleared_since: datetime | None = None
    alerted_before = previous.alerted_since

    if record.last_outcome == OUTCOME_SUCCESS and alerted_before is not None:
        cleared = True
        cleared_since = alerted_before
        record = replace(record, alerted_since=None)
    else:
        alert_reason = alert_reason_for(record, now=now)
        if alert_reason is not None:
            record = replace(record, alerted_since=now)

    # FR-10 / FR-10.1: persist the counters before delivering banners and alerts. A STATUS.md write
    # that fails (permissions, integrity label) must not freeze last_run_at or repeat alerts forever.
    write_health(health_path, record)

    if cleared and cleared_since is not None:
        if marker_path.is_file():
            marker_path.unlink()
        _remove_status_banner(status_doc)
        _append_alerts_block(
            alerts_md,
            f"{now.isoformat()} - cleared",
            (
                f"alerted_since: {cleared_since.isoformat()}",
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
                alerted_since=cleared_since.isoformat(),
            )
    elif alert_reason is not None:
        _write_marker(marker_path, alert_reason, record, now)
        _prepend_status_banner(status_doc, _banner_line(alert_reason, record, now))
        last_success = record.last_success_at.isoformat() if record.last_success_at else "none"
        _append_alerts_block(
            alerts_md,
            f"{now.isoformat()} - alert: {alert_reason}",
            (
                f"reason: {alert_reason}",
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
                reason=alert_reason,
                consecutive_failures=record.consecutive_failures,
                last_success_at=record.last_success_at.isoformat()
                if record.last_success_at
                else None,
            )

    changed = _deliver_robots(
        previous=previous,
        record=record,
        robots=robots,
        now=now,
        alerts_md=alerts_md,
        status_doc=status_doc,
        logger=logger,
    )
    reason = alert_reason
    if reason is None and changed:
        # FR-A1.7: a readable change is a decision point, delivered at once, not averaged over three days.
        reason = REASON_ROBOTS_CHANGED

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
