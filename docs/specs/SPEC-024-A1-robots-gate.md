# SPEC-024 Amendment A1: an unreadable `robots.txt` is not a changed one

Feature:      One `robots.txt` read that says *which* of four things happened — unchanged, changed, no rules, or
              unreadable — and a daily run that survives a failed read instead of recording a rule change that did
              not happen
Tag:          [SW]
Rigor tier:   Structured (inherited from SPEC-024)
Priority:     P0 — the 2026-12-11 run refused Formula on a read that failed; a halt nobody can reproduce is
              indistinguishable from a rule change, and the record currently cannot tell the two apart
Status:       See `SPEC-024-A1.status`. Nothing here is implemented; this file is a draft, and that is the gate.
Amends:       SPEC-024 §2 (Always/Never), FR-6 (exit codes), FR-10 (failure states), FR-10.1 (alert delivery); and,
              as implemented today, the shared robots gate behind SPEC-020 FR-12 and every SPEC-023 walk
Dependencies: SPEC-020 FR-5 (politeness floor) and FR-12 (change detection), SPEC-023 FR-6, SPEC-024 FR-4 (the
              shared request budget) and FR-10 / FR-10.1, D-052 (a resting outlet is not a failure), D-061 §3 (the
              finding this amendment answers)
Related docs: [`ALERTS.md`](../../ALERTS.md), [`docs/STATUS.md`](../STATUS.md), SPEC-024's Implementation Status (the
              2026-12-11 run and the 2026-12-12 read-back), `docs/steering/decisions.md` D-063 (George's four rulings)

---

## A1.1 The finding

The daily run of **2026-12-11 23:39–23:46** refused Formula with `robots changed - ask George` and exited `1`. The
next day a single read of the same file — the project's own User-Agent, no other Formula page fetched — returned the
156-byte document whose normalised `sha256` is `7584eb05d61aad5429d2a06af1e9a5311a81cb1bb1728d0e6f7f39b8e07ae924`,
identical to `sources.robots_hash`. No rule had changed (D-061 §3).

The code cannot say that, because it collapses four different facts into one:

- `BrowserFetcher.robots_text()` (`src/gtaf/infrastructure/web_fetch.py`) returns the body **or `None`** and catches
  every `WebFetchError` — a timeout, a transport failure, a 5xx, a 429/503 rate block, a 403 — to produce that `None`.
  It also caches the `None` per origin, so one transient failure answers every later question in the same process.
- Both gates (`ingest_web.ingest_source`, `backfill._robots_gate`) then compute
  `robots_content_hash(raw) if raw is not None else ROBOTS_ABSENT_HASH` and compare it with the stored hash. A failed
  read therefore becomes the hash of a *different* document, `absent`, which differs from every stored hash — so
  **"I could not read the file" is reported as "the file changed"**, and on Formula that halts the outlet.
- The 404 case is not separated either: a genuinely absent file and a blocked one take the same branch, and the
  stored hash is overwritten with `absent`, which makes the file's later return read as a second change.

Two consequences, both bad. The run's record is false — it says the rules changed when the evidence is that we did not
get the file — and a human is asked to make a decision (halt or not) on a fact that was never measured. Nothing else
in the register is relaxed by fixing this: a real change still halts Formula, exactly as it does today.

## A1.2 The rule (FR-A1.1 … FR-A1.9)

- **FR-A1.1 (one read, four states).** THE SYSTEM SHALL read `robots.txt` through **one** application-level path, used
  by the daily job, `gtaf ingest-web` and every SPEC-023 walk, and SHALL classify one attempt as exactly one of:
  - `unchanged` — a body was read and its hash equals `sources.robots_hash`, or no hash is stored yet (first contact);
  - `changed` — a body was read and its hash differs from the stored hash;
  - `no_rules` — the origin answered **4xx**; RFC 9309 §2.3.1 treats that as "no restrictions";
  - `unreadable` — no usable body: a transport failure, a timeout, a **5xx**, or a **429/503** rate block.
  The fetcher SHALL surface the HTTP status and the failure class on this path. `robots_text() -> str | None` keeps
  answering `allowed()` — its callers only need the policy — but the change detector SHALL NOT read a failure as an
  absent file.

- **FR-A1.2 (one retry, then skip the outlet).** WHEN a read is `unreadable` THE SYSTEM SHALL retry **exactly once**,
  through the same fetcher, so the ≥ 2 s politeness floor (SPEC-020 FR-5) applies between the two attempts and the
  retry is charged to the run's request budget (SPEC-024 FR-4; at most six extra requests against its ~10 % headroom).
  WHEN the retry is also `unreadable` THE SYSTEM SHALL skip that outlet for the remainder of the run — no listing,
  sitemap or article request to its origin — and SHALL NOT write `sources.robots_hash`: the last readable hash stands,
  because a file we could not read is not evidence about the file's content.

- **FR-A1.3 (recorded as itself, never as a change).** The skip SHALL be recorded as `robots_unreadable` with the
  failure class and, when there was one, the HTTP status: the outlet's run status is `robots_unreadable` and the log
  carries `collect.robots_unreadable` (daily) or `ingest.robots_unreadable` (manual ingest and walks) with
  `source_id`, `reason`, `status` and `attempts`. **No surface** — the log, the run summary, `robots_action`,
  `ALERTS.md` or `docs/STATUS.md` — SHALL describe it as `robots changed`. The two states are different facts and the
  record must not merge them.

- **FR-A1.4 (partial: exit 0, with a delivered warning).** The run's outcome SHALL be `partial` when at least one
  outlet was skipped as `robots_unreadable` and no outlet hit a real error (precedence: `error`, then `partial`, then
  `success` / `blocked`). `daily_exit_code("partial", None)` SHALL return **0** — a transient read failure is not a
  failed collection (FR-6) — and the warning SHALL still reach a human, in FR-10.1's shape and with its own wording:
  - a `> **COLLECTION WARNING**` banner line at the top of `docs/STATUS.md` naming the outlet, the failure class and
    the attempt count;
  - one `robots_unreadable:` block appended to `ALERTS.md` **when the state begins** (streak `0 → 1`), not on every
    following run while it stands — the same rule FR-10.1 applies to an alert;
  - the run summary's last line.
  The banner and the standing warning SHALL be removed by the first later run in which that outlet's `robots.txt`
  reads (`unchanged`, `changed` or `no_rules`), which appends a `cleared:` block to `ALERTS.md`.

- **FR-A1.5 (three consecutive runs: FR-10's alarm).** The health record SHALL keep a per-outlet count of consecutive
  runs in which that outlet was `robots_unreadable`, incremented on such a run and reset to `0` on any run in which
  that outlet's file reads. WHEN a count reaches **3** THE SYSTEM SHALL raise FR-10's alarm with reason
  `robots_unreadable_3runs`: `collect.alert`, the marker file `data/COLLECTION-ALERT.txt`, an `ALERTS.md` block, the
  `docs/STATUS.md` banner and a **non-zero exit** — the run stops exiting `0` exactly here, because three days of not
  being able to read one outlet's `robots.txt` is no longer transient. FR-10's existing rule clears it (the next clean
  run), and a run that reaches it is no longer `partial`: it is an alarm.

- **FR-A1.6 (4xx: allow-all, recorded, alerted when a file was held).** WHEN the origin answers **4xx** THE SYSTEM
  SHALL follow RFC 9309 §2.3.1, treat the origin as having no restrictions, proceed with the outlet, and record
  `robots_no_rules` with the status code. It SHALL **not** write `ROBOTS_ABSENT_HASH` over a stored hash — `absent` is
  a hash like any other, and writing it would make the file's return look like a change on the next run and halt
  Formula for nothing. When a hash was already stored (a file we held has stopped answering) the run SHALL also alert:
  an `ALERTS.md` block and the `docs/STATUS.md` banner, recorded once when the state begins. All six outlets served a
  `robots.txt` on 2026-12-12, so losing one is news. When no hash was ever stored the read is ordinary first contact:
  recorded, not alerted.

- **FR-A1.7 (a real change: today's behaviour, plus an immediate alarm).** WHEN a readable body's hash differs from
  the stored hash THE SYSTEM SHALL behave as it does today — Formula `halt`s (`refused`, "robots changed — ask
  George", non-zero exit, the new hash **not** recorded), every other outlet honours the new file and records its hash
  — and SHALL additionally alarm **immediately** rather than waiting for a streak: `collect.robots_changed` at
  WARNING, an `ALERTS.md` block, the `docs/STATUS.md` banner and a non-zero exit for that run. A rule change is a
  decision point; averaging it over three days is how an outlet gets crawled under rules nobody accepted.

- **FR-A1.8 (an unreadable streak is not a failure).** A `robots_unreadable` skip SHALL NOT increment
  `consecutive_failures`, SHALL NOT update `last_success_at` and SHALL NOT clear a standing alert — mirroring FR-10's
  treatment of `locked` and `blocked`. A `partial` run records `last_outcome = partial` and resets nothing.

- **FR-A1.9 (no schema change).** All of the above state lives where FR-10 already keeps run state:
  `data/collection-health.json` (extended with `robots_unreadable_streak` and `robots_unreadable_since`), the
  structured log, and `ALERTS.md`. **No migration, no new table, no new column.** SPEC-024 §1's non-goal stands, and
  `sources.robots_hash` keeps its present meaning: the hash of the last body we actually read.

## A1.3 Acceptance tests (written before implementation)

`tests/test_spec024_a1_robots_gate.py`. Offline: the fetcher, the clock and the store are fakes that raise the typed
`WebFetchError` subclasses the real adapter raises (`RequestTimeoutError`, `SiteDownError`, `RateLimitError`,
`HttpBlockedError`, `FetchError` with a status), and no test touches the network or the live database. Each test is
written first and watched fail for the right reason before the code it names exists.

| Case | Input | Expected | Test |
|---|---|---|---|
| E19 (FR-A1.2) | the first `robots.txt` attempt times out, the retry does too | two attempts, the outlet is skipped, no page requested | `test_a1_network_error_retries_once_then_skips_the_outlet` |
| E20 (FR-A1.2) | the first attempt times out, the retry returns the stored file | the run proceeds normally, `unchanged` | `test_a1_retry_success_proceeds` |
| E21 (FR-A1.3) | a 5xx on both attempts | status `robots_unreadable`, `collect.robots_unreadable` logged, nothing says "changed" | `test_a1_unreadable_is_recorded_as_itself` |
| E22 (FR-A1.4) | one outlet unreadable, the other five clean | run outcome `partial`, `daily_exit_code(...) == 0` | `test_a1_partial_run_exits_zero` |
| E23 (FR-A1.4) | the same run | `> **COLLECTION WARNING**` at the top of STATUS.md, one `robots_unreadable:` block, summary last line | `test_a1_partial_run_delivers_the_warning` |
| E24 (FR-A1.4) | a `partial` run, then a run where that outlet reads | banner removed, `cleared:` block appended, no second block while it stood | `test_a1_warning_is_cleared_by_the_next_readable_run` |
| E25 (FR-A1.5) | the same outlet unreadable on three consecutive runs | `collect.alert` reason `robots_unreadable_3runs`, marker file, banner, exit 1 | `test_a1_three_unreadable_runs_raise_the_alert` |
| E26 (FR-A1.5) | unreadable twice, then readable | streak back to `0`, no alarm | `test_a1_streak_resets_when_the_file_reads` |
| E27 (FR-A1.6) | the origin answers 404 | outlet collected (allow-all), `robots_no_rules` recorded | `test_a1_4xx_means_no_rules` |
| E28 (FR-A1.6) | a stored hash, then a 403 | `sources.robots_hash` unchanged (never `absent`) | `test_a1_4xx_does_not_overwrite_the_stored_hash` |
| E29 (FR-A1.6) | a stored hash, then a 404 | the alert block and banner are written once | `test_a1_4xx_after_a_held_file_alerts` |
| E30 (FR-A1.7) | Formula's file reads back different | `refused`, "robots changed — ask George", new hash not written, exit 1 | `test_a1_readable_change_still_halts_formula` |
| E31 (FR-A1.7) | another outlet's file reads back different | new hash recorded, outlet collected, immediate alarm | `test_a1_readable_change_on_another_outlet_is_honoured_and_alarms` |
| E32 (FR-A1.8) | a `partial` run after two real failures | `consecutive_failures` unchanged, `last_success_at` unchanged | `test_a1_unreadable_is_not_a_failure` |
| E33 (FR-A1.2) | an unreadable outlet | no `record_source_run(robots_hash=…)` call for it | `test_a1_unreadable_writes_no_hash` |
| E34 (FR-A1.1) | a walk whose robots read fails twice | the walk stops before any request, reported as `robots_unreadable` | `test_a1_walk_gate_reports_unreadable` |
| E35 (FR-A1.1) | a source with no stored hash, file readable | hash recorded, `unchanged` (first contact, not a change) | `test_a1_first_read_records_the_hash` |

## A1.4 What this amendment does NOT do

- It does not change the politeness floor, the 800-request budget, any SPEC-022 threshold, or `parse_robots`'s
  matching rules. Only the *reading* of the file and the *recording* of what happened change.
- It does not retry more than once, and it does not retry a 4xx: three attempts against an origin that is failing is a
  crawl, and a 4xx is an answer, not a failure.
- It does not touch `sources.robots_hash` semantics: it is still the hash of the last body we read, and it is written
  only from a body.
- It does not re-run the 2026-12-11 Formula collection or re-read any outlet's page. No request is made by this
  amendment; bringing it to life is the implementation task.
- It does not decide whether a 403 should halt Formula rather than allow-all. George's ruling — 4xx follows RFC 9309 —
  is followed as given, with the alert that makes it visible.
- It does not fix the stale `G3 is pending` caveat printed by `src/gtaf/cli.py:3361`, reported beside D-062: that is a
  separate defect in a different command, and it stays open for George.

## A1.5 For George to confirm — three readings I had to choose

His four rulings do not say these, and each is a one-line change if he wants it otherwise:

1. **A 429/503 counts as `unreadable`, not as a 4xx.** A rate block is "come back later", and D-052 already treats a
   resting outlet as an expected state; allow-all on the strength of a 429 would be reading a refusal as permission.
   Under FR-A1.2 it therefore costs one retry and, if it persists, a skip recorded as `robots_unreadable`.
2. **A 4xx alerts only when a file was previously held.** "Record it and raise an alert, since all six outlets had a
   `robots.txt`" is read as: a file we had has stopped answering is news; a 404 on an outlet that never had one is
   ordinary first contact — recorded, not alerted. Otherwise every new outlet would put a banner on `STATUS.md` on its
   first day.
3. **"Alarm immediately" on a real change applies to every outlet, while the *halt* stays Formula's.** The other five
   still honour a changed file and re-record its hash — that is today's behaviour and FR-A1.7 keeps it — but the change
   is delivered as an alarm at once rather than discovered in a log week.

## A1.6 Where the change lands (the implementation plan, not a requirement)

Order: tests first (all of A1.3, watched failing for the right reason), then the domain classification, then the
fetcher, then the one gate, then the daily wiring, then the health delivery.

| File | Change |
|---|---|
| `src/gtaf/domain/web.py` | `RobotsRead` (body, status, failure class) and `classify_robots_read(...) -> RobotsOutcome` — pure, stdlib only: `unchanged` / `changed` / `no_rules` / `unreadable`, plus the rule that a failure never yields `ROBOTS_ABSENT_HASH`. |
| `src/gtaf/infrastructure/web_fetch.py` | `BrowserFetcher.robots_read(url)` returns the typed read; `robots_text()` / `robots()` keep their present contract for `allowed()` and delegate to it. A failed read is **not** cached per origin (today it is, as `None`, for the whole process). |
| `src/gtaf/application/robots_gate.py` (new) | read → one retry → classify → record, returning the outcome; the single entry point for `ingest_web.ingest_source`, `backfill._robots_gate` and the daily loop. |
| `src/gtaf/application/daily_web.py` | `OUTCOME_ROBOTS_UNREADABLE`, run outcome `partial`, `_classify`, `_run_outcome`, `daily_exit_code`. |
| `src/gtaf/application/collection_health.py` | `robots_unreadable_streak`, `robots_unreadable_since`, `REASON_ROBOTS_UNREADABLE = "robots_unreadable_3runs"`, the `COLLECTION WARNING` banner and its clearing, and the `ALERTS.md` block wording. |
| `src/gtaf/presentation/daily_summary.py`, `src/gtaf/cli.py` | the summary line for a skipped outlet and the exit-code pass-through; no new flag. |
| `tests/test_spec024_a1_robots_gate.py` | the seventeen tests of A1.3. |

`docs/steering/conventions.md`'s stable event set grows by `collect.robots_unreadable`, `ingest.robots_unreadable`,
`ingest.robots_no_rules` and `collect.robots_no_rules`; the dotted names are an API and are registered when the code
lands, not before.
