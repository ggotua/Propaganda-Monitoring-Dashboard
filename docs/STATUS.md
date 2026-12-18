# STATUS — GTAF

Last updated: **2026-12-12 (route A complete; SPEC-024 merged; the A4 refit done — G3 pending on the new sample)**. The
pilot-window fit completed cleanly on the third attempt — run `9997e97f…`, status **`ok`**, 1 h 54 min, `chunk_mean` +
`balanced` under D-055 — over 2026-11-01 … 11-30: **13,105 stored, 12,829 with a body, all 12,829 modelled, 2,496
outliers, 19.46 % overall**, so D-055's **> 27.5 % fallback is not triggered** and `chunk_mean` stands (worst outlet GPB
25.9 %, best POSTV 14.8 %; truncation share 0.0, duplicate rate 0.63 %, `reportable = true`). It found **16 topics, short
of the 20-topic G3 sample**, and labelled them with DeepSeek for **USD 0.0024** after George raised this one run's cap
to USD 50 (the FR-15 pre-flight priced 12,829 *calls*, USD 43.12, while a fit makes one call per topic). **George's G3
verdict on that run is FAIL, recorded as D-056 (2026-12-11)**: eight topics judged coherent subjects (ids 2, 4, 9, 8, 7,
11, 15, 13 — about 22 % of the assignments) and fourteen template, mixed or incoherent (0 the giant mixed cluster, 1 a
catch-all, 3, 6, 5, 12, 14 a condolence template, 10 carrying the `1tvმეცნიერება` channel tag). FR-19 therefore still
forbids presenting any topic figure as a finding — from *that* run; the sample, the two failed attempts and the full
evidence are in [`AGENDA-PILOT-2026-11.md`](AGENDA-PILOT-2026-11.md), and that run's 16-topic sample is in git at
`b66d5b8` because the committed [`WEB-TOPIC-COHERENCE.md`](WEB-TOPIC-COHERENCE.md) now carries the A4 sample.
The diagnosed causes (a fit sample of 2,318 for 10,333 assignments, outlet boilerplate inside the embedded text, a
newest-first G3 sampler, exact within-outlet duplicates) are answered by **SPEC-022 Amendment A4, approved by George
2026-12-11**: clean the text before embedding and c-TF-IDF (title suffixes, hashtags/channel tags, HTML entities; bumps
`chunker_version` so the vector cache misses), collapse exact within-outlet duplicates for the fit, raise the balanced
cap to **2,000 per outlet** with `min_topic_size` **15**, and sample **2 representative + 5 random** headlines per topic
with the outlet mix. A4 is **implemented, tested and merged** (2026-12-12, `0fabd27`), and its refit of the pilot
window has **finished**: run `4b591d54…`, status **`ok`**, 2 min of wall clock because every one of the 12,769 vectors
came from the A3 cache (A4 bumped `CHUNKER_VERSION` to 2, so the first post-A4 run, `8684e03…`, embedded them all in
94 min and this run reused them), with `text_cleaning = "a4-v1"` recorded. It found **127 topics** (smallest 17
publications, largest 573), assigned **8,401** of the 12,829 modelled publications and left **4,428 outliers
(34.52 %)**, labelled all 127 from the label cache for **USD 0.0000**, and reports `reportable = true`; the four topics
the old floor had let through below 15 publications are gone, which is the 50-outlier difference to `8684e03…`
(4,378, 34.13 %). The outlier rate is now flat across outlets (32.9 – 36.1 %), so it **exceeds D-055's 27.5 % fallback
threshold** — a decision for George, recorded rather than taken. **G3 is pending on that run**: the new sample, 20 topics
sampled largest-first from the 127 with 2 representative + 5 random headlines each and the outlet mix, is
[`WEB-TOPIC-COHERENCE.md`](WEB-TOPIC-COHERENCE.md) and the measurement is §7 of
[`AGENDA-PILOT-2026-11.md`](AGENDA-PILOT-2026-11.md); the pre-A4 sample D-056 judged is in git at `b66d5b8`. **SPEC-022 Amendment A3 (the
embedding cache and staged writes) is implemented, tested and **merged** (2026-12-12, `publication_embeddings`,
migration `022`, schema **22**; a re-run embeds only what it has not seen and the topics, assignments, metrics and
outlet rows are staged before the first label call). **SPEC-022 Amendment
A2 is applied (schema 21)**: a topic's size is its **assignments in the window** (`web_topics.n_publications`, 10,333 in
total, median 221.5, largest 4,263 = 41 %), with the fit-sample size beside it in `n_fit_sample`; `gtaf agenda-coherence`
rebuilds the sample from a stored run read-only, so the pilot's figures were **repaired with no refit and no label call**
(verified against E10/E35: 10,333 = 12,829 − 2,496). Still open: **FR-17 is unmeasured** (`label_agreement` NULL —
Gemini's free tier is exhausted and a 429 must not be retried, SPEC-005 FR-5); deferred to the next quota reset. **SPEC-023
route A is implemented, tested and committed** (`f2baf2b`, migration `020` `discovery_source`, live DB migrated; 16 new
tests) and **finished on 2026-12-11 23:30** — a detached walk of Imedi's 2,199 archived ids at `--delay 2`, 2,204 requests,
cursor **`complete`** at 2,199 of 2,199, no stall and no rate limit. **SPEC-024 (daily web collection, FR-10.1 alerts)
is merged into `report1-prep`** on the strength of that end; scheduling it is George's act, not the code's.
**Its first manual run (2026-12-11 23:39–23:46) spent 196 of the 800-request budget** and stored **180 publications
with 180 bodies cached** across nine sources — GPB 69, Rustavi 2 52, TV Pirveli 26, Imedi 20, POSTV 13 — while
**Formula was refused** ("robots changed"); civil, netgazeti and publika stored nothing and each reports a shortfall
against 2026-12-10 (netgazeti holds from 2026-11-28, publika from 2026-11-27, and publika also logs `ingest.refused:
no backfill mechanism`). The run exits 1 and the health record says `consecutive_failures = 1`: **no alert is
delivered until three consecutive failing runs** (FR-10), and no Windows task is registered.
**D-061 (2026-12-12) closes the reporting chain and records the Formula finding.** `gtaf agenda-shares --run <id>` now
reads a named fit (default unchanged: the newest), so the pilot report cites run `8585f1fb…` instead of whatever run was
stored last; an unknown id is exit 2, never a silent fall back. `parse_topic_label` keeps `KA:`/`EN:` as primary and also
accepts a JSON reply with a string `label_ka` — every Gemini reply measured on 2026-12-11 was JSON, so the line-only
parser would have turned a parsing failure into a 0 % FR-17 agreement; FR-17 itself stays `NULL` (six of twenty answered,
no retry). The Formula "robots changed" refusal in that run was investigated read-only: one `robots.txt` request with the
project's own User-Agent returned the same file the last accepted read stored (`sha256 7584eb05…`, identical to
`sources.robots_hash`), so **no rule had changed** — an unreadable `robots.txt` is hashed as `absent` and so reads as a
change. Nothing was changed; whether the gate should separate those two states is George's decision.
**D-062 (2026-12-12) records the twenty label verdicts.** All twenty G3 topics of run `8585f1fb…` now carry a verdict in
`docs/WEB-TOPIC-LABELS-REVIEW.md` — nine accepted, eleven renamed in both languages, DeepSeek's proposal and keywords
kept beside them as the audit trail — with the rule that a published label is neutral and does not adopt an outlet's
framing. DeepSeek was factually wrong on two of twenty (topic 8, a Beşiktaş v Hapoel club match named a Turkey-Georgia
game; topic 17, fraud and theft arrests named organised crime), which is why no model label is published unreviewed.
The reviewed names are **not in the database**: `web_topics` holds one label pair per topic and no history, so storing
them needs a new append-only table, proposed in D-062 §4 and awaiting George's approval.
**D-063 (2026-12-12) rules on the robots gate, and Formula's 429 is the outlet's own output.** George's four rulings: an
unreadable `robots.txt` (network error or 5xx) is retried once, then that outlet is skipped for the run and recorded as
`robots_unreadable` — never as `changed` — with the run reported `partial`, exit 0 and a warning in this file and
`ALERTS.md`; the same outlet unreadable on three consecutive runs raises FR-10's alarm; a 4xx follows RFC 9309
(allow-all) but is recorded and alerts, since all six outlets served a `robots.txt`; a real hash change keeps today's
behaviour and now alarms immediately. The amendment is **drafted, not approved** —
[`SPEC-024-A1-robots-gate.md`](specs/SPEC-024-A1-robots-gate.md), `SPEC-024-A1.status` = `draft`, nine requirements and
seventeen named tests to be written before any code; **nothing was implemented and no request was made**. The
measurement he asked for (read-only, database only, 2026-11-01 … 11-30) closes the Formula question: **432** stored
publications cover **432 of the 445 ids** between 135107 and 135551 — **97.08 %**, in near-contiguous runs, 13 ids never
published, October the same shape — so the **429** cached bodies are the outlet's real output, not a collection gap
([`COVERAGE-REPORT-PILOT.md` §8](COVERAGE-REPORT-PILOT.md)).
**D-064 (2026-12-13) stores the reviewed labels and prints G3 where a verdict exists.** George approved D-062 §4 as
proposed, so migration **`023_web_topic_label_reviews.sql`** (schema **23**, append-only, primary key including
`reviewed_on`, foreign key to `web_topics`) is applied and `gtaf agenda-labels review --run <id> --from <doc>
--reviewer george --reviewed-on 2026-12-13` copies a review document's own `verdict:` lines into it — no model call,
and a topic with no verdict, a rename missing a language, or a topic the run does not store is refused before any row
is written. The pilot run `8585f1fb…` now carries **20 rows, 9 `ok` + 11 `renamed`**; `agenda_topic_labels` and
`stored_web_topics` prefer the newest review row over the labeller's proposal, which is left untouched — so
`agenda-shares --run 8585f1fb… --week 2026-11-23` prints the reviewed Georgian names. The stale `agenda-shares` caveat
is fixed the same way: `presentation/agenda_md.g3_status_lines()` is the one source the markdown sample and the printer
share, so that run prints **G3 status: RECORDED** with D-059's PASS and its four limits, while a run George has not
judged still prints **G3 status: PENDING** and FR-19's sentence. Tests first: `tests/test_topic_label_reviews.py` (22
tests) written and watched fail, then `ruff` clean, `mypy` clean, **854 passed**. The sheet `SPEC-024-A1` was still
`draft` at that commit; it is now approved and implemented — see the next paragraph.

