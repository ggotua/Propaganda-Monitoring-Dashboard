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
              D-049 (GPB feed), D-050 (George's answers to §9 as recorded 2026-12-05),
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
| Imedi (`imedi.ge`) | its `/archive` listing **does paginate** (`?page=N`, 20 dated cards per page) but the ingest reads one listing page per run, so a nightly run adds 20 rows; the sitemap is a **rolling** window (today 2026-10-05 … 2026-12-05) and can no longer reach 2026-10-01 | `imedi-archive-pages`: walk `?page=1…N`, **cards only** (George, 2026-12-05, A2) |
| TV Pirveli (`tvpirveli.ge`) | the listing does **not** paginate (`?page=2` re-serves page 1, `/page/2` is 404, `/ka/rss` is 404) and the site's `_cmssitemap` carries **one `lastmod` for all 13,708 URLs** (2026-12-05, i.e. regeneration time), so no date signal | `tvpirveli-id-walk`: walk the sitemap's numeric ids downwards, date each article from its own page |
| Rustavi 2 (`rustavi2.ge`) | `/ka/news` shows the newest **52** items and `?page=`, `/page/` and `/ka/news/all` all re-serve the same head; the sitemap is stale (`lastmod` 2017, ids ≤ 73,901 while the site is at 373,643) | `rustavi2-id-walk`: walk `/ka/news/<id>` downwards |

The three walks reuse what SPEC-020 FR-8 already built: a resumable cursor in `data/backfill/<source>.json`, a hard
request cap per run, the 2 s fetcher, `store_article` for one canonical store path, and `record_source_run` for
`coverage_from` and (now that FR-6 is repaired) `yield_pct`.

### Non-Goals

- No new outlet and no change to a leaning. Leanings stay as George recorded them (D-048).
- No change to the 2026-10-01 window start, and no re-dating of rows already stored (George, A5).
- No merged broadcast/web figure (D-034 §1); the broadcast corpus stays frozen (D-033).
- No evasion of a block: no proxy, no header spoofing, no retry by another route (SPEC-020 FR-10).
- No backfill of the three independent sites (Publika, Netgazeti, Civil.ge) — their feeds are a separate question.
- No guessing of a missing date: a publication with no reliable date is stored, counted and excluded from shares
  (SPEC-020 FR-9).
- No re-extraction of a body a **fit has used**. FR-13's re-fetch is limited to publications with no
  `publication_topics` row, so the single-version rule never rewrites evidence a figure rests on.

## 2. Boundaries

✅ Always: re-read `robots.txt` at every run; keep ≥ 2 s between requests to one origin; cap requests per run; record
`coverage_from` and per-run yield; record each date with its precision and its source; record the extractor version with
every cached body (FR-13); state in the report which outlet reached which date.

⚠️ Ask first: raising a walk's volume above the request cap in §4; changing `sources.access_mode`; switching Imedi back
to **article pages** (George chose card-only, A2 — that switch multiplies its request count by ~20, so it is a new
decision, not a tuning change); replacing a cached body a fit has used; changing a threshold in FR-7 or FR-14 to make a
measurement look better.

🚫 Never: request a robots-disallowed path (Imedi `/api/`, `/preview/`, `/en/preview/`; Rustavi 2 `/date/…`, honoured
even though only a Googlebot group names it — A1); fill a missing date or a missing day by guessing; substitute the
excerpt share for the yield; publish a per-outlet volume figure without its yield; merge broadcast and web counts;
rewrite an existing cached body outside FR-13's re-fetch.

## 3. Acceptance criteria (EARS)

- **FR-1** THE SYSTEM SHALL add one bounded, resumable discovery mechanism per outlet, selected by `source_id`, and
  SHALL refuse a source with no mechanism before spending a request:

  | Outlet | Mechanism key | Discovery | Article page requested? |
  |---|---|---|---|
  | Imedi | `imedi-archive-pages` | `GET https://imedi.ge/archive?page=<N>`, N = 1, 2, 3 …; 20 cards per page, each carrying a stamp `parse_listing` already reads | **no** — cards only (A2); bodies come from the shared `ingest-web --bodies` pass |
  | TV Pirveli | `tvpirveli-id-walk` | ids from `GET https://tvpirveli.ge/_cmssitemap` (13,699 article URLs, ids 101 … 140,449), walked **downwards** from the newest | yes — the page is the only date source (and its body is cached, FR-8) |
  | Rustavi 2 | `rustavi2-id-walk` | `GET https://rustavi2.ge/ka/news/<id>`, walked downwards from the head id read from `/ka/news` | yes — that request *is* the article |

- **FR-2** THE SYSTEM SHALL walk each outlet back to `start = 2026-10-01`, SHALL record the earliest day reached in
  `sources.coverage_from`, and WHEN an outlet cannot reach `start` (archive exhausted, ids exhausted, block) THE SYSTEM
  SHALL record the earliest date actually reached and SHALL state the gap in the coverage report. A gap is never filled
  by guessing, and a walk never reports success for a day it did not see.

- **FR-3** THE SYSTEM SHALL end a walk on a *grace* rule, not on the first old article: WHEN `grace_stop` consecutive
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
  a single `User-agent: Googlebot` group with `Disallow: */date/*` and no `*` group — **the project honours `*/date/*`
  anyway** (A1), so a path matching it is never requested even though no group names this agent.

- **FR-6** THE SYSTEM SHALL cap each run at `max_requests_per_run` requests and SHALL persist the cursor after every
  run, so a walk is resumable across as many runs as the cap requires. A cap hit is reported as `paused`, never as
  `complete`.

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

  **This change is approved inside this spec (George, 2026-12-05, A3), with two conditions that FR-13 and FR-14 make
  binding**: it is implemented and tested *before* the full body pass, and the extractor version is recorded per cached
  body so the whole cache comes from one version. It replaces the rules for every outlet that shares them (POSTV, GPB,
  Formula included); rows already stored are **not** rewritten — only the body cache is, under FR-13.

  The historical figure (Rustavi 2 "16 of 43 ≈ 37 %", D-046) is not reproduced by today's 11-page sample (91 % of pages
  carry *some* prose). The two are reconcilable through text **length** per page, which is why FR-7 reports both.

- **FR-8** THE SYSTEM SHALL write each walked article's full prose to the SPEC-022 §4.4 body cache during the walk —
  the follow-up `docs/STATUS.md` records, that the FR-8 backfill path does not cache bodies — so a second
  `ingest-web --bodies` pass is not needed for the articles these walks fetch. **Approved as part of this spec (A4).**
  The cache keeps its `write_once` invariant: a second fetch of an edited page never rewrites stored text, and the only
  exception is FR-13's version re-fetch.

- **FR-9** THE SYSTEM SHALL treat HTTP 403/429, a request timeout or a dead host as a stop for that outlet for this run
  (log it; no retry by another route; the cursor stays where it is), and SHALL skip and log a source whose site is down.

- **FR-10** THE SYSTEM SHALL deduplicate by canonical URL and by body fingerprint, exactly as the ingest does, so a
  second pass over the same ids adds no row; a re-read id is a `duplicate`, not a new publication, and its prose counts
  as text in the yield (SPEC-020 FR-6 as repaired 2026-12-05).

- **FR-11** THE SYSTEM SHALL emit the `ingest.*` log events SPEC-020 §6 names — `ingest.source`, `ingest.robots_changed`,
  `ingest.refused`, `ingest.source_stopped`, `ingest.coverage_gap` — from the walk path too. Measured 2026-12-05:
  `logs/app.jsonl` holds **no** `ingest.*` event, because neither `ingest_web.py` nor `backfill.py` logs at all, so the
  excerpt share in `COVERAGE-REPORT1.md` was the only per-run trace and the yield column stayed NULL. Never log an
  article body.

- **FR-12** THE SYSTEM SHALL NOT change the database schema for this spec: `coverage_from`, `yield_pct` and `robots_hash`
  already exist (schema v18), and a new field a walk needs lives in the cursor JSON (`data/backfill/<source>.json`) or
  in the body cache (FR-13), never in a table.

