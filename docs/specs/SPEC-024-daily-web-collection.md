# SPEC-024: Daily web collection for the six outlets

Feature:      Discover each of the six outlets' new publications once a day, cache their bodies at discovery,
              and catch up the days missed since 2026-12-05 — without ever competing with a running walk for
              the single database writer
Tag:          [SW]
Rigor tier:   Structured
Priority:     P1 — without it the corpus only grows when a human runs `gtaf ingest-web` by hand, so every gap
              in the record is a gap nobody chose
Status:       See `SPEC-024.status`. This line is for human reference only.
Revised:      2026-12-09 at George's direction, four revisions: **FR-4**'s budget is derived
              from the measured daily volume instead of a round number, **FR-6** registers the task with
              `StartWhenAvailable`, **FR-9** caches Imedi's bodies at discovery, and **FR-10** alerts on consecutive
              failures. **Approved the same day with FR-10.1** (George): the alert is delivered to `ALERTS.md` and to
              a banner line at the top of `docs/STATUS.md`, not only recorded.
Dependencies: SPEC-018 (web corpus), SPEC-020 (FR-5 robots/delay, FR-6 yield, FR-8 walk + cursor), SPEC-022
              (§4.4 body cache), SPEC-023 (FR-1 mechanisms, FR-13 extractor version, FR-14 measurement), D-051
              (the two Windows tasks are disabled)
Related docs: `docs/COVERAGE-REPORT1.md` (window coverage), D-005 (one writer), D-033 (broadcast frozen),
              D-034 (separate corpora), D-051 (scheduling is currently off), `scripts/run_daily_collection.ps1`
              (the shape a scheduled entry point already has here)

---

## 1. Overview

The corpus grows only when someone types `gtaf ingest-web`. Measured on **2026-12-09**: GPB 5,876
publications, Rustavi 2 5,043, Imedi 4,648, TV Pirveli 4,079, POSTV 2,247, Formula 976 — and the newest stored
publication is **2026-12-07 08:13** for Imedi, **2026-12-06** for Rustavi 2 and TV Pirveli, **2026-12-04** for GPB
and POSTV and **2026-12-03** for Formula. Nothing has been collected since, because nothing runs on a schedule:
both Windows tasks are disabled (D-051) and web collection was never among them.

This spec is the daily job that closes that. It is deliberately **not** a new discovery mechanism: SPEC-020's
listing ingest already fetches each source's newest page, and SPEC-023's walks already reach backwards. What
is missing is a schedule, and three properties the manual command does not have:

1. **bodies at ingest** — today `ingest-web` writes no body cache at all (only `--bodies` does), so a daily
   run that stored 300 headlines would leave the agenda unable to fit any of them (§4.4 of SPEC-022, D-042);
2. **lock awareness** — collection is exclusive (D-005), and a task firing while a walk is running would
   either kill the walk or fail itself; a scheduled job has to treat "someone else is writing" as a normal
   outcome, not an error;
3. **a written record of the days it missed** — a machine that is off for four days must catch up those four
   days, or state that it did not.

### Non-Goals

- No change to any discovery mechanism, request cap or politeness floor (SPEC-020 FR-5, SPEC-023 FR-5).
- No backfill of the three independent sites (Publika, Netgazeti, Civil.ge) here; they are a separate question
  with their own feeds.
- No broadcast collection. The broadcast corpus stays frozen (D-033), and this spec does not re-enable the
  two disabled tasks (D-051).
- No merging of broadcast and web counts (D-034 §1).
- No new schema, no new table: the run's record is the log, `sources.*` bookkeeping, the cursor files and one
  git-ignored health file (`data/collection-health.json`, FR-10).
- No retry loop on a lock collision: the next day's run is the retry.

## 2. Boundaries

