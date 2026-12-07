# Coverage report 1 — six outlets and the independent sites, 2026-10-01 … 2026-11-30

Measured **2026-12-07** against `data/gtaf.duckdb` (schema version **18**), read-only, plus the article-body
cache under `data/web-body/`. Corpus at measurement: **19,953 publications** across nine sources; **17,351**
fall inside the window (dated `published_at` in 2026-10-01…2026-11-30); **51** are undated.

The cache holds **11,988** bodies, all at extractor version **2** (single-version). Only **10,031** of them
belong to a dated in-window publication; the rest are for out-of-window or undated rows. Overall in-window
body coverage is therefore **10,031 / 17,351 = 57.8 %**.

> **The headline is a body-coverage finding, and it corrects the working assumption.** The SPEC-023 chain
> reported "complete" with 11,988 cached bodies, but the shared body pass (`gtaf ingest-web --bodies`) ran only
> about **five** passes over `postv, formula, gpb, imedi, tvpirveli`. Each pass caches at most ~400 bodies per
> source, so the three largest text sources are far from covered: **GPB 7.85 %, POSTV 20.95 %, Formula
> 47.83 %** — all below SPEC-022's `MIN_BODY_COVERAGE = 0.75`. This is *recoverable*, not structural: the pass
> recovered essentially every body it attempted (GPB 400/400, Formula 395/400 in the sampled runs); it simply
> did not attempt enough. Imedi (97.0 %), TV Pirveli (100 %), Rustavi 2 (99.5 %) and the independent sites are
> above the floor.

## 1. Per-outlet coverage inside the window

`Publications in window`, `First/last`, and `Days` count only rows with a non-null `published_at` inside the
window. `Undated` counts the whole source's rows with `published_at IS NULL` (they sit in no week and no
range). `Bodies cached` is the number of those in-window rows whose `data/web-body/<id>.txt` exists; because
the cache never writes an empty file, that is also the count **with prose**. `Body coverage` = bodies with
prose ÷ dated publications in window.

| Source | Leaning | Publications in window | First (in window) | Last (in window) | Days covered | Undated | Bodies cached | Body coverage | Below 0.75? |
|---|---|---:|---|---|---:|---:|---:|---:|---|
| GPB (First Channel) | pro-government | 5,552 | 2026-10-01 05:22 | 2026-11-30 22:12 | 61 / 61 | 0 | 436 | **7.85 %** | **YES** |
| Imedi | pro-government | 3,755 | 2026-10-05 17:26 | 2026-11-30 22:38 | 28 / 61 | 8 | 3,643 | 97.02 % | no |
| TV Pirveli | opposition | 3,718 | 2026-10-01 06:19 | 2026-11-30 20:01 | 61 / 61 | 0 | 3,718 | 100.00 % | no |
| POSTV | pro-government | 2,043 | 2026-10-01 06:19 | 2026-11-30 20:22 | 61 / 61 | 0 | 428 | **20.95 %** | **YES** |
| Rustavi 2 | pro-government | 1,353 | 2026-11-18 11:39 | 2026-11-30 20:46 | 13 / 61 | 43 | 1,346 | 99.48 % | no¹ |
| Formula | opposition | 897 | 2026-10-01 07:01 | 2026-11-30 19:28 | 61 / 61 | 0 | 429 | **47.83 %** | **YES** |
| Netgazeti | independent | 32 | 2026-11-26 10:21 | 2026-11-28 08:16 | 3 / 61 | 0 | 30 | 93.75 % | no² |
| Publika | independent | 1 | 2026-11-27 18:41 | 2026-11-27 18:41 | 1 / 61 | 0 | 1 | 100.00 % | no² |
| Civil.ge | independent | 0 | — | — | 0 / 61 | 0 | 0 | — | n/a |

Totals: **17,351** dated in-window publications. By leaning the pro-government four hold **12,703**
(GPB 5,552 + Imedi 3,755 + POSTV 2,043 + Rustavi 2 1,353), the opposition two **4,615** (TV Pirveli 3,718 +
Formula 897), and the independents **33** (Netgazeti 32 + Publika 1 + Civil.ge 0).

¹ Rustavi 2's body coverage is high but its *window* coverage is the gap: it holds a publication on only 13 of
61 days, because its id walk reached 2026-11-18 and no further before resting. The id walk to 2026-10-01 was
launched after this snapshot (Part 3), so its 1,353 in-window publications and 13 covered days are a **lower
bound** that will rise; only its body coverage (already 99.5 %) is settled.