**D-065 (2026-12-13) implements SPEC-024 A1: an unreadable `robots.txt` is no longer a changed one.** George approved
`SPEC-024-A1.status` and the three readings of §A1.5 as drafted (a 429/503 is `unreadable`, not a 4xx; a 4xx alerts
only when a file was held; "alarm immediately" on a change reaches every outlet while the *halt* stays Formula's).
`domain/web.py` now classifies one read as `unchanged` / `changed` / `no_rules` / `unreadable` and a failure never
yields the `absent` sentinel; `BrowserFetcher.robots_read()` makes one attempt and caches only an answer; a new
`application/robots_gate.py` is the single gate behind the daily job, `ingest-web` and every walk — one retry through
the same fetcher (charged to the 800-request budget), then the outlet is skipped as **`robots_unreadable`** with its
stored hash untouched. A run with such a skip is **`partial`** and exits **0**; FR-10's counter and
`last_success_at` are not touched; `docs/STATUS.md` carries a `> **COLLECTION WARNING**` banner, `ALERTS.md` one
block when the state begins and a `cleared:` block when the file reads again. Three consecutive unreadable runs raise
FR-10's alarm (`robots_unreadable_3runs`, marker + banner + exit 1), and a **readable** change alarms at once
(`robots_changed`) while Formula still halts ("robots changed — ask George", new hash not recorded). The health file
gains `robots_unreadable_streak`, `robots_unreadable_since` and `robots_no_rules_lost` — no migration, no schema
change (FR-A1.9). Tests first: `tests/test_spec024_a1_robots_gate.py` (E19–E35, 17 tests) written and watched fail on
a missing name, then `ruff` clean, `mypy` clean (77 source files), **871 passed**. One existing assertion was widened
because the approved spec extends the record: the health-file key set now names the three new keys.
**D-068 (2026-12-18) resets the repository's integrity label.** The repo root carried an explicit **Low**
integrity label inherited by `.venv\Scripts\python.exe` and every file; the parent folder and the `-parallel`
worktree had no such label, and the origin is unknown. George reset the whole tree to **Medium** with an
elevated `icacls` run on 2026-12-18 (no code change), so tomorrow's daily run should now exit 0 and update
`collection-health.json`.





Previous (2026-12-10, SPEC-024 implemented). George approved SPEC-024 on 2026-12-09
with one addition — **FR-10.1**: an alert is *delivered*, by appending a block to [`ALERTS.md`](../ALERTS.md) at the
repository root and by putting one banner line at the top of this file. Implemented on branch `spec-024-impl`, cut from
`report1-prep`: `gtaf ingest-web --daily` (FR-1 bodies cached at discovery, including Imedi's cards; FR-2 a lock is exit
0 with `collect.skipped_locked`; FR-3 catch-up by the listing and then the outlet's own walk, with a shortfall recorded
rather than guessed; FR-4 one shared 800-request budget; FR-5 `collect.*` events; FR-8 the per-outlet summary; FR-9
card→article bodies with an absent card counted as a hole; FR-10/FR-10.1 the health record and the delivered alert),
`scripts/run_daily_web_collection.ps1`, and a **separate** `scripts/register_daily_web_task.ps1` (`-StartWhenAvailable`,
`IgnoreNew`, 90-minute limit, no wake). **Nothing is scheduled and no Windows task was created or modified** —
registering it is George's act, not the code's. 27 offline tests, all fixtures synthetic; gates green (ruff, mypy,
pytest 665). Deviation recorded in the spec's Implementation Status: the catch-up walk runs under its own
`data/backfill/daily/` cursors because SPEC-023's cursors are `complete` after the backfill to 2026-10-01.
Previous (2026-12-09, D-053 the pilot window, D-054 route A, SPEC-024 revised). George fixed the reporting
windows: the first deliverable is a **one-month pilot for 2026-11-01 … 2026-11-30**, and it is the **baseline
period** every later "change versus previous period" figure compares against; two-month reports resume at
**2026-12-01 … 2027-01-31** and then every two months (D-053, superseding D-003's first-window wording only). The
pilot's coverage evidence is [`COVERAGE-REPORT-PILOT.md`](COVERAGE-REPORT-PILOT.md), measured read-only today
(schema 19): **13,105 publications in the window** (six outlets 13,072; independents 33), **five of six outlets on
all 30 days**, **Imedi on 27** — it has no publication dated 2026-11-01 … 11-03, which is the stated gap, never an
estimate — **97.90 %** of six-outlet rows with a cached body, every outlet above `MIN_BODY_COVERAGE = 0.75`
(POSTV weakest at 81.50 %), and **`publication_topics` still empty** because no fit has run. Route **A** is approved
for Imedi's October hole (D-054, SPEC-023 §10.2.6): the Internet Archive's saved URL list, fetched at the live
outlet, every row marked `discovery_source = 'archive'` and **excluded from pilot shares** — **not run**, because it
waits for the §4.3 measurement, which is still computing (`title_lead` finished: 123 topics, 42.1 % outliers, median
topic 54, 1,783.6 s; the second strategy is running). **SPEC-024 revised** with George's four revisions: FR-4's
budget is derived (800 = 677 measured busiest day + listings + robots + headroom), FR-9 caches Imedi's bodies at
discovery, FR-10 alerts on three consecutive real failures, FR-6 registers with `-StartWhenAvailable` — still
`planning`, awaiting his approval. Previous (2026-12-09, A1 applied to the live database): in-window body coverage is **19,797 / 20,089 = 98.55 %** on the active denominator, and every source clears SPEC-022's `MIN_BODY_COVERAGE = 0.75` (GPB 99.77 %, POSTV 89.92 %, Formula 98.89 %, Imedi 99.43 %, Rustavi 2 99.02 %, TV Pirveli 100 %, Netgazeti 96.88 %). The body backfill finished 2026-12-07 (19,797 bodies, 98.10 % of the then 20,180 dated rows); Rustavi 2's id walk to 2026-10-01 completed (4,182 in-window rows, 38/61 days, oldest 2026-10-24); residual no-body pages are structural, not extractor defects (30/30 samples each for POSTV video/live, Rustavi 2 video/thin, Imedi dead link/weather). **SPEC-022 Amendment A1 is approved by George (2026-12-07), implemented, tested and now applied to the live database**: `store_article` rejects the "news not found" template (FR-A1.1), migration `019` adds `publications.status` (FR-A1.2), every denominator filters `status='active'` (FR-A1.3), the companion `body_coverage_text_bearing` sits beside the unchanged gate (FR-A1.5) — and after a live re-read of all 112 uncached Imedi pages (91 absent, 21 kept active) the 91 stored dead links are marked `gone`, retired not deleted (schema now 19; 22,811 active / 91 gone). The SPEC-022 §4.3 measurement is the outstanding item: its input profile is measured (128-token window, 97.2 % of bodies over it) and `WEB-TOPIC-EVAL.md` still carries the strategy and pooled/balanced rows as pending. Full detail: `COVERAGE-REPORT1.md` section 7.

Previous (2026-12-07 coverage pass: corpus 19,953 rows / 17,351 dated in-window (2026-10-01..2026-11-30); body cache 11,988 all at v2 covers Imedi 97.0 %, TV Pirveli 100 %, Rustavi 2 99.5 %, but GPB 7.9 %, POSTV 21.0 %, Formula 47.8 % -- below SPEC-022's 0.75 floor from an incomplete `--bodies` backfill (the pass ran ~5 times, ~400/source each, and recovered ~100 % of what it attempted -- not missing text). Imedi's 112 in-window no-body pages are structural (91 dead "News not found" links, 19 weather stub, 2 deleted since ingest), 0 extractor defects. Rustavi 2's id walk to 2026-10-01 is running detached (6 s/request, bodies cached by the walk); the SPEC-022 §4.3 measurement in `WEB-TOPIC-EVAL.md` is pending its end. See `COVERAGE-REPORT1.md`.) Previous state (2026-12-06, branch `report1-prep`) — **SPEC-023 §10.1 approved and implemented: Imedi's sitemap
route.** George pre-approved the amendment on a measurement condition — the date element had to be found on **≥ 9 of
10** sampled article pages *and* agree with the archive card date on every overlapping id — and both hold: **9 of 10**
pages carry the stamp (the tenth is Imedi's own HTTP 200 `სიახლე ვერ მოიძებნა` template, i.e. not an article) and
**6 of 6** overlapping ids agree **to the minute**. So FR-16's `imedi-sitemap-route` snapshots `sitemap.xml` once per
run (5,013 `<url>` entries, 5,000 article ids 476,269…485,817, tail **2026-10-05**), walks those ids downwards, and
takes each publication's date from the page's *own* stamp — `"publishedAt":"05 ოქტომბერი 2026, 21:26"` and the byline
span above the `<h1>`, full Georgian month, minute precision, Tbilisi local — together with its body. `lastmod` is a
modification stamp and is never used as a date; a 200 carrying no `publishedAt` is a hole in the id space, not an
undated article. The code, its fixtures and tests E33–E39 are on branch **`imedi-sitemap-route`** (gates green), **not
merged and not run**: it goes after the current chained backfill finishes. Earlier today: **SPEC-023 FR-15 added and
implemented** — a walk now stops when five consecutive pages or ids add no publication and move the earliest date not
at all, records the day it did reach, and is never called `complete` (measured live: Imedi stops in **6** requests
instead of spending 400, cursor `stalled_reason` set, `coverage_from` 2026-11-07). That rule exists because **Imedi's
`/archive` provably cannot reach 2026-10-01**: page 199 is its last real page and every higher page repeats one
already shown, so the outlet's reachable start is a sliding window of ≈4,180 articles that is already at 2026-11-08
— which is why the sitemap route above is the only Imedi route that reaches October at all. Earlier the same branch
carried: environment synced
from `requirements.lock`; the database migrated **v16 → v18** (two migrations, `017` + `018`); the **SPEC-020 FR-6
yield repair** — a walk now writes `sources.yield_pct` and a bookkeeping call no longer erases a measured yield, four
named regression tests; the **body cache started** (`gtaf ingest-web --bodies`, 333 of 10,847 publications cached, and
its limit fixed so a re-run advances); **SPEC-023 approved by George and implemented the same day** — the three
core-outlet walks, the FR-7 extractor change behind `EXTRACTOR_VERSION = 2`, the single-version body cache with its
re-fetch, and the FR-14 before/after measurement recorded in [`WEB-BODY-EXTRACT.md`](WEB-BODY-EXTRACT.md); **D-051**
recorded (both Windows tasks disabled); **SPEC-024 drafted** at `planning` (a daily web collection). Not merged to
`main`).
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
| Web corpus | **22,902 publications** across 9 sources (22,811 active, 91 `gone`) — GPB 5,876 · Rustavi 2 5,043 · Imedi 4,648 · TV Pirveli 4,079 · POSTV 2,247 · Formula 976 · Netgazeti 32 · Publika 1 · Civil.ge 0; **20,089** active rows dated 2026-10-01 … 2026-11-30, of which **13,105** are in the pilot month 2026-11-01 … 11-30 |
| Web sources configured | imedi, tvpirveli, rustavi2, postv, gpb, formula (all `full`), publika, netgazeti, civil |
| Body cache (SPEC-022 §4.4) | **19,797 of 20,089** active dated rows in 2026-10-01 … 2026-11-30 (**98.55 %**), all at `EXTRACTOR_VERSION = 2`; **22,245** of 22,811 active rows corpus-wide carry a body. Per outlet on the **pilot month** ([`COVERAGE-REPORT-PILOT.md`](COVERAGE-REPORT-PILOT.md) §4): TV Pirveli 100 %, GPB 99.56 %, Imedi 99.43 %, Formula 99.31 %, Rustavi 2 98.98 %, POSTV **81.50 %** — the only outlet under 90 %, and still above the 0.75 floor |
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
| D-051 (both Windows scheduled tasks disabled while broadcast collection is frozen) | **Recorded** (2026-12-05); verified `Disabled` — `GTAF daily collection`, `GTAF daily validation` |
| D-053 (the pilot month is the first deliverable and the baseline) | **Recorded** (2026-12-09); pilot **2026-11-01 … 11-30**, two-month reports from **2026-12-01 … 2027-01-31**; D-003 marked superseded for its first-window wording only; ANALYSIS-BRIEF **v2.1**, SPEC-019 and SPEC-022 updated to match |
| D-054 (route A for Imedi's October hole) | **Recorded** (2026-12-09); approved, **not run** — it waits for the §4.3 measurement. SPEC-023 §10.2.6 carries FR-17 and its four sub-requirements |
| Analysis Brief v2.0 | **`approved`** by George (2026-12-03) |
| SPEC-014 (framing) | **`approved`** by George; **implemented** 2026-04-12 on branch `spec-014-framing` (schema v17, `gtaf framing` / `gtaf frame-validate`, 49 framing tests) — blocked on `publication_topics`, which SPEC-022 (below) writes; the table stays empty until the first agenda fit runs |
| SPEC-019 (narrative cards) | **`planning`** — draft, awaiting George |
| SPEC-020 (new-outlet ingest) | **`approved`** by George; **implemented** 2026-12-03 (schema v16, POSTV/GPB/Formula full text, D-048 leanings, Formula robots conditions); FR-9 redate run 2026-12-04 (all undated rows now dated); FR-8 backfill **complete** 2026-12-04 — POSTV 5,658 requests to 2026-09-30, GPB 6,556 to 2026-09-30 (feed route accepted, D-049), Formula 1,078 to 2026-09-29, all three cursors `complete`; `docs/COVERAGE-REPORT1.md` written from the completed walks |
| SPEC-021 (this replan) | **`approved`** by George; executed |
| SPEC-023 (core-outlet backfill) | **`approved`** by George and **implemented** 2026-12-05. Code: `imedi-archive-pages` (cards only, A2), `tvpirveli-id-walk` and `rustavi2-id-walk` in `application/backfill.py`; FR-4's seconds-less ISO form and TV Pirveli's dotted byline in `domain/web.py`; FR-7's extractor change behind **`EXTRACTOR_VERSION = 2`**; FR-13's `.ver` sidecar, `replace()` as the single re-fetch path, the `publication_topics` guard and `--bodies` refusing a mixed cache; FR-11's `ingest.*` events; FR-14's measurement. Tests: `test_backfill_core_outlets.py` (E1–E8, E12–E14, E18–E21), `test_web_extract.py` (E9–E17), `test_web_body_versions.py` (E22–E25), `test_body_eval.py` (E26–E27) — **606 pass**, `mypy` 70 files clean, `ruff check` clean. **FR-14 result** ([`WEB-BODY-EXTRACT.md`](WEB-BODY-EXTRACT.md), same saved HTML both columns): GPB **9/25 → 0/25**, POSTV **9/25 → 0/25**, Formula **8/25 → 3/25**, Imedi **12/25 → 11/25**, Netgazeti 1/1 → 0/1, TV Pirveli 0/25 → 0/25; Rustavi 2, Publika and Civil.ge have no uncached row to sample. The walks and the body pass run unattended through `scripts/run_spec023_backfill.ps1` (re-fetch → Imedi → TV Pirveli → Rustavi 2 → body pass, one step at a time, resumable, never overlapping) |
| SPEC-023 FR-15 (a walk stops when the outlet stops descending) | **Added and implemented 2026-12-06** (SPEC-023 §10; George's instruction in session). `_ProgressGuard` with `NO_PROGRESS_STOP = 5`, seeded from the cursor's `oldest_date`: a walk stops when five consecutive pages or ids add no publication **and** move the earliest date not at all; it records `coverage_from` = the day actually reached, `stalled_reason` in the cursor JSON, and `ingest.source_stalled`. The CLI prints `stalled (…) — this mechanism cannot go further` and `scripts/run_spec023_backfill.ps1` skips a stalled outlet instead of resuming into the same pages. Tests E28–E32 (`test_fr15_*`) cover the clamp, a resume at the clamp, a long single day (not a stall), 404 id holes (not a stall) and undated articles (progress). **Measured live:** the Imedi run that had spent 400 requests and reached no new day now spends **6** and stops at `coverage_from 2026-11-07` |
| SPEC-023 Imedi's measured shortfall | **2026-11-07, and it recedes.** Its `/archive` stops descending at **page 199**: pages 300/350/400/500/1000/1600 all answer 200 with the same 21 cards (20 dated 2026-11-08), page 198 is the 11-09/11-08 boundary and 199 the last real page, and pages 200–220 and 300+ are two *different* dead pages. The outlet keeps ≈199 pages ≈ 4,180 articles, so the reachable start slides: at 05:02 UTC the tail still held ids 481318–481329 dated 2026-11-07 (the 12 rows the corpus holds), by 13:00 it held 481360 dated 2026-11-08. 2026-10-01 lies 38 days beyond that wall, whatever the request budget. The evidence and the four routes are in SPEC-023 §10; the route that can reach October is now chosen and built (next row) |
| SPEC-023 FR-16 (Imedi sitemap route) | **Approved by George under a measurement condition, and implemented 2026-12-06 on branch `imedi-sitemap-route`, not merged.** George's condition: the date element must be found on **≥ 9 of 10** sampled article pages **and** agree with the card date on every overlapping id. Measured the same day, read-only at 2 s: the sitemap (one request) is 1,590,052 B, **5,013** `<url>` entries, **5,000** article ids **476,269…485,817**, `lastmod` 2026-10-05T19:43Z … 2026-12-06T13:37Z, saved with a sha256 sidecar under `data/raw/imedi-sitemap/`; **9 of 10** sampled pages carry the visible stamp (the tenth, id 482,398, is Imedi's HTTP 200 `სიახლე ვერ მოიძებნა` template — not an article) and **6 of 6** ids on archive pages 199–202 agree with their card stamp to the minute. Code: `imedi-sitemap-route` in `application/backfill.py` (own cursor `imedi-sitemap-route.json`, `EXTRA_MECHANISMS`, `save_sitemap_snapshot`), `parse_imedi_stamp` / `imedi_article_absent` in `domain/web.py`, `ingest-web --backfill --mechanism imedi-sitemap-route`. Tests **E33–E41** (`test_fr16_*`), fixtures trimmed from the real pages (D-034 §6); full suite green, `ruff check` clean, `ruff format` clean on the touched files, `mypy` 70 files. **Not run** |

| SPEC-024 (daily web collection) | **`approved` and merged** — approved by George 2026-12-09 with **FR-10.1** (an alert is delivered, to `ALERTS.md` and this file's banner), revised the same day, implemented on branch `spec-024-impl` and **merged into `report1-prep`** as `e70e3b8` (2026-12-10). `.status` = `approved`. A daily `gtaf ingest-web --daily` for the nine active sources that caches bodies at discovery (SPEC-022 §4.4, including Imedi's cards), treats a lock collision as a normal outcome (exit 0, `collect.skipped_locked`), catches up missed days through each outlet's own walk, caps the run at **800 requests derived from the measured busiest day (677)**, alerts after **three consecutive real failures** (FR-10), and ships `scripts/run_daily_web_collection.ps1` plus a separate `scripts/register_daily_web_task.ps1` (`-StartWhenAvailable`, `IgnoreNew`). 27 offline tests. **One manual run 2026-12-11 23:39–23:46:** 196 of 800 requests, **180 publications with 180 bodies** (GPB 69, Rustavi 2 52, TV Pirveli 26, Imedi 20, POSTV 13), Formula refused (`robots changed - ask George`), civil/netgazeti/publika stored nothing and report a shortfall, exit 1, `consecutive_failures = 1`. **Nothing is scheduled** — registering the task is George's act (D-051 keeps the other two tasks off) |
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
   `application/methods.py`; `docs/WEB-TOPIC-EVAL.md` holds the protocol and the empty tables. The measurement is
   **running as this is written** (`spikes/web_topic_eval.py` over 2026-10-01 … 2026-11-30, 19,797 publications
   with a body): `title_lead` finished at 123 topics / 42.1 % outliers / median topic 54 / 1,783.6 s, and
   `chunk_mean`, `title_only` and the pooled-versus-balanced comparison remain. When it finishes, the agent
   **proposes** the strategy and fit sample and **stops for George**; the winner then needs a `decisions.md` entry,
   and the first real fit runs on the **pilot window** (D-053), not on the measurement window.
5. **The coverage gaps are being closed — and now by three outlets.** SPEC-023 was approved and implemented on
   2026-12-05: TV Pirveli's ids and Rustavi 2's ids are walked back to 2026-10-01, with the FR-7 extractor change and
   the single-version body cache that George's A3 made binding. **Imedi could not join them through `/archive`**: page
   199 is its last real page and its wall is already at 2026-11-08, so that cursor is `stalled` at 2026-11-07 with the
   shortfall recorded (SPEC-023 §10). Item 8 is **answered** — George approved the sitemap route on 2026-12-06 under a
   measurement condition, and the measurement held (SPEC-023 §10.1): the route that reaches 2026-10-05 is built on
   branch `imedi-sitemap-route`, and it runs once the current chain finishes. Item 7 is answered as well — SPEC-024 is
   approved and merged, and one manual daily run has stored its first 180 publications; what remains is registering
   that run's Windows task, which is George's act, not the code's.
6. Confirm that the API key once pasted into `.env.example` (2026-11-13) has been **rotated**.
7. **SPEC-024 (daily web collection) — ANSWERED 2026-12-09, merged 2026-12-10.** `docs/specs/SPEC-024-daily-web-collection.md`
   is `approved` (with your FR-10.1 alert addition), implemented and merged into `report1-prep` (`e70e3b8`), and its
   first manual run stored 180 publications with 180 bodies on 2026-12-11. The one thing still yours is the act of
   **scheduling**: `scripts/register_daily_web_task.ps1` registers the daily run (`-StartWhenAvailable`, `IgnoreNew`)
   and no Windows task is registered, so the corpus still only grows when someone types a command (D-051).
8. **Imedi's date source — ANSWERED 2026-12-06.** George confirmed the article pages show a visible publication date
   and pre-approved the sitemap route on a measurement condition (SPEC-023 §10.1). Both halves of the condition were
   then measured (9 of 10 sampled pages carry the stamp — the tenth is the 200 `სიახლე ვერ მოიძებნა` template — and 6
   of 6 overlapping ids agree with their archive card to the minute), so option **(a), read the article page**, is the
   decision: `lastmod` is a modification stamp and was rejected, and id calibration was not needed. The route is built
   on branch `imedi-sitemap-route` and is **not run**. The original three options are kept here as the record of what
   the measurement settled: (a) read every article page for its date; (b) accept `lastmod` with its disagreement
   stated; (c) calibrate ids against the ≈4,100 dated rows already held. **Every day of delay costs a day of reachable
   history**, because the sitemap's tail drops like the archive's — today's tail is 2026-10-05.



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
7. **The body cache is single-version and being filled** (2026-12-05). `gtaf ingest-web --bodies --bodies-limit 40
   --delay 2` then a second pass at `25` cached **333 of 10,847** publications (Publika 1/1 and Rustavi 2 16/16
   complete, Netgazeti 30/32, TV Pirveli 65/670, GPB 59/5,876, Formula 57/976, Imedi 54/1,029, POSTV 51/2,247);
   the earlier passes leave no-body and failure counts in `docs/WEB-BODY-EXTRACT.md`. **All 333 are pre-change
   bodies**, so FR-13 re-fetches them at `EXTRACTOR_VERSION = 2` before the pass continues — that is why
   `scripts/run_spec023_backfill.ps1` runs the re-fetch first and refuses to go on if the cache is still mixed.
   `--bodies` now also refuses a mixed cache outright (FR-13.4), and `--bodies-limit` bounds *requests* rather than
   rows, so every run advances (regression `test_backfill_limit_bounds_requests_not_cached_rows`). A full pass is
   ≈ 6 h at the 2 s floor; the chained script runs it to `attempted 0` per source.
8. **Run Imedi's sitemap route — after the chain, and only after the branch is merged.** Ordering as George set it on
   2026-12-06: the chained backfill (`scripts/run_spec023_backfill.ps1`, TV Pirveli and Rustavi 2 plus the body pass) is
   still running and is the only writer; the route must not start beside it, because one DuckDB writer is the rule and
   because a second walk would resume a cursor the runner is also reading. Once the chain ends and
   `imedi-sitemap-route` is merged into `report1-prep`, the run is:

   ```powershell
   .venv\Scripts\python.exe -m gtaf ingest-web --source imedi --backfill --mechanism imedi-sitemap-route `
       --start 2026-10-01 --max-requests 400 --delay 2
   ```

   Each run takes **one** sitemap snapshot (1.6 MB, sha256 sidecar, under `data/raw/imedi-sitemap/`) and then walks
   ≤ 399 article ids at 2 s; the full 5,000-id space is ≈ 5,001 requests ≈ 2.8 h, i.e. eight runs of the existing cap.
   Its cursor is `data/backfill/imedi-sitemap-route.json`, separate from the stalled archive cursor `imedi.json`.
   Reading the outcome: `coverage_from` is the earliest day the route *stored*, `gaps` counts the ids that answer 200
   with `სიახლე ვერ მოიძებნა`, and FR-15 stops it if the ids stop leading anywhere — the same rule that ended the
   archive walk honestly.


