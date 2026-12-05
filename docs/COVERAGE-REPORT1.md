# Coverage report 1 — six outlets and the independent sites, 2026-10-01 … 2026-11-30

Measured **2026-12-04** against `data/gtaf.duckdb` (schema version **16**), read-only, after all three FR-8 backfill
cursors reported `complete`. Corpus at measurement: **10,847 publications** across nine sources; **10,239** of them
fall inside the window.

**Headline: three of the six outlets cover the window, three do not.** GPB, POSTV and Formula hold a publication on
every one of the window's 61 days. Imedi holds nine days, TV Pirveli two, Rustavi 2 two, and the independent sites
one to three. A six-outlet weekly table is therefore only possible because *three* outlets fill it; the other three
contribute a November sliver each.

## 1. Corpus inside the window

| Source | Leaning | Publications in window | Share of window | First stored (in window) | Last stored (in window) | Days with a publication | Undated | With an excerpt (`body_chars > 0`) | Excerpt share | Recorded yield |
|---|---|---|---|---|---|---|---|---|---|---|
| GPB (First Channel) | pro-government | **5,552** | 54.2 % | 2026-10-01 05:22 | 2026-11-30 22:12 | **61 / 61** | 0 | 5,407 | 97.4 % | not recorded |
| POSTV | pro-government | **2,043** | 20.0 % | 2026-10-01 06:19 | 2026-11-30 20:22 | **61 / 61** | 0 | 1,655 | 81.0 % | not recorded |
| Imedi | pro-government | 1,028 | 10.0 % | 2026-11-12 20:05 | 2026-11-28 06:15 | 9 / 61 | **1** | 920 | 89.5 % | not recorded |
| Formula | opposition | 897 | 8.8 % | 2026-10-01 07:01 | 2026-11-30 19:28 | **61 / 61** | 0 | 876 | 97.7 % | not recorded |
| TV Pirveli | opposition | 670 | 6.5 % | 2026-11-27 00:00 | 2026-11-28 00:00 | 2 / 61 | 0 | 662 | 98.8 % | not recorded |
| Netgazeti | independent | 32 | 0.3 % | 2026-11-26 10:21 | 2026-11-28 08:16 | 3 / 61 | 0 | 31 | 96.9 % | not recorded |
| Rustavi 2 | pro-government | 16 | 0.2 % | 2026-11-27 17:08 | 2026-11-28 08:59 | 2 / 61 | 0 | 16 | 100.0 % | not recorded |
| Publika | independent | 1 | 0.01 % | 2026-11-27 18:41 | 2026-11-27 18:41 | 1 / 61 | 0 | 1 | 100.0 % | not recorded |
| Civil.ge | independent | 0 | — | — | — | 0 / 61 | 0 | 0 | — | not recorded |

Total inside the window: **10,239**. Four pro-government outlets hold 8,639 (84.4 %) and the two opposition outlets
1,567 (15.3 %); the independents hold 33.

"Undated" counts a stored publication with `published_at IS NULL` (FR-9 stores it, counts it, and drops it from weekly
shares). One Imedi row is undated: it has no date, so it is inside no week and no range, which is why Imedi's corpus
count is 1,029 while its in-window count is 1,028.

**The yield column is empty because nothing wrote it.** `sources.yield_pct` is NULL for all nine sources: the FR-8
backfill walks store publications and never compute discovered-versus-stored yield (SPEC-020 FR-6), so no run has
recorded one. The excerpt share above is *not* yield — it asks whether an excerpt was stored at all, not whether a
discovered article yielded text.

## 2. Publications per week per outlet

Monday-start weeks. The first column holds only 2026-10-01 … 2026-10-04 (4 days) and the last only 2026-11-30
(1 day), because the window opens on a Thursday and closes on a Monday.

| Source | Sep 28 (4 d) | Oct 5 | Oct 12 | Oct 19 | Oct 26 | Nov 2 | Nov 9 | Nov 16 | Nov 23 | Nov 30 (1 d) |
|---|---|---|---|---|---|---|---|---|---|---|
| GPB | 317 | 649 | 630 | 633 | 655 | 607 | 696 | 629 | 616 | 120 |
| POSTV | 114 | 231 | 182 | 203 | 210 | 227 | 238 | 264 | 273 | 101 |
| Imedi | 0 | 0 | 0 | 0 | 0 | 0 | 200 | 0 | 828 | 0 |
| Formula | 49 | 110 | 124 | 106 | 84 | 102 | 101 | 109 | 97 | 15 |
| TV Pirveli | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 670 | 0 |
| Netgazeti | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 32 | 0 |
| Rustavi 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 16 | 0 |
| Publika | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| Civil.ge | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Steady rates, for reading the zeros: GPB ≈ 90/day, POSTV ≈ 33/day, Formula ≈ 15/day. Imedi's nine stored days average
114/day and TV Pirveli's two stored days carry 51 and 619 — both are collection artefacts, not volumes: see §4 and §5.

