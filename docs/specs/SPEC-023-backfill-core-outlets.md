# SPEC-023: Backfill the three core outlets to 2026-10-01 — Imedi, TV Pirveli, Rustavi 2

Feature:      Discover Imedi, TV Pirveli and Rustavi 2 publications back to the coverage window start (2026-10-01), with a
              dated, resumable, bounded walk per outlet
Tag:          [SW]
Rigor tier:   Structured
Priority:     P0 — closes the coverage gap `docs/COVERAGE-REPORT1.md` measured (three of six outlets hold a publication on
              only 2–9 of the window's 61 days)
Status:       See `SPEC-023.status`. This line is for human reference only.
Dependencies: SPEC-018 (web corpus + `sources` schema), SPEC-020 (FR-6 yield, FR-8 walk pattern, FR-9 dates,
              `backfill.py`), SPEC-022 (§4.4 body cache)
Related docs: D-034 (separate corpora), D-046 (Rustavi 2's 16/43 yield), D-048 (leanings, Formula robots),
              `docs/COVERAGE-REPORT1.md` (2026-12-04), `docs/specs/SPEC-020-new-outlets.md` (Implementation Status)

---

## 1. Overview

`docs/COVERAGE-REPORT1.md` (2026-12-04) measured the corpus inside the 2026-10-01 … 2026-11-30 window: GPB, POSTV and
Formula hold a publication on **all 61 days**; **Imedi holds 9**, **TV Pirveli 2** and **Rustavi 2 2**. The report's own
conclusion is that those are *collection* gaps, not publishing pauses, and that closing them is new work — a mechanism
per outlet, a spec before any code.

This spec is that spec. Every claim below was measured read-only on **2026-12-05** against the live sites, at the
politeness floor of one request per two seconds with `robots.txt` honoured first: **16 requests to Imedi, 14 to TV
Pirveli, 20 to Rustavi 2**, no database write, no body stored. §8 records each request and its result.

| Outlet | Why it stops where it stops (measured) | Mechanism this spec adds |
|---|---|---|
| Imedi (`imedi.ge`) | its `/archive` listing **does paginate** (`?page=N`, 20 dated cards per page) but the ingest reads one listing page per run, so a nightly run adds 20 rows; the sitemap is a **rolling** window (today 2026-10-05 … 2026-12-05) and can no longer reach 2026-10-01 | `imedi-archive-pages`: walk `?page=1…N` |
| TV Pirveli (`tvpirveli.ge`) | the listing does **not** paginate (`?page=2` re-serves page 1, `/page/2` is 404, `/ka/rss` is 404) and the site's `_cmssitemap` carries **one `lastmod` for all 13,708 URLs** (2026-12-05, i.e. regeneration time), so no date signal | `tvpirveli-id-walk`: walk the sitemap's numeric ids downwards, date each article from its own page |
| Rustavi 2 (`rustavi2.ge`) | `/ka/news` shows the newest **52** items and `?page=`, `/page/` and `/ka/news/all` all re-serve the same head; the sitemap is stale (`lastmod` 2017, ids ≤ 73,901 while the site is at 373,643) | `rustavi2-id-walk`: walk `/ka/news/<id>` downwards |

The three walks reuse what SPEC-020 FR-8 already built: a resumable cursor in `data/backfill/<source>.json`, a hard
request cap per run, the 2 s fetcher, `store_article` for one canonical store path, and `record_source_run` for
`coverage_from` and (now that FR-6 is repaired) `yield_pct`.

### Non-Goals

- No new outlet and no change to a leaning. Leanings stay as George recorded them (D-048).
- No change to the 2026-10-01 window start, and no re-dating of rows already stored.
- No merged broadcast/web figure (D-034 §1); the broadcast corpus stays frozen (D-033).
- No evasion of a block: no proxy, no header spoofing, no retry by another route (SPEC-020 FR-10).
- No backfill of the three independent sites (Publika, Netgazeti, Civil.ge) — their feeds are a separate question.
- No guessing of a missing date: a publication with no reliable date is stored, counted and excluded from shares
  (SPEC-020 FR-9).

## 2. Boundaries

✅ Always: re-read `robots.txt` at every run; keep ≥ 2 s between requests to one origin; cap requests per run; record
`coverage_from` and per-run yield; record each date with its precision and its source; state in the report which outlet
reached which date.

⚠️ Ask first: raising a walk's volume above the request cap in §4; changing `sources.access_mode`; adopting the archive
container/extractor change in FR-7 (it changes the *future* stored text for every outlet, not just these three);
reading Rustavi 2's Googlebot-only `robots.txt` group as "no rule applies to us" (§9, question 1); fetching article
pages for Imedi (the volume choice in §9, question 2).

🚫 Never: request a robots-disallowed path (Imedi `/api/`, `/preview/`, `/en/preview/`; Rustavi 2 `/date/…`); fill a
missing date or a missing day by guessing; substitute the excerpt share for the yield; publish a per-outlet volume
figure without its yield; merge broadcast and web counts.

## 3. Acceptance criteria (EARS)

- **FR-1** THE SYSTEM SHALL add one bounded, resumable discovery mechanism per outlet, selected by `source_id`, and
  SHALL refuse a source with no mechanism before spending a request:

  | Outlet | Mechanism key | Discovery | Article page requested? |
  |---|---|---|---|
  | Imedi | `imedi-archive-pages` | `GET https://imedi.ge/archive?page=<N>`, N = 1, 2, 3 …; 20 cards per page, each carrying a stamp `parse_listing` already reads | only if George opts into article pages (§9 q2) |
  | TV Pirveli | `tvpirveli-id-walk` | ids from `GET https://tvpirveli.ge/_cmssitemap` (13,699 article URLs, ids 101 … 140,449), walked **downwards** from the newest | yes — the page is the only date source |
  | Rustavi 2 | `rustavi2-id-walk` | `GET https://rustavi2.ge/ka/news/<id>`, walked downwards from the head id read from `/ka/news` | yes — that request *is* the article |

- **FR-2** THE SYSTEM SHALL walk each outlet back to `start = 2026-10-01`, SHALL record the earliest day reached in
  `sources.coverage_from`, and WHEN an outlet cannot reach `start` (archive exhausted, ids exhausted, block) THE SYSTEM
  SHALL record the earliest date actually reached and SHALL state the gap in the coverage report. A gap is never filled
  by guessing, and a walk never reports success for a day it did not see.

- **FR-3** THE SYSTEM SHALL end a walk on a *grace* rule, not on the first old article: WHEN `grace_stop` consecutive

- **FR-7** THE SYSTEM SHALL record, per run, the yield (articles discovered and read ÷ those from which body text was
  extracted) through the same `compute_yield` / `is_low_yield` pair SPEC-020 FR-6 defines, SHALL write it to
  `sources.yield_pct`, and SHALL flag a yield below `min_yield_pct` as "low yield". The stored excerpt share is a
  different measure and SHALL NOT be reported as yield.

  Measured cause of a low yield on Rustavi 2, and what raises it: on 11 article pages fetched today, **10 carried
  prose** (146–1,289 characters) and **1 carried none** (`/ka/news/373643`) — because its **lead paragraph contains
  "ასევე"**, which `TEASER_MARKERS` reads as "another story starts here" and breaks *before* keeping any paragraph.
  Raising the yield is therefore three concrete changes, each testable offline against a saved page:
  1. apply the teaser-marker break only **after** the lead paragraphs are kept (or only when a paragraph *starts* with
     the marker), so a lead sentence containing "ასევე" no longer empties the excerpt;
  2. add Rustavi 2's real body container (`<div class="txt" id="nw_txt">`, `<span itemprop="articleBody">`) to
     `BODY_CONTAINERS`, so extraction starts at the article instead of scanning the whole page;
  3. keep reporting the *short* items as short: a video item with 146 characters is neither a 0 % item nor a
     1,500-character article — `body_chars` per outlet is reported next to the yield.

  The historical figure (Rustavi 2 "16 of 43 ≈ 37 %", D-046) is not reproduced by today's 11-page sample (91 % of pages
  carry *some* prose). The two are reconcilable through text **length** per page, which is why FR-7 reports both.

- **FR-8** THE SYSTEM SHALL write each walked article's full prose to the SPEC-022 §4.4 body cache during the walk —
  the follow-up `docs/STATUS.md` records, that the FR-8 backfill path does not cache bodies — so a second
  `ingest-web --bodies` pass is not needed for the articles these walks fetch. The cache keeps its `write_once`
  invariant: a second fetch of an edited page never rewrites stored text.

- **FR-9** THE SYSTEM SHALL treat HTTP 403/429, a request timeout or a dead host as a stop for that outlet for this run
  (log it; no retry by another route; the cursor stays where it is), and SHALL skip and log a source whose site is down.

- **FR-10** THE SYSTEM SHALL deduplicate by canonical URL and by body fingerprint, exactly as the ingest does, so a
  second pass over the same ids adds no row; a re-read id is a `duplicate`, not a new publication, and its prose counts
  as text in the yield (SPEC-020 FR-6 as repaired 2026-12-05).

- **FR-11** THE SYSTEM SHALL emit the `ingest.*` log events SPEC-020 §6 names — `ingest.source`, `ingest.robots_changed`,

## 4. Examples (EP + BVA)

| Case | Input | Expected | Test |
|---|---|---|---|
| E1 (FR-1) | source `imedi` | `imedi-archive-pages` selected; `?page=1…` requested | `test_fr1_imedi_archive_mechanism` |
| E2 (FR-1) | source `tvpirveli` | `tvpirveli-id-walk` selected; ids read from `_cmssitemap` | `test_fr1_tvpirveli_id_mechanism` |
| E3 (FR-1) | source `rustavi2` | `rustavi2-id-walk` selected; head id read from `/ka/news` | `test_fr1_rustavi2_id_mechanism` |
| E4 (FR-1) | source `publika` (no mechanism) | refused before any request | `test_fr1_source_without_mechanism_refused` |
| E5 (FR-2) | walk reaches 2026-10-01 | cursor `complete`; `coverage_from = 2026-10-01` | `test_fr2_reaches_window` |
| E6 (FR-2) | archive/ids exhausted at 2026-10-04 | `coverage_from = 2026-10-04`; report states the 3-day gap | `test_fr2_gap_recorded_and_reported` |
| E7 (FR-3) | one article dated 2026-09-20 among newer ones | walk continues (grace not reached) | `test_fr3_single_old_article_does_not_stop` |
| E8 (FR-3) | `grace_stop` consecutive articles older than start | walk stops, cursor `complete` | `test_fr3_grace_stop_completes` |
| E9 (FR-4) | TV Pirveli page with `datePublished": "2026-09-26T20:55"` | `published_at = 2026-09-26 16:55` UTC (offset applied), precision minute | `test_fr4_iso_without_seconds_parsed` |
| E10 (FR-4) | TV Pirveli page with only the visible `26.09.26 20:55` | date read from the byline | `test_fr4_visible_dd_mm_yy_byline` |
| E11 (FR-4) | Imedi card without a stamp | row stored undated, counted, excluded from shares | `test_fr4_undated_stored_and_counted` |
| E12 (FR-5) | Imedi URL `/api/…` or `/preview/…` | never requested (`robots.txt` disallows) | `test_fr5_imedi_api_not_requested` |
| E13 (FR-6) | run hits `max_requests_per_run` | `paused`, cursor advanced, resumable | `test_fr6_cap_pauses_and_resumes` |
| E14 (FR-7) | page whose lead paragraph contains "ასევე" | excerpt kept, not emptied | `test_fr7_lead_containing_aseve_keeps_text` |
| E15 (FR-7) | Rustavi 2 page with `id="nw_txt"` body | body region starts at the article container | `test_fr7_rustavi2_body_container` |
| E16 (FR-7) | walk yields 16 of 43 | `yield_pct ≈ 37.2`, flagged low (`< 40`) | `test_fr7_low_yield_flagged` |
| E17 (FR-8) | walked article with prose | body written once to the cache; second walk writes nothing | `test_fr8_walk_caches_body_once` |
| E18 (FR-9) | HTTP 429 mid-walk | stop, log, cursor unchanged | `test_fr9_block_stops_and_keeps_cursor` |
| E19 (FR-10) | same id walked twice | one row; second is a duplicate; text still counts | `test_fr10_second_pass_adds_no_row` |
| E20 (FR-11) | any completed walk | `ingest.source` log event carries discovered, text, yield, requests | `test_fr11_ingest_source_logged` |

Each `Test` is a named pytest test in `tests/`, offline against saved fixtures (the pages captured by §8's probe live
under `tests/fixtures/web/` once this spec is approved), no network.

Defaults (proposals; George may change them at approval): `coverage_start = 2026-10-01`, `grace_stop = 5` (POSTV uses
`POSTV_STOP_GRACE`), `max_requests_per_run = 400`, `request_delay_s = 2`, `request_timeout_s = 30`, `min_yield_pct = 40`
(unchanged from SPEC-020). At 2 s per request a 400-request run is ≈ 13 minutes of wall clock.

### Measured cost of each walk (estimation basis in §8)

| Outlet | Window-start position (measured) | Requests to reach it | Runs at 400/run | Wall clock at 2 s |
|---|---|---|---|---|

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1 mechanism per outlet | a `MECHANISMS` entry per `source_id` in `application/backfill.py`; refusal before any request |
| FR-2 window + `coverage_from` | the walk's stop rule + `record_source_run(coverage_from=…)`; the report states the gap |
| FR-3 grace stop | the walk's consecutive-old counter (as POSTV already does) |
| FR-4 dates + precision | per-outlet date source in `domain/web.py`; the no-seconds ISO form accepted by `_parse_iso_datetime` |
| FR-5 robots + delay | `BrowserFetcher` (RFC 9309 parser, per-origin throttle); `sources.robots_hash` re-checked per run |
| FR-6 cap + resumable cursor | `max_requests` in the walk + `data/backfill/<source>.json` |
| FR-7 yield + low-yield flag | `compute_yield` / `is_low_yield` → `sources.yield_pct`; extractor changes in `domain/web.py` |
| FR-8 body cache during the walk | `WebBodyCache.write_once` called from the walk's store step |
| FR-9 stops and skips | the walk's typed-error branches + logging |
| FR-10 dedupe | canonical URL + `body_fingerprint` in `store_article` |
| FR-11 log events | `ingest.*` events emitted from `ingest_web.py` and `backfill.py` |
| FR-12 no schema change | cursor JSON only; schema stays v18 |

## 6. Logging

Emit from the walk path, never an article body: `ingest.source` (source_id, discovered, stored_with_text, yield_pct,
requests, robots_status), `ingest.robots_changed` (source_id, old_hash, new_hash), `ingest.refused` (source_id, reason),
`ingest.source_stopped` (source_id, reason), `ingest.coverage_gap` (source_id, coverage_from), and
`ingest.walk_paused` (source_id, next_position, requests) for a cap hit. Event names are dotted and stable — treat them
as an API (`docs/steering/conventions.md`).

## 7. Stage 6 validity: three ways this could mislead or break

1. **Coverage read as content.** Filling October for Imedi, TV Pirveli and Rustavi 2 makes a six-outlet weekly table
   possible for the first time. It does not make the outlets comparable: the volume split is already 5.5:1 and the
   genres differ (Rustavi 2 is video-heavy, TV Pirveli is a CMS dump). *Mitigation:* per-outlet figures only, or per
   side with the outlet counts printed, and every volume figure carries its yield (D-048, D-034).
2. **A re-dated corpus read as a corrected one.** TV Pirveli's 670 existing rows sit at 00:00 because the sitemap's

## 8. Probe evidence (read-only, 2026-12-05)

`BrowserFetcher(delay_s=2.0)`, `robots.txt` read first and honoured, 16 / 14 / 20 requests, no database write. The saved
bodies were analysed with the project's own `parse_listing`, `parse_article_date`, `extract_excerpt` and `extract_body`,
so each finding is a property of *this* code, not of a hand reading.

### Imedi — 16 requests

| # | Request | Result |
|---|---|---|
| 1 | `/robots.txt` | 200, 121 B: `User-agent: *`, `Allow: /`, `Disallow: /api/`, `/preview/`, `/en/preview/`, `Sitemap: https://imedi.ge/sitemap.xml` |
| 2, 44 | `/sitemap.xml` | 200, 1.60 MB: **5,013 `<url>`, every one with `<lastmod>`**, but only **34 distinct lastmod dates**, range **2026-10-05 … 2026-12-05** → a rolling window, already 4 days short of 2026-10-01 |
| 3 | `/archive` | 200: 20 dated cards; `parse_listing` returns 21 items, 20 dated; `page=2…6` links present |
| 4, 5, 41, 42, 43, r3-1 | `/archive?page=2`, `10`, `40`, `80`, `120`, `300` | each a **different** 20-card page → pagination is real. Oldest card reached: 2026-11-19 at page 120, **2026-11-07 at page 300** |
| 6 | `/archive/page/2` | 200 but the "no news found" page, 0 cards — not a route |
| 7, 8 | `/feed`, `/rss` | 200 "Redirect" pages, no RSS |
| 9 | `/ge/` | 200, 200 links (home page) |
| 10 | `/sitemap_index.xml` | **404** (one flat sitemap, no index) |
| 45 | article `/ge/politika/476276/…` | 200: `extract_excerpt` 823 chars, `parse_article_date` **None** (no meta, no `<time>`, no JSON-LD, no visible stamp) |

### TV Pirveli — 14 requests

| # | Request | Result |
|---|---|---|
| 1 | `/robots.txt` | 200, 69 B: `Allow: /`, `Sitemap: https://tvpirveli.ge/_cmssitemap` |
| 2, 41 | `/_cmssitemap` | 200, 3.10 MB: **13,708 `<url>`, 13,699 article-shaped**, ids **101 … 140,449**, and **every `<lastmod>` is `2026-12-05`** (1 distinct value) → regeneration time, no publication date |
| 3 | `/ka/siaxleebi/politika` | 200: 27 cards; `parse_listing` 27 items, **0 dated**; each card shows `05.12.26 15:23` in `tvpcard__date`, which the parser does not read |
| 4 | `?page=2` | same 27 cards → no pagination |
| 5 | `/ka/siaxleebi/politika/page/2` | **404** |
| 6 | `/sitemap.xml` | **404** |
| 7 | `/ka/rss` | **404** |
| 8 | `/ka/siaxleebi` | 200, 27 cards (section root, same head) |
| 42 | article `…/politika/140471-…` (2026-12-05) | 200: `extract_excerpt` 1,500; JSON-LD `"datePublished" : "2026-12-05T15:23"` → `_parse_iso_datetime` **None** (no seconds); visible `news__date-text` `05.12.26 15:23` |

### Rustavi 2 — 20 requests

| # | Request | Result |
|---|---|---|
| 1 | `/robots.txt` | 200, 40 B: a **single** `User-agent: Googlebot` group, `Disallow: */date/*` — there is **no `*` group** (§9 q1) |
| 2 | `/sitemap.xml` | 200: 642 `<loc>`, 162 `/ka/news/` locs, ids ≤ **73,901**, `lastmod` **2017** → stale, cannot reach 2026-10-01 |
| 3 | `/ka/news` | 200: `parse_listing` **52 items, 0 dated**; each card has `<div class="date_l en">05-12-2026</div>` + `<span class="dt">15:40</span>`; newest id 373,643, oldest 373,584 |
| 4, 5, 6 | `?page=2`, `/page/2`, `?page=10` | **the same 52 items** → no pagination (`?page=` appears in the markup but the server ignores it) |
| 7, 8 | `/feed`, `/rss` | **404** |
| 9 | `/ka/news/all` | 200, 44 cards, same head → not a deeper route |
| 41–45 | `/ka/news/373643`, `/370000`, `/360000`, `/350000`, `/340000` | all 200; JSON-LD `datePublished` with offset → `parse_article_date` **works**: 2026-12-05, 2026-11-05, 2026-08-02, 2026-05-08, 2026-02-15 |
| 46–51 | `/ka/news/373642`, `373640`, `373638`, `373635`, `373633`, `373631` | all 200, dated 2026-12-05; excerpts 447, 1,289, 286, 398, 146, 270 chars |

Id ↔ date calibration: 373,643 → 2026-12-05; 370,000 → 2026-11-05 (3,643 ids / 30 days); 360,000 → 2026-08-02
(10,000 / 95 days); 350,000 → 2026-05-08; 340,000 → 2026-02-15. **≈ 105–121 ids/day**, so **2026-10-01 ≈ id 366,300**
and a full walk from the head is ≈ 7,350 ids.

Text yield, measured on the 11 article pages above: 10 carried prose (146–1,289 chars), 1 carried none
(`/ka/news/373643`, the "ასევე" lead-paragraph case in FR-7). For reference, the D-046 figure in the corpus is 16 of 43
≈ 37 %; today's listing route stores 52 items per run and every one is dated from its own page.

## 9. Questions for George (stop conditions, not decisions taken here)

1. **Rustavi 2's `robots.txt` names only Googlebot** (`Disallow: */date/*`). Read literally (RFC 9309), no group
   applies to this project's agent, so nothing is disallowed. The proposal is to honour `*/date/*` anyway — it costs
   nothing (the walk uses `/ka/news/<id>`), and reading a robots file as inapplicable because of a missing `*` group
   is the kind of cleverness SPEC-020 FR-5 exists to prevent. **Confirm "honour it anyway", or record the literal
   reading as the decision.**
2. **Imedi's volume choice.** Card-only walking reaches 2026-10-01 in ≈ 695 requests (≈ 23 min) and stores dated
   *headlines*; fetching each article page adds ≈ 13,900 requests (≈ 8 h) and stores full text plus bodies. This is a
   cost/coverage decision, not an implementation detail. **Which one?** (A third option: card-only now, bodies via the
   existing `ingest-web --bodies` pass later.)
3. **The extractor change (FR-7).** Relaxing the teaser-marker rule and adding Rustavi 2's body container changes the
   *future* stored excerpt for every outlet that shares those rules (POSTV, GPB, Formula included). Existing rows are
   not rewritten. **Approve the change here, or split it into its own spec?**
4. **Body caching inside these walks (FR-8).** It closes the follow-up in `docs/STATUS.md` ("the backfill path should
   cache bodies itself") and removes a second pass over the same pages. **Approve it as part of this spec?**
5. **The 2026-10-01 window start is not challenged here.** Imedi's sitemap can no longer reach it and Rustavi 2's and
   TV Pirveli's walks land at ids measured *today*; the start stays 2026-10-01 and any shortfall is reported as
   `coverage_from` (FR-2), never estimated.

## Implementation Status

STATUS: **`planning`** (see `SPEC-023.status`). Drafted 2026-12-05 from the read-only probe in §8; **no backfill has
been run, no code has been written, and nothing was written to `data/gtaf.duckdb`.** The three outlets' corpora are
unchanged: Imedi 1,029 rows (9 days of the window), TV Pirveli 670 (2 days, all at 00:00), Rustavi 2 16 (2 days).

Prerequisites this draft relies on, both true today: `sources.coverage_from` and `sources.yield_pct` exist (schema v18),
and the FR-6 yield repair of 2026-12-05 means a walk now writes `yield_pct` instead of leaving it NULL.

| 43 | article `…/politika/133638-…` | 200: excerpt 1,291; visible `18.08.26` → id 133,638 ≈ **2026-08-18** |
| 44 | article `…/tabloidi/128256-…` | 200: excerpt 1,500; page date **2026-05-23** |
| r3-1 | id **136,000** | 200: `datePublished 2026-09-26T20:55`, excerpt 388 |
| r3-2 | id **137,000** | 200: `datePublished 2026-10-13T11:24`, excerpt 252 |

→ **2026-10-01 ≈ id 136,300**; newest id 140,449 → a walk of ≈ 4,150 ids. Ids are dense and resolve for any value
tested, so a nonexistent id answers with a page (not a 404) and the walk must read the date, not the status, to decide.

   `lastmod` was used; the walk will add *new* rows with real times while the old rows keep their day stamps. Weekly
   shares would mix two date precisions without saying so. *Mitigation:* the report states per-outlet date precision
   and provenance, and the spec does not silently re-date stored rows (FR-2's non-goal).
3. **A yield read as a property of the outlet.** Rustavi 2's 16/43 was a *route* measurement (one listing page on one
   day). Today's 11-page sample gives 10 pages with prose. Neither is "Rustavi 2's yield". *Mitigation:* FR-7 records
   yield per run with its own request and text counts, and the low-yield flag is per run, not per outlet.

| Imedi | page ≈ 695 (`?page=300` reached 2026-11-07) | **≈ 695 page requests** (cards carry the date) | 2 | ≈ 23 min |
| Imedi (with article pages) | as above + one request per new article | ≈ 14,600 | 37 | ≈ 8 h |
| TV Pirveli | id ≈ 136,300 (136,000 → 2026-09-26; 137,000 → 2026-10-13) | **≈ 4,150 article requests** | 11 | ≈ 2.3 h |
| Rustavi 2 | id ≈ 366,300 (370,000 → 2026-11-05; 360,000 → 2026-08-02; ≈ 105–121 ids/day) | **≈ 7,350 article requests** | 19 | ≈ 4 h |

The Imedi volume choice is a real trade — 23 minutes for dated headlines, 8 hours for dated full text — and is put to
George as §9 question 2 rather than decided here.

  `ingest.refused`, `ingest.source_stopped`, `ingest.coverage_gap` — from the walk path too. Measured 2026-12-05:
  `logs/app.jsonl` holds **no** `ingest.*` event, because neither `ingest_web.py` nor `backfill.py` logs at all, so the
  excerpt share in `COVERAGE-REPORT1.md` was the only per-run trace and the yield column stayed NULL. Never log an
  article body.

- **FR-12** THE SYSTEM SHALL NOT change the `sources` schema version for the discovery work: `coverage_from`,
  `yield_pct` and `robots_hash` already exist (schema v18). A new field a walk needs lives in the cursor JSON
  (`data/backfill/<source>.json`), not in the database.

  dated articles are older than `start`, THE SYSTEM SHALL stop and mark the cursor `complete`. Rationale measured: a
  single back-dated or pinned article must not end a walk (SPEC-020 FR-8 already applies this rule to POSTV).

- **FR-4** THE SYSTEM SHALL record `published_at` from a named per-outlet source with its precision, and SHALL accept
  the ISO form these outlets publish, which has **no seconds**:

  | Outlet | `published_at` source | Precision | Measured gap it closes |
  |---|---|---|---|
  | Imedi | the archive card's stamp (already parsed by `parse_listing`; 20 of 21 cards dated per page) | minute | article pages carry **no** machine-readable date (`parse_article_date` → None) |
  | TV Pirveli | the article page's JSON-LD `datePublished`, e.g. `2026-09-26T20:55`, else the visible `news__date-text` `26.09.26 20:55` | minute | `_parse_iso_datetime` rejects a timestamp **without seconds**, so today every TV Pirveli article is undated and all 670 stored rows sit at 00:00 |
  | Rustavi 2 | the article page's JSON-LD `datePublished` (`2026-12-05T15:40:00+04:00`) — already parsed | minute | none on the article page; the listing itself parses with 0 dates |

  A page with none of these is stored undated, counted, and excluded from weekly shares (SPEC-020 FR-9).

- **FR-5** THE SYSTEM SHALL re-read `robots.txt` at the start of every run, SHALL never request a disallowed path, and
  SHALL send no more than one request per **2 s** per origin (`--delay` may raise it, never lower it). Measured
  policies: Imedi `Allow: /` with `Disallow: /api/`, `/preview/`, `/en/preview/`; TV Pirveli `Allow: /`; Rustavi 2 has
  a single `User-agent: Googlebot` group with `Disallow: */date/*` and no `*` group (§9 q1).

- **FR-6** THE SYSTEM SHALL cap each run at `max_requests_per_run` requests and SHALL persist the cursor after every
  run, so a walk is resumable across as many runs as the cap requires. A cap hit is reported as `paused`, never as
  `complete`.

