# SPEC-020: New-outlet ingest — POSTV, GPB (First Channel), Formula

Feature:      Add POSTV, GPB (First Channel) and Formula to the web corpus as full-text sources, with George's recorded leanings
Tag:          [SW]
Rigor tier:   Structured
Priority:     P0 — widens coverage back to the six channels (D-047)
Status:       See `SPEC-020.status`. This line is for human reference only.
Dependencies: SPEC-018 (web corpus + `sources` schema), SPEC-021 DL-3 (`docs/SOURCE-FEASIBILITY.md`)
Related docs: D-047 (pivot), D-046 (leaning unassigned), D-048 (leanings + Formula robots), D-049 (GPB's feed as its FR-8 mechanism), `docs/SOURCE-FEASIBILITY.md` (2026-12-01), `docs/COVERAGE-REPORT1.md` (2026-12-04)

---

## 1. Overview

The web corpus currently ingests Imedi, TV Pirveli and Rustavi 2 (plus three thin independent feeds). D-047 widens
the scope back to the six channels, which requires adding the three outlets measured in SPEC-021 DL-3. DL-3's
verdicts decide what this spec may do:

| Outlet | DL-3 verdict | Action here |
|---|---|---|
| POSTV (`postvmedia.ge`) | feasible | add, full text, listing (`?cat=…` / `?p=<id>`), leaning pro-government (D-048) |
| GPB / First Channel (`1tv.ge`) | feasible | add, full text, listing (`/akhali-ambebi/…`, `/news/<slug>`), leaning pro-government (D-048) |
| Formula (`formulanews.ge`) | feasible (George, D-048) | add, full text, listing (`/Category/All` → `/News/<id>`), leaning opposition, with the D-048 robots conditions |

George recorded the leanings on 2026-12-03 (D-048), as editorial judgements attributed to him, never inferred by
the model: Rustavi 2 = pro-government, POSTV = pro-government, GPB (1tv.ge) = pro-government, Formula = opposition
(Imedi = pro-government and TV Pirveli = opposition were already set). Every outlet whose leaning is recorded here
is stored with `leaning_assigned = TRUE` and a `leaning_note` citing George (D-048). Rustavi 2 was added earlier
with `leaning_assigned = FALSE` (D-046); its leaning becomes pro-government and its `leaning_assigned` flag becomes
`TRUE` in this spec.

### Non-Goals

- No inference of a leaning — leanings are George's recorded editorial judgements (D-048), not the model's.
- No Formula full-text ingest outside the D-048 conditions (obey the other `robots.txt` lines literally, at least
  2 s between requests, re-read `robots.txt` at every ingest, stop and ask George if it changes).
- No merged broadcast/web figures (D-034 §1).
- No fetch of any robots-disallowed path, and no evasion (no proxy, no header spoofing).

## 2. Boundaries

✅ Always: re-check `robots.txt` at every ingest run; record per-outlet yield next to every volume figure; store
the recorded leaning with its provenance (George, D-048); keep at least 2 s between requests; obey Formula's other
`robots.txt` lines (`/tag`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw`) literally.

⚠️ Ask first: changing a source's `access_mode`; adding a source; raising scrape volume; any change to Formula's
`robots.txt` (stop and ask George).

🚫 Never: infer a leaning; fetch a disallowed path; set `leaning_assigned = TRUE` without George's recorded
leaning.

## 3. Acceptance criteria (EARS)

- **FR-1** THE SYSTEM SHALL store each source's DL-3 verdict as a `feasibility_verdict` field on the `sources`
  row (not in a markdown file), validate it at load time, and SHALL ingest only sources whose verdict is
  `feasible` or `headline-only` — refusing any other.
- **FR-2** THE SYSTEM SHALL add POSTV, GPB and Formula as `full`-access sources with the D-048 leanings and
  `leaning_assigned = TRUE`, and SHALL set Rustavi 2's `leaning` to `pro-government` with `leaning_assigned =
  TRUE`; each leaning carries a `leaning_note` citing George (D-048).
- **FR-3** WHEN a source's `robots.txt` is re-fetched at ingest and it now disallows a path previously allowed,
  THE SYSTEM SHALL stop requesting that path and record the change.
- **FR-4** THE SYSTEM SHALL ingest Formula full text at `/News/<id>`, SHALL obey its other `robots.txt` lines
  (`/tag`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw`) literally, SHALL re-read `robots.txt` at every ingest,
  and SHALL stop and ask George if `robots.txt` changes.
- **FR-5** THE SYSTEM SHALL fetch at most one request per 2 seconds per source and SHALL honour `robots.txt`
  (disallowed paths are never requested).
- **FR-6** THE SYSTEM SHALL record, per source per run, the yield (publications stored with text ÷ publications
  discovered), and SHALL flag a source whose yield is below `min_yield_pct` as "low yield".
- **FR-7** THE SYSTEM SHALL use POSTV's official domain `postvmedia.ge` (not `postv.ge`, which does not respond).
- **FR-8** THE SYSTEM SHALL backfill each new outlet to a coverage window starting **2026-10-01** and SHALL
  discover publications back to that date per outlet, with a hard cap on requests per run:

  | Outlet | Discovery back to 2026-10-01 | Request cap |
  |---|---|---|
  | POSTV | bounded `?p=<id>` ranges (no RSS; no paginated archive measured) | `max_pages_per_source_per_run` |
  | GPB | the outlet's own `witv/posts` offset feed (**D-049**; it supersedes "archive pages (`/arqivi/`) and category sections (`/akhali-ambebi/<category>/`)", neither of which paginates) | `max_pages_per_source_per_run` |
  | Formula | category pagination (`/Category/All` → `/News/<id>`) | `max_pages_per_source_per_run` |

  WHEN an outlet cannot reach 2026-10-01, THE SYSTEM SHALL record the earliest date reached (`coverage_from`) and
  the report SHALL state the gap. Never fill a gap by guessing.

  **The GPB row was amended by D-049 (2026-12-04).** The archive/category mechanism this row originally named
  cannot reach 2026-10-01 — measured, `/arqivi/` is a category index with no direct article links,
  `/akhali-ambebi/page/N/` re-serves one page, the sitemaps return HTTP 500, the date archives return 404, and
  `wp/v2/news` returns 404 — while the feed the outlet's own markup declares (`wp-json/witv/posts`, twelve items
  per offset, `post_date_gmt` on every item) does. George accepted the substitution; the requirement's *intent* (a
  bounded, polite, resumable walk back to the window start) is unchanged.
