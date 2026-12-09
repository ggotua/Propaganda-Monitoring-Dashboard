"""Retire stored Imedi pages that now answer the "news not found" template (SPEC-022 A1, FR-A1.2).

A1 makes ingest reject that template (FR-A1.1), but the rows stored *before* the rule still sit in
``publications`` and inflate every denominator. This script re-reads each stored page that has no
cached body, asks the pipeline's own :func:`gtaf.domain.web.imedi_article_absent`, and marks the
pages it recognises ``status = 'gone'``. It never deletes a row and never touches a page that still
carries an article, a weather stub or any other structural page: FR-A1.4 keeps those in the
denominator.

Read-only by default. Without ``--apply`` it prints the verdicts and writes nothing; with
``--apply`` it performs the single ``UPDATE`` per recognised page. One writer at a time (D-005).

Usage::

    python scripts/retire_imedi_gone.py
    python scripts/retire_imedi_gone.py --apply --delay 2
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

from gtaf.domain.web import PUBLICATION_ACTIVE_STATUS, WebFetchError, imedi_article_absent
from gtaf.infrastructure.web_fetch import BrowserFetcher

DB = Path("data/gtaf.duckdb")
BODY_ROOT = Path("data/web-body")


def schema_version() -> str:
    """Return the database's recorded schema version.

    Returns:
        The ``schema_version`` value from ``schema_meta``.

    Raises:
        SystemExit: If the database cannot be read or records no version.
    """
    try:
        conn = duckdb.connect(str(DB), read_only=True)
        try:
            row = conn.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()
        finally:
            conn.close()
    except duckdb.Error as exc:
        raise SystemExit(f"cannot read {DB}: {exc}") from exc
    if row is None:
        raise SystemExit(f"{DB} records no schema_version; run `gtaf init-db` first")
    return str(row[0])


def uncached_active_rows(source: str, start: str, end: str) -> list[tuple[str, str, str]]:
    """Return the source's active, dated, in-window publications with no cached body.

    Args:
        source: Source id to re-read.
        start: First day of the window (ISO date).
        end: Last day of the window, inclusive (ISO date).

    Returns:
        ``(publication_id, url, published_on)`` per uncached publication.

    Notes:
        A page with a cached body already proved it was an article when the body was extracted, so
        only the uncached remainder is re-read. That keeps the pass to the population the finding
        is about instead of re-fetching the whole outlet.
    """
    conn = duckdb.connect(str(DB), read_only=True)
    try:
        rows = conn.execute(
            "SELECT publication_id, url, CAST(published_at AS DATE) FROM publications "
            "WHERE source_id = ? AND published_at IS NOT NULL "
            "AND CAST(published_at AS DATE) BETWEEN ? AND ? AND status = ? "
            "ORDER BY published_at, publication_id",
            [source, start, end, PUBLICATION_ACTIVE_STATUS],
        ).fetchall()
    finally:
        conn.close()
    return [
        (str(publication_id), str(url), str(day))
        for publication_id, url, day in rows
        if not (BODY_ROOT / f"{publication_id}.txt").is_file()
    ]


def mark_gone(publication_ids: list[str]) -> int:
    """Mark the given publications ``gone`` in one transaction.

    Args:
        publication_ids: Rows recognised as the absent-article template.

    Returns:
        Rows changed by the update.
    """
    if not publication_ids:
        return 0
    conn = duckdb.connect(str(DB))
    try:
        conn.execute("BEGIN TRANSACTION")
        changed = 0
        for publication_id in publication_ids:
            changed += conn.execute(
                "UPDATE publications SET status = 'gone' WHERE publication_id = ?",
                [publication_id],
            ).fetchone()[0]
        conn.execute("COMMIT")
    finally:
        conn.close()
    return changed


def main() -> int:
    """Re-read the uncached pages and retire the absent-article ones."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="imedi", help="source id to re-read (default: imedi)")
    parser.add_argument("--start", default="2026-10-01", help="window start, ISO date")
    parser.add_argument("--end", default="2026-11-30", help="window end, ISO date (inclusive)")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between requests")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write status = 'gone' for recognised pages (default: print only)",
    )
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    version = schema_version()
    if version != "19":
        print(f"schema_version is {version}; this script needs 19 (run `gtaf init-db`)")
        return 1

    rows = uncached_active_rows(args.source, args.start, args.end)
    print(
        f"# retire {args.source}: {len(rows)} active uncached in-window page(s), "
        f"{'APPLY' if args.apply else 'dry run'} at {args.delay}s"
    )
    fetcher = BrowserFetcher(delay_s=args.delay)
    tally: dict[str, int] = {}
    gone: list[str] = []
    for publication_id, url, day in rows:
        try:
            if not fetcher.allowed(url):
                verdict = "robots-blocked"
            else:
                page = fetcher.get(url)
                verdict = "absent(gone)" if imedi_article_absent(page) else "article(stays active)"
        except WebFetchError as exc:
            verdict = f"fetch-error:{type(exc).__name__}"
        tally[verdict] = tally.get(verdict, 0) + 1
        if verdict == "absent(gone)":
            gone.append(publication_id)
        print(f"  {day}  {publication_id}  {verdict}")

    print("## tally")
    for key in sorted(tally, key=lambda k: -tally[k]):
        print(f"  {tally[key]:4d}  {key}")

    if args.apply:
        changed = mark_gone(gone)
        print(f"marked {changed} publication(s) status='gone'")
    else:
        print(
            f"dry run: {len(gone)} publication(s) would be marked status='gone' "
            f"(re-run with --apply)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
