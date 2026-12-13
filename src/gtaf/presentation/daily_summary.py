"""Console summary of a daily web collection run (SPEC-024 FR-8).

A human reading the log after a scheduled run needs a *state*, not a success message: which day each
outlet now holds, what this run yielded, how many bodies it cached and how large the cache is.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from gtaf.application.daily_web import DailyRun, SourceRun
from gtaf.domain.web import WebSource

STATUS_LABELS = {
    "ok": "ok",
    "blocked": "blocked",
    "refused": "refused",
    "robots_unreadable": "robots unreadable (skipped)",
    "error": "ERROR",
    "paused": "paused (budget)",
    "not_run": "not run (budget)",
}


def _status_text(run: SourceRun) -> str:
    """Return the one-line status of an outlet's run.

    Args:
        run: The outlet's result.

    Returns:
        The status label, with the reason and the shortfall flag appended when they apply.
    """
    text = STATUS_LABELS.get(run.status, run.status)
    if run.detail:
        text = f"{text}: {run.detail}"
    if run.shortfall:
        held = run.newest_after.isoformat() if run.newest_after else "nothing"
        text = f"{text} - SHORTFALL, holds from {held}"
    return text


def render_daily_summary(
    run: DailyRun,
    sources: Sequence[WebSource],
    cache_counts: Mapping[str, int],
) -> str:
    """Render the run's per-outlet state and its totals.

    Args:
        run: The finished run.
        sources: The outlets as stored *after* the run, so ``coverage_from`` is the day actually held.
        cache_counts: The body cache's version distribution (``WebBodyCache.versions()``).

    Returns:
        The summary as one block of text, ready to print.

    Notes:
        ``coverage_from`` comes from the source row rather than from this run: it records the earliest
        day ever held, which is what a reader comparing a report's window against the corpus needs
        (FR-3, FR-8).
    """
    coverage = {source.source_id: source.coverage_from for source in sources}
    lines = [
        f"daily web collection started {run.started_at.isoformat()} "
        f"({run.requests} of {run.max_requests} requests, outcome {run.outcome})",
        "",
        f"{'source':12} {'earliest held':>13} {'yield':>6} {'stored':>7} {'text':>5} "
        f"{'bodies':>6} {'req':>4} {'newest':>11}  status",
    ]
    for entry in run.sources:
        earliest = coverage.get(entry.source_id)
        earliest_text = earliest.isoformat() if earliest else "-"
        yield_text = f"{entry.yield_pct:.0f}%" if entry.yield_pct is not None else "-"
        newest_text = entry.newest_after.isoformat() if entry.newest_after else "-"
        lines.append(
            f"{entry.source_id:12} {earliest_text:>13} {yield_text:>6} {entry.stored:>7} "
            f"{entry.with_text:>5} {entry.bodies_cached:>6} {entry.requests:>4} "
            f"{newest_text:>11}  {_status_text(entry)}"
        )
    total_bodies = sum(cache_counts.values())
    versions = (
        ", ".join(f"v{version}={count}" for version, count in cache_counts.items()) or "empty"
    )
    lines.extend(
        [
            "",
            f"this run: {run.stored} publications stored, {run.bodies_cached} bodies cached, "
            f"{run.requests} requests",
            f"body cache holds: {total_bodies} bodies ({versions})",
            f"requests spent: {run.requests} of {run.max_requests}"
            + (" - the run paused and will resume from the same cursors" if run.paused else ""),
            "",
            "Publications are a separate corpus: counts here are never added to broadcast segments (D-034).",
        ]
    )
    lines.extend(_unreadable_lines(run))
    return "\n".join(lines)


def _unreadable_lines(run: DailyRun) -> list[str]:
    """Return one closing line per outlet skipped as ``robots_unreadable`` (SPEC-024 A1 FR-A1.4).

    Args:
        run: The finished run.

    Returns:
        The lines FR-A1.4 requires the run summary to end with, empty when no outlet was skipped.

    Notes:
        The line names the failure class, the attempt count and what was *not* done (the hash was left
        alone), because the 2026-12-11 run's record said "robots changed" and nobody could reproduce it.
    """
    return [
        f"robots_unreadable: {entry.source_id} - {entry.detail}; skipped, stored robots.txt hash kept"
        for entry in run.sources
        if entry.status == "robots_unreadable"
    ]