- **FR-9** THE SYSTEM SHALL record `published_at` from a named per-outlet source and SHALL store its precision; the
  precedence is (a) an article meta publication tag where the page exposes one, (b) the sitemap `lastmod`, (c) the
  listing time — following the existing decision that a sitemap date records the last edit, not necessarily the
  publication. A publication with no reliable date is stored but excluded from weekly shares, and counted.

  | Outlet | `published_at` source | Precision |
  |---|---|---|
  | POSTV | article meta tag, else listing time | minute (listing: day) |
  | GPB | article meta tag, else archive/category listing time | minute (listing: day) |
  | Formula | article meta tag, else listing relative time | minute (listing: relative only) |
- **FR-10** THE SYSTEM SHALL treat an HTTP 403/429 or a request timeout on a source as a stop for that source for
  this run (log it, no retry by another route); SHALL skip a source whose site is down and log it; SHALL cap pages
  fetched per source per run at `max_pages_per_source_per_run`; and SHALL apply a per-request timeout of
  `request_timeout_s`.
- **FR-11** THE SYSTEM SHALL send an honest User-Agent that names the project and a contact address, set in
  config — never a browser string.
- **FR-12** THE SYSTEM SHALL parse `robots.txt` with a standard RFC 9309 parser using case-sensitive path matching
  (`/News/123` is not `/news/123`), and SHALL treat "robots.txt changed" as a difference in its stored content
  hash. WHEN Formula's hash changes, THE SYSTEM SHALL halt Formula ingest and ask George; WHEN another outlet's
  hash changes, THE SYSTEM SHALL honour the new rules and log the change.
