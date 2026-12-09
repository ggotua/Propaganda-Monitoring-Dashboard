"""Read-only: per-source body coverage for the in-window dated publications.

For each source in the window 2026-10-01..2026-11-30 it prints:
    source, in_window, uncached, with_prose, empty_cached, coverage%

``coverage`` is ``with_prose / in_window`` -- the same denominator the agenda's
``body_coverage`` gate uses. ``uncached`` counts publications with no body file (what a
bodies pass would still attempt); ``empty_cached`` is a deliberately empty body (never
written by write_once, so normally 0) and is reported separately so a miss and an empty
capture stay distinct. Writes nothing.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from gtaf.domain.web import PUBLICATION_ACTIVE_STATUS
from gtaf.infrastructure.web_body_cache import WebBodyCache

DB = "data/gtaf.duckdb"
START = "2026-10-01"
END = "2026-11-30"


def main() -> int:
    cache = WebBodyCache(Path("data/web-body"))
    conn = duckdb.connect(DB, read_only=True)
    try:
        rows = conn.execute(
            "SELECT source_id, publication_id FROM publications "
            "WHERE published_at IS NOT NULL "
            "AND CAST(published_at AS DATE) BETWEEN ? AND ? AND status = ? "
            "ORDER BY source_id",
            [START, END, PUBLICATION_ACTIVE_STATUS],
        ).fetchall()
    finally:
        conn.close()

    total: dict[str, int] = {}
    uncached: dict[str, int] = {}
    with_prose: dict[str, int] = {}
    empty: dict[str, int] = {}
    for source_id, publication_id in rows:
        sid = str(source_id)
        pid = str(publication_id)
        total[sid] = total.get(sid, 0) + 1
        body = cache.read(pid)
        if body is None:
            uncached[sid] = uncached.get(sid, 0) + 1
        elif body.strip():
            with_prose[sid] = with_prose.get(sid, 0) + 1
        else:
            empty[sid] = empty.get(sid, 0) + 1

    print(
        f"{'source':12} {'in_window':>9} {'uncached':>8} {'prose':>7} {'empty':>6} {'coverage':>9}"
    )
    grand_total = 0
    grand_prose = 0
    for sid in sorted(total):
        n = total[sid]
        grand_total += n
        grand_prose += with_prose.get(sid, 0)
        pct = (100.0 * with_prose.get(sid, 0) / n) if n else 0.0
        print(
            f"{sid:12} {n:9d} {uncached.get(sid, 0):8d} {with_prose.get(sid, 0):7d} "
            f"{empty.get(sid, 0):6d} {pct:8.2f}%"
        )
    overall = (100.0 * grand_prose / grand_total) if grand_total else 0.0
    print(f"{'TOTAL':12} {grand_total:9d} {'':>8} {grand_prose:7d} {'':>6} {overall:8.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