² Netgazeti and Publika are tiny (32 and 1 publications); their high body coverage is a fact about 33 rows, not
a usable weekly series.

## 2. Why GPB, POSTV and Formula sit below the body-coverage floor

These three are **not** a structural no-prose problem — they are an *incomplete backfill*. The per-source body
pass reported by the SPEC-023 chain (`logs/spec023-chain-d052.log`, 2026-12-07) is unambiguous: every attempt
recovered prose.

| Source | last pass: attempted | recovered | already cached at start | no body | failed |
|---|---:|---:|---:|---:|---:|
| Formula | 400 | 395 | 57 | 4 | 1 |
| GPB | 400 | 400 | 59 | 0 | 0 |
| Imedi | 131 | 19 | 4,509 | 112 | 0 |
| TV Pirveli | 0 (all cached) | 0 | 4,079 | 0 | 0 |

A pass caches only ~400 bodies per source (the `--bodies-limit`), and the chain looped about five times. To
lift each below-floor source to `MIN_BODY_COVERAGE = 0.75` the body pass must run to completion:

| Source | in-window | cached | needed for 0.75 | shortfall |
|---|---:|---:|---:|---:|
| GPB | 5,552 | 436 | 4,164 | **3,728** |
| POSTV | 2,043 | 428 | 1,532 | **1,104** |
| Formula | 897 | 429 | 673 | **244** |

That is ~5,076 more bodies at ≥2 s each (single writer, D-005): a few hours, not a restart. **Recommendation:
run `gtaf ingest-web --bodies --delay 2 --bodies-limit 400` in a loop until each source's dated-in-window count
is covered, before any fit is described as final.** The SPEC-022 §16 answer 1 deferred re-checking the
threshold table "after the body backfill completes"; on GPB/POSTV/Formula it has not completed.

## 3. Imedi no-body pages — classification (structural, not an extractor defect)

Imedi has **112** in-window publications (2026-10-01…2026-11-30) with no cached body. All 112 have
`body_chars = 0` at ingest (they never carried an excerpt), and they are exactly the 112 the v2 body pass
reported as `no_body` (attempted 131, recovered 19, no_body 112). A 30-page even sample was fetched at 2 s
through the project's polite `BrowserFetcher` (robots honoured); every page was also analysed for prose that
the extractor might miss.

**Result: 30 / 30 sampled pages are STRUCTURAL; 0 extractor defects.** The 112 reduce to just four titles:

| Title (as stored at ingest) | count | nature |
|---|---:|---|
| `სიახლე ვერ მოიძებნა` ("News not found") | 91 | dead link — the URL now serves a 404-style "not found" shell |
| `როგორი ამინდია მოსალოდნელი დღეს საქართველოში` (daily-weather stub) | 19 | client-rendered stub; no prose in the served HTML |
| `ლევან მაჭავარიანი გიგაურზე: …` | 1 | real headline at ingest; the id now serves a nav-only shell (article gone) |
| `შალვა პაპუაშვილი ბრიუსელის მცდელობაზე …` | 1 | real headline at ingest; the id now serves a nav-only shell (article gone) |

Per-id evidence (the 30-page sample plus the two real-headline pages and one body-bearing contrast):

| # | id | date | v2 body len | visible text | long `<p>` (≥120) | article container | verdict |
|---|---|---|---|---:|---:|---|---|
| sample | 30 pages, ids `a3e28f7580`…`dc282fe60c` | Nov 8–27 | 0 | 700–1,000 | 1 (the nav menu) | none | STRUCTURAL |
| real-headline | `8a162ef0c8` | 2026-11-… | 0 | 934 | 1 (nav) | none | STRUCTURAL |
| real-headline | `2137d9613c` | 2026-11-… | 0 | 1,018 | 1 (nav) | none | STRUCTURAL |
| **contrast (body present)** | `ab6fc121a3` | 2026-10-05 | **2,589** | 4,951 | 7 | prose in `<p>` | extracts correctly |

The contrast row is the proof the extractor works: a live Imedi article returns ~4,950 visible characters,
19 `<p>` paragraphs and `extract_body` = 2,589 characters. The 112 no-body pages return ~700–1,000 characters
of navigation and footer only — no article container (`class="article-body"`, `id="nw_txt"`,
`itemprop="articleBody"` all absent), no `articleBody` JSON, no `<video>`/`og:video`. Where prose exists in the
served HTML the extractor reads it; where it does not, there is nothing to read. (Example cross-check: a
*2026-12-06* Imedi article that shares the `levan-machavariani` person-slug — slugs are reused across ids — does
carry prose and extracts to source text normally, confirming slugs are not the issue; the numeric id is.)