## 3. Thin outlet-weeks: the threshold, and what it catches

**Proposed floor: 20 publications per outlet-week**, pro-rated for the two partial weeks (**≥ 12** for the 4-day
first week, **≥ 3** for the 1-day last week). Rationale: in a week of 20 publications one publication moves a topic
share by 5 percentage points (1/20), so anything smaller cannot carry a weekly share; 20 is also ≈ 3 items a day,
below which a "quiet week" and a "broken collector" look identical.

| Source | Weeks with ≥ 1 publication (of 10) | Weeks meeting the floor | Flag |
|---|---|---|---|
| GPB | 10 | **10** | covered |
| POSTV | 10 | **10** | covered |
| Formula | 10 | **10** | covered |
| Imedi | 2 | 2 | **partial coverage** — stored 2026-11-12 … 11-28 with a Nov 15–22 hole |
| TV Pirveli | 1 | 1 | **partial coverage** — 2 stored days, dates are midnight stamps |
| Netgazeti | 1 | 1 | **thin** — one week (32), RSS depth |
| Rustavi 2 | 1 | **0** | **thin** — 16, below the floor |
| Publika | 1 | **0** | **thin** — 1, below the floor |
| Civil.ge | 0 | 0 | **no data** — the source is configured, nothing is stored |

**The floor catches nothing among the three full outlets, and that is the finding.** The small outlet-weeks here are
not thin weeks — they are weeks the collector never reached. Applying the floor as a quality warning would have
mis-sorted the corpus: the problem to fix is coverage (Imedi's archive depth, TV Pirveli's sitemap, both independents'
feed depth), not sampling noise.

## 4. Three ways this could mislead

### 1. Rustavi 2's 16 publications are the number that survived, not the number published

The 16 rows all arrived in **one** ingest run (`fetched_at` 2026-11-28), span fifteen hours of publication time
(2026-11-27 17:08 → 2026-11-28 08:59), and every one carries text. Rustavi 2 is discovered from its `/ka/news` listing
(`sources.kind = 'listing'`), and the yield measured for that route earlier was **16 of 43 ≈ 37 %** — the number
SPEC-020 uses as its low-yield boundary example (E6). So 16 is at most the survivors of 43 discovered items, and the 27
that did not become rows are invisible in this table: the database stores no discovered-count per run
(`sources.yield_pct` is NULL, §1). Reading 16 as "Rustavi 2 published 16 things in the window" understates the outlet by
an unknown factor, and reading it as a *rate* is worse — it is a one-listing depth times a yield. The same caution
applies to Publika (1) and Netgazeti (32), whose RSS feeds stock one to three days.

### 2. Feasibility read as yield

The three `feasible` verdicts in `docs/SOURCE-FEASIBILITY.md` rest on **three articles per site**. The window shows what
the walks actually stored: GPB 97.4 % of rows carry an excerpt, POSTV **81.0 %** — 388 of 2,043 POSTV rows store an
*empty* excerpt (their titles average 118 characters against 215 for the rest, and the empty share rises from 9.5 % in
October to 27.0 % in November). That is a 16-point gap a three-article sample could not have shown, and neither figure
is FR-6's yield: yield is stored ÷ discovered, and nothing recorded "discovered". Concretely: a POSTV content analysis
would silently lose a fifth of the outlet's window, and a "POSTV yields less than GPB" claim would rest on a number
nobody computed. The empty-excerpt cause is **not diagnosed** here — short, largely video items is the shape of the
evidence, not a finding — and no parser change is made on a guess.

### 3. Six outlets read as comparable at a 4:2 split

