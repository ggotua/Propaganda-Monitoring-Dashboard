"""Read-only: the pilot window's coverage (D-053), per outlet and per day.

``docs/COVERAGE-REPORT-PILOT.md`` is produced from this script. The window is the pilot
month 2026-11-01..2026-11-30 -- the first deliverable and the baseline every later
"change versus previous period" figure compares against (D-053).

For each source it prints the active publications in the window, the days covered, first
and last publication, the rows A1 retired (``status = 'gone'``), the source's undated
active rows, the cached bodies and the coverage percentage, then a per-day matrix for the
six outlets and each outlet's daily min/median/mean/max (the volume SPEC-024's budget is
derived from). Every denominator filters ``status = active`` (SPEC-022 A1, FR-A1.3).

Writes nothing: one connection, ``read_only=True``, and bodies are read from the cache.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import duckdb

from gtaf.domain.web import PUBLICATION_ACTIVE_STATUS
from gtaf.infrastructure.web_body_cache import WebBodyCache

DB = "data/gtaf.duckdb"
START = date(2026, 11, 1)
END = date(2026, 11, 30)
RETIRED_STATUS = "gone"
SIX = ("imedi", "tvpirveli", "rustavi2", "postv", "gpb", "formula")
ORDER = (*SIX, "netgazeti", "publika", "civil")
SIX_LABELS = {
    "imedi": "Imedi",
    "tvpirveli": "TV Pirveli",
    "rustavi2": "Rustavi 2",
    "postv": "POSTV",
    "gpb": "GPB",
    "formula": "Formula",
}


def main() -> int:
    cache = WebBodyCache(Path("data/web-body"))
    conn = duckdb.connect(DB, read_only=True)
    try:
        sources = conn.execute("SELECT source_id, name_en, leaning FROM sources").fetchall()
        rows = conn.execute(
            "SELECT publication_id, source_id, published_at, status, body_chars FROM publications"
        ).fetchall()
    finally:
        conn.close()

    name = {str(sid): str(name_en) for sid, name_en, _ in sources}
    leaning = {str(sid): str(lean) for sid, _, lean in sources}

    days = [START + timedelta(days=i) for i in range((END - START).days + 1)]
    seen: dict[str, set[date]] = defaultdict(set)
    daily: dict[str, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    n: dict[str, int] = defaultdict(int)
    gone: dict[str, int] = defaultdict(int)
    undated: dict[str, int] = defaultdict(int)
    bodies: dict[str, int] = defaultdict(int)
    no_text: dict[str, int] = defaultdict(int)
    first: dict[str, object] = {}
    last: dict[str, object] = {}

    for pid, sid, published, status, body_chars in rows:
        source = str(sid)
        if published is None:
            if status == PUBLICATION_ACTIVE_STATUS:
                undated[source] += 1
            continue
        day = published.date()
        if status == RETIRED_STATUS and START <= day <= END:
            gone[source] += 1
            continue
        if status != PUBLICATION_ACTIVE_STATUS or not (START <= day <= END):
            continue
        n[source] += 1
        seen[source].add(day)
        daily[source][day] += 1
        first[source] = min(first[source], published) if source in first else published
        last[source] = max(last[source], published) if source in last else published
        body = cache.read(str(pid))
        if body is not None and body.strip():
            bodies[source] += 1
        elif body_chars == 0:
            no_text[source] += 1

    print(f"pilot window {START} .. {END}\n")
    print(
        "| source | leaning | publications | first | last | days | gone | undated | bodies | cov |"
    )
    print("|---|---|---:|---|---|---:|---:|---:|---:|---:|")
    for source in ORDER:
        total = n[source]
        if not total:
            print(
                f"| {name.get(source, source)} (`{source}`) | {leaning.get(source, '?')} | "
                f"0 | n/a | n/a | 0 | {gone[source]} | {undated[source]} | 0 | n/a |"
            )
            continue
        pct = 100.0 * bodies[source] / total
        print(
            f"| {name.get(source, source)} (`{source}`) | {leaning.get(source, '?')} | "
            f"{total:,} | "
            f"{first[source]:%Y-%m-%d %H:%M} | {last[source]:%Y-%m-%d %H:%M} | "
            f"{len(seen[source])} / {len(days)} | {gone[source]} | {undated[source]} | "
            f"{bodies[source]:,} | {pct:.2f} % |"
        )

    six_total = sum(n[s] for s in SIX)
    six_bodies = sum(bodies[s] for s in SIX)
    print(
        f"\nsix outlets: {six_total:,} publications, {six_bodies:,} bodies, "
        f"{100.0 * six_bodies / six_total:.2f} %"
    )

    print("\n| day | " + " | ".join(SIX_LABELS[s] for s in SIX) + " | total |")
    print("|---|" + "---:|" * (len(SIX) + 1))
    for day in days:
        values = [daily[s].get(day, 0) for s in SIX]
        print(
            f"| {day.isoformat()} | " + " | ".join(str(v) for v in values) + f" | {sum(values)} |"
        )

    totals = [sum(daily[s].get(day, 0) for s in SIX) for day in days]
    print(
        f"\nday totals: min {min(totals)} · median {statistics.median(totals)} · max {max(totals)}"
    )

    print("\nper outlet, days with any publication:")
    for source in SIX:
        counts = [c for day, c in sorted(daily[source].items()) if c]
        if not counts:
            print(f"- {source}: none")
            continue
        print(
            f"- {source}: days {len(counts)} · min {min(counts)} · "
            f"median {statistics.median(counts)} · mean {statistics.mean(counts):.1f} · "
            f"max {max(counts)} · total {sum(counts)}"
        )

    print("\nmissing days in the window:")
    for source in ORDER:
        missing = [day.isoformat() for day in days if not daily[source].get(day)]
        state = f"{len(missing)} missing ({', '.join(missing)})" if missing else "none"
        print(f"- {source}: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
