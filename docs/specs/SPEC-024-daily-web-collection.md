# SPEC-024: Daily web collection for the six outlets

Feature:      Discover each of the six outlets' new publications once a day, cache their bodies at discovery,
              and catch up the days missed since 2026-12-05 — without ever competing with a running walk for
              the single database writer
Tag:          [SW]
Rigor tier:   Structured
Priority:     P1 — without it the corpus only grows when a human runs `gtaf ingest-web` by hand, so every gap
              in the record is a gap nobody chose
Status:       See `SPEC-024.status`. This line is for human reference only.
Dependencies: SPEC-018 (web corpus), SPEC-020 (FR-5 robots/delay, FR-6 yield, FR-8 walk + cursor), SPEC-022
              (§4.4 body cache), SPEC-023 (FR-1 mechanisms, FR-13 extractor version, FR-14 measurement), D-051
              (the two Windows tasks are disabled)
Related docs: `docs/COVERAGE-REPORT1.md` (window coverage), D-005 (one writer), D-033 (broadcast frozen),
              D-034 (separate corpora), D-051 (scheduling is currently off), `scripts/run_daily_collection.ps1`
              (the shape a scheduled entry point already has here)

---

## 1. Overview

The corpus grows only when someone types `gtaf ingest-web`. Measured on **2026-12-05**: GPB 5,876
publications, POSTV 2,247, Imedi 1,029, Formula 976, TV Pirveli 670, Rustavi 2 16 — and the newest stored
publication for three of the six is **2026-11-28** (Imedi, Rustavi 2) and **2026-11-27** (TV Pirveli), while
GPB and POSTV stop at **2026-12-04**. Nothing has been collected since, because nothing runs on a schedule:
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
- No new schema, no new table: the run's record is the log, `sources.*` bookkeeping and the cursor files.
- No retry loop on a lock collision: the next day's run is the retry.

## 2. Boundaries

✅ Always: pass `--delay 2` (never lower); read `robots.txt` before the first request of a run; write each
discovered article's body to the cache as it is stored (SPEC-023 FR-8); record per-source yield and
`coverage_from`; exit 0 when the database is locked by another writer; log one `collect.*` event per source
per run.

⚠️ Ask first: raising the daily request volume above §4's budget; changing any outlet's `access_mode`;
scheduling anything beyond the single task this spec registers; running the job at a time when a walk is
expected to be running.

🚫 Never: run two collections at once; retry a lock collision in a loop; lower the delay to "finish before
midnight"; store a publication without its body when the page was fetched; report a caught-up day that was
never fetched; write a body a fit has used (SPEC-023 FR-13.3).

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

- **FR-4** THE SYSTEM SHALL cap the whole run at `max_requests_per_run` (default **600**, ≈ 20 minutes at the
  2 s floor) across all sources, and SHALL leave the remainder to the next run rather than exceed it. A run
  that spends its cap SHALL log `collect.paused` and SHALL resume from the same cursors next time.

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
  `0` and only a real error is non-zero.

- **FR-7** THE SYSTEM SHALL NOT disturb a running walk: the registered trigger SHALL sit outside the window
  in which the SPEC-023 sequence is expected to run, and FR-2 SHALL hold when the two overlap anyway.

- **FR-8** THE SYSTEM SHALL print, at the end of a run, per outlet: the earliest day now held, the yield of
  this run, the bodies cached this run and the cache size — so a human reads a state, not a success message.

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