✅ Always: pass `--delay 2` (never lower); read `robots.txt` before the first request of a run; write each
discovered article's body to the cache as it is stored (SPEC-023 FR-8), including Imedi's, whose listing gives
cards only (FR-9); record per-source yield and `coverage_from`; write the run's health record (FR-10); exit 0 when
the database is locked by another writer; log one `collect.*` event per source per run.

⚠️ Ask first: raising the daily request volume above §4's budget; changing any outlet's `access_mode`;
scheduling anything beyond the single task this spec registers; running the job at a time when a walk is
expected to be running; adding an outbound alert channel (email, webhook) — FR-10 records an alert, it does not
deliver one.

🚫 Never: run two collections at once; retry a lock collision in a loop; lower the delay to "finish before
midnight"; store a publication without its body when the page was fetched; report a caught-up day that was
never fetched; write a body a fit has used (SPEC-023 FR-13.3); count a locked or rate-limited run as a failure
(FR-10) or a real failure as success.

## 3. Acceptance criteria (EARS)

- **FR-1** THE SYSTEM SHALL provide one command, `gtaf ingest-web --daily`, that ingests every active outlet
  through its configured listing (SPEC-018 / SPEC-020 discovery), stores each publication, and **caches each
  fetched article's body** in the SPEC-022 §4.4 cache — the same write-once rule, the same extractor version
  (SPEC-023 FR-13), and no second pass over the same page later.

- **FR-2** WHEN the run starts THE SYSTEM SHALL attempt the single write lock and SHALL treat a lock
  collision as a **normal** outcome: log `collect.skipped_locked`, write nothing, and exit `0`, because the
  writer holding the lock is a walk or a body pass and the next day's run will do the work. The run SHALL NOT
  wait, retry or queue behind it.

- **FR-3** THE SYSTEM SHALL catch up every day between the newest stored publication of each source and
  today, using that outlet's own walk (SPEC-023 FR-1) when the listing window cannot reach back that far, and
  SHALL record in `sources.coverage_from` the earliest day it actually held afterwards. A day that cannot be
  reached is reported as a shortfall; it is never filled by guessing and never silently dropped.

