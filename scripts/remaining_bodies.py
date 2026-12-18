"""Read-only: per-source count of dated in-window publications with no cached body.

Prints one line per source:  ``source_id<TAB>remaining<TAB>in_window_total``.
``remaining`` is the number of dated publications in the window whose
``data/web-body/<id>.txt`` does not exist -- exactly what a bodies pass would still
try. The unattended chain (``scripts/run_body_backfill_chain.ps1``) reads this to decide
whether a source is done and whether a pass is still making progress. Writes nothing.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from gtaf.domain.web import PUBLICATION_ACTIVE_STATUS

DB = "data/gtaf.duckdb"
BODY_ROOT = Path("data/web-body")
START = "2026-10-01"
END = "2026-11-30"


def main() -> int:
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
    missing: dict[str, int] = {}
    for source_id, publication_id in rows:
        sid = str(source_id)
        total[sid] = total.get(sid, 0) + 1
        if not (BODY_ROOT / f"{publication_id}.txt").is_file():
            missing[sid] = missing.get(sid, 0) + 1
    for sid in sorted(total):
        print(f"{sid}\t{missing.get(sid, 0)}\t{total[sid]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