Each `Test` is a named pytest test in `tests/`, offline: the fetcher, the clock and the store are fakes, and
the lock is a repository stub raising the typed `DatabaseLockedError`.

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1 daily ingest with bodies | `ingest_all(..., body_cache=WebBodyCache(...))` on the `--daily` path; one request per publication |
| FR-2 lock awareness | `connect()` raises `DatabaseLockedError` (exit 4); `--daily` catches it, logs `collect.skipped_locked`, exits 0 |
| FR-3 catch-up | newest stored publication per outlet vs today; SPEC-023's walks when the listing cannot reach back |
| FR-4 request budget | one counter shared by the sources in turn |
| FR-5 log events | `log_event` from the `--daily` path (the pattern SPEC-023 FR-11 established) |
| FR-6 Task Scheduler entry point | `scripts/run_daily_web_collection.ps1` + the registration snippet in its header |
| FR-7 non-interference | the trigger time, plus FR-2's behaviour when it overlaps anyway |
| FR-8 run summary | the console summary, and `sources.coverage_from` in the database |

## 6. Logging

`collect.run` (started_at, sources, requests, stored, bodies_cached, paused), `collect.source` (source_id,
discovered, stored, with_text, yield_pct, bodies_cached, requests, coverage_from), `collect.skipped_locked`
(holder unknown by design — the lock does not say who holds it), `collect.paused` (requests, next_cursor),
`collect.source_stopped` (source_id, reason) and `collect.coverage_gap` (source_id, coverage_from,
wanted_from). Event names are dotted and stable — an API, not a message (`docs/steering/conventions.md`).


## 7. Stage 6 validity: three ways this could mislead or break

1. **A daily run read as complete coverage.** A task that fires every day still misses the days the machine is
   off, and FR-3 only chases the gap when the outlet's own mechanism can reach it. *Mitigation:* per-outlet
   `coverage_from` and the FR-8 summary state the earliest day actually held; the coverage report carries the
   shortfall rather than an assumption that a schedule implies continuity.
2. **A lock collision read as a successful run.** Exiting 0 on a locked database is right for the scheduler
   and wrong for a reader who assumes 0 means "collected". *Mitigation:* `collect.skipped_locked` is logged and
   the summary prints "skipped: another writer held the database" — the exit code says "not an error", the log
   says "nothing happened".
3. **A daily volume that drifts into a crawl.** Each outlet's listing page holds ~20–52 items, but the
   catch-up path walks, and a four-day gap on Rustavi 2 is ≈ 400–480 ids. *Mitigation:* FR-4's shared budget
   and the `collect.paused` event; the run never borrows against the next day's politeness floor.

## 8. Measured basis (2026-12-05, read-only)

| Outlet | Stored publications | Newest stored | Mechanism a daily run uses |
|---|---|---|---|
| GPB (`1tv.ge`) | 5,876 | 2026-12-04 | listing → its own `witv/posts` feed (D-049) for catch-up |
| POSTV (`postvmedia.ge`) | 2,247 | 2026-12-04 | listing → `?p=<id>` walk (SPEC-020 FR-8) |
| Imedi (`imedi.ge`) | 1,029 | 2026-11-28 | `/archive?page=1`, cards only (SPEC-023 A2) |
| Formula (`formulanews.ge`) | 976 | 2026-12-03 | `/Category/All` → `News/<id>` |
| TV Pirveli (`tvpirveli.ge`) | 670 | 2026-11-27 | `_cmssitemap` ids (SPEC-023 FR-1) |
| Rustavi 2 (`rustavi2.ge`) | 16 | 2026-11-28 | `/ka/news/<id>` from the head id (SPEC-023 FR-1) |

The body cache held **333 of 10,847** dated publications before SPEC-023's re-fetch; a daily run that caches as
it stores is what keeps that ratio from decaying. Database write lock: `data/gtaf.duckdb`, one writer (D-005),
collision exits 4. Tasks on this machine today: `GTAF daily collection` and `GTAF daily validation`, both
**Disabled** (D-051) — this spec would register a third, and only after approval.

## Implementation Status

STATUS: **`planning`** (see `SPEC-024.status`). Drafted 2026-12-05 at George's direction: docs only. **Nothing
has been scheduled, no code has been written for this spec, and no Windows task was created or modified.** The
next act is George's: review, then set `SPEC-024.status` to `approved`.