### Proposal for how `MIN_BODY_COVERAGE` should count no-prose items (for George — not changed)

The 112 are of two kinds, and neither can ever carry agenda text: **91 are dead links** (a discovery/ingestion
defect — the id 404s) and **21 are stubs** (daily-weather / deleted-since). Counting them in the denominator
is conservative and honest, but it conflates "body not retrieved yet" with "body can never exist". Proposed,
for George to accept or reject:

1. **Keep the FR-8 gate (`body_coverage ≥ 0.75`) on the full dated-in-window denominator** — never let an
   outlet look better by dropping hard rows (the "never weaken a threshold" rule).
2. **Publish a companion figure beside it:** `structural_no_prose` (the count of dated in-window rows with no
   prose in the served page) and `body_coverage_text_bearing = bodies_with_prose ÷ (dated_in_window −
   structural_no_prose)`. A reader then sees how much of any shortfall is unrecoverable rather than unfetched.
3. **Separately, fix the source of the 91 dead links:** reject a discovered URL whose page title is
   `სიახლე ვერ მოიძებნა` at ingest so a 404 shell is never stored as a publication. That is a code change and
   needs approval; it removes the rows from the corpus instead of from a coverage denominator.

For Imedi these items do not change the flag — 0.9702 already clears 0.75 either way — but the rule matters for
any outlet whose page mix carries many stubs.


## 4. Coverage caveats the numbers do not show

- **TV Pirveli's dates are last-modified stamps, not publication times.** Its 3,718 in-window rows are
  sitemap `lastmod` day-stamps; treat its weekly shape as "the day our crawler saw it", not as publication
  time (FR-9's trap).
- **Imedi now spans 28 days, not a sliver.** The sitemap route carried it back to 2026-10-05 (first in-window
  row), so October is largely present; the earlier "two crawl windows" caveat no longer holds for October but
  the daily distribution should still be read as a crawl, not a publishing rhythm.
- **Rustavi 2 is a lower bound.** 13 covered days from 2026-11-18; the id walk to 2026-10-01 is in progress
  (Part 3). Its window count and day coverage will rise; body coverage is already settled at 99.5 %.
- **`body_chars` is the stored 1,500-character excerpt length, capped.** It says "an excerpt exists", never
  "the article is this long"; the full body lives only in the git-ignored cache (§4.4).
- **Undated rows** (Imedi 8, Rustavi 2 43) sit in no week and no range; they are stored and counted separately,
  which is why a source's total may exceed its in-window count.
- **`ingest-web` writes no `runs` row**; `fetched_at` on each publication is the only record of when it was
  collected, and the body cache's `.ver` sidecar the only record of which extractor produced a body.

## 5. How to reproduce

Read-only against `data/gtaf.duckdb` (DuckDB, schema 18) plus the body cache:

```sql
-- section 1 (one row per source)
SELECT source_id, count(*) AS n,
       min(published_at), max(published_at),
       count(DISTINCT CAST(published_at AS DATE)) AS days,
       count(*) FILTER (WHERE published_at IS NULL) AS undated
FROM publications
WHERE CAST(published_at AS DATE) BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
GROUP BY source_id ORDER BY n DESC;
```

Body coverage is not a SQL-only figure: fetch the in-window `publication_id` list per source and count the
ones whose `data/web-body/<id>.txt` exists (the file is written once and never empty). The measurement scripts
used here live under `.tmp/` (`coverage_part1.py`, `diag_bodies.py`, `imedi_nobody_probe.py`,
`imedi_titles.py`); they read the DB read-only and write nothing. Per-id Imedi evidence was gathered at 2 s
through `gtaf.infrastructure.web_fetch.BrowserFetcher` (robots honoured).

## 6. What this table supports, and what it does not

**Supports:** per-outlet *body* coverage for the window — which outlets have text a topic fit can read today
(Imedi, TV Pirveli, Rustavi 2, independent sites) and which do not yet (GPB, POSTV, Formula, pending more body
passes); and the structural classification of Imedi's 112 empty pages.

**Does not support:** any six-outlet weekly *publication* comparison until the body backfill completes for the
three large sources; any October figure for Rustavi 2 until its walk finishes; or any claim that GPB/POSTV/
Formula lack text — they have it, it is simply not cached yet.

