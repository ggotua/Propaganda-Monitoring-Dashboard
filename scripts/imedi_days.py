"""Read-only Imedi day-gap diagnostic (2026-10-01..2026-11-30). Writes nothing.

Answers the question put to the docs: which days in the window have no Imedi
publication, and is that because the sitemap *snapshot lacks those ids* or because the
sitemap route *skipped* them. Uses only the database (read-only) and the saved sitemap
snapshot + route cursor on disk; it makes **no** network request and starts no walk.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import duckdb

DB = "data/gtaf.duckdb"
START = dt.date(2026, 10, 1)
END = dt.date(2026, 11, 30)
SNAP_DIR = Path("data/raw/imedi-sitemap")
CURSOR = Path("data/backfill/imedi-sitemap-route.json")
# Imedi article ids are numeric and appear as a path segment in the url.
NUM = re.compile(r"/(\d{4,})(?:/|$)")


def _days(a: dt.date, b: dt.date) -> list[dt.date]:
    out: list[dt.date] = []
    d = a
    while d <= b:
        out.append(d)
        d += dt.timedelta(days=1)
    return out


def main() -> int:
    conn = duckdb.connect(DB, read_only=True)
    try:
        per = dict(
            conn.execute(
                "SELECT CAST(published_at AS DATE) d, count(*) FROM publications "
                "WHERE source_id='imedi' AND published_at IS NOT NULL "
                "AND CAST(published_at AS DATE) BETWEEN ? AND ? "
                "GROUP BY d ORDER BY d",
                [START, END],
            ).fetchall()
        )
        rows = conn.execute(
            "SELECT publication_id, url FROM publications "
            "WHERE source_id='imedi' AND published_at IS NOT NULL "
            "AND CAST(published_at AS DATE) BETWEEN ? AND ?",
            [START, END],
        ).fetchall()
    finally:
        conn.close()

    window = _days(START, END)
    covered = sorted(per)
    missing = [d for d in window if d not in per]

    print(f"# Imedi day-gap diagnostic {START}..{END}")
    print(
        f"window_days={len(window)} covered_days={len(covered)} "
        f"missing_days={len(missing)} in_window_pubs={sum(per.values())}"
    )
    print("## per-day counts (covered)")
    for d in covered:
        print(f"{d}\t{per[d]}")

    stored_nums: set[int] = set()
    for _pid, url in rows:
        match = NUM.search(url or "")
        if match:
            stored_nums.add(int(match.group(1)))

    snap_ids: set[int] = set()
    snap_files = sorted(SNAP_DIR.glob("*.xml"))
    for path in snap_files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for loc in re.findall(r"<loc>(.*?)</loc>", text):
            match = NUM.search(loc)
            if match:
                snap_ids.add(int(match.group(1)))

    print("## sitemap snapshot")
    print(f"snapshot_files={len(snap_files)}")
    if snap_files:
        latest = snap_files[-1]
        print(f"latest_xml={latest.name}")
        sidecar = latest.with_suffix(".json")
        if sidecar.exists():
            try:
                print("sidecar=" + json.dumps(json.loads(sidecar.read_text("utf-8")), ensure_ascii=False))
            except (OSError, json.JSONDecodeError):
                print("sidecar=<unreadable>")

    if snap_ids:
        lo, hi = min(snap_ids), max(snap_ids)
        stored_in_range = {n for n in stored_nums if lo <= n <= hi}
        print(f"sitemap_ids={len(snap_ids)} min_id={lo} max_id={hi}")
        print(
            f"stored_numeric_ids_in_window={len(stored_nums)} "
            f"stored_within_sitemap_range={len(stored_in_range)}"
        )
        print(f"sitemap_ids_not_stored={len(snap_ids - stored_in_range)}")
        example = sorted(snap_ids - stored_in_range)[:15]
        print(f"example_sitemap_ids_not_stored={example}")

    print("## sitemap-route cursor")
    if CURSOR.exists():
        try:
            print("cursor=" + json.dumps(json.loads(CURSOR.read_text("utf-8")), ensure_ascii=False))
        except (OSError, json.JSONDecodeError):
            print("cursor=<unreadable>")
    else:
        print("cursor=absent")

    print("## missing days")
    for d in missing:
        print(d)
    print(f"## missing_count={len(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
