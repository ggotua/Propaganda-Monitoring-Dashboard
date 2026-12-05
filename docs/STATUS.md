# STATUS — GTAF

Last updated: **2026-12-05** (branch `report1-prep`, cut from `main`: environment synced from `requirements.lock`;
the database migrated **v16 → v18** (two migrations, `017` + `018`); the **SPEC-020 FR-6 yield repair** — a walk now
writes `sources.yield_pct` and a bookkeeping call no longer erases a measured yield, four named regression tests; the
**body cache started** (`gtaf ingest-web --bodies`, 333 of 10,847 publications cached, and its limit fixed so a re-run
advances); **SPEC-023 drafted** at `planning` from a read-only probe of Imedi, TV Pirveli and Rustavi 2, with its five
open questions answered by George the same day (**D-050**: Rustavi 2's `*/date/*` honoured anyway, Imedi card-only,
the extractor change approved behind a single-version body cache, bodies cached inside the walks, window start
unchanged). Not merged to `main`).
Branch: **`report1-prep`** (from `main`, which carries the SPEC-014 framing + SPEC-022 web-agenda merge and the
completed FR-8 backfill), not yet merged to `main`. Tracking `origin`
(`github.com/ggotua/Propaganda-Monitoring-Dashboard`). SPEC-014 framing (schema v17) and SPEC-022 (web agenda — the
writer of `publication_topics`, schema v18, cut from `spec-014-framing` so its migration is 018, not a second 017) are
both **implemented**.

## Where the project stands

The project is now officially **monitoring of Georgian TV channels' websites** ([D-047](steering/decisions.md)).
Web publications are the primary corpus; broadcast (YouTube) stays as a **frozen reference corpus**
([D-033](steering/decisions.md): IP-level block), and no effort goes into unblocking it unless George reopens the
question. Coverage widens back to the **six channels**: Imedi, TV Pirveli, Rustavi 2, POSTV, GPB (First Channel),
Formula. Framing (M5) and narratives return to the plan; stance is one supporting method.

| Quantity | Value |
|---|---|
| Broadcast corpus | **263 videos**, Imedi only, 2026-11-03 … 2026-11-13 — **frozen** |
| Web corpus | **10,847 publications** across 9 sources — GPB 5,876 · POSTV 2,247 · Imedi 1,029 · Formula 976 · TV Pirveli 670 · Netgazeti 32 · Rustavi 2 16 · Publika 1 · Civil.ge 0; **10,239** of them inside the 2026-10-01 … 2026-11-30 window |
| Web sources configured | imedi, tvpirveli, rustavi2, postv, gpb, formula (all `full`), publika, netgazeti, civil |
| Body cache (SPEC-022 §4.4) | **333 of 10,847** publications cached — Publika 1/1 and Rustavi 2 16/16 complete, Netgazeti 30/32, TV Pirveli 65/670, GPB 59/5,876, Formula 57/976, Imedi 54/1,029, POSTV 51/2,247; resumable (`--bodies-limit` now bounds *requests*, so a re-run continues) |
| New outlets measured | POSTV (`postvmedia.ge`) **feasible** · GPB (`1tv.ge`) **feasible** · Formula **feasible (George, D-048)** — see [`SOURCE-FEASIBILITY.md`](SOURCE-FEASIBILITY.md) |
| Leaning | recorded by George (D-048): Imedi / Rustavi 2 / POSTV / GPB **pro-government**, TV Pirveli / Formula **opposition** |
| Stance (supporting) | model-labelled, G-8 conditional; `supportive` structurally rare (6 rows) |

## Gate state