- **FR-13** THE SYSTEM SHALL deduplicate by canonical URL, so one POSTV article reachable from more than one
  category is stored once.
- **FR-14** GPB programme pages (`/show/moambe/`, the programme schedule) are **out of scope** for this spec; they
  are not ingested here and become a separate spec if the brief later requires programme-page text.

### Schema changes (migration `016_new_outlets.sql`, schema version 16)

| Column | Change |
|---|---|
| `sources.feasibility_verdict` | new — the DL-3 verdict, validated at load time (FR-1) |
| `sources.robots_hash` | new — content hash of the last-read `robots.txt` (FR-12) |
| `sources.coverage_from` | new — earliest publication date reached per outlet (FR-8) |
| `sources.yield_pct` | new — latest per-run yield (FR-6) |
| `sources.leaning`, `leaning_assigned`, `leaning_note` | updated — Rustavi 2 → pro-government / assigned `TRUE`; POSTV, GPB, Formula rows added with the D-048 leanings and notes |
| `sources.access_mode` | updated — POSTV, GPB, Formula set to `full` |

## 4. Examples (EP + BVA)

| Case | Input | Expected | Test |
|---|---|---|---|
| E1 (FR-1) | source with a `feasibility_verdict` other than `feasible`/`headline-only` | refused — not ingested | `test_fr1_refuse_unverdict` |
| E2 (FR-1) | source with verdict `feasible` | ingested | `test_fr1_feasible_ingested` |
| E3 (FR-1) | source with verdict `headline-only` | ingested, headline-only | `test_fr1_headline_only_ingested` |
| E4 (FR-3) | robots.txt re-fetch adds `Disallow: /news/` | `/news/` requests stop; change logged | `test_fr3_robots_new_disallow_stops` |
| E5 (FR-4) | Formula, article `/News/<id>`, `robots.txt` unchanged | full-text ingested; `/tag`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw` not requested | `test_fr4_formula_fulltext_allowed` |
| E5b (FR-4) | Formula `robots.txt` changes at ingest | ingest stops; George asked | `test_fr4_formula_robots_change_asks` |
| E5c (FR-12) | Formula path `/News/123` | allowed (case-sensitive: capital **N** does not match `/news/%`) | `test_fr12_formula_news_upper_allowed` |
| E5d (FR-12) | Formula path `/news/123` | disallowed (`/news/%`) | `test_fr12_formula_news_lower_disallowed` |
| E5e (FR-12) | Formula path `/tag/x` | disallowed | `test_fr12_formula_tag_disallowed` |
| E6 (FR-6, below) | yield 39 % | flagged "low yield" | `test_fr6_yield_low_flag` |
| E7 (FR-6, on boundary) | yield 40 % | not flagged (40 is `min_yield_pct`) | `test_fr6_yield_boundary` |
| E8 (FR-6, above) | yield 41 % | not flagged | `test_fr6_yield_above` |
| E9 (FR-7) | POSTV configured with `postv.ge` | rejected at config validation | `test_fr7_postv_domain_rejected` |
| E10 (FR-8) | outlet reaches 2026-10-01 | backfill complete; `coverage_from = 2026-10-01` | `test_fr8_reaches_window` |
| E11 (FR-8) | outlet cannot reach 2026-10-01 (archive stops earlier) | `coverage_from` records earliest reached; report states the gap | `test_fr8_gap_recorded_and_reported` |
| E12 (FR-9) | publication with no reliable date | stored; excluded from weekly shares; counted | `test_fr9_no_date_excluded_and_counted` |
| E13 (FR-9) | sitemap `lastmod` is the only date | stored with precision "sitemap lastmod (last edit, not publication)" | `test_fr9_sitemap_lastmod_precision` |
| E14 (FR-10) | HTTP 403/429 on a source | stop that source for this run; log; no retry by another route | `test_fr10_http_block_stops_source` |
| E15 (FR-10) | request timeout | stop that source for this run; log | `test_fr10_timeout_stops_source` |
| E16 (FR-10) | site down (no response) | skip source; log | `test_fr10_site_down_skip_logged` |
| E17 (FR-11) | User-Agent is a browser string | rejected at config validation | `test_fr11_browser_string_rejected` |
| E18 (FR-11) | User-Agent names the project + contact | used on every request | `test_fr11_honest_ua` |
| E19 (FR-13) | one POSTV article reachable from two categories | stored once (canonical URL) | `test_fr13_canonical_url_dedupe` |
| E20 (FR-14) | GPB programme page `/show/moambe/` | not ingested (out of scope for this spec) | `test_fr14_gpb_programme_out_of_scope` |

Each `Test` is a named pytest test (`tests/…`, offline against saved fixtures, no network), following the pattern
SPEC-018 §5 sets for its parsers.

Defaults (proposals; George may change them at approval): `min_yield_pct = 40` (Rustavi 2 measured 16/43 ≈ 37 %),
`coverage_from = 2026-10-01`, `max_pages_per_source_per_run = 200`, `request_timeout_s = 30` (matches the existing
fetcher timeout). The yield flag exists so a comparable yield is visible rather than silent.

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1 verdict, FR-2 leanings | `sources.feasibility_verdict` + `sources` rows, migration `016_new_outlets.sql` (schema v16) |
| FR-3, FR-4, FR-5, FR-12 robots + rate + Formula conditions | the web fetcher (SPEC-018) RFC 9309 parser re-checks robots at ingest; `sources.robots_hash` |
| FR-6 yield | `sources.yield_pct` per-run yield column + the low-yield flag |
| FR-7 domain | config validation asserts the POSTV base URL |
| FR-8 backfill | discovery logic per outlet + `sources.coverage_from`; the report states any gap |
| FR-9 date | per-outlet date source + precision; weekly shares drop undated rows and count them |
| FR-10 failure/limits | fetcher error handling + `max_pages_per_source_per_run`, `request_timeout_s` |
| FR-11 User-Agent | config `user_agent` / `contact` |
| FR-13 dedupe | canonical-URL key in the publication upsert |
| FR-14 programme pages | scope statement; no GPB programme-page ingest in this spec |

## 6. Logging

Log `ingest.source` (source_id, discovered, stored_with_text, yield_pct, requests, robots_status),
`ingest.robots_changed` (source_id, old_hash, new_hash), `ingest.refused` (source_id, reason),
`ingest.source_stopped` (source_id, reason — 403/429/timeout/site-down), `ingest.coverage_gap` (source_id,
coverage_from). Never log article body text.

## 7. Stage 6 validity: three ways this could mislead or break

1. **Feasibility read as yield.** DL-3 marked POSTV and GPB `feasible` on a 3-article sample, not on a full
   listing crawl; a site whose article pages carry text can still have a low stored/discovered yield once crawled
   at scale (Rustavi 2: 16/43). *Mitigation:* FR-6 reports yield on every run and flags low yield.
2. **A robots.txt snapshot read as permission forever.** DL-3 recorded `robots.txt` on 2026-12-01; a site can
   change it the next day, and an ingest that trusts the old snapshot would fetch a now-disallowed path.
   *Mitigation:* FR-3 re-checks `robots.txt` at every ingest.
3. **Six outlets read as six comparable outlets.** Adding POSTV, GPB and Formula makes a six-way table tempting,
   but the outlets differ in genre mix (POSTV is video-"სიუჟეტები"-heavy), and the leanings split four
   pro-government against two opposition (D-048). *Mitigation:* side comparisons are per outlet, or per side with
   the outlet counts shown — never a pooled share that hides the 4:2 imbalance (D-048) — and every cross-outlet
   figure carries per-outlet yield.

---

## Implementation Status

STATUS: **`approved`** by George (2026-12-03); implemented (schema v16). This section records the FR-9 redate
pass and the FR-8 backfill reachability measurements, both taken **2026-12-04** against the live sites.

### FR-9 redate pass (undated → dated)

`gtaf ingest-web --redate --delay 2` re-fetched every stored article whose `published_at` was NULL and wrote the
date from the page (meta `article:published_time` for POSTV, JSON-LD `datePublished` for GPB, the visible
`news__inner__images_created` byline for Formula).

| Outlet | Undated before redate | Undated after redate |
|---|---|---|
| POSTV | 0 | 0 |
| GPB | 7 | 0 |
| Formula | 18 | 0 |

### Corpus state after redate (numbers as of 2026-12-04)

| Outlet | Publications | Yield (`sources.yield_pct`) | Earliest `published_at` reached | Backfill to 2026-10-01 |
|---|---|---|---|---|
| POSTV | 16 | 100 % (smoke run) | 2026-12-03 08:42 UTC | **reachable** — ID range `?p=<id>` |
| GPB | 25 | 100 % (smoke run) | 2026-12-02 07:50 UTC | **reachable** — `witv/posts` feed (offset walk) |
| Formula | 18 | 100 % (smoke run) | 2026-12-02 16:00 UTC | **reachable** — `/Category/All` load-more |

Both columns of the earliest date and the reachability verdict are the **pre-backfill** state (measured 2026-12-04,
before the walks ran) and are kept as the redate record; the walks have since completed — see *Corpus state after the
FR-8 backfill* below. The smoke-run yield shown there does not survive in the database: `sources.yield_pct` is NULL
for every source today (see the FR-6 note below).

### FR-8 backfill reachability evidence

- **POSTV — reachable via `?p=<id>` (WordPress numeric post ID).** No sitemap and no `robots.txt` (both 404), so
  the ID range is the only discovery path. Probe of `article:published_time` across IDs: `p=26070 → 2026-12-03`,
  `p=24000 → 2026-11-10`, `p=23500 → 2026-11-04`, `p=23000 → 2026-10-29`, `p=21500 → 2026-10-09`,
  `p=21000 → 2026-10-05`, `p=20000 → 2026-09-24`. The sequence has 404 gaps (deleted/non-post IDs), but

### FR-6 repair (2026-12-05, branch `report1-prep`)

The FR-6 note above was correct when it was written and is now historical. Two defects kept `sources.yield_pct` NULL,
and both are fixed:

1. `DuckDBRepository.record_source_run` assigned `yield_pct = ?` unconditionally while its own docstring said "None to
   leave unchanged". The FR-8 walk writes robots at its start (`_robots_gate`) and coverage at its end, so a measured
   yield was erased by the next bookkeeping call — which is why even the smoke-run 100 % figures in the tables above did
   not survive. The column is now `coalesce(?, yield_pct)`.
2. `backfill_source` never computed a yield: it recorded `coverage_from` only. It now records
   `compute_yield(counters.fetched, counters.with_text)` — the denominator is what the walk discovered and read, so a
   404 id (not a publication) and a blocked or failed request (existence unknown) cannot enter it — and
   `BackfillResult`/the CLI show it. A duplicate counts as text in the numerator, because its prose is stored under the
   URL that carried it first; without that, a resumed walk or a nightly listing re-read would compute 0 %.

No completed run's yield could be backfilled: the FR-8 cursors kept `requests_total` only, the tables above kept
requests and stored counts, `ingest-web` writes no `runs` row and emits no `ingest.*` event, so the discovered count of
the 2026-12-04 walks does not exist anywhere. Rustavi 2's 16/43 ≈ 37 % (D-046) is therefore not written to the column
either: it was measured on a listing read *before* the run that stored the 16 rows, so attributing it to that run would
be an inference, not a record. The column fills from each outlet's next run.

Tests: `test_fr6_walk_records_yield_for_the_run`, `test_fr6_walk_that_discovered_nothing_records_no_yield`,
`test_fr6_walk_flags_a_low_yield`, `test_fr6_duplicate_article_still_counts_as_text_in_the_yield` (walk path),
`test_fr6_yield_survives_a_run_that_does_not_measure_it` (repository), and
`test_fr6_repeat_ingest_of_one_listing_is_not_a_zero_yield` (listing path).

  2026-10-01 falls around `?p≈20500`, well within a bounded walk.
- **GPB — reachable through the outlet's own `witv/posts` feed (measured 2026-12-04).** The earlier probes stand:
  every Yoast/WP sitemap variant returns HTTP 500, WordPress date archives (`/2026/12/03/`, `/2026/10/01/`) return
  404, `/akhali-ambebi/page/2/` re-serves the same ~147 links, `wp/v2/news` and `wp/v2/types` return 404, `/arqivi/`
  is a category index, and `admin-ajax.php` answers *every* action with the 386 kB listing (so it is not a load-more
  endpoint). What the listing markup itself declares is a feed:
  `<div data-latest-news-feed data-endpoint="https://1tv.ge/wp-json/witv/posts"
  data-query='{"offset":0,"page_id":1426,"lang":"ge","per_page":12}'>`. That endpoint returns **twelve items per
  call** (a larger `per_page` is ignored), newest first, each carrying `post_permalink` and `post_date_gmt`:
  `offset=0 → 2026-12-04`, `500 → 2026-11-28`, `2000 → 2026-11-12`, `6000 → 2026-09-29`, i.e. roughly ninety
  articles a day and 2026-10-01 near `offset ≈ 5300`.

  **This substitutes a mechanism for FR-8's GPB row.** The row names "archive pages (`/arqivi/`) and category
  sections (`/akhali-ambebi/<category>/`)", and neither paginates — the archive is a category index and the category
  sections re-serve the same first page. The feed is the outlet's own published interface (declared in its own
  markup), which is why the backfill walk uses it. **Accepted by George on 2026-12-04 (D-049); the substitution is
  no longer outstanding for veto.**
- **Formula — reachable via `/Category/All` "load more".** The listing carries
  `<button class="news-load-more" data-row="16" data-all="121001">`; its AJAX endpoint is
  `index.php?module=news_category&category=all&row=<N>`. Probe: `row=16 → 2026-12-03`, `row=1500 → 2026-08-28`
  (articles `News/134087`…). With 121,001 articles total, 2026-10-01 falls around `row≈900`.

**Backfill implemented and completed.** All three outlets have a resumable walk in
`src/gtaf/application/backfill.py` (`postv-id`, `formula-load-more`, `gpb-feed`), driven by
`gtaf ingest-web --backfill --source <id> --max-requests <n>` with a cursor in `data/backfill/<id>.json`. At the
politeness floor of one request per two seconds the walks are hours long — POSTV alone is one request per post id
across ~5,600 ids, and the 2 s floor cannot be traded for speed — so they ran in `--max-requests`-bounded chunks and
resumed from their cursors.

### Corpus state after the FR-8 backfill (2026-12-04)

All three cursors report `complete`:

| Outlet | Mechanism | Cursor `next_position` | Requests spent | `coverage_from` | Earliest `published_at` | Stored publications |
|---|---|---|---|---|---|---|
| POSTV | `postv-id` | 20542 | 5,658 | 2026-09-30 | 2026-09-30 07:34 | 2,247 |
| GPB | `gpb-feed` | 5904 | 6,556 | 2026-09-30 | 2026-09-30 16:38 | 5,876 |
| Formula | `formula-load-more` | 1012 | 1,078 | 2026-09-29 | 2026-09-29 12:06 | 976 |

Each outlet reached the window start with margin (2026-09-29 … 2026-09-30), so FR-8's gap clause is not triggered for
any of them: none needs a `coverage_from` gap statement. The corpus now holds **10,847 publications**; the
2026-10-01 … 2026-11-30 window holds **10,239** of them across all nine sources — including the six that were never
backfilled (Imedi, TV Pirveli, Rustavi 2 and the three independents), whose stored coverage starts in November.
Per-week counts, the thin-week flag and the caveats are in `docs/COVERAGE-REPORT1.md`.

**FR-6's yield is not recorded.** `sources.yield_pct` is NULL for all nine sources, before and after the walks: a
backfill run stores publications and does not compute discovered-versus-stored yield. The body-text share in the
coverage report is a different measure (an excerpt exists at all) and must not be read as yield.