The outlet count splits four pro-government to two opposition (D-048), but the **volume** splits 8,639 to 1,567 — 5.5:1.
GPB alone is 54.2 % of the window and its rate (≈ 90 a day) is six times Formula's (≈ 15 a day) and nearly three times
POSTV's (≈ 33 a day). Any pooled "pro-government vs opposition" figure would be reporting GPB's feed depth, not a
balance of coverage: strip GPB and the remaining pro-government outlets (POSTV + Imedi + Rustavi 2 = 3,087) are only
2.0× the opposition total. The genres differ too — POSTV is video-story-heavy, TV Pirveli is a sitemap crawl — so
"publications per week" is not the same unit of speech across the six. Per D-048 the only lawful comparisons are per
outlet, or per side **with the outlet counts printed next to the numbers**.

## 5. Coverage caveats that the numbers do not show

- **TV Pirveli's dates are not publication times.** All 670 rows sit at `00:00:00`, split 51 on 2026-11-27 and 619 on
  2026-11-28 — the two days the crawler ran. These are sitemap-style day stamps (`lastmod`), the trap FR-9 was written
  for. Its single weekly figure is therefore the week *of the crawl*, not of publication, and "619 published on
  2026-11-28" is a last-modified cluster.
- **Imedi has two crawl windows, not two weeks of coverage.** Rows were fetched on 2026-11-26 (published Nov 12–14,
  201 rows) and 2026-11-28 (published Nov 23–28, 828 rows); its `/archive` listing does not reach further back. The
  Nov 15–22 hole and all of October are **collection gaps**, not a publishing pause.
- **The excerpt is capped at 1,500 characters.** `body_chars` is the stored excerpt length
  (`domain/web.py: extract_excerpt(max_chars=1500)`), and every outlet's maximum is exactly 1,500, so the column says
  "an excerpt exists", never "the article is this long". Medians run 732 (POSTV) to 1,082 (GPB).
- **`sources.coverage_from` covers only the three walked outlets** (POSTV 2026-09-30, GPB 2026-09-30, Formula
  2026-09-29) and is NULL for the other six, although their stored data starts in November. The "first stored" column
  above is computed from `publications`, not read from that field.
- **`ingest-web` writes no `runs` row** (only `collect` and `topics` do), so the run history cannot date these ingests;
  `fetched_at` on each row is the only record of when something was collected.

## 6. How to reproduce

Read-only against `data/gtaf.duckdb` (DuckDB), schema version 16:

```sql
-- section 1 and the daily rates
SELECT source_id, count(*) AS n,
       min(published_at), max(published_at),
       count(DISTINCT CAST(published_at AS DATE)) AS days,
       count(*) FILTER (WHERE published_at IS NULL) AS undated,
       count(*) FILTER (WHERE body_chars > 0) AS with_excerpt
FROM publications
WHERE CAST(published_at AS DATE) BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
GROUP BY source_id ORDER BY n DESC;

-- section 2
SELECT source_id, CAST(date_trunc('week', published_at) AS DATE) AS week, count(*)
FROM publications
WHERE CAST(published_at AS DATE) BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
GROUP BY ALL ORDER BY source_id, week;

-- the yield column (all NULL today)
SELECT source_id, yield_pct, coverage_from FROM sources ORDER BY source_id;
```

Corpus-level counts (10,847 total) and the cursor state come from `publications` and `data/backfill/<id>.json`; the
per-outlet backfill results are recorded in `docs/specs/SPEC-020-new-outlets.md` (Implementation Status).

## 7. What this table supports, and what it does not

**Supports:** per-week shares for **GPB, POSTV and Formula across all ten weeks** — the first three-outlet comparison
the brief needs; a **two-window** Imedi comparison (Nov 12–14 versus Nov 23–28), stated as such; and the statement that
the independent sites contributed 33 publications in total, which is a commentary shortfall rather than a measurement.

**Does not support:** any six-outlet weekly table for eight of the ten weeks; **any October figure** for Imedi, TV
Pirveli, Rustavi 2, Netgazeti, Publika or Civil.ge; any yield, efficiency or "coverage balance" claim; or any comparison
that uses TV Pirveli's publication *dates* rather than its publication *count*.

**Next, and it is coverage work, not analysis:** Imedi needs an archive walk back to 2026-10-01 (its listing stops at
about two weeks), TV Pirveli needs a real publication-date source (its sitemap gives `lastmod`), and the two independent
sites need deeper feeds. Each of those is a mechanism choice — a spec and, for anything that changes a source's
contract, a decision — not something this report can fix by re-querying.
