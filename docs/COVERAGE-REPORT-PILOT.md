# Coverage report — pilot window, 2026-11-01 … 2026-11-30

Measured **2026-12-09** against `data/gtaf.duckdb` (schema version **19**, opened `read_only=True`) and the
article-body cache under `data/web-body/`. The window is the **pilot** fixed by [D-053](steering/decisions.md): the
first deliverable and the **baseline period** every later "change versus previous period" figure compares against.
Every denominator filters `status = 'active'` (SPEC-022 Amendment A1, FR-A1.3), so the 91 retired Imedi dead-link
rows are visible as `gone` and never counted.

> **In one paragraph.** The pilot month holds **13,105 publications** across nine sources — **13,072** from the six
> outlets, **33** from the three independent sites. Five of the six outlets publish on **all 30 days**; **Imedi on
> 27**, because it has no publication dated 2026-11-01 … 11-03. **12,797 of the 13,072** six-outlet rows carry a
> cached body (**97.90 %**), every outlet clears SPEC-022's `MIN_BODY_COVERAGE = 0.75`, and POSTV is the only one
> below 90 % (81.50 %). **No topic figure exists yet** — `publication_topics` holds 0 rows because no fit has run,
> and FR-19 keeps topic numbers out of reports until G3 is recorded anyway. So this report measures *coverage*, not
> agenda: it says what the pilot window will be computed on, and where it is thin.

## 1. Per-outlet coverage inside the pilot window

