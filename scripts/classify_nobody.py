"""Read-only classifier for a source's in-window publications that have no cached body.

Samples up to ``--limit`` of them (spread evenly across the list), fetches each once at the
source's polite floor, and reports whether the page is a STRUCTURAL no-prose page (video /
embed / teaser / gone) or an EXTRACTOR DEFECT (the page clearly carries article prose in
``<p>`` tags that :func:`gtaf.domain.web.extract_body` still returns empty). It writes nothing
to the database or the cache -- it only prints evidence. It does not change any code; the
proposal is left to a human.

Usage::

    python scripts/classify_nobody.py --source postv --limit 30 --delay 2
    python scripts/classify_nobody.py --source rustavi2 --limit 30 --delay 6
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import duckdb

from gtaf.domain.web import (
    FULL_BODY_PARAGRAPH_MIN,
    PUBLICATION_ACTIVE_STATUS,
    WebFetchError,
    _is_markup,
    _is_navigation,
    _is_teaser,
    clean_text,
    extract_body,
    extract_excerpt,
)
from gtaf.infrastructure.web_fetch import BrowserFetcher

DB = "data/gtaf.duckdb"
BODY_ROOT = Path("data/web-body")
START = "2026-10-01"
END = "2026-11-30"

TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.DOTALL | re.IGNORECASE)
PGRAPH = re.compile(r"<p[^>]*>(.*?)</p>", re.DOTALL | re.IGNORECASE)
VIDEO_MARKERS = ("<video", "<iframe", "og:video", "youtube.com/embed", "player.vimeo")


def _articleish_prose(page: str) -> int:
    """Characters of article-like prose ANYWHERE on the page, using the extractor's own filters.

    A paragraph counts only if it survives the same markup / navigation / teaser filters that
    :func:`gtaf.domain.web.extract_body` applies -- but WITHOUT the article-region restriction. So a
    non-zero result means real article prose exists on the page that the region selector missed (an
    extractor defect); zero means there is no server-rendered article prose at all (structural: the
    body is a video/live widget or JavaScript-rendered). Counting raw ``<p>`` length instead would
    count the site menu and the "enable JavaScript" placeholder as prose -- a false defect.
    """
    total = 0
    for raw in PGRAPH.findall(page):
        text = clean_text(raw)
        if len(text) <= FULL_BODY_PARAGRAPH_MIN:
            continue
        if _is_markup(text) or _is_navigation(text) or _is_teaser(text):
            continue
        if any(m in text for m in (".", ",", "!", "?", "—")):
            total += len(text)
    return total


def _title(page: str) -> str:
    match = TITLE.search(page)
    return clean_text(match.group(1))[:80] if match else ""


def _uncached_in_window(source: str) -> list[tuple[str, str, str]]:
    conn = duckdb.connect(DB, read_only=True)
    try:
        rows = conn.execute(
            "SELECT publication_id, url, CAST(published_at AS DATE) FROM publications "
            "WHERE source_id=? AND published_at IS NOT NULL "
            "AND CAST(published_at AS DATE) BETWEEN ? AND ? AND status = ? "
            "ORDER BY published_at, publication_id",
            [source, START, END, PUBLICATION_ACTIVE_STATUS],
        ).fetchall()
    finally:
        conn.close()
    return [
        (str(pid), str(url), str(day))
        for pid, url, day in rows
        if not (BODY_ROOT / f"{pid}.txt").is_file()
    ]


def _evenly(items: list, limit: int) -> list:
    if len(items) <= limit:
        return items
    step = len(items) / float(limit)
    return [items[int(i * step)] for i in range(limit)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--delay", type=float, default=2.0)
    args = parser.parse_args()
    # Page titles are Georgian; write them as UTF-8 so a cp1251 console (or a file) keeps them.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    uncached = _uncached_in_window(args.source)
    sample = _evenly(uncached, args.limit)
    fetcher = BrowserFetcher(delay_s=args.delay)

    tally: dict[str, int] = {}
    print(
        f"# classify {args.source}: {len(uncached)} uncached in-window, sampling {len(sample)} at {args.delay}s"
    )
    print(f"{'#':>3} {'date':10} {'id':12} {'prose':>6} {'body':>5} {'exc':>5} vid  class | title")
    for index, (pid, url, day) in enumerate(sample, 1):
        try:
            if not fetcher.allowed(url):
                cls = "robots-blocked"
                print(f"{index:3d} {day:10} {pid:12} {'-':>6} {'-':>5} {'-':>5}  -  {cls}")
                tally[cls] = tally.get(cls, 0) + 1
                continue
            page = fetcher.get(url)
        except WebFetchError as exc:
            cls = f"gone/error:{type(exc).__name__}"
            print(f"{index:3d} {day:10} {pid:12} {'-':>6} {'-':>5} {'-':>5}  -  {cls}")
            tally[cls] = tally.get(cls, 0) + 1
            continue

        body = extract_body(page)
        excerpt = extract_excerpt(page)
        prose = _articleish_prose(page)
        lowered = page.lower()
        has_video = any(m in lowered for m in VIDEO_MARKERS)
        needs_js = "enable javascript" in lowered or (
            "javascript" in lowered and "იტვირთება" in page
        )
        if body:
            cls = "recovered-now(prose)"
        elif prose >= 200:
            cls = "EXTRACTOR-DEFECT"
        elif has_video:
            cls = "structural:video/embed"
        elif needs_js:
            cls = "structural:js-rendered"
        else:
            cls = "structural:thin/gone"
        tally[cls] = tally.get(cls, 0) + 1
        print(
            f"{index:3d} {day:10} {pid:12} {prose:6d} {len(body):5d} {len(excerpt):5d} "
            f"{'Y' if has_video else 'n':>3}  {cls} | {_title(page)}"
        )

    print("## tally")
    for key in sorted(tally, key=lambda k: -tally[k]):
        print(f"{tally[key]:3d}  {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