| Item | Status |
|---|---|
| D-047 (pivot + approval delegation ended) | **Recorded** (2026-12-01) |
| D-048 (leanings + Formula robots + brief approval) | **Recorded** (2026-12-03) |
| D-049 (GPB's `witv/posts` feed is its FR-8 mechanism) | **Recorded** (2026-12-04) |
| D-050 (SPEC-023's five answers; extractor change approved, cache made single-version) | **Recorded** (2026-12-05) |
| Analysis Brief v2.0 | **`approved`** by George (2026-12-03) |
| SPEC-014 (framing) | **`approved`** by George; **implemented** 2026-04-12 on branch `spec-014-framing` (schema v17, `gtaf framing` / `gtaf frame-validate`, 49 framing tests) — blocked on `publication_topics`, which SPEC-022 (below) writes; the table stays empty until the first agenda fit runs |
| SPEC-019 (narrative cards) | **`planning`** — draft, awaiting George |
| SPEC-020 (new-outlet ingest) | **`approved`** by George; **implemented** 2026-12-03 (schema v16, POSTV/GPB/Formula full text, D-048 leanings, Formula robots conditions); FR-9 redate run 2026-12-04 (all undated rows now dated); FR-8 backfill **complete** 2026-12-04 — POSTV 5,658 requests to 2026-09-30, GPB 6,556 to 2026-09-30 (feed route accepted, D-049), Formula 1,078 to 2026-09-29, all three cursors `complete`; `docs/COVERAGE-REPORT1.md` written from the completed walks |
| SPEC-021 (this replan) | **`approved`** by George; executed |
| SPEC-023 (core-outlet backfill) | **`planning`** — drafted 2026-12-05 (`.status` = `planning`; no code, no backfill run). Measured read-only with 16 / 14 / 20 requests: Imedi's `/archive` **does** paginate (`?page=N`, 20 dated cards, 2026-11-07 at page 300), TV Pirveli's `_cmssitemap` carries **one `lastmod` for all 13,708 URLs** and its article JSON-LD has no seconds, Rustavi 2 resolves any `/ka/news/<id>` with a JSON-LD date but has no pagination and a 2017 sitemap. Its five open questions were answered by George on 2026-12-05 (**D-050**, recorded in §9) and are folded into the spec: FR-1/FR-5 (Rustavi 2's Googlebot-only `robots.txt` honoured anyway; Imedi card-only, bodies via the shared pass), FR-7 (**the extractor change is approved** — teaser-marker fix plus Rustavi 2's body container, tested offline against the probe pages), FR-13 (cache made **single-version**: `EXTRACTOR_VERSION`, a `.ver` sidecar per cached body, one re-fetch of the 333 existing bodies, refused for any publication holding a `publication_topics` row) and FR-14 (no-body rate per source on the same pinned 25-article sample, before and after — the 2026-12-05 baseline is Imedi 7/25, POSTV 8/25). The window start stays 2026-10-01; a shortfall is reported as `coverage_from`. **Binding order:** extractor change + its tests → versioned cache → FR-14 measurement → re-fetch of the 333 → the three walks → the rest of the body pass → coverage-report refresh. Awaiting George's `approved`; no code written, no backfill run |
| SPEC-020 FR-6 (yield recorded) | **fixed** 2026-12-05, in two parts. (1) `record_source_run` set `yield_pct = ?` unconditionally, so the FR-8 walk's robots-only and coverage-only calls overwrote a measured yield with NULL; it is now `coalesce(?, yield_pct)`, matching its own docstring. (2) The walk never computed a yield at all: it now does (`text ÷ fetched`), writes it, and the CLI prints it. A duplicate counts as text in the numerator (its prose is stored under the first URL), otherwise a nightly listing re-read computes 0 %. Regression tests: `test_fr6_walk_records_yield_for_the_run`, `test_fr6_walk_that_discovered_nothing_records_no_yield`, `test_fr6_walk_flags_a_low_yield`, `test_fr6_duplicate_article_still_counts_as_text_in_the_yield`, `test_fr6_yield_survives_a_run_that_does_not_measure_it`, `test_fr6_repeat_ingest_of_one_listing_is_not_a_zero_yield`. **No completed run's yield could be backfilled**, and that is stated rather than estimated: the cursors kept `requests_total` only, `ingest-web` writes no `runs` row and emits no `ingest.*` event, so no discovered count survives for 2026-12-04's walks. Rustavi 2's documented 16/43 ≈ 37 % (D-046) is left out of the column for the same reason — it was measured on a listing read *before* the run that stored the 16 rows |
| SPEC-022 (web agenda) | **`approved`** by George; **implemented** 2026-12-04 on branch `spec-022-web-agenda` (schema v18, migration `018_web_topics.sql`; `gtaf agenda` / `gtaf agenda-shares`, `ingest-web --bodies`, the git-ignored body cache at `data/web-body/`). It fits **one** topic model across all six outlets (unit = publication, title + cached body) and writes `publication_topics`, which framing reads. Two gates stay with George: the §4.3 strategy measurement (needs the backfilled body corpus — `docs/WEB-TOPIC-EVAL.md` is protocol-only until then, and `EMBED_STRATEGY` / `FIT_SAMPLE` are provisional) and **G3**, the coherence verdict over `docs/WEB-TOPIC-COHERENCE.md`. FR-19 keeps topic figures out of reports while G3 is pending |
| Presentation stack | **fixed** 2026-04-12: `streamlit` was imported by `presentation/app.py` but absent from `requirements.lock`, so `tests/test_app.py` could not be collected and `mypy` reported an `app.py:32` implicit-return error. With the stack pinned, `mypy` reports *Success: no issues found in 68 source files* and `tests/test_app.py` passes (5 tests) |
| Lock collision exit code | **fixed** 2026-12-04: on Windows the driver reports a held lock as a file-sharing violation ("The process cannot access the file because it is being used by another process … File is already open in … (PID n)") rather than with the word *lock*, so the marker list in `infrastructure/db.py` did not translate it. A second process against a busy database therefore exited **1** with `error: IOException`, not the documented **4** (SPEC-001 FR-8, D-005), and the workbench would have shown a traceback instead of its "collection in progress" notice. Markers added, regression test built from the measured text, re-verified against a real held lock (`gtaf schema-version` → exit 4) |
| Analytical policy | In force (D-023); gates G-1…G-8 |

## Waiting for George

1. **G1** — approve SPEC-019 (narrative cards). SPEC-014, SPEC-020 and SPEC-022 are approved.
2. **Framing's input table now has a writer.** `publication_topics` is written by `gtaf agenda` (SPEC-022,
   schema v18). The table is still **empty until the first fit runs**, and that fit needs the body backfill
   (`gtaf ingest-web --bodies`, 2 s per source) — until then `gtaf framing` refuses (exit 2) rather than infer
   a topic from a title.
3. **G3 (coherence check).** SPEC-022 §10 defines George's human check over a 20-topic sample with example
   headlines; every fit regenerates `docs/WEB-TOPIC-COHERENCE.md`, which states `G3 status: PENDING` until the
   verdict is recorded as a `decisions.md` entry. Distinct from ANALYTICAL-POLICY's `G-3` (two-channel gate).
   FR-19 keeps topic figures out of reports while G3 is pending.
4. **The §4.3 strategy measurement.** `EMBED_STRATEGY` and `FIT_SAMPLE` are provisional values in
   `application/methods.py`; `docs/WEB-TOPIC-EVAL.md` holds the protocol and the empty tables, and the winner
   needs both the backfilled corpus and a `decisions.md` entry.
5. **Whether to chase the coverage gaps.** Imedi's October and Nov 15–22, TV Pirveli's real publication dates, and the
   two independent sites' one-to-three-day feeds are each a *new mechanism* per outlet — a spec before code, as with
   every other ingest route. `docs/COVERAGE-REPORT1.md` §5 and §7 say why re-querying cannot close them. **SPEC-023 now
   holds those three mechanisms at `planning`**, and its five questions are answered (**D-050**, 2026-12-05): Rustavi 2's
   `*/date/*` honoured anyway, Imedi walked card-only, the extractor change approved with a single-version body cache,
   bodies cached inside the walks, the 2026-10-01 start unchanged. What remains is George's own act: setting
   `SPEC-023.status` to `approved`. Nothing in the spec is implementable before that.
6. Confirm that the API key once pasted into `.env.example` (2026-11-13) has been **rotated**.

## API keys — standing reminder

Keys belong only in `D:\Data analysis\Propaganda Dashboard2\.env` (gitignored, unreadable by the harness).
`.env.example` must stay empty; `tests/test_env_template.py` fails otherwise. On 2026-11-13 a live key was pasted
into `.env.example`; it never entered a commit, but it appeared in a session transcript and should be rotated
(waiting item 6 above).

## Next

1. **SPEC-022 (web agenda) is approved and implemented** on branch `spec-022-web-agenda` (`.status` =
   `approved`, schema v18), now integrated here. It unblocks framing: `publication_topics` now has a writer
   (`gtaf agenda`), and the same run produces the weekly per-outlet shares the brief asks for first
   (`gtaf agenda-shares --week`). Nothing may be published from it yet: the fit needs the body backfill, the §4.3
   measurement is not run, and **G3** is pending (see Waiting for George, items 2–4).
2. **FR-9 redate is done** (2026-12-04): `gtaf ingest-web --redate` filled every undated row — GPB 7, Formula 18
   (POSTV already 0) — so all three outlets now carry `published_at`. See the Implementation Status in
   `docs/specs/SPEC-020-new-outlets.md` for the numbers.
3. **FR-8 backfill is complete** (2026-12-04). Each outlet walked its own mechanism with the cursor in
   `data/backfill/<id>.json`; all three report `complete`:

   | Outlet | Mechanism | Requests spent | Cursor position | Earliest `published_at` | Stored |
   |---|---|---|---|---|---|
   | POSTV | `?p=<id>` (`postv-id`) | 5,658 | 20542 | 2026-09-30 | 2,247 |
   | Formula | `category=all&row=<N>` (`formula-load-more`) | 1,078 | 1012 | 2026-09-29 | 976 |
   | GPB | `wp-json/witv/posts` (`gpb-feed`) | 6,556 | 5904 | 2026-09-30 | 5,876 |

   GPB's route is a substitution for the row FR-8 named (its archive and category sections do not paginate); George
   accepted it on 2026-12-04 as **D-049**, so nothing here is still awaiting a veto. The FR-8 walk and the FR-9
   redate fetch pages without writing the body cache, so the backfilled corpus still needs a `gtaf ingest-web
   --bodies` pass before SPEC-022's fit can read it (follow-up: the backfill path should cache bodies itself, so
   future walks need no second pass).