`Publications` counts active rows whose `published_at` falls inside 2026-11-01 … 2026-11-30. `Days` counts the
distinct local dates those rows occupy. `Gone` counts rows in the same range that A1 retired (`status = 'gone'`, a
200 that serves Imedi's "news not found" template). `Undated` counts the whole source's active rows with
`published_at IS NULL` — they sit in no day of any window, so they are reported here rather than silently dropped.
`Cached bodies` counts those in-window rows whose `data/web-body/<id>.txt` exists; because the cache never writes an
empty file, that is also the count **with prose**.

| Source | Leaning | Publications | First (in window) | Last (in window) | Days | Gone | Undated | Cached bodies | Body coverage |
|---|---|---:|---|---|---:|---:|---:|---:|---:|
| Imedi | pro-government | 3,661 | 2026-11-04 11:13 | 2026-11-30 22:38 | **27 / 30** | 91 | 8 | 3,640 | 99.43 % |
| TV Pirveli | opposition | 1,841 | 2026-11-01 06:04 | 2026-11-30 20:01 | 30 / 30 | 0 | 0 | 1,841 | 100.00 % |
| Rustavi 2 | pro-government | 3,323 | 2026-11-01 06:09 | 2026-11-30 20:46 | 30 / 30 | 0 | 163 | 3,289 | 98.98 % |
| POSTV | pro-government | 1,108 | 2026-11-01 07:00 | 2026-11-30 20:22 | 30 / 30 | 0 | 0 | 903 | **81.50 %** |
| GPB (First Channel) | pro-government | 2,707 | 2026-11-01 04:00 | 2026-11-30 22:12 | 30 / 30 | 0 | 0 | 2,695 | 99.56 % |
| Formula | opposition | 432 | 2026-11-01 06:17 | 2026-11-30 19:28 | 30 / 30 | 0 | 0 | 429 | 99.31 % |
| **six outlets** | | **13,072** | 2026-11-01 04:00 | 2026-11-30 22:38 | | 91 | 171 | **12,797** | **97.90 %** |
| Netgazeti | independent | 32 | 2026-11-26 10:21 | 2026-11-28 08:16 | 3 / 30 | 0 | 0 | 31 | 96.88 % |
| Publika | independent | 1 | 2026-11-27 18:41 | 2026-11-27 18:41 | 1 / 30 | 0 | 0 | 1 | 100.00 % |
| Civil.ge | independent | 0 | — | — | 0 / 30 | 0 | 0 | 0 | n/a |
| **all nine** | | **13,105** | | | | 91 | 171 | **12,829** | **97.89 %** |

Shares of the six-outlet total (the shares a report would carry, each with its denominator):

| Outlet | Share of 13,072 | | Leaning block | Publications | Share |
|---|---:|---|---|---:|---:|
| Imedi | 28.01 % | | pro-government (Imedi, Rustavi 2, POSTV, GPB) | 10,799 | 82.61 % |
| Rustavi 2 | 25.42 % | | opposition (TV Pirveli, Formula) | 2,273 | 17.39 % |
| GPB (First Channel) | 20.71 % | | **total** | **13,072** | 100 % |
| TV Pirveli | 14.08 % | | | | |
| POSTV | 8.48 % | | | | |
| Formula | 3.30 % | | | | |

The pro-government/opposition split is a **volume** fact about publishing rates, not an agenda result: Rustavi 2
publishes roughly eight times as often as Formula (3,323 against 432), and no figure here is adjusted for that. An
outlet's share of a topic is computed against its own publication count, never against the corpus total
(SPEC-022 FR-6).

## 2. Every day of the window, and the daily volume

| Day | Imedi | TV Pirveli | Rustavi 2 | POSTV | GPB | Formula | Six-outlet total |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2026-11-01 | 0 | 23 | 54 | 5 | 39 | 8 | 129 |
| 2026-11-02 | 0 | 66 | 116 | 34 | 100 | 16 | 332 |
| 2026-11-03 | 0 | 74 | 150 | 61 | 138 | 27 | 450 |
| 2026-11-04 | 91 | 69 | 118 | 44 | 108 | 15 | 445 |
| 2026-11-05 | 153 | 85 | 135 | 41 | 95 | 14 | 523 |
| 2026-11-06 | 126 | 51 | 110 | 25 | 82 | 13 | 407 |
| 2026-11-07 | 86 | 38 | 53 | 7 | 41 | 12 | 237 |
| 2026-11-08 | 79 | 23 | 50 | 15 | 43 | 5 | 215 |
| 2026-11-09 | 138 | 64 | 134 | 41 | 96 | 15 | 488 |
| 2026-11-10 | 179 | 76 | 152 | 59 | 128 | 20 | 614 |
| 2026-11-11 | 218 | 84 | 175 | 42 | 145 | 13 | 677 |
| 2026-11-12 | 152 | 78 | 116 | 44 | 117 | 11 | 518 |
| 2026-11-13 | 125 | 63 | 115 | 31 | 103 | 17 | 454 |
| 2026-11-14 | 78 | 47 | 65 | 15 | 66 | 16 | 287 |
| 2026-11-15 | 81 | 20 | 47 | 6 | 41 | 9 | 204 |
| 2026-11-16 | 170 | 75 | 156 | 41 | 122 | 20 | 584 |
| 2026-11-17 | 143 | 79 | 121 | 18 | 110 | 27 | 498 |
| 2026-11-18 | 187 | 90 | 165 | 71 | 110 | 16 | 639 |
| 2026-11-19 | 165 | 88 | 135 | 53 | 98 | 15 | 554 |
| 2026-11-20 | 153 | 68 | 141 | 33 | 99 | 13 | 507 |
| 2026-11-21 | 102 | 39 | 59 | 42 | 56 | 8 | 306 |
| 2026-11-22 | 72 | 31 | 63 | 6 | 34 | 10 | 216 |
| 2026-11-23 | 100 | 54 | 71 | 44 | 68 | 12 | 349 |
| 2026-11-24 | 162 | 75 | 127 | 58 | 87 | 25 | 534 |
| 2026-11-25 | 181 | 86 | 142 | 44 | 119 | 10 | 582 |
| 2026-11-26 | 218 | 83 | 153 | 57 | 105 | 12 | 628 |
| 2026-11-27 | 130 | 63 | 101 | 46 | 83 | 13 | 436 |
| 2026-11-28 | 107 | 63 | 106 | 11 | 88 | 12 | 387 |
| 2026-11-29 | 90 | 20 | 56 | 13 | 66 | 13 | 258 |
| 2026-11-30 | 175 | 66 | 137 | 101 | 120 | 15 | 614 |

Daily volume per outlet over the days it publishes (30 Nov days):

| Outlet | Days | Min | Median | Mean | Max | Total |
|---|---:|---:|---:|---:|---:|---:|
| Imedi | 27 | 72 | 138 | 135.6 | 218 | 3,661 |
| Rustavi 2 | 30 | 47 | 117 | 110.8 | 175 | 3,323 |
| GPB (First Channel) | 30 | 34 | 97 | 90.2 | 145 | 2,707 |
| TV Pirveli | 30 | 20 | 66 | 61.4 | 90 | 1,841 |
| POSTV | 30 | 5 | 41 | 36.9 | 101 | 1,108 |
| Formula | 30 | 5 | 13 | 14.4 | 27 | 432 |

The window's busiest day is **2026-11-11 (677)**, its quietest **2026-11-01 (129)**; the six-outlet day median is
**452**. Two features matter for anything scheduled later: the weekday/weekend swing is large (weekend totals run
129–387, weekday totals 332–677), and the spread between outlets is 14.4 to 135.6 publications per day. A daily
collection budget derived from this window is in SPEC-024 §4.

## 3. Imedi's stated gap: 2026-11-01 … 2026-11-03

Imedi holds **no publication dated 2026-11-01 … 11-03**; its first November row is dated **2026-11-04 11:13**. This
is the tail of the larger hole — Imedi has nothing dated 2026-10-01 … 11-03 — and it is **ours, not the outlet's**:
Imedi published throughout, its `/archive` cannot descend that far (page 199 is its last real page; SPEC-023 §10)
and the sitemap route's tail is 2026-10-05 (SPEC-023 FR-16).

[D-053](steering/decisions.md) fixes what the pilot does about it: **the gap is stated and never estimated.** The
pilot reports Imedi on 27 of 30 days and names the three missing ones in the coverage block next to every Imedi
figure. Rows later recovered through the Internet Archive (SPEC-023 §10.2 route A, approved 2026-12-09) will be
stored with `discovery_source = archive` and **excluded from every pilot share**: they are evidence that the outlet
published, not equally-sampled corpus, and admitting them to the denominator would quietly change the baseline
mid-series.

Effect on the pilot's comparability, stated plainly: Imedi's own shares are unaffected by the three missing days (a
share is computed within the outlet), but **Imedi's absolute count is depressed by roughly 3 days at ~136 a day ≈
410 publications** — about a tenth of its month — and any cross-outlet volume comparison that puts Imedi beside an
outlet with 30 covered days carries that difference. It is the largest single residual in the window.

## 4. Body coverage on the pilot denominator

`MIN_BODY_COVERAGE = 0.75` (SPEC-022 FR-8) holds for **all six outlets** on this window. The residual rows are
counted, not explained away:

| Outlet | No cached body | Of which stored no text at ingest | Body coverage | Above 0.75? |
|---|---:|---:|---:|---|
| POSTV | 205 | 299 (94 later recovered) | 81.50 % | yes, narrowly |
| Rustavi 2 | 34 | 34 | 98.98 % | yes |
| Imedi | 21 | 40 (19 recovered) | 99.43 % | yes |
| GPB (First Channel) | 12 | 66 (54 recovered) | 99.56 % | yes |
| Formula | 3 | 8 (5 recovered) | 99.31 % | yes |
| TV Pirveli | 0 | 0 | 100.00 % | yes |

POSTV is the only outlet whose coverage is materially below the corpus figure, and its residual is **structural, not
unfetched**: 299 of its 1,108 November rows stored no text at ingest (a video page, a live-stream page or a
thumbnail-only listing item), the v2 body pass recovered prose for 94 of them and 205 remain with no prose in the
served page. That is the same class of residual SPEC-023 FR-14 and [COVERAGE-REPORT1.md](COVERAGE-REPORT1.md) §3
sampled for Imedi, and it is why the companion `body_coverage_text_bearing` figure was added by A1: POSTV reads
**81.50 %** against the plain denominator and would read higher against a text-bearing one. The gate itself is not
relaxed and is not proposed to be.

## 5. What the pilot report cannot contain yet — and why

| Item | State on 2026-12-09 | What unblocks it |
|---|---|---|
| Topic shares per outlet (`publication_topics`) | **0 rows** — no fit has ever run | the §4.3 measurement finishing; then one fit on this window |
| `EMBED_STRATEGY` / `FIT_SAMPLE` | provisional (`title_lead` / `pooled`), measurement running | the measurement's numbers plus a `decisions.md` entry |
| Topic figures *in a report* | forbidden by SPEC-022 FR-19 while G3 is pending | George's coherence verdict recorded as a decisions entry |
| Narrative cards | none, by rule — reports 1 and 2 carry none (SPEC-019 FR-6) | cards begin at report 3 (2027-02-01 … 03-31) |
| Imedi 2026-11-01 … 11-03 | **absent, stated** | nothing in the pilot; route A rows stay out of its shares (D-053) |
| Independent sites | 33 rows over 4 days — a count, not a series | out of scope for cross-outlet comparison |

So the pilot's **first** complete report is not waiting on coverage: it is waiting on a topic fit. Every figure in
this document is about *what will be computed on*, and the honest summary is that the corpus is ready and the method
is not yet fixed.

## 6. How these numbers were produced

Read-only, one connection, no writes: `scripts/pilot_coverage.py` (`PYTHONPATH=src python scripts/pilot_coverage.py`),
which opens `data/gtaf.duckdb` with `read_only=True` and checks body files on disk. The two queries that carry every
figure are:

```sql
-- active rows in the window, per source (the coverage denominator)
SELECT s.name_en,
       count(*)                                        AS publications,
       count(DISTINCT CAST(p.published_at AS DATE))     AS days_covered,
       min(p.published_at), max(p.published_at)
FROM publications p JOIN sources s USING (source_id)
WHERE p.status = 'active'
  AND p.published_at >= TIMESTAMP '2026-11-01'
  AND p.published_at <  TIMESTAMP '2026-12-01'
GROUP BY 1 ORDER BY 2 DESC;

-- the retired rows A1 keeps out of the denominator, reported rather than deleted
SELECT s.name_en, count(*)
FROM publications p JOIN sources s USING (source_id)
WHERE p.status = 'gone'
  AND p.published_at >= TIMESTAMP '2026-11-01'
  AND p.published_at <  TIMESTAMP '2026-12-01'
GROUP BY 1;
```

`Cached bodies` is the number of those active rows whose `data/web-body/<publication_id>.txt` exists; the cache
writes no empty file, so the file's presence is prose. Nothing here reads caption text, and no body is reproduced.

## 7. What will change these figures, and what will not

- **Route A rows (SPEC-023 §10.2, approved 2026-12-09)** add Imedi publications dated in the October hole and
  2026-11-01 … 11-03 to the corpus, marked `discovery_source = archive`. They change the *corpus* count and the
  evidence that Imedi published; they **do not** change any pilot share, by D-053.
- **Daily collection (SPEC-024, awaiting approval)** stops the window from being the end of the record. It cannot
  change the completed pilot window retroactively: a day already held is not re-collected day-by-day, only bodies
  are re-fetched under SPEC-023 FR-13, and A1 retires rows that turn out to be dead links.
- **A later re-read of this report is dated, not silent.** If the same queries are re-run for the same window after
  new collection, Imedi's count may rise slightly (route A moves rows into `archive`, not into shares) and POSTV's
  body figure may rise as its residual 205 are re-attempted. Any such re-read replaces this table **with its own
  measurement date**; the figures above stand as the 2026-12-09 baseline.


## 8. Formula's November ids: 432 of 445, and why that is the outlet's own output

Measured **2026-12-12**, read-only, schema 22, no request to any outlet: the question was whether Formula's
**432** publications (**429** with a cached body, §1) in the pilot window are the outlet's real output or the visible
part of a collection gap. Formula publishes one URL shape, `https://formulanews.ge/News/<id>`, over a single integer
counter, so the ids answer it directly.

| Measure | November 2026 | October 2026 (shape only) |
|---|---:|---:|
| Stored publications (`active`) | 432 | 465 |
| Distinct ids | 432 | 465 |
| Min id / max id | 135107 / 135551 | 134620 / 135106 |
| Id span (`max − min + 1`) | 445 | 487 |
| **Share of the span held** | **97.08 %** | **95.48 %** |
| Median / mean gap between consecutive held ids | 1 / 1.03 | 1 / 1.05 |
| Largest gap between consecutive held ids | **3** | 4 |
| Gaps over 100 ids | **0** | 0 |
| Days in the window with at least one row | 30 / 30 | — |
| Counter advance / held ids per day | 15.3 / 14.4 | 15.7 / 15.0 |

The counter moved 444 ids over 29 days (15.3 a day) and the record holds 14.4 a day, in **near-contiguous runs**: 419
of the 431 consecutive pairs are adjacent ids, the median gap is one, the largest is three. A collection gap cannot
look like this — it would show as blocks of consecutive missing ids and as days with no rows at all, and there are
neither.

Thirteen ids in the span were never stored, each one bracketed by two publications minutes apart:

| Missing id(s) | Between |
|---|---|
| 135176, 135177 | 135175 (11-05 08:19) and 135178 (11-05 10:18) |
| 135196 | 135195 (11-06 08:26) and 135197 (11-06 09:57) |
| 135241 | 135240 (11-10 07:25) and 135242 (11-10 07:52) |
| 135271 | 135270 (11-12 09:16) and 135272 (11-12 10:22) |
| 135357 | 135356 (11-17 11:02) and 135358 (11-17 12:20) |
| 135374 | 135373 (11-18 08:09) and 135375 (11-18 09:04) |
| 135389 | 135388 (11-19 06:04) and 135390 (11-19 08:38) |
| 135409 | 135408 (11-20 08:02) and 135410 (11-20 09:10) |
| 135427 | 135426 (11-22 07:08) and 135428 (11-22 06:16) |
| 135486 | 135485 (11-26 09:32) and 135487 (11-26 10:00) |
| 135490 | 135489 (11-26 10:44) and 135491 (11-26 14:15) |
| 135498 | 135497 (11-26 21:48) and 135499 (11-27 06:08) |

An id allocated and then not served as a `/News/` page — a deleted draft, a story moved to another section, a video —
is what that pattern is, not an id the walk passed over: a listing that skipped thirteen scattered articles while
carrying everything between them is not a mechanism this project has.

**Verdict: 432 is Formula's real output, and 429 is its body count, not a collection gap.** The three rows without a
cached body are individual pages, not a run of them — `News/135185` (2026-11-05 16:50), `News/135442` (11-23 09:47)
and `News/135468` (11-24 13:03), all fetched 2026-12-04 — so they are three failed fetches rather than a systematic
hole, and re-fetching them is a three-request job if wanted. One limit stands: this proves the record holds
essentially all of Formula's `/News/<id>` output; it cannot prove the outlet published nothing in a page type this
project never lists.