- **FR-13** THE SYSTEM SHALL make the body cache single-version, so no figure is computed from a mix of extractors
  (George's condition on A3):

  1. THE SYSTEM SHALL expose an **extractor version** — a constant in `domain/web.py`, bumped whenever `extract_body`,
     `extract_excerpt`, `BODY_CONTAINERS` or `TEASER_MARKERS` change — and SHALL record the version that produced each
     cached body **beside the body, in the cache** (`data/web-body/<publication_id>.ver`, proposed), never in the
     database (FR-12). A cached body with no version file is version `unknown`: that is exactly the state of the **333
     bodies cached on 2026-12-05**, all of them pre-change.
  2. THE SYSTEM SHALL provide a re-fetch that replaces a cached body whose recorded version differs from the current
     one, and this SHALL be the **only** path allowed to replace an existing body file — `write_once` keeps refusing to
     overwrite, because the body a fit used is evidence (D-034 §6).
  3. THE re-fetch SHALL refuse a publication that has a `publication_topics` row, whatever its version, and SHALL log
     the refusal. Measured 2026-12-05: `publication_topics` holds **0 rows** — no fit has run — so all 333 bodies are
     replaceable today; the guard exists so this stays true after the first fit.
  4. THE full `ingest-web --bodies` pass SHALL NOT start until every cached body carries the current version, and the
     pass SHALL report the version distribution it read. A run that finds a stale body while the pass is underway SHALL
     stop and report rather than mix versions.

  Evidence for the rule: the cache is 333 files, all `.txt`, with no metadata of any kind (measured 2026-12-05), so
  after the change nothing in it could distinguish text from the old extractor from text from the new one — and FR-7
  changes the text of every outlet that shares the teaser rule, not only these three.

- **FR-14** THE SYSTEM SHALL measure the extractor change on a **pinned sample** and report it before the full body
  pass (George's condition on A3):

  1. The sample is **25 publications per source**, taken as the first 25 uncached rows in `list_publication_urls`
     order; the ids SHALL be written to the eval document, so "the same 25" is checkable rather than asserted.
  2. Each sampled page SHALL be fetched **once** and its HTML kept, so both measurements run on identical input and a
     page edited between them cannot be mistaken for an extractor effect.
  3. THE SYSTEM SHALL report the **no-body rate per source** for the pre-change extractor and for the post-change
     extractor on that same saved HTML, with the extractor version of each column, in `docs/WEB-BODY-EXTRACT.md`,
     together with `body_chars` (median and quartiles) per source, since FR-7 argues length is the measure that
     reconciles the yield figures.
  4. The pre-change column SHALL be produced by the extractor as it stood at the pre-change commit (named in the doc),
     not by a re-typed copy of it — the comparison is only meaningful if "before" is the code that actually ran.

  Baseline, from the 2026-12-05 body pass (second batch of 25 per source): **Imedi 7 of 25 no-body**, **POSTV 8 of 25**,
  GPB 5 of 25, Formula 5 of 25, Netgazeti 1 of 2, TV Pirveli 0 of 25, Rustavi 2 0 of 0 (already complete). Those are the
  numbers the change is judged against; a rate that does not improve is **reported as it stands** — the measurement is
  not tuned, and no threshold moves to make it look better.

## 4. Examples (EP + BVA)

| Case | Input | Expected | Test |
|---|---|---|---|
| E1 (FR-1) | source `imedi` | `imedi-archive-pages` selected; `?page=1…` requested, **no article page** | `test_fr1_imedi_archive_mechanism` |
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
| E13 (FR-5) | Rustavi 2 URL matching `*/date/*` | never requested, though no group names this agent (A1) | `test_fr5_rustavi2_date_path_honoured_without_star_group` |
| E14 (FR-6) | run hits `max_requests_per_run` | `paused`, cursor advanced, resumable | `test_fr6_cap_pauses_and_resumes` |
| E15 (FR-7) | page whose lead paragraph contains "ასევე" | excerpt kept, not emptied | `test_fr7_lead_containing_aseve_keeps_text` |
| E16 (FR-7) | Rustavi 2 page with `id="nw_txt"` body | body region starts at the article container | `test_fr7_rustavi2_body_container` |
| E17 (FR-7) | walk yields 16 of 43 | `yield_pct ≈ 37.2`, flagged low (`< 40`) | `test_fr7_low_yield_flagged` |
| E18 (FR-8) | walked article with prose | body written once to the cache; second walk writes nothing | `test_fr8_walk_caches_body_once` |
| E19 (FR-9) | HTTP 429 mid-walk | stop, log, cursor unchanged | `test_fr9_block_stops_and_keeps_cursor` |
| E20 (FR-10) | same id walked twice | one row; second is a duplicate; text still counts | `test_fr10_second_pass_adds_no_row` |
| E21 (FR-11) | any completed walk | `ingest.source` log event carries discovered, text, yield, requests | `test_fr11_ingest_source_logged` |
| E22 (FR-13) | body cached before the change (no `.ver` file) | read as version `unknown`, never as current | `test_fr13_unversioned_body_reads_as_unknown` |
| E23 (FR-13) | cached body at version `1`, extractor now `2` | re-fetch replaces it and writes `.ver` = 2 | `test_fr13_stale_body_refetched_and_versioned` |
| E24 (FR-13) | publication with a `publication_topics` row, stale version | refused, logged, file untouched | `test_fr13_refuses_to_replace_a_fitted_body` |
| E25 (FR-13) | `--bodies` pass finds one stale body among current ones | pass stops and reports the mix; nothing written | `test_fr13_pass_refuses_mixed_versions` |
| E26 (FR-14) | same saved HTML, pre-change and post-change extractor | both no-body rates reported per source on the same ids | `test_fr14_same_sample_before_and_after` |
| E27 (FR-14) | sample of 25 where the change fixes 1 of 7 no-body pages | doc reports 7/25 → 6/25 (not "improved") | `test_fr14_rate_reported_as_measured` |

Each `Test` is a named pytest test in `tests/`, offline against saved fixtures (the pages captured by §8's probe and by
FR-14's sample live under `tests/fixtures/web/` once this spec is approved), no network.

Defaults (George has answered the §9 questions; these remain implementer-settable): `coverage_start = 2026-10-01`,
`grace_stop = 5` (POSTV uses `POSTV_STOP_GRACE`), `max_requests_per_run = 400`, `request_delay_s = 2`,
`request_timeout_s = 30`, `min_yield_pct = 40` (unchanged from SPEC-020), `sample_size = 25` (FR-14). At 2 s per
request a 400-request run is ≈ 13 minutes of wall clock.

### Measured cost of each walk (estimation basis in §8)

| Outlet | Window-start position (measured) | Requests to reach it | Runs at 400/run | Wall clock at 2 s |
|---|---|---|---|---|
| Imedi | page ≈ 695 (`?page=300` reached 2026-11-07) | **≈ 695 page requests** (cards carry the date) | 2 | ≈ 23 min |
| TV Pirveli | id ≈ 136,300 (136,000 → 2026-09-26; 137,000 → 2026-10-13) | **≈ 4,150 article requests** | 11 | ≈ 2.3 h |
| Rustavi 2 | id ≈ 366,300 (370,000 → 2026-11-05; 360,000 → 2026-08-02; ≈ 105–121 ids/day) | **≈ 7,350 article requests** | 19 | ≈ 4 h |

Imedi's article pages are **not** fetched (A2): the card-only walk is ≈ 23 minutes and stores dated headlines; its
bodies arrive through the shared `ingest-web --bodies` pass, one request per publication (≈ 1,030 today, ≈ 8 h only if
every row is still uncached).

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1 mechanism per outlet | a `MECHANISMS` entry per `source_id` in `application/backfill.py`; refusal before any request |
| FR-2 window + `coverage_from` | the walk's stop rule + `record_source_run(coverage_from=…)`; the report states the gap |
| FR-3 grace stop | the walk's consecutive-old counter (as POSTV already does) |
| FR-4 dates + precision | per-outlet date source in `domain/web.py`; the no-seconds ISO form accepted by `_parse_iso_datetime` |
| FR-5 robots + delay | `BrowserFetcher` (RFC 9309 parser, per-origin throttle); `sources.robots_hash` re-checked per run; the `*/date/*` honouring is an added rule for Rustavi 2 |
| FR-6 cap + resumable cursor | `max_requests` in the walk + `data/backfill/<source>.json` |
| FR-7 yield + low-yield flag | `compute_yield` / `is_low_yield` → `sources.yield_pct`; extractor changes in `domain/web.py` |
| FR-8 body cache during the walk | `WebBodyCache.write_once` called from the walk's store step |
| FR-9 stops and skips | the walk's typed-error branches + logging |
| FR-10 dedupe | canonical URL + `body_fingerprint` in `store_article` |
| FR-11 log events | `ingest.*` events emitted from `ingest_web.py` and `backfill.py` |
| FR-12 no schema change | cursor JSON + cache sidecars only; `schema_version` stays 18 |
| FR-13 single-version cache | `EXTRACTOR_VERSION` in `domain/web.py`; `.ver` sidecar written by `WebBodyCache`; the re-fetch guarded by the `publication_topics` lookup |
| FR-14 before/after measurement | an offline harness over saved HTML + `docs/WEB-BODY-EXTRACT.md` |
| FR-15 stall rule (§10) | `_ProgressGuard` + `NO_PROGRESS_STOP = 5` in `application/backfill.py`; `stalled_reason` in the cursor JSON, `ingest.source_stalled`, and the runner skipping a stalled outlet |
| FR-16 Imedi sitemap route (§10.1) | `imedi-sitemap-route` mechanism in `application/backfill.py`: one sitemap snapshot into `data/raw/imedi-sitemap/` (git-ignored, sha256 sidecar), then one request per article id; the date from the page's own stamp (`parse_imedi_stamp` in `domain/web.py`, `KA_MONTHS`, minute precision, Tbilisi local); its own cursor `imedi-sitemap-route.json`; FR-15 with the same `_ProgressGuard` |

## 6. Logging

Emit from the walk path, never an article body: `ingest.source` (source_id, discovered, stored_with_text, yield_pct,
requests, robots_status), `ingest.robots_changed` (source_id, old_hash, new_hash), `ingest.refused` (source_id, reason),
`ingest.source_stopped` (source_id, reason), `ingest.coverage_gap` (source_id, coverage_from),
`ingest.walk_paused` (source_id, next_position, requests) for a cap hit, and — FR-13 —
`ingest.body_refetch` (source_id, publication_id, from_version, to_version) and
`ingest.body_refetch_refused` (source_id, publication_id, reason). Event names are dotted and stable — treat them as an
API (`docs/steering/conventions.md`).

## 7. Stage 6 validity: four ways this could mislead or break

1. **Coverage read as content.** Filling October for Imedi, TV Pirveli and Rustavi 2 makes a six-outlet weekly table
   possible for the first time. It does not make the outlets comparable: the volume split is already 5.5:1 and the
   genres differ (Rustavi 2 is video-heavy, TV Pirveli is a CMS dump). *Mitigation:* per-outlet figures only, or per
   side with the outlet counts printed, and every volume figure carries its yield (D-048, D-034).
2. **A re-dated corpus read as a corrected one.** TV Pirveli's 670 existing rows sit at 00:00 because the sitemap's
   `lastmod` was used; the walk will add *new* rows with real times while the old rows keep their day stamps. Weekly
   shares would mix two date precisions without saying so. *Mitigation:* the report states per-outlet date precision
   and provenance, and the spec does not silently re-date stored rows (FR-2's non-goal).
3. **A yield read as a property of the outlet.** Rustavi 2's 16/43 was a *route* measurement (one listing page on one
   day). Today's 11-page sample gives 10 pages with prose. Neither is "Rustavi 2's yield". *Mitigation:* FR-7 records
   yield per run with its own request and text counts, and the low-yield flag is per run, not per outlet.
4. **A cache of two extractors read as one corpus.** FR-7 changes what `extract_body` returns for every outlet sharing
   the teaser rule. A corpus half-extracted by the old rules and half by the new ones would produce a length
   distribution and a no-body rate that belong to neither. *Mitigation:* FR-13's versioned cache with the 333
   pre-change bodies re-fetched before the pass, FR-14's before/after measurement on identical HTML, and the rule that
   a body a fit has used is never replaced. The residual risk is stated rather than removed: the re-fetch re-reads
   pages as they are **today**, so an article edited since its first fetch can come back shorter or longer, and the
   report says so where it matters.

## 8. Probe evidence (read-only, 2026-12-05)

`BrowserFetcher(delay_s=2.0)`, `robots.txt` read first and honoured, 16 / 14 / 20 requests, no database write. The saved
bodies were analysed with the project's own `parse_listing`, `parse_article_date`, `extract_excerpt` and `extract_body`,
so each finding is a property of *this* code, not of a hand reading.

### 8.1 Imedi — 16 requests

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

### 8.2 TV Pirveli — 14 requests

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
| 43 | article `…/politika/133638-…` | 200: excerpt 1,291; visible `18.08.26` → id 133,638 ≈ **2026-08-18** |
| 44 | article `…/tabloidi/128256-…` | 200: excerpt 1,500; page date **2026-05-23** |
| r3-1 | id **136,000** | 200: `datePublished 2026-09-26T20:55`, excerpt 388 |
| r3-2 | id **137,000** | 200: `datePublished 2026-10-13T11:24`, excerpt 252 |

→ **2026-10-01 ≈ id 136,300**; newest id 140,449 → a walk of ≈ 4,150 ids. Ids are dense and resolve for any value
tested, so a nonexistent id answers with a page (not a 404) and the walk must read the date, not the status, to decide.

### 8.3 Rustavi 2 — 20 requests

| # | Request | Result |
|---|---|---|
| 1 | `/robots.txt` | 200, 40 B: a **single** `User-agent: Googlebot` group, `Disallow: */date/*` — there is **no `*` group** (A1: honoured anyway) |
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

### 8.4 Body-cache baseline — the 333, and the sample FR-14 measures (measured 2026-12-05)

Two `gtaf ingest-web --bodies --delay 2` batches (limits 40 then 25, requests bounded, not rows) filled **333 of
10,847** publications. Per source after both batches, and the second batch's own outcomes, which are FR-14's baseline:

| Source | cached / stored | batch 2: attempted · recovered · **no body** · failed |
|---|---|---|
| TV Pirveli | 65 / 670 | 25 · 25 · **0** · 0 |
| GPB | 59 / 5,876 | 25 · 20 · **5** · 0 |
| Formula | 57 / 976 | 25 · 20 · **5** · 0 |
| Imedi | 54 / 1,029 | 25 · 18 · **7** · 0 |
| POSTV | 51 / 2,247 | 25 · 17 · **8** · 0 |
| Netgazeti | 30 / 32 | 2 · 0 · **1** · 1 |
| Rustavi 2 | 16 / 16 | complete |
| Publika | 1 / 1 | complete |
| **total** | **333 / 10,847** | 41 no-body pages, 2 fetch failures, 0 robots-blocked, across both batches |

The cache holds **333 `.txt` files and nothing else** — no version marker, no manifest, no index. Every one was written
by the extractor as it stands **before** FR-7's change, which is why FR-13 reads them as `unknown`.

## 9. George's answers (2026-12-05)

The five questions this spec left open (they were §9 of the draft) were answered by George on 2026-12-05 and are
recorded here as the spec's binding answers. They are also recorded as [D-050](../steering/decisions.md). Approving
the *spec* is a separate act: `SPEC-023.status` remains `planning` until George sets it to `approved`.

**A1 — Rustavi 2's `robots.txt`: honour `*/date/*` anyway.** Read literally (RFC 9309), no group names this agent, so
nothing would be disallowed. The project honours the rule regardless: a path matching `*/date/*` is never requested,
even though the walk uses `/ka/news/<id>` and never needs one. Reading a robots file as inapplicable because a `*`
group is missing is exactly the cleverness SPEC-020 FR-5 exists to prevent. *Where:* FR-5, §2 🚫, E13.

**A2 — Imedi: card-only walk now, bodies later through the shared body pass.** The archive walk reaches 2026-10-01 in
≈ 695 page requests (≈ 23 min) and stores dated headlines; article pages are not fetched by the walk, and their bodies
arrive through `gtaf ingest-web --bodies` (FR-8's cache, one request per publication). The ~13,900-request / ~8-hour
article-per-card alternative is not adopted. *Where:* §1 table, FR-1 (Imedi row), §4 cost table. Switching later is an
Ask First boundary, not a tuning change.

**A3 — the extractor change (FR-7) is approved inside this spec, with two conditions and one measurement.** All three
bind:

1. it is **implemented and tested BEFORE the full body pass**, so the pass runs on the final extractor;
2. the **333 bodies already cached are re-fetched with the new extractor**, so the entire cache comes from one extractor
   version, and **the extractor version is recorded per cached body**;
3. **a measurement of the no-body rate per source on the same 25-article sample, before and after the change** (Imedi
   7/25 and POSTV 8/25 as measured today), added at George's request.

   Consequence recorded honestly: re-fetching replaces stored text, which the cache's `write_once` rule forbids for the
   reason D-034 §6 gives (a body a fit used is evidence). It is permitted here *only* because no fit has run —
   `publication_topics` holds 0 rows (verified 2026-12-05) — and FR-13 keeps that bound in code by refusing a
   publication that has a topic row. *Where:* FR-7 (approval), FR-13 (versioning, re-fetch, guard), FR-14 (measurement),
   §7 risk 4, E22–E27.

**A4 — body caching inside the walks (FR-8) is approved.** The walks cache each fetched article's prose as they store
it, which closes the `docs/STATUS.md` follow-up ("the backfill path should cache bodies itself") and removes a second
pass over the same pages. `write_once` still governs, except for FR-13's version re-fetch. *Where:* FR-8.

**A5 — the 2026-10-01 window start stays.** Imedi's sitemap can no longer reach it and the two id walks land at ids
measured on one day; the start is unchanged and any shortfall is reported as `coverage_from` (FR-2), never estimated.
*Where:* FR-2, Non-Goals.

Nothing in these answers weakens an acceptance criterion, and none of them authorises a guess: a date with no source, a
day with no collection and a body with no text are still recorded as absent.

## Implementation Status

STATUS: **`approved`** (George, 2026-12-05) and **implemented the same day**. §9's five answers (A1–A5) are
folded into FR-1, FR-5, FR-7, FR-8, FR-13, FR-14 and §7 risk 4. Steps 1–4 of the required order below are done
(extractor + tests, versioned cache, measurement, re-fetch tooling); steps 5–7 are the walks and the body pass,
which the chained script `scripts/run_spec023_backfill.ps1` runs unattended, followed by the coverage refresh.
The measurement that A3 demanded is in §9 of this section, and in full in `docs/WEB-BODY-EXTRACT.md` with the
25 ids per source.

Prerequisites this draft relies on, both true today: `sources.coverage_from` and `sources.yield_pct` exist (schema v18),
and the FR-6 yield repair of 2026-12-05 means a walk now writes `yield_pct` instead of leaving it NULL.

### Required order of work (A3 makes this binding)

1. **FR-7 extractor change + its tests** (E15, E16) — teaser-marker rule and the Rustavi 2 body container, offline
   against the pages saved in §8.
2. **FR-13 versioned cache** (`EXTRACTOR_VERSION`, `.ver` sidecar, `write_once` unchanged, the `publication_topics`
   guard, E22–E25) — implemented and tested before any body is re-fetched.
3. **FR-14 measurement** — fetch the 25-per-source sample once, save the HTML, report no-body rate and `body_chars`
   before/after in `docs/WEB-BODY-EXTRACT.md`, on identical input.
4. **FR-13 re-fetch of the 333 cached bodies** under the new extractor, then verify the cache is single-version.
5. **The three walks** (FR-1 … FR-8) — resumable at 400 requests per run, caching bodies as they store.
6. **The rest of the body pass** (`ingest-web --bodies`) until every source reports `attempted 0`.
7. **`docs/COVERAGE-REPORT1.md` refresh** from the completed walks: per outlet, which days are now held, `coverage_from`
   with its shortfall, date precision and provenance, and the yield and `body_chars` beside every volume figure.

Steps 1–4 change stored text; steps 5–6 add rows; step 7 re-measures. A failure in 1–4 stops the sequence — the walks
must not start on a mixed cache.

## Implementation record (2026-12-05)

What landed, in the order the section above requires, with the gate results in `docs/STATUS.md`.

| Step | State | Where |
|---|---|---|
| 1. FR-7 extractor + tests | **done** — teaser break fires on position/short label after the first kept paragraph; `id="nw_txt"` and `itemprop="articleBody"` containers; `EXTRACTOR_VERSION = 2` | `src/gtaf/domain/web.py`, `tests/test_web_extract.py` (E9–E17) |
| 2. FR-13 versioned cache | **done** — `.ver` sidecar, `write_once` still refuses to overwrite, `replace()` is the single re-fetch path, `publication_topics` guard, `--bodies` refuses a mixed cache | `src/gtaf/infrastructure/web_body_cache.py`, `src/gtaf/application/ingest_web.py`, `tests/test_web_body_versions.py` (E22–E25) |
| 3. FR-14 measurement | **done** — 25-per-source sample fetched once, saved, both columns on the same HTML | `scripts/fr14_measure.py`, `scripts/…`, `docs/WEB-BODY-EXTRACT.md`, `tests/test_body_eval.py` (E26–E27) |
| 4. Re-fetch of the 333 | **tooling done, run pending** — `gtaf ingest-web --refetch-bodies`, looped by the chained script until the cache is single-version | `scripts/run_spec023_backfill.ps1` |
| 5. The three walks | **implemented, run started** — `imedi-archive-pages`, `tvpirveli-id-walk`, `rustavi2-id-walk`, 400 requests per run, bodies cached as they store | `src/gtaf/application/backfill.py`, `tests/test_backfill_core_outlets.py` (E1–E8, E12–E14, E18–E21) |
| 6. The rest of the body pass | **started** by the same script | `gtaf ingest-web --bodies` |
| 7. Coverage-report refresh | **pending** the walks | `docs/COVERAGE-REPORT1.md` |

### The FR-14 measurement (E26, E27)

Same saved HTML, pre-change extractor loaded from commit `c14826e`, current extractor from the working tree:

| Source | before (v1) | after (v2) |
|---|---|---|
| formula | 8/25 | **3/25** |
| gpb | 9/25 | **0/25** |
| imedi | 12/25 | **11/25** |
| netgazeti | 1/1 | **0/1** |
| postv | 9/25 | **0/25** |
| tvpirveli | 0/25 | 0/25 |

Rustavi 2, Publika and Civil.ge have no uncached publication to sample and are not measured here. The numbers are
reported as they stand: Imedi's eleven no-body pages did not change, and the document says so rather than
averaging them into an "improvement". The 2026-12-05 batch baseline in §8.4 measures *different* publications
(the body pass had already cached the first 50 uncached rows per source) and is not this table's before-column.


## 10. Amendment (2026-12-06): FR-15 — a walk stops when the outlet stops descending

Authorised by George in session on 2026-12-06, after the chained run spent 1,250 Imedi requests without reaching a
single day further back. It **adds** one requirement and records one measured finding; it changes no existing FR,
weakens no threshold and reverses no decision.

### FR-15

- **FR-15** WHEN a walk's last `K` pages or ids (a) added no publication the corpus did not already hold and (b) moved
  the earliest date reached not at all, THE SYSTEM SHALL stop that walk, SHALL NOT report it as `complete`, SHALL
  record `coverage_from` as the earliest date actually reached, and SHALL record why in the cursor
  (`stalled_reason`) and in an `ingest.source_stalled` warning.

  `K = 5` (`NO_PROGRESS_STOP`). The guard (`application.backfill._ProgressGuard`) is seeded with the cursor's
  `oldest_date`, so a resumed run cannot claim a day it did not see; "new publication" means a url this run has not
  stored yet, or — for the two id walks — an article whose prose the corpus does not already hold under another url
  (FR-10's duplicate). A 404 hole in an id space is **not** stagnation, and neither is a page of one day that keeps
  offering new articles; both are tested (E30, E31). A stalled cursor is a measured shortfall, not a pause: the runner
  skips it (`scripts/run_spec023_backfill.ps1`) instead of resuming into the same pages forever.

- **FR-15.1** The stall is a property of the **mechanism**, not of the outlet. Recording it authorises no other route;
  reaching an earlier day needs a new mechanism and George's approval (see below).

### Examples

| # (FR) | Given | Then | Test |
|---|---|---|---|
| E28 (FR-15) | Imedi's archive descends for three pages, then serves its last page again | the walk stops after `K` repeats, `complete` is false, `coverage_from` is the day reached, the cursor carries `stalled_reason` naming that day | `test_fr15_clamped_archive_stalls_instead_of_walking_forever` |
| E29 (FR-15) | the same archive, resumed from the stalled cursor | the clamp is recognised in `K + 1` requests, not another 400 | `test_fr15_restart_at_the_clamp_costs_k_pages_not_a_run` |
| E30 (FR-15) | every page stands inside one day but carries new articles | the walk keeps going to its cap: the date not moving is not stagnation on its own | `test_fr15_a_long_day_is_not_a_stall` |
| E31 (FR-15) | six consecutive Rustavi 2 ids answer 404, then one answers | the holes are counted as gaps and the walk continues | `test_fr15_id_holes_are_not_a_stall` |
| E32 (FR-15) | eight TV Pirveli articles, none with a parseable date | each is stored and counted `undated`; the walk is not stalled | `test_fr15_undated_article_is_progress_not_stagnation` |

Logging (FR-11 names): `ingest.source_stalled` (WARNING, `source_id`, `reason`, `next_position`, `coverage_from`),
emitted instead of `ingest.walk_paused` for that run. CLI status: `stalled (<reason>) — this mechanism cannot go
further`. Cursor field: `stalled_reason` (JSON only — FR-12's no-schema-change still holds).


### The measured shortfall: Imedi's `/archive` stops at page 199, and the stop moves forward

Read-only probes, 2026-12-06, two-second delay, no database writes (`.tmp/imedi_probe.py`,
`.tmp/imedi_boundary.py`, `.tmp/imedi_edgesearch.py`, `.tmp/imedi_sitemap.py` — the HTML they saved is under
`.tmp/imedi-probe/`, which is not committed).

| Probe | Result |
|---|---|
| `?page=300, 350, 400, 500, 1000, 1600` | the **same** 21 cards every time, 20 of them dated **2026-11-08**, one undated (`/ge/teqnologiebi`); HTTP 200, no "no news" template, no error |
| bisection between 1 and 200 | **page 199 is the last real page** (ids 481389–481418, all 2026-11-08); page 198 is the boundary (2026-11-09 + 2026-11-08); every page from 200 on repeats a page it has already shown |
| pages 200 … 220 | identical to each other (ids 481361–481419) |
| pages 300 … 1600 | identical to each other (ids 481360–481385) — a **different** dead page from 200's, so which page the outlet repeats is not stable, but nothing past 199 is ever older than 2026-11-08 |
| the walk itself, 13:16 UTC | 400 requests, `stored 8400`, **0 new dates**: `oldest` stayed 2026-11-07 while `next position` ran 1611 → 1686 |

Two consequences, both measured rather than inferred:

1. **2026-10-01 is unreachable through `/archive` by any amount of walking.** The deepest day the archive served on
   2026-12-06 was **2026-11-07**, and only at the very start of that day (05:02 UTC, ids 481318–481329 — the 12 rows the
   corpus holds from this outlet); by 13:00 its tail was **2026-11-08**. The gap to the window start is 38 days.
2. **The window slides forward.** At 05:02 UTC the last page still carried ids 481318–481329 dated 2026-11-07; at
   13:00 UTC the last page carried ids from 481360 dated 2026-11-08. The outlet keeps roughly 199 pages ≈ 4,180
   articles, so each day of delay pushes the reachable start a day later — 2026-11-07 is already gone from it.

With FR-15 in place the same run costs **6 requests** and records
`stalled (no progress: 5 consecutive pages added no new publication and did not move the oldest date (2026-11-07))`
— measured live on 2026-12-06 at 13:29 UTC, `requests 6`, cursor `next_position 1691`, `complete false`,
`stalled_reason` set.

### Routes to 2026-10-01 — evidenced, not run, and awaiting George

1. **`https://imedi.ge/sitemap.xml` (declared by its own robots.txt).** Measured once, 2026-12-06: 1,590,191 bytes,
   **5,013 `<url>` entries of which 5,000 carry an article id**, ids **476269 … 485815**, and **5,001 distinct
   `<lastmod>` values** running **2026-10-05T19:43:51Z … 2026-12-06T13:24:00Z** — i.e. it reaches back to the window's
   first week, beyond the archive's wall, for one request. It is *not* a date source on the evidence: on five ids whose
   day the archive cards had already given, four `lastmod` stamps agree with the card's date and one does not
   (id 481318: card 2026-11-07, `lastmod` 2026-11-08T17:41Z), so `lastmod` reads as a *modification* stamp and using it
   as `published_at` would be a guess (`docs/steering/principles.md`). The sitemap is therefore a **discovery**
   mechanism that needs a date decision: (a) article page for the date — but Imedi's article pages carry no
   machine-readable date at all (A2), which is why the archive walk used the card stamp; (b) `lastmod` accepted as the
   date, with its disagreement stated; or (c) ids calibrated against the ~4,100 dated rows already held. Each is a
   methodological choice for George, not an implementation detail.
2. **An id walk over the sitemap's ids** is the cheap shape of that: 5,000 ids, no pagination, and the ids are
   contiguous enough that the walk resumes by id like Rustavi 2's. It reaches 2026-10-05 in the sitemap's *current*
   state; the tail drops as new articles arrive, exactly like the archive's.
3. **Category archives** (`/ge/politika`, `/ge/sazogadoba`, …): not evidenced as paginated. The listing's own
   navigation offers only `/archive` and `/archive?page=2 … 10` (offline scan of the saved page-1 HTML), so no
   category or date archive link exists that would be walked without first measuring the category pages.
4. **Date archives** (`/ge/date/<day>`): no such link exists anywhere in the listing, the sitemap or robots.txt —
   nothing to measure yet, and Rustavi 2's `*/date/*` precedent does not transfer without evidence.

Nothing in *this* section is approved for implementation, and the routes above stay as measured on the morning of
2026-12-06. **Later the same day §10.1 chooses route 1 and records it as FR-16**, approved by George under the
sampling condition the amendment states: the article page was measured to carry its own visible stamp, so option (a)
is the answer and (b) `lastmod` and (c) id calibration are rejected. FR-15 only stops the archive walk honestly;
reaching October from this outlet is the new route in §10.1.

### Amendment 10.1 (2026-12-06, pre-approved by George under two conditions): FR-16 — the Imedi sitemap route

George's instruction in session on 2026-12-06: *"pre-approves a SPEC-023 amendment for an Imedi route (sitemap
snapshot → article page → visible date + body, 2 s, FR-15 stop rule) ON CONDITION that the date element is found on
at least 9 of 10 sampled pages AND agrees with the card date on every overlapping id. If the condition fails, stop
and report."*

Both conditions were measured against the live site the same day and **both hold** (evidence in 10.1.2), so FR-16
is recorded here as **approved by George under that condition**. It converts §10's route 1 ("awaiting George") into
the chosen route: option **(a)**, read the article page — because the article page *does* carry the date, as a
visible stamp rather than a meta tag. That corrects nothing in A2: A2 said the article pages carry no
*machine-readable* date, which is why the archive walk used the card stamp; it never said the page has no date.
§2's Ask-First boundary ("switching Imedi back to article pages … is a new decision") is thereby taken.

#### FR-16

- **FR-16** WHEN the Imedi sitemap route runs THE SYSTEM SHALL take **one** snapshot of
  `https://imedi.ge/sitemap.xml` at the start of the run, save it raw under `data/raw/imedi-sitemap/` with its fetch
  time, byte count, article-url count, id range and sha256 beside it, and walk the sitemap's article ids downwards
  at the mandated ≥ 2 s delay, requesting each article page once, taking that page's publication date, and storing
  the publication with that date and its body.

- **FR-16.1 Date source.** *(This is the date element the sampling was conditioned on.)* The article page carries
  its own stamp twice, and only twice, on every real article measured:

  ```html
  <span class="text-xs leading-4 font-semibold text-ink-200">… უკან 05 ოქტომბერი 2026, 21:26 …</span>
  …
  {\"publishedAt\":\"05 ოქტომბერი 2026, 21:26\",\"locale\":\"ka\"}   (inside the page's own Next.js payload)
  ```

  The stamp is `დდ <full Georgian month> yyyy, HH:MM` — the same shape as the archive card's — read as **Tbilisi
  local time** (D-012) at **minute precision** (the page carries no seconds) and stored as the UTC-naive
  `published_at` the pipeline uses, through the existing `KA_MONTHS` table. `lastmod` is **never** the date: it is a
  modification stamp (measured below, §10 route 1, and again here: id 481297's `lastmod` is 2 minutes *after* its
  own published stamp; id 483456's is a day and an hour after). When the payload and the visible byline both carry a
  stamp and the two **disagree**, the publication SHALL be stored with `published_at = NULL` and counted `undated`
  (FR-9) — never one of the two by preference.

- **FR-16.2 An absent id is a gap, not an article.** Imedi answers an id it no longer serves with HTTP **200** and
  the template `სიახლე ვერ მოიძებნა` ("news not found"), which carries no `publishedAt` and no prose. Such an id
  SHALL be counted in `gaps`, SHALL store no row, and SHALL NOT be counted `undated`: it is a hole in the id space
  exactly like a 404 on the two other id walks, and it neither resets nor extends FR-3's grace counter.


- **FR-16.3 One request is also the body.** The page read for the date is the page FR-8 needs for text, so the walk
  SHALL store the excerpt through `store_article` and cache the full body through the single-version cache, and
  SHALL record `with_text` and `fetched` (FR-6). This is the first route that gives Imedi dated rows *and* their
  prose; the ~4,100 rows the archive walk already stored stay card-only until the shared body pass reaches them (A5
  forbids re-dating, not re-reading text).

- **FR-16.4 Bounds and politeness unchanged.** One snapshot request plus one request per article against the same
  `--max-requests` cap (400 in the runner), the same 2 s fetcher, robots.txt answered per request (SPEC-020 FR-5),
  a 403/429 ending the run, no other route and no retry through another mechanism.

- **FR-16.5 FR-15 applies unchanged.** `NO_PROGRESS_STOP = 5`, seeded from this cursor's `oldest_date`; a sitemap
  walk that keeps serving ids this corpus already holds and no earlier day records `stalled_reason` and is never
  `complete`. The two Imedi routes keep **separate cursors** — `imedi.json` (archive pages) and
  `imedi-sitemap-route.json` (this one) — so neither resumes in the other's position space.

- **FR-16.6 `coverage_from`** is the earliest date this route actually stored, and each run reports the sitemap's
  own url count and id range from the snapshot it took, so a shrinking tail is visible in the evidence rather than
  inferred.

#### 10.1.1 Examples

| # (FR) | Given | Then | Test |
|---|---|---|---|
| E33 (FR-16.1) | a saved Imedi article page whose payload and byline both say `05 ოქტომბერი 2026, 21:26` | `published_at` is `2026-10-05 17:26` UTC-naive, minute precision, and every one of the twelve Georgian month names parses | `test_fr16_visible_stamp_parsed_for_every_georgian_month` |
| E34 (FR-16.1) | a page whose payload says 21:26 and whose byline says 22:26 | the date is NULL and the publication is counted `undated`; nothing is guessed | `test_fr16_disagreeing_stamp_is_undated_never_a_choice` |
| E35 (FR-16.2) | an id that answers 200 with the `სიახლე ვერ მოიძებნა` template | no row is stored, the id counts as a `gap`, and the walk continues | `test_fr16_not_found_id_is_a_gap_and_stores_no_row` |
| E36 (FR-16.3) | a sitemap of two ids whose pages carry dates and prose | two requests store two dated publications with text, and the body cache holds each full body | `test_fr16_one_request_stores_date_and_body` |
| E37 (FR-16) | the same sitemap walked across three capped runs | the snapshot is written once, the later runs recognise it by sha256 instead of writing a duplicate, and each resumes at the next id | `test_fr16_snapshot_written_once_and_resumed_by_id` |
| E38 (FR-16.5) | a sitemap whose ids keep answering pages this corpus already holds, no earlier day | the walk stops after `K` ids with `stalled_reason` and `complete` false | `test_fr16_sitemap_walk_stalls_instead_of_walking_forever` |
| E39 (FR-16.1, FR-16.6) | a sitemap whose `lastmod` is months away from every page's own stamp | every stored date is the page's own stamp; `coverage_from` is the earliest stored day | `test_fr16_lastmod_is_never_the_date` |
| E40 (FR-16.4) | a 403 on one of the sitemap's article ids | the run stops, reports the block, and leaves the cursor over that id | `test_fr16_block_stops_the_walk_and_keeps_the_cursor` |
| E41 (FR-16.5) | the new route requested for another outlet, and Imedi's default requested with no mechanism | the request is refused before a single request; Imedi's default is still the archive walk, with its own cursor file | `test_fr16_route_is_selected_explicitly_and_refused_for_another_outlet` |


#### 10.1.2 The evidence the condition was judged on

Read-only, 2026-12-06 13:44–14:05 UTC, at the 2 s floor, no database write, no cursor touched: **1** sitemap request,
**4** archive pages (199–202) and **16** article pages — 21 requests. Probes: `.tmp/imedi_article_date.py`,
`.tmp/imedi_card_vs_page.py`, `.tmp/imedi_context.py`, `.tmp/imedi_published_at.py`,
`.tmp/imedi_date_occurrences.py`, `.tmp/imedi_extraction.py` (not committed); the HTML they saved is under
`.tmp/imedi-probe2/` (not committed). The snapshot itself is `data/raw/imedi-sitemap/imedi-sitemap-2026-12-06T1344Z.xml`
plus its `.json` sidecar — git-ignored, as `data/raw/` is:

| Field | Value |
|---|---|
| fetched at | **2026-12-06T13:44:02Z** |
| bytes | 1,590,052 |
| `<url>` entries | 5,013 |
| article urls (path `/ge/`, numeric id) | 5,000 |
| article ids | **476,269 … 485,817** |
| `<lastmod>` range | 2026-10-05T19:43:51.874Z … 2026-12-06T13:37:00.199Z (5,013 values) |
| sha256 | `7e3f155ac95c90fd0df68d7134ba21cb39193b2b61a2c0933f757e6a19b18139` — recorded in the sidecar, so a re-run with the same bytes reuses the file instead of writing a second 1.6 MB copy, and a changed sitemap is provable |

**Condition 1 — the date element on at least 9 of 10 sampled pages.** Ten ids spread evenly across the sitemap's
own date order, one page request each:

| id | sitemap `lastmod` | the page's own stamp |
|---|---|---|
| 476,269 | 2026-10-05 19:43 | `05 ოქტომბერი 2026, 21:26` |
| 481,297 | 2026-11-07 13:49 | `07 ნოემბერი 2026, 17:47` |
| 481,870 | 2026-11-11 10:08 | `11 ნოემბერი 2026, 14:08` |
| 482,398 | 2026-11-15 07:34 | **none** — HTTP 200 serving `სიახლე ვერ მოიძებნა` ("news not found"), title tag included |
| 483,004 | 2026-11-18 14:27 | `18 ნოემბერი 2026, 18:27` |
| 483,456 | 2026-11-22 11:59 | `21 ნოემბერი 2026, 14:17` |
| 484,150 | 2026-11-26 07:58 | `26 ნოემბერი 2026, 11:55` |
| 484,701 | 2026-11-29 18:40 | `29 ნოემბერი 2026, 22:16` |
| 485,272 | 2026-12-03 04:45 | `03 დეკემბერი 2026, 08:45` |
| 485,815 | 2026-12-06 13:35 | `06 დეკემბერი 2026, 17:24` |

**9 of 10 carry the stamp, and the tenth is not an article at all** (zero occurrences of `publishedAt`, `<time`,
`datetime=`, any date, or any prose; its `<title>` is "news not found"). Among pages that *are* articles the count is
9 of 9. **Condition 1 holds.** The tenth is what produced FR-16.2.

The stamp is the same string in two places on every one of the 15 real pages — the byline
`<span class="text-xs leading-4 font-semibold text-ink-200">… უკან <stamp> …` and the page payload's
`"publishedAt":"<stamp>"` — with **identical text in all 15** (`.tmp/imedi-probe2/date-occurrences.txt`), so scoping
is not a guess: there is exactly one `publishedAt` per page and it names this article, while the other ~12 Georgian
stamps on the page belong to the "latest news" sidebar.

`lastmod` is *not* that date: across the nine articles it is never earlier than the page's own stamp and is later on
six (by 2 minutes, 3 minutes, 11 minutes, 24 minutes, 2 h 17 m and **1 day 1 h 42 m** — id 483,456), equal to the
minute on three. That is the shape of a modification stamp, which is why FR-16.1 forbids using it.


**Condition 2 — agrees with the archive card date on every overlapping id.** The sitemap sample shares no id with the
archive's tail (the wall slid past 2026-11-07 between the 05:02 and 13:00 measurements), so the overlap was
manufactured the only honest way: read the archive's last real pages (199–202, all four serving the same 21 cards
dated **2026-11-08**) and then fetch the article page of six of the ids they date:

| id | archive card (UTC-naive, as stored) | article page stamp (Tbilisi) | verdict |
|---|---|---|---|
| 481,406 | 2026-11-08 17:23 | `08 ნოემბერი 2026, 21:23` | agrees to the minute |
| 481,407 | 2026-11-08 17:11 | `08 ნოემბერი 2026, 21:11` | agrees to the minute |
| 481,408 | 2026-11-08 17:20 | `08 ნოემბერი 2026, 21:20` | agrees to the minute |
| 481,410 | 2026-11-08 17:37 | `08 ნოემბერი 2026, 21:37` | agrees to the minute |
| 481,411 | 2026-11-08 17:42 | `08 ნოემბერი 2026, 21:42` | agrees to the minute |
| 481,417 | 2026-11-08 17:47 | `08 ნოემბერი 2026, 21:47` | agrees to the minute |

**6 of 6 agree**, and the agreement also confirms the offset: the cards' UTC stamps are the pages' local stamps
minus four hours, exactly D-012's reading. **Condition 2 holds.**

Two more measurements, because FR-16.3 promises body text:

- The article pages carry **no** `BODY_CONTAINER_MARKERS` container, so the shared extractor falls back to the whole
  page: on the 15 real pages it returned excerpts of **455 … 1,500** characters and bodies of **320 … 2,655**
  (`.tmp/imedi-probe2/extraction.txt`); the not-found page returned 0 and 0. Text is therefore available from the
  same request, which is what FR-16.3 relies on — the byline prefix the fallback exposes is already normalised by
  `dedupe_key`'s `_LEADING_STAMP` rule (measured 2026-11-28 for exactly this outlet).
- The archive's tail is now **2026-11-08 on pages 199, 200, 201 and 202 alike** (20 dated cards each, all one day) —
  a day further than the 13:00 measurement in the section above, which is the sliding window continuing to slide
  while the decision was being taken.

#### 10.1.3 What this amendment does not do

- It does not re-date a stored row (A5), does not touch the archive walk or its cursor, and does not change the
  nightly `ingest-web` listing path.
- It does not raise a cap, shorten the delay, or use `lastmod` as a date. At the 2 s floor the full 5,000-id walk is
  ≈ 5,001 requests ≈ 2.8 hours of wall time, i.e. eight 400-request runs; the chunking is the existing cap, not a
  new limit.
- It does not promise 2026-10-01. The route reaches exactly what the snapshot still lists: today's tail is
  **2026-10-05**, and it drops like the archive's does (§10, consequence 2). Running it soon is what buys October;
  running it in three weeks buys November.
- It does not run automatically. Ordering (George, 2026-12-06): the route runs **after the current chained backfill
  finishes and this branch is merged**, so the machine never has two writers of the same corpus at once.

### Amendment 10.2 (2026-12-09, evidence only, nothing approved): the URL alone decides whether Imedi serves an article

**The question.** SPEC-022 A1 §2.1 measured Imedi's corpus as 28 covered days of 61, with **2026-10-01 …
2026-11-03 contiguous and empty**, and recorded that the 5,000-id snapshot cannot fill it. George then asked for
the two remaining feasibilities, read-only and inside one budget: **(a)** does an article resolve by id alone (the
URL with a wrong or an empty slug), and **(b)** what does the Internet Archive's index hold for those 33 days.

**What ran.** 2026-12-09, 22:45–23:35 local, while the SPEC-022 topic measurement was running on the same machine:
**26 requests to `imedi.ge`** two seconds apart (one of them an accidental duplicate re-fetch after a
console-encoding crash in the probe script — disclosed rather than dropped), sent through the pipeline's own
`REQUEST_HEADERS` (`GTAF-web-monitor/1.0`) and judged by its own recognisers (`parse_imedi_stamp`,
`imedi_article_absent`, `extract_excerpt`), plus **3 CDX index queries** to `web.archive.org`, one of which timed
out and was retried. **No database was opened, no walk started, no cursor touched, and nothing was downloaded from
archive.org.** Probes: `.tmp/imedi_idroute.py`, `.tmp/imedi_idroute2.py`, `.tmp/imedi_idroute3.py`,
`.tmp/imedi_canon.py`, `.tmp/imedi_www.py`, `.tmp/imedi_html_look.py`, `.tmp/imedi_cdx.py`,
`.tmp/imedi_cdx_summary.py` (not committed); the HTML they saved is under `.tmp/imedi-idroute/` (not committed).

#### 10.2.1 (a) An id resolves, and resolving is all it does

Every request below answered **HTTP 200 with no redirect** (`final` = requested on all of them); the outlet never
returned a 404.

| # | Request | Result |
|---|---|---|
| 1 | `/robots.txt` | 200, 121 B, unchanged (`Allow: /`, `Disallow: /api/`, `Sitemap: …/sitemap.xml`) |
| 2 | `/ge/politika/476276` (no slug) | 200, 54,290 B, correct `<title>`, **no `<h1>`, no stamp, 0 excerpt chars** |
| 3 | `/ge/politika/476276/zzz-wrong-slug` | 200, 54,336 B, same title, same shell: **no `<h1>`, no stamp, 0 excerpt chars** |
| 4 | `/ge/politika/476276/` (trailing slash) | 200, 54,290 B, identical to #2 |
| 5 | `/ge/news/476276` (wrong section) | 200, 53,825 B, article-sized (not the 49,706 B absent template); identity not checked |
| 6 | `/ge/476276` (id alone, no section) | 200, 46,506 B, `<title>კატეგორია - იმედი - IMEDI.GE</title>` — a **category page**, not the article |

The three empty-slug forms are not the article. They are the outlet's Next.js shell for that id: the article's
`<title>` is server-rendered, but `self.__next_f` fires 4 times, 20 `<script>` tags load the body, and there is no
`<h1>`, no `publishedAt`, no `<time>`, no Georgian month name anywhere in the 54 KB — `extract_excerpt` returns
**0 characters**.

**The same id, requested at its own URL, is a complete article.** The two October ids were re-requested at the
*exact* URL the Internet Archive indexed for them, and a covered id at the exact URL the sitemap snapshot lists —
the shape both sources share (section + id + slug):

| id | URL form | status | bytes | `<h1>` | `parse_imedi_stamp` | excerpt chars |
|---|---|---|---|---|---|---|
| 476,276 | `www.imedi.ge/ge/politika/476276/shalva-papuashvili-…-gaemgzavra` | 200 | 80,688 | 1 | **2026-10-05 17:55** | **823** |
| 476,266 | `www.imedi.ge/ge/politika/476266/gia-abashidze-…-ar-jdeba` | 200 | 87,239 | 1 | **2026-10-05 17:25** | **1,500** |
| 485,879 | `imedi.ge/ge/sazogadoeba/485879/garemos-erovnuli-…-aprtkhilebs` | 200 | 80,851 | 1 | **2026-12-07 08:13** | **1,141** |
| 485,879 | `imedi.ge/ge/politika/485879` (no slug) | 200 | 54,309 | 0 | none | 0 |

So the host is irrelevant (`www` and bare both work), a wrong section still answered an article-sized page (identity
not checked), and **the exact slug is what turns the page into an article**. 476,276's 823 characters are exactly
the 823 §8.1 measured for that page on 2026-12-05, so the page has not changed: only the URL decides whether its
markup is delivered or deferred to the client.

**What this means for an id walk.** An id walk can synthesize `/ge/<section>/<id>/<anything>` and learn that an
article exists and what its title is — nothing else. It has no date, no prose, and no way to guess the slug, which
is the part it would need. Together with 10.2.3 (the id space under 476,269 holds **seven** article ids in 34 days
of archive), the answer to (a) is **no: an id route is not a date or body source, and is not worth its 2 s.**

#### 10.2.2 The absent template is a hole, and deletion is real but not uniform

Of the nine ids sampled in the October band, seven answered the 200 `სიახლე ვერ მოიძებნა` template at exactly
49,706 B (`imedi_article_absent` = True: 476,268, 476,100, 476,000, 475,800, 475,700, 475,650, 475,600), one
answered an article shell carrying a title (476,200), and two answered full articles at their own URLs (476,266,
476,276). Two points keep those seven from being read as "October deleted":

- **The id space is not a date proxy below the floor.** The Archive's index of the same period (10.2.3) contains
  **seven** article ids in the whole of 475,600 … 476,268 (476,252 … 476,265) and 1,298 in 476,269 … 480,815. The
  ~153-ids-a-day calibration (480,816 → 485,879 across 33 days) therefore says nothing below 476,269: those
  "absent" ids are far likelier never to have been articles than to have been deleted.
- **Deletion does happen, and fast.** Id 480,830 is listed in the snapshot taken 2026-12-07T11:10Z and answered
  `სიახლე ვერ მოიძებნა` on 2026-12-09, two days later. That is the first direct evidence for the reading §2.1
  offered for the 354 snapshot ids the corpus never stored, and it means a sitemap snapshot decays within days.

Nothing here changes FR-16.2: a 200 that is not an article is a gap, neither stored nor counted undated. It does
add one residual risk worth stating: a **shell** is also a 200, is not the absent template, and carries no stamp,
so a walk that ever requests a URL the outlet has since re-shaped would store an **undated** publication with an
empty body instead of a gap. The route as implemented requests the snapshot's own `<loc>` verbatim
(`src/gtaf/application/backfill.py`, `_walk_imedi_sitemap`, the `for identifier, url in pairs` loop), so it is not
exposed today; a slug change at the outlet would expose it.

#### 10.2.3 (b) The Archive's index of the gap: 1,547 article URLs, 1,298 article ids

One CDX index query over the capture window 2026-10-01 … 2026-11-03
(`url=imedi.ge/ge/&matchType=prefix&from=20261001&to=20261103&output=text&fl=original,timestamp,statuscode&collapse=urlkey`,
HTTP 200):

| Measure | Value |
|---|---|
| distinct URLs (`collapse=urlkey`) | **3,899** |
| article-shaped URLs (`/ge/<section>/<id>/…`) | **2,121** |
| distinct article ids | **1,778** |
| id range | 7 … 480,546 |
| capture status | 200: 3,137, revisit `-`: 373, 308: 172, 301: 161, 403: 51, 504: 3, 404: 2 |

By id band, which is what decides whether the gap is recoverable:

| id band | distinct ids | URLs | reading |
|---|---|---|---|
| **476,269 … 480,815** (the snapshot's floor up to 2026-11-04) | **1,298** | **1,547** | exactly the hole: the Archive crawled these while they were live |
| 475,600 … 476,268 (the estimated 2026-10-01 … 10-05 ids) | 7 | 7 | the id space is nearly empty here — not a date range a walk can enumerate |
| 480,816 and above | 0 | 0 | nothing later was captured in this window, as expected |
| below 475,600 | 473 | 567 | 2024-era articles recrawled in these months, not October news |

Capture volume per day (all captured URLs, articles or not): 2026-10-05 **433**, 10-11 366, 10-12 300, 10-07/08/09
252/257/262, 10-16 213, 10-13 206, 10-01/02/03/04 only 3/24/33/39, and then a thin tail — 10-18 to 10-31 between
**8 and 62 a day**, 11-01/02/03 at 61/124/43. The Archive was densest exactly where the corpus already has
coverage (2026-10-05) and thinnest across the days that are actually missing.

At ~150 articles a day the 33 missing days would hold ~5,000 articles, so 1,298 distinct ids is about **a quarter of
the hole**, not all of it. It is, however, the only October source measured to exist.

#### 10.2.4 Routes, with cost — proposed, nothing approved

| Route | Requests | Wall time at the 2 s floor | What it would yield | Where it fails |
|---|---|---|---|---|
| **A.** replay the Archive's 1,547 URLs at the live outlet (exact archived URL) | 1,547 | **≈ 52 min** (four `--max-requests 400` runs) | the page's own stamp and body through FR-16.1/16.3 — the mechanism already approved — for every URL still served | about a quarter of the hole, and it decays: an id from the 12-07 snapshot was already absent on 12-09 |
| **B.** replay the remainder through `web.archive.org` | the remainder | ~2 s each | the same two fields from the 2026-10 copy | needs a decode probe first (not run — George's limit was index queries, no page downloads); archive.org rate limits |
| **C.** live id walk with synthesized URLs (476,400 … 480,815) | 4,416 | 2 h 27 min | article titles of survivors, nothing else | measured dead (10.2.1): shells carry no date and no prose |
| **D.** FR-16 sitemap walk, as approved | 5,001 | 2 h 47 min | stamps and bodies for ids ≥ 476,269 | cannot reach 2026-10-01 … 10-04 at all, and its tail drops (today's floor is 2026-10-05) |

**Recommendation, for George — no decision taken here.**

1. **Route A is the only measured way to date Imedi from the gap**, and it is cheap: one CDX query (free, ~1 min) plus
   1,547 polite requests ≈ 52 min, i.e. four capped runs.
2. It is **not covered by any FR**. It is a *discovery* mechanism — a URL list — feeding the article-page read FR-16
   already approved, so it needs its own requirement (source = a saved CDX list, cursor = position in that list,
   429 policy, the absent template as a gap, FR-15's stop rule optional) rather than an implementation under FR-16.
3. **Before it is built**, a small probe (5 requests) should replay a few mid-band ids (477,xxx … 480,xxx) from the
   same list: both October URLs measured in 10.2.1 are 2026-10-05 ids, the one day the corpus already covers, so
   the mid-band behaviour is the part still untested.
4. **Order matters more than usual.** 480,830 went from "in the snapshot" to "news not found" in two days, so the
   Archive's list is a decaying asset in the same way the sitemap is; waiting costs coverage.

#### 10.2.6 George's decision (2026-12-09): route A, marked and excluded from pilot shares

**Route A is approved** — recorded as [D-054](../../steering/decisions.md). The approval is narrow and it is
conditional in exactly one place: nothing runs until the SPEC-022 §4.3 measurement has finished, because that
measurement owns the machine and the topic question outranks one outlet's October.

The requirement this amendment adds, **FR-17**, in the shape the implementation must take:

- **FR-17** THE SYSTEM SHALL discover publications for one outlet from a **saved Internet-Archive CDX URL list**
  (a file on disk, not a live index query at run time), fetch each listed URL **at the live outlet** through the
  existing article-page read (FR-16.1's stamp, FR-16.3's body, A1's absent-template check), and record
  `discovery_source = 'archive'` on every row it stores. It SHALL keep a cursor over the list, apply D-052's 429/503
  cooldown, honour the 2 s floor, and never request `web.archive.org` itself.
- **FR-17.1** THE SYSTEM SHALL skip a listed URL whose page is the absent template (a hole, never an undated row)
  and SHALL count it separately from a URL it did not reach.
- **FR-17.2** A publication's date SHALL come from the page's own stamp (FR-16.1). The archive's capture timestamp
  is **not** a publication date and SHALL NOT be stored as one.
- **FR-17.3** Rows with `discovery_source = 'archive'` SHALL be **excluded from every pilot share** (D-053) and
  SHALL be counted, and reported, separately in the coverage block — the pilot's numbers and the recovered rows are
  two different facts.
- **FR-17.4** BEFORE the first walk, THE SYSTEM SHALL replay **5 mid-band ids (477,xxx … 480,xxx)** from the saved
  list and record their outcome, because the only two October articles measured in 10.2.1 are 2026-10-05 ids — the
  one day the corpus already covers — and the mid-band behaviour is untested.

`discovery_source` needs a column: **migration 020**, `publications.discovery_source TEXT NOT NULL DEFAULT 'native'`
(values `native` — the outlet's own listing, sitemap or feed — and `archive`), so every existing row is `native`
without a backfill and the *filter* is a plain equality on a non-null column rather than a three-valued NULL test
(the same discipline as `status` in A1). One shared constant holds the value, and one shared predicate holds the
pilot-share filter, so no query can include archive rows by accident.

Cost, unchanged from 10.2.4: **1,547 requests ≈ 52 min** at the 2 s floor, run as four capped runs of ~400, which
is also how it avoids competing with anything else for the writer. Priority order after the decision: the §4.3
measurement finishes → this walk → the first fit on the pilot window (D-053).

#### 10.2.5 What this amendment does not do

- It runs no walk, opens no database, writes no cursor, re-dates no row (A5), and changes no requirement: FR-15 and
  FR-16 stand exactly as approved, and the eight E33–E41 tests are untouched.
- It does not claim the page changed: 476,276 returns the same 823 characters §8.1 measured, at its own URL. What
  changed is the number of URL forms that serve it.
- It does not decide A, B, C or D, does not raise a cap, and does not touch the SPEC-022 topic measurement that was
  running throughout. *(Written 2026-12-09 before George's answer; §10.2.6 is that answer — route A — so read this
  section as the record of what the measurement alone decided.)*