4. **The coverage report is written:** [`COVERAGE-REPORT1.md`](COVERAGE-REPORT1.md), window 2026-10-01 … 2026-11-30,
   per outlet per week. Its headline is a coverage finding, not a content one: **GPB, POSTV and Formula hold a
   publication on all 61 days; Imedi holds 9, TV Pirveli 2, Rustavi 2 2, and the independents 1–3.** Imedi's October
   and its Nov 15–22 are missing because its `/archive` stops ~two weeks back, TV Pirveli's dates are sitemap `lastmod`
   stamps rather than publication times, and Publika/Netgazeti carry one to three days of feed. Closing those gaps is
   new work (a mechanism per outlet) and needs its own spec before any code is written.
5. Then SPEC-014 (framing) and SPEC-019 (narrative cards) on the approved brief (v2.0) — with SPEC-022 approved and
   its first fit run, since framing has no topics to read until then.
6. **The FR-6 yield is recorded from now on, but it is not backfilled** (2026-12-05). The repair is in the walk and in
   `record_source_run`; the completed 2026-12-04 walks kept no discovered count, so `sources.yield_pct` stays NULL for
   them and for every source until its next run. The next `ingest-web` or `--backfill` run per outlet fills it, and
   `test_fr6_*` pins both halves. Do not read the excerpt share as a yield substitute (SPEC-020 FR-6, §7 of this file).
7. **The body cache is being filled** (2026-12-05): `gtaf ingest-web --bodies --bodies-limit 40 --delay 2` then a second
   pass at `25` cached **333 of 10,847** publications (Publika 1/1 and Rustavi 2 16/16 complete, Netgazeti 30/32,
   TV Pirveli 65/670, GPB 59/5,876, Formula 57/976, Imedi 54/1,029, POSTV 51/2,247). Not-recovered reasons, both runs:
   **41 no-body pages** (the page answered but had no prose — for Rustavi 2 partly the `ასევე` teaser-marker defect
   SPEC-023 FR-7 measures) and **2 fetch failures**, 0 robots-blocked. The run is resumable: `--bodies-limit` now bounds
   *requests* instead of rows, so the second pass advanced instead of re-reading the first 40 per source (regression
   test `test_backfill_limit_bounds_requests_not_cached_rows`). Repeat the command until every source reports
   `attempted 0`; a full pass is ≈ 6 h at the 2 s floor. **Wait before spending those hours:** SPEC-023 FR-13/FR-14
   (D-050) change the extractor and re-fetch the 333 existing bodies first, so the remaining pass runs once, on one
   extractor version — see Waiting for George, item 5.