- **FR-4** THE SYSTEM SHALL cap the whole run at `max_requests_per_run` and SHALL leave the remainder to the next
  run rather than exceed it. The default SHALL be **800**, derived from the measured daily volume and not chosen
  round: the busiest day in the pilot window carried **677** six-outlet publications (2026-11-11), bodies cost one
  request each, listings cost ~1 page per 21–52 items (Imedi's `/archive` is 21 cards a page), and `robots.txt` is
  one per source — 677 + ~30 listing pages + 6 robots ≈ 713, plus ~10 % headroom for a day that exceeds the
  measured maximum. A run that spends its cap SHALL log `collect.paused` and SHALL resume from the same cursors
  next time.
  *Consequence to accept explicitly:* 800 requests at the 2 s floor is ≈ **27 minutes**, and a catch-up day costs
  about one run, so a four-day gap takes about four days of slack to close (≈ 120 spare requests a day at the
  pilot window's 436-average volume). The cap is a guard against a runaway crawl, never a target.

- **FR-5** THE SYSTEM SHALL write one `collect.source` event per outlet per run carrying `source_id`,
  `discovered`, `stored`, `with_text`, `yield_pct`, `bodies_cached`, `requests` and `coverage_from`, and one
  `collect.run` with the run's totals. These names join the stable dotted-event set of
  `docs/steering/conventions.md`, next to the `ingest.*` events of SPEC-020/SPEC-023. No article body and no
  headline is ever logged.

- **FR-6** THE SYSTEM SHALL ship a Windows Task Scheduler entry point,
  `scripts/run_daily_web_collection.ps1`, following the shape already proven by
  `scripts/run_daily_collection.ps1`: `-ExecutionPolicy Bypass`, working directory at the repository root,
  `PYTHONPATH` set to `src`, one daily trigger, output appended to `logs/daily-web-collection.log`, and exit
  codes mapped so that the *expected* outcomes — locked by another writer, an outlet answering 403/429 — are
  `0` and only a real error is non-zero. Its registration SHALL set:
  - **`-StartWhenAvailable`** (Task Scheduler: "run task as soon as possible after a scheduled start is missed"),
    so a machine that was off at the trigger does the collection when it comes up instead of skipping the day —
    which is what makes FR-3's catch-up reachable at all;
  - **`MultipleInstances = IgnoreNew`**, so a task that fires while a run is still spending its cap is ignored
    rather than started (the task-level half of FR-2 and D-005; the lock check remains the guarantee);
  - **`ExecutionTimeLimit` ≈ 90 minutes** — three times FR-4's ceiling — so Task Scheduler kills a genuinely hung
    process without ever killing a run that is merely spending its budget;
  - **`WakeToRun` off**: this machine's schedule is not the collection's to control, and a wake-up alarm for a
    polite crawler is a side effect nobody asked for.

- **FR-7** THE SYSTEM SHALL NOT disturb a running walk: the registered trigger SHALL sit outside the window
  in which the SPEC-023 sequence is expected to run, and FR-2 SHALL hold when the two overlap anyway.

- **FR-8** THE SYSTEM SHALL print, at the end of a run, per outlet: the earliest day now held, the yield of
  this run, the bodies cached this run and the cache size — so a human reads a state, not a success message.

- **FR-9** WHEN an outlet's configured listing carries **cards only** — Imedi's `/archive`, whose cards give the
  headline, a date and a URL but no prose (SPEC-023 A2) — THE SYSTEM SHALL follow each newly discovered card to its
  article page **once**, store the page's own body through the SPEC-022 §4.4 cache and the SPEC-023 FR-13 extractor
  version, and count that request against FR-4. A card SHALL NOT be stored as a body-less publication on that path
  when its page was reachable: the agenda cannot fit a headline (D-042), so a stored Imedi card without a body is a
  row that will cost a second request later or never be fittable at all.

- **FR-10** THE SYSTEM SHALL record the outcome of every run in a health record (`data/collection-health.json`,
  git-ignored — its ignore line ships with the implementation, beside `data/backfill/` — holding `last_run_at`,
  `last_success_at`, `consecutive_failures`, `last_outcome`) and
  SHALL raise an **alert** when either threshold is crossed — `consecutive_failures ≥ 3` real errors, or no
  successful run for **3 days** while runs are still firing. The alert SHALL:
  - log `collect.alert` with the reason, the counter and `last_success_at`;
  - write a marker file `data/COLLECTION-ALERT.txt` naming the reason (a human opening the log finds it, and its
    presence is checkable);
  - print the alert as the run summary's last line and **exit non-zero**, so the task's *Last Run Result* is not
    `0x0` — a scheduler that reports success for three broken days is the failure this requirement exists for;
  - be **cleared** by the next clean run, which logs `collect.alert_cleared` and deletes the marker.

  `locked` and `blocked`/`rate_limited` outcomes SHALL NOT count as failures and SHALL NOT reset the counter: a
  locked database and a resting outlet are expected states (FR-2, D-052), and counting them would turn normal
  operation into an alarm. Only a *real* error increments the counter — an unexpected exception, a parse failure
  that drops a whole outlet, or an outlet that answers 200 with zero stored publications three runs running. A
  *silent* streak long enough to trip the second threshold is reported with the outcome that caused it (`locked`,
  `blocked` or `error`), so the human reads which of the three actually happened instead of a generic warning.

- **FR-10.1** *(George, 2026-12-09)* THE SYSTEM SHALL **deliver** the alert, not only record it: in addition to the
  marker file and the non-zero exit, it SHALL **append a block to `ALERTS.md` at the repository root** — the file is
  committed, so the history is diffable and survives the machine — and SHALL put **one banner line at the top of
  `docs/STATUS.md`** naming the reason, the counter and `last_success_at`, so a human opening the repository sees the
  alert before anything else. The banner SHALL be removed, and a `cleared:` block appended to `ALERTS.md`, by the
  next clean run. A standing alert SHALL NOT be appended again on every run: the marker's presence is the state, one
  block records the moment it started, and the file must not fill with the same line for a week.

## 4. Examples (EP + BVA)

| Case | Input | Expected | Test |
|---|---|---|---|
| E1 (FR-1) | one new article on an outlet's listing | one publication stored **and** its body cached | `test_fr1_daily_caches_the_body_it_stored` |
| E2 (FR-2) | database held by another writer | `collect.skipped_locked`, exit 0, no write | `test_fr2_locked_run_exits_zero` |
| E3 (FR-2) | lock released before the next day's run | the next run proceeds normally | `test_fr2_next_run_proceeds_after_lock` |
| E4 (FR-3) | newest stored publication is 4 days old | the run walks back over those 4 days | `test_fr3_catches_up_missed_days` |
| E5 (FR-3) | an outlet cannot reach a missed day | the shortfall is recorded, not guessed | `test_fr3_unreachable_day_is_recorded` |
| E6 (FR-4) | the run reaches the request cap | `collect.paused`, cursors saved, next run resumes | `test_fr4_cap_pauses_and_resumes` |
| E7 (FR-5) | any completed run | one `collect.source` per source with its counts | `test_fr5_collect_source_logged` |
| E8 (FR-6) | task runs with the repository as working directory | 0 on success, 0 on lock, 1 on a real error | `test_fr6_expected_outcomes_exit_zero` |
| E9 (FR-8) | completed run | the summary states days held, yield and cache size | `test_fr8_summary_states_coverage_and_yield` |
| E10 (FR-4) | a day holding 677 publications across the six outlets | every one fetched within the 800-request cap | `test_fr4_budget_covers_the_measured_busiest_day` |
| E11 (FR-9) | an Imedi card whose article page is reachable | one publication stored **and** its body cached, one request spent | `test_fr9_imedi_card_is_followed_to_its_body` |
| E12 (FR-9) | an Imedi card whose page is the absent template | no publication stored, the hole counted | `test_fr9_imedi_absent_card_is_a_hole` |
| E13 (FR-10) | three consecutive runs each raising a real error | `collect.alert`, `data/COLLECTION-ALERT.txt` written, exit non-zero | `test_fr10_three_failures_raise_the_alert` |
| E14 (FR-10) | three consecutive runs locked by another writer | no alert, counter unchanged, exit 0 | `test_fr10_locked_runs_are_not_failures` |
| E15 (FR-10) | a clean run after an alert | `collect.alert_cleared`, marker removed, counter reset | `test_fr10_clean_run_clears_the_alert` |
| E16 (FR-10) | a run locked by another writer after an alert | the alert stands — only a clean run clears it | `test_fr10_alert_persists_through_a_locked_run` |
| E17 (FR-6) | the registration block | `StartWhenAvailable` set, `MultipleInstances = IgnoreNew` | `test_fr6_registration_sets_start_when_available` |
| E18 (FR-10.1) | three failures, then a clean run | one `ALERTS.md` block, one banner line at the top of `docs/STATUS.md`, banner removed and `cleared:` block added by the clean run | `test_fr10_clean_run_clears_the_alert` |

Each `Test` is a named pytest test in `tests/`, offline: the fetcher, the clock and the store are fakes, and
the lock is a repository stub raising the typed `DatabaseLockedError`.

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1 daily ingest with bodies | `ingest_all(..., body_cache=WebBodyCache(...))` on the `--daily` path; one request per publication |
| FR-2 lock awareness | `connect()` raises `DatabaseLockedError` (exit 4); `--daily` catches it, logs `collect.skipped_locked`, exits 0 |
| FR-3 catch-up | newest stored publication per outlet vs today; SPEC-023's walks when the listing cannot reach back |
| FR-4 request budget | one counter shared by the sources in turn; `max_requests_per_run` = 800, derived in FR-4 |
| FR-5 log events | `log_event` from the `--daily` path (the pattern SPEC-023 FR-11 established) |
| FR-6 Task Scheduler entry point | `scripts/run_daily_web_collection.ps1` + the registration snippet in its header; `-StartWhenAvailable`, `MultipleInstances = IgnoreNew`, `ExecutionTimeLimit` 90 min |
| FR-7 non-interference | the trigger time, plus FR-2's behaviour when it overlaps anyway |
| FR-8 run summary | the console summary, and `sources.coverage_from` in the database |
| FR-9 Imedi bodies at discovery | the card→article follow on the `--daily` path, through `WebBodyCache` and `EXTRACTOR_VERSION` |
| FR-10 consecutive-failure alert | `data/collection-health.json` written per run, `collect.alert` + `data/COLLECTION-ALERT.txt` when the threshold is crossed, cleared by a clean run |
| FR-10.1 alert delivery | `ALERTS.md` block appended once per alert and once per clearing; one banner line at the top of `docs/STATUS.md`, removed by the clean run that clears it |

## 6. Logging

`collect.run` (started_at, sources, requests, stored, bodies_cached, paused), `collect.source` (source_id,
discovered, stored, with_text, yield_pct, bodies_cached, requests, coverage_from), `collect.skipped_locked`
(holder unknown by design — the lock does not say who holds it), `collect.paused` (requests, next_cursor),
`collect.source_stopped` (source_id, reason), `collect.coverage_gap` (source_id, coverage_from,
wanted_from), `collect.alert` (reason, consecutive_failures, last_success_at) and `collect.alert_cleared`
(consecutive_failures reset, alerted_since). Event names are dotted and stable — an API, not a message
(`docs/steering/conventions.md`). No secret, no headline and no body text is ever logged, and the health record
holds counters and instants only.


## 7. Stage 6 validity: four ways this could mislead or break

1. **A daily run read as complete coverage.** A task that fires every day still misses the days the machine is
   off, and FR-3 only chases the gap when the outlet's own mechanism can reach it. *Mitigation:* per-outlet
   `coverage_from` and the FR-8 summary state the earliest day actually held; the coverage report carries the
   shortfall rather than an assumption that a schedule implies continuity. `-StartWhenAvailable` (FR-6) narrows
   this gap — a machine that was off collects when it comes back — but it does not close it, because nothing runs
   while the machine is off.
2. **A lock collision read as a successful run.** Exiting 0 on a locked database is right for the scheduler
   and wrong for a reader who assumes 0 means "collected". *Mitigation:* `collect.skipped_locked` is logged and
   the summary prints "skipped: another writer held the database" — the exit code says "not an error", the log
   says "nothing happened". The mirror risk is the alert: a run locked every day for a week is *not* three
   failures, and FR-10 refuses to count it as one, so the alert cannot be tuned out by treating expected states
   as emergencies.
3. **A daily volume that drifts into a crawl.** Each outlet's listing page holds ~20–52 items, but the
   catch-up path walks, and a four-day gap on Rustavi 2 is ≈ 400–480 ids. *Mitigation:* FR-4's shared budget
   and the `collect.paused` event; the run never borrows against the next day's politeness floor.
4. **An alert nobody sees.** A marker file and a non-zero exit are only a real alert if a human looks; a
   scheduler that has been failing since Friday will keep failing quietly over a weekend. *Mitigation, and a
   limit:* the health record makes the failure state machine-readable and the non-zero exit makes it visible in
   Task Scheduler's *Last Run Result*, but **no outbound channel (email, webhook, notification) is specified
   here** — those need a credential this project does not hold, and inventing one is George's decision, not this
   spec's. Until then the honest statement is: the alert is recorded, not delivered.

## 8. Measured basis (re-measured 2026-12-09, read-only, schema 19)

| Outlet | Rows stored | Active | Newest stored | Mechanism a daily run uses | Mean publications/day (Nov 2026) |
|---|---:|---:|---|---|---:|
| GPB (`1tv.ge`) | 5,876 | 5,876 | 2026-12-04 07:43 | listing → its own `witv/posts` feed (D-049) for catch-up | 90.2 |
| Rustavi 2 (`rustavi2.ge`) | 5,043 | 5,043 | 2026-12-06 21:56 | `/ka/news/<id>` from the head id (SPEC-023 FR-1) | 110.8 |
| Imedi (`imedi.ge`) | 4,648 | 4,557 | 2026-12-07 08:13 | `/archive?page=1`, cards only (SPEC-023 A2) → **each card's article page for its body (FR-9)** | 135.6 |
| TV Pirveli (`tvpirveli.ge`) | 4,079 | 4,079 | 2026-12-06 12:17 | `_cmssitemap` ids (SPEC-023 FR-1) | 61.4 |
| POSTV (`postvmedia.ge`) | 2,247 | 2,247 | 2026-12-04 07:12 | listing → `?p=<id>` walk (SPEC-020 FR-8) | 36.9 |
| Formula (`formulanews.ge`) | 976 | 976 | 2026-12-03 17:41 | `/Category/All` → `News/<id>` | 14.4 |

The daily volume FR-4's budget is derived from, measured over the pilot window 2026-11-01 … 11-30
([COVERAGE-REPORT-PILOT.md](../COVERAGE-REPORT-PILOT.md) §2): **13,072** six-outlet publications over 30 days
(435.7 a day), a **day median of 452**, and a **busiest day of 677** (2026-11-11); weekdays run 332–677, weekends
129–387. December measures lower over its first seven days — 2,478 active rows ≈ 354 a day — so the budget is set
from the higher, November, measurement and not from the quieter month.

The record still ends where the last manual run left it: **2026-12-07** for Imedi, 2026-12-06 for Rustavi 2 and
TV Pirveli, 2026-12-04 for GPB and POSTV, 2026-12-03 for Formula. `publication_topics` is **empty** (no fit has
run), so nothing daily collection stores is fittable until SPEC-022's first fit — which is exactly why FR-1 and
FR-9 cache bodies at discovery rather than after the fact. Body coverage on the pilot window is **97.90 %** for the
six outlets; POSTV is the weakest at 81.50 %, above `MIN_BODY_COVERAGE = 0.75`. Database write lock:
`data/gtaf.duckdb`, one writer (D-005), collision exits 4. Tasks on this machine today: `GTAF daily collection` and
`GTAF daily validation`, both **Disabled** (D-051) — this spec would register a third, and only after approval.

## Implementation Status

STATUS: **`approved` and implemented** (branch `spec-024-impl`, cut from `report1-prep`, 2026-12-10). Drafted
2026-12-05, revised 2026-12-09, approved by George 2026-12-09 with **FR-10.1** added.

Files:

- `src/gtaf/application/daily_web.py` — `run_daily`, the shared `RequestBudget`, `BudgetedFetcher`, the catch-up walk,
  `SourceRun`/`DailyRun`, `daily_exit_code`.
- `src/gtaf/application/collection_health.py` — the health record (`data/collection-health.json`), `conclude_run`,
  `record_locked_run`, and FR-10.1's delivery (`ALERTS.md` block, `docs/STATUS.md` banner, marker file).
- `src/gtaf/presentation/daily_summary.py` — the FR-8 summary.
- `src/gtaf/cli.py` — `ingest-web --daily`, `_cmd_daily_web`, the four document paths, `--max-requests` reused as the
  daily budget (default 800).
- `src/gtaf/application/ingest_web.py` — `IngestResult.holes` and `StoredArticle.absent`, so an Imedi card whose page
  is the absent template is counted and never stored (FR-9).
- `src/gtaf/infrastructure/repository.py` — `latest_publication_date` (active rows only), FR-3's anchor.
- `scripts/run_daily_web_collection.ps1`, `scripts/register_daily_web_task.ps1` — ASCII-only, PowerShell 5.1-safe, no
  `2>&1` under `$ErrorActionPreference = 'Stop'`; the registration script is never invoked by this repository.
- `ALERTS.md`, `.gitignore` (health record and marker ignored beside `data/backfill/`).

Tests: `tests/test_spec024.py`, 27 offline tests covering E1–E18 plus the budget boundary, the ASCII/registration
checks, the health record's field set, the zero-stored escalation and the CLI lock path.

Deviations, recorded rather than hidden:

1. **Catch-up cursors.** FR-3 says the outlet's own walk runs "when the listing window cannot reach back that far", but
   the SPEC-023 walks wrote `complete` cursors when they reached 2026-10-01; re-running them would return immediately
   and catch nothing up. The daily job therefore runs them under its own `data/backfill/daily/` cursors and deletes a
   cursor the moment a walk reports `complete` or `stalled_reason`, so the next gap starts from the outlet's head. No
   SPEC-023 cursor is read, written or reset.
2. **Walk start day.** The catch-up walk starts at yesterday (`wanted_from`), not at the newest stored publication: a
   walk covers a contiguous stretch ending at the head, so starting at yesterday covers every missing day in one pass.
3. **Formula robots halt counts as `error`.** FR-10 names three kinds of real error; a `halt` verdict (ask George) is a
   fourth state the spec does not classify. It is treated as an error so three days of it raise the alert instead of
   leaving the outlet silently uncollected.

Nothing has been scheduled: no Windows task was created, modified, enabled or triggered.

**First manual run (2026-12-11 23:39–23:46), `gtaf ingest-web --daily --delay 2 --max-requests 800` against the live
database (schema 22):** 196 of the 800-request budget spent, **180 publications stored with 180 bodies cached** —
GPB 69, Rustavi 2 52, TV Pirveli 26, Imedi 20, POSTV 13 — Formula `refused` (`robots changed - ask George`), and
civil, netgazeti and publika stored nothing with a recorded shortfall (netgazeti from 2026-11-28, publika from
2026-11-27; both also `ingest.refused: no backfill mechanism`). Exit 1; `data/collection-health.json` holds
`last_outcome = error`, `consecutive_failures = 1`, `last_success_at = null`, so **no alert was delivered** (FR-10
needs three consecutive failures).

**The Formula refusal was not a rule change (checked read-only 2026-12-12).** One `robots.txt` request, sent with the
project's own `GTAF-web-monitor/1.0` User-Agent, returned the same 156-byte file the last accepted read stored:
`sha256(normalised) = 7584eb05d61aad5429d2a06af1e9a5311a81cb1bb1728d0e6f7f39b8e07ae924`, identical to
`sources.robots_hash` for `formula`. The rules are unchanged — `User-agent: *` with `Disallow:` on `/?m=46&kw`,
`/index.php?m=46&kw`, `/tag`, `/news/%`, `/video/%` (none of which covers `/News/<id>` or `/Category/All`), plus an
`Allow: /` group for `facebookexternalhit` that does not apply to us. So the file held on 2026-12-12 is the one the last
accepted read stored: the run's "changed" verdict came either from a **failed read** at 23:40 on 2026-12-11 or from a
file that differed that night and has since reverted — and the two cannot be told apart, because the refused read's
body was never stored. A failed read is the plausible one, because `robots_text()` returns `None` on any `FetchError`
and the gate then hashes that as `ROBOTS_ABSENT_HASH`, which differs from every stored hash: an unreadable
`robots.txt` is therefore reported as a change, and a transient 403/timeout during a catch-up walk is enough to halt
Formula. No code was changed: whether the gate should distinguish *unreadable* from *changed* is George's decision
(reported 2026-12-12).


