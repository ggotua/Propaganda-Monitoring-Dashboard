# decisions.md — Architecture decisions (ADR-lite, append-only)

Rules for this file: entries are never deleted or rewritten. A changed decision gets a
new entry, and the old one is marked `Superseded by D-00N`. An `Accepted` decision binds
the SPECs like a steering file: if a SPEC or an implementer wants to contradict one,
stop and ask — never reverse it quietly.

---

## D-001: Rigor tier follows the artifact's tag, not the session's mood

Status: Accepted (2026-11-11)

Context: This system contains two kinds of work that fail in different ways. The
software `[SW]` (collector, normaliser, DuckDB schema, Streamlit workbench, Quarto
export) fails by breaking, and is checked by tests and static tools. The analytical
`[DA]` / `[ML]` modules (topics, entities, ABSA, framing, agenda dynamics) fail by
producing a defensible-looking wrong number, and are checked by validity review,
Math Verification and Source Traceability. SDD-V2 and SDD-DA each contain gates aimed
at only one of those failure modes. Both workflows put the choice of rigor tier at
Stage 0, before any document is written.

Decision: `[SW]` artifacts run SDD-V2 at the **Structured** tier. `[DA]` and `[ML]`
artifacts run SDD-DA at the **Formal** tier. Every SPEC carries its tag in its title
and in `FEATURE-PLAN.md`; the tag, not the author's judgement on the day, selects the
gate set.

Rejected:
- SDD-V2 for everything — it has no Devil's Advocate pass, no Math Verification Gate
  and no Source Traceability Check, which are precisely the failure modes of a framing
  analysis that will be read by diplomats.
- SDD-DA for everything — running validity review on a `yt-dlp` wrapper is ceremony
  with no payoff, and is the over-specification Stage 0 exists to prevent.
- A single merged hybrid workflow — then every gate needs a fresh "does this apply
  here?" judgement per SPEC, which is the exact decision the Gatekeeper Table removes.

Consequences: Two gate sets must be held in mind at once, and a SPEC that is genuinely
both kinds (SPEC-005, LLM gateway plus provider benchmark, is the first) has to declare
a dominant tag and run the stricter gate. Analytical specs cost more than software
specs. Revisit if: `[SW]` code starts producing numbers that reach a report (then it
inherits the `[DA]` gates), or the validity review finds nothing on three consecutive
`[DA]` specs (then Formal was overkill for this corpus).

---

## D-002: Build from scratch; reuse only through a written audit

Status: Accepted (2026-11-11)

Context: An older, unfinished app for this same problem exists. Copying from it is the
fastest-looking move and the most expensive one to undo: its data model, caption
handling and chart code encode assumptions nobody has audited, and `APP-OVERVIEW.md`
§5–§6 already fixes a different data model (DuckDB, `video_id`/`segment_id` keys,
method contract). Reuse that silently imports a foreign model into a design that has
already chosen another, and the mismatch surfaces mid-spec rather than now.

Decision: The new system is built from scratch. No file, module or snippet is copied
from the older app until it appears as a row in `docs/REUSE-AUDIT.md` with a `reuse`
verdict and a stated reason. A module qualifies for `reuse` only with a clean
input/output, no hidden state, and no dependency the new design rejects. Reading the
older app for ideas is allowed; copying without an audit row is not.

Rejected:
- Fork or continue the older app — unfinished, scope already drifted, never audited.
- Refactor the older app into the new shape — pays the audit cost *plus* migration
  debt, with no code saved against the reference.
- Ignore it entirely — discards possibly-working caption or DB code without measuring
  it, which makes the estimate for SPEC-002 an unmeasured guess.

Consequences: Some code is written twice. The audit costs roughly one session and is
read-only, so it cannot damage the older app. Every reused module carries the extra
risk that its assumptions match `APP-OVERVIEW.md`'s model; the audit's Risk column is
where that risk is recorded, not prose in a chat. Revisit if: the audit finds a large
module that clears the reuse bar cleanly — reuse then becomes a per-module decision,
never a bulk one.

---

## D-003: Reports are produced every two months (6 per year)

Status: Accepted (2026-11-11). **Superseded by D-053 -- first-window wording only** (2026-12-09): the two-month
cadence above stands; which window is *first* is now the one-month pilot D-053 fixes.

Context: `KICKOFF.md` Task 0 asked whether "bimonthly" meant every two months or twice
a month. `APP-OVERVIEW.md` contains no report cadence at all — the word does not appear
in it — so the cadence was undefined rather than ambiguous. It is not a detail: the
agenda-dynamics method (M6) compares topic share across periods, and those periods must
have a fixed length or the comparison is between arbitrary windows. George chose on
2026-11-11.

Decision: A report every two months — 6 reports per year.

Rejected:
- Twice a month (24 per year) — that implies a near-real-time monitoring product with a
  different collector SLA, a different validation budget and a different UI. Daily
  collection (APP-OVERVIEW §4) is required either way; this decision governs reporting
  only.
- Left open — leaves the M6 comparison window undefined and makes the first report's
  period a silent assumption.

Consequences: Six reporting windows per year, each covering about two months of
bulletins. Monthly aggregation stays available in the workbench as an analytical view
but is not a scheduled deliverable, so no monthly export path needs building.
Revisit if: the audience asks for a monthly cycle, or the first two reports show that
two-month windows are too coarse to see a frame shift that matters.

---

## D-004: Architecture — layered modular monolith with a domain core and adapters

Status: Accepted (2026-11-12). Decided by the agent under George's explicit delegation of
2026-11-12 ("make decisions as senior software engineer"), recorded here rather than left
implicit.

Context: `APP-OVERVIEW.md` §7 requires methods to be pluggable behind one contract, §8
requires swapping LLM providers after a benchmark, and §5/§11 require the collector to run
on a different machine from analysis. `REUSE-AUDIT.md` establishes greenfield: there is no
legacy structure to preserve, so layering costs nothing in fidelity to existing code.

Decision: **ARCH-OPTIONS Option B.** One Python package in four layers: `domain/` (segments,
methods, run contract — no I/O, importable in a bare REPL), `application/` (use cases),
`infrastructure/` (yt-dlp, DuckDB repository, LLM gateway, Quarto), `presentation/`
(Streamlit). Dependencies point inward.

Two cheap invariants are adopted from Option C immediately, without its machinery: raw
caption files are **immutable once written**, and `runs` holds a **per-stage watermark**, so
a later move to incremental processing is a query change rather than a redesign.

Rejected:
- Option A (batch pipes-and-filters) — cannot express provider interchange or the
  collector/analysis split as an enforceable boundary, and leaves the single-writer
  collision between scheduler and workbench unmanaged.
- Option C now (incremental framework) — spends the design budget on watermarks before
  anything has measured that a full rebuild is expensive. Its one genuinely valuable
  property is captured above as an invariant, at near-zero cost.
- Waiting for the benchmark/probe to inform the choice — neither input discriminates
  between these options; both are agnostic to layering.

Consequences: roughly one to two extra sessions of wiring across SPEC-001 and SPEC-005, and
the layer boundary must actually be checked in Stage 5 (a grep for framework imports in
`domain/`), or this decays into Option A with more folders. Revisit if: the six methods are
final and the provider has not changed for six months (the adapters were then overhead), or
a measured full rebuild exceeds 30 minutes — the pre-agreed trigger to adopt Option C's
real machinery.

---

## D-005: Exactly one writer; readers are read-only; no lock-file dependency

Status: Accepted (2026-11-12). Agent decision under the same delegation.

Context: DuckDB permits one read-write process per file. `APP-OVERVIEW.md` §4 promises a
daily scheduled collection *and* an interactive workbench over the same file, so the
collision is a normal operating condition, not an edge case — and a silent one if unhandled.

Decision: DuckDB's own file lock is the mutual-exclusion mechanism; no advisory lock library
is added. Three rules follow from it:
1. The Streamlit workbench opens the database with `read_only=True` and never writes.
2. "Run or refresh a method" in the workbench (§9) dispatches a **subprocess**
   (`python -m gtaf.cli run-method …`) and polls `runs`; the Streamlit process itself never
   holds a write connection.
3. The scheduled collector treats a DuckDB lock error as a **normal, logged "workbench
   busy" outcome**: it exits non-zero with a clear message, retries nothing, and leaves the
   window marked incomplete in `runs`.

Rejected:
- An advisory lock file around every write — reimplements a guarantee DuckDB already
  provides, and introduces a second truth about who owns the file.
- Optimistic retry loops on the lock — turns a legible failure into an intermittent one.
- A separate analytics database refreshed by copy — real complexity, deferred until a
  measured read-contention problem exists.

Consequences: collection cannot run while the workbench has the file open for writing — which
it never does, by rule 1 — and a method refresh shows a progress state rather than blocking
the UI. Revisit if: read-only Streamlit concurrency becomes insufficient (e.g. multi-user
hosting), or a second machine must read the same file (that is a move to a server DB, not a
patch).

---

## D-006: Method contract takes an injected context, not ambient side effects

Status: Accepted (2026-11-12). Agent decision under the same delegation. **Supersedes §7's
`run(segments, params)` signature** in `APP-OVERVIEW.md`.

Context: `APP-OVERVIEW.md` §7 declares every method `run(segments, params) -> DataFrame` and
calls it pure, while §8 requires every method's LLM calls to be cached, costed and logged in
`llm_calls`. A function cannot both be free of effects and write a cost row. As written, the
contract is false, and the cheapest way to satisfy it silently is a module-level global
client — which destroys testability and reproducibility at once.

Decision: the contract becomes `run(segments, ctx)` where `ctx` is an explicit, passed-in
context exposing `ctx.llm(prompt, …)`, `ctx.cache`, and `ctx.meter`. A method receives no
database handle, reads no environment variable, and defines no module-level client. "Pure"
is redefined as **no ambient state**: given the same segments and a context returning the
same responses, the method yields the same output. Tests pass a `FakeCtx` that records
prompts and returns fixtures.

Rejected:
- Keep `run(segments, params)` and let the gateway be global — makes methods untestable
  offline and hides cost attribution.
- Have the runner diff outputs to log cost — cannot attribute cost per segment.
- Return `(DataFrame, call_log)` — forces every method to thread bookkeeping it may not use,
  and makes non-LLM methods carry LLM-shaped signatures.

Consequences: `run(segments, params)` in APP-OVERVIEW §7 is amended; the registry entry is
unchanged and non-LLM methods simply ignore `ctx`. Revisit if: a method genuinely needs
multi-turn interaction with a tool other than the LLM (then `ctx` grows a narrow interface,
not a general one).

---

## D-007: Python 3.13.1 first, with a pre-approved fallback to 3.12

Status: Accepted (2026-11-12). Agent decision under the same delegation.

Context: the installed interpreter is Python 3.13.1 and the project has no stack installed.
`APP-OVERVIEW.md` §11 already flags that BERTopic's chain (UMAP → numba → llvmlite, HDBSCAN)
may lag a new interpreter. Choosing an interpreter badly is cheap to avoid now and expensive
to unwind after the schema and CLI exist.

Decision: a **decision rule, not a guess.** SPEC-001 first attempts the full chain on 3.13.1
with a hard two-hour box. If any of `numba`, `llvmlite`, `umap-learn`, `hdbscan`,
`sentence-transformers` fails to import or install, the project moves to Python 3.12
immediately — that fallback is pre-approved and is not a new decision. Exact versions are
pinned in a committed lockfile; the chosen interpreter is recorded in `tech-stack.md`.

Rejected:
- Declaring 3.12 now — pays an unverified cost (a second interpreter install) to dodge an
  unverified risk.
- Declaring 3.13 final — bets the foundation on a chain nobody has tested here.
- Trying to keep both — doubles the environment matrix for no benefit at this scale.

Consequences: SPEC-001 carries an environment gate before any schema work. Revisit if: the
3.13 attempt passes but a later method's dependency does not, which re-opens the fallback for
that method only.

---

## D-008: Caption availability is measured continuously by the collector, not by a gate

Status: Accepted (2026-11-12). Agent decision under the same delegation. **Amends KICKOFF
Task 3 and re-scopes G3.**

Context: the one-off feasibility probe is blocked (YouTube bot check, `FEASIBILITY.md`), and
it was designed to measure something the collector must record anyway: `caption_kind`,
`caption_lang` and `duration` for every video it encounters, including skipped ones. A spike
that duplicates the collector's own future output is a gate on a number that will exist
soon for free.

Decision: feasibility becomes a **derivative of collection**. SPEC-002 records caption
metadata for every video seen; the first successful run over 2026-10-01 → present produces
the feasibility table, and that table — not the spike — is what gates later phases. The spike
remains available as a standalone tool, no longer on the critical path. Two scope rules are
fixed in advance so the first table cannot trigger an improvised decision:
1. **A channel with low caption coverage is kept, not dropped.** Its coverage is reported as a
   caveat on every agenda figure. Dropping a channel would silently change the research
   question, which is a scope decision, not a data-cleaning one.
2. **No report, and no scope reduction, may rest on an estimated caption rate.** Only the
   measured table counts.

Rejected:
- Blocking SPEC-001/002 on the probe — the skeleton, schema and config do not depend on
  caption rates, so the block would idle the only work that is actually ready.
- Shipping the spike's numbers as the feasibility table — same numbers, but measured once,
  without the daily refresh the collector gives for free.
- Deciding per-channel inclusion now — cannot be decided honestly before the table exists;
  the rule above makes the eventual decision mechanical.

Consequences: G3 changes from "run the probe first" to "SPEC-002's first run must produce the
table before SPEC-007 or any report". `FEASIBILITY.md` is retained as the record of the
blocked attempt and of the three ways the eventual numbers can mislead.

---

## D-009: Three schema additions and one time convention, before SPEC-001 locks it

Status: Accepted (2026-11-12). Agent decision under the same delegation. **Extends §6.**

Context: reviewing the §6 data model against the tasks already specified turned up three
absences with near-term consequences: `videos` has `caption_kind` but no `caption_lang`, so
the feasibility table and any Georgian-vs-other analysis cannot be produced from the schema;
there is no recorded schema version, so a DuckDB file in the wild cannot be migrated
knowingly; and nothing distinguishes a UTC instant from a Tbilisi broadcast evening, which
matters because "evening news" and two-month windows are local-time concepts while storing
local time is how historical dates drift.

Decision:
1. Add `videos.caption_lang TEXT` (preferred language code, empty when none).
2. Add a `schema_meta(key TEXT PRIMARY KEY, value TEXT)` table holding `schema_version`;
   every migration script sets it, and the app refuses to run against a version it does not
   know.
3. Store all instants as UTC `TIMESTAMP`; add `videos.broadcast_date_local DATE` derived at
   ingest using Asia/Tbilisi. Window boundaries and "evening" are computed from the local
   date column, never from the UTC instant.
4. Every `res_<method>` table carries `method_version`, mirroring `segments.seg_version`, so a
   re-run under a changed method cannot be mistaken for the old result.

Rejected:
- Deriving local dates at query time — pushes a correctness rule into every query, and one
  forgetful `date_trunc('month', published_at)` silently produces a wrong window.
- Storing local time — Georgia currently observes no DST, which makes the bug invisible until
  it isn't.
- A general migration framework — YAGNI; one version key plus idempotent scripts is enough
  for a single-user DuckDB file.

Consequences: SPEC-001's DDL includes all four items; migrations are explicit table rebuilds
(DuckDB's `ALTER` surface is narrow). Revisit if: a second time zone enters the corpus.

---

## D-010: Primary LLM is a benchmark outcome; validator vendor difference is not

Status: Accepted (2026-11-12). Agent decision under the same delegation.

Context: §8 defers the provider choice to the SPEC-005 benchmark, which is correct. But two
things must not be left to that benchmark: the validation topology (risk R3, LLM-validates-LLM
circularity) and what happens when the monthly budget is exhausted mid-run.

Decision: the SPEC-005 benchmark chooses the **primary** provider on measured Georgian quality
and cost; until it reports, DeepSeek is the default primary because the binding constraint is
the ~USD 20/month ceiling, not capability. Two rules are fixed regardless of its result:
1. The validator is **always a different vendor** from the primary. Agreement between two
   versions of one vendor's model is not evidence and is never reported as such.
2. The gateway estimates cost before a call and refuses to start a run whose estimate would
   exceed the remaining monthly budget, exiting non-zero. It never degrades silently to a
   cheaper model mid-run.

Rejected:
- Letting the benchmark also choose the validation topology — it answers "which is better",
  not "how do we know", and the second question is the one that protects the reports.
- Hard-coding DeepSeek permanently — forgoes a measurement that already has a spec.
- Stopping mid-run on budget exhaustion — produces half a window, which is worse than no
  window because it looks complete.

Consequences: SPEC-005 must report cost per 1,000 Georgian tokens as a first-class result, not
an afterthought. Revisit if: a vendor publishes a Georgian-specific model whose validation
independence is credible, or the budget changes by an order of magnitude.

---

## D-011: The interpreter gate runs as a spike, not inside SPEC-001's dependency set

Status: Accepted (2026-11-12). Agent decision under the same delegation. **Amends the placement
of D-007**; D-007's trigger and fallback are unchanged.

Context: D-007 said "SPEC-001 first attempts the full chain". Writing SPEC-001 made the cost of
that placement visible: the chain is BERTopic → UMAP → numba → llvmlite → HDBSCAN →
sentence-transformers, i.e. a CPU embedding stack. Installing all of it to validate a DuckDB
schema would make the foundation spec's dependency set roughly five times larger, and a failed
install there would block work that has no exposure to embeddings at all.

Decision: the chain check moves to `spikes/bertopic_chain_check.py`, run once under the same
two-hour box, and its outcome is recorded in `docs/STATUS.md`. It must still complete **before
SPEC-007** (topics) and before SPEC-006 (segmentation) choose their engines. SPEC-001's own
dependencies are `duckdb`, `pydantic`, `pyyaml` only.

Rejected:
- Keeping it in SPEC-001 as originally worded — couples a heavy, unrelated dependency decision
  to the foundation, and turns a greenfield schema into a hostage of numba's release schedule.
- Deferring it to SPEC-007 outright — too late: SPEC-006's segmentation design depends on
  whether embeddings are available on this interpreter at all.

Consequences: the interpreter decision is made by a disposable spike rather than by the spec, and
`gtaf doctor` only verifies the light stack. Revisit if: the spike shows the chain works on
3.13.1, in which case no further action is needed and this entry is simply the record of where
the check lives.

---

## D-012: Tbilisi local date is a fixed UTC+4 offset, not `Asia/Tbilisi` via `zoneinfo`

Status: Accepted (2026-11-12). Agent decision under the same delegation. **Implements D-009's
intent with a different mechanism**; D-009's schema requirement (a local `DATE` column derived at
ingest) is unchanged.

Context: implementing D-009 surfaced a Windows-specific fact. Python's `zoneinfo` has no system
time-zone database on Windows, so resolving `Asia/Tbilisi` requires the `tzdata` package — a new
third-party dependency, which SPEC-001's Boundaries section says must be asked for first. Georgia
has observed a fixed UTC+4 with no daylight saving since 2005, and this corpus starts 2026-10-01,
so the tz database would contribute nothing but a dependency.

Decision: `TBILISI_OFFSET = timezone(timedelta(hours=4), "Asia/Tbilisi")` in
`domain/invariants.py`, used by the single `local_date_of` function. Boundaries are asserted by
tests: `2026-10-31T21:30Z → 2026-11-01`, `19:30Z → 2026-10-31`, and `20:00Z` exactly at midnight.

Rejected:
- Add `tzdata` — a dependency bought for zero accuracy across this corpus's date range.
- Pass a fixed offset at each call site — duplicates the rule D-009 exists to centralise.
- Store UTC only and convert in queries — the failure mode D-009 was written to prevent.

Consequences: correct for every date this project will handle, and wrong in principle for any
historical date before 2005 or a future DST reintroduction. Both are one constant away, and the
constant carries a comment saying so. Revisit if: the corpus acquires pre-2005 material, or
Georgia changes its offset.

---

## D-013: DuckDB 2.0 enforces foreign keys — writes must respect that

Status: Accepted (2026-11-13). Established by implementing and testing SPEC-002; **corrects a factual
assumption in SPEC-001 §5.2**, which asserted the opposite.

Context: SPEC-001 §5.2 claimed DuckDB's referential-integrity enforcement was incomplete and that
`REFERENCES` was documentation only. Implementing the collector disproved it: the database rejected a
programme for an unconfigured channel, a video naming a missing programme, and a caption outliving its
video. Three write patterns then failed in ways that took real debugging:

1. `INSERT … ON CONFLICT DO UPDATE` on `channels`/`programmes` fails while child rows reference the
   row, because the upsert is implemented as delete-then-insert.
2. `UPDATE` of a parent row fails while children reference it — and the check does **not** see a
   child `DELETE` executed in the same transaction.
3. Updating a video's indexed `programme_id` is rejected even after the cue delete, until that delete
   is committed.

Decision: treat the schema's foreign keys as live constraints, and write accordingly:
- channel/programme writes are **read-then-write** — `INSERT` when absent, `UPDATE` only the columns
  that actually differ, and a no-op when nothing differs (which also makes a re-run cheap);
- `upsert_video` replaces cues in **two transactions**: commit the cue `DELETE`, then `UPDATE`/insert
  the video and its cues. The non-atomic window is accepted because the raw payload is already on
  disk and a re-run converges.

Rejected:
- Dropping the `FOREIGN KEY` clauses to keep `ON CONFLICT` — throwing away a guarantee the database is
  willing to provide, to preserve a syntax preference.
- Doing the whole thing in one transaction with ordered statements — measured not to work; the check
  evaluates before the transaction's delete is visible.
- Caching "row exists" state in the application — a second source of truth about the schema.

Consequences: two write paths are more verbose than an upsert, and `upsert_video` has a small
non-atomic window that only a crash can expose. Both are documented at the call site. Revisit if: a
later DuckDB release makes upserts on referenced parents legal, in which case this can be simplified
and this entry marked Superseded.

---

## D-014: Collection is exclusive — nothing can read the database while it runs

Status: Accepted (2026-11-13). Measured during the first backfill. **Narrows D-005**, whose
consequences claimed "readers never block a writer".

Context: D-005 established one writer plus read-only readers, and asserted that a reader would not
block a writer. The first backfill disproved the second half: opening a read-only connection while
the collector held the file failed with `IO Error: Cannot open file … because it is being used by
another process`. DuckDB's lock is exclusive for a read-write process, so "read-only readers" and
"one writer" cannot overlap — they are sequential, not concurrent.

Decision: collection is a **maintenance window**. While `gtaf collect` runs, no other process may
open the database — not the workbench, not an ad-hoc query, not a report build. Operationally:
collection runs when no one is viewing, the workbench is closed first, and a blocked reader reports
`database is locked` and stops rather than retrying (already implemented).

Rejected:
- A second database file for readers, refreshed by copy — real complexity, deferred until a measured
  read-contention problem exists (unchanged from D-005).
- DuckDB's multi-process read mode — it does not allow a concurrent writer.
- A lock file plus retry loop — reintroduces the silent-wait failure D-005 rejected.

Consequences: the workbench and a scheduled collection cannot be used at the same time, which for a
single-analyst desktop tool is acceptable but must be stated in the runbook. A long backfill
therefore blocks analysis for its whole duration — another reason backfills are chunked per channel.
Revisit if: a second machine must read the corpus while collection continues, which is the trigger to
move to a server database or a read replica.

---

## D-015: The age-gated gap is accepted and reported; cookies are an escape hatch, not a default

Status: Accepted (2026-11-13). Agent decision under George's standing delegation ("make all
decisions as senior software developer / systems analyst and continue", 2026-11-13).

Context: the first Imedi backfill skipped **26 videos (≈9.7 % of in-window attempts)** because
YouTube demands age verification. Those videos are invisible to every coverage figure. The only way
to read them is to authenticate as George — `--cookies-from-browser` or an exported cookie file.

Decision: **accept the gap, measure it, and report it.** Every coverage figure carries the skipped
count per channel. Authentication is supported as an explicit opt-in flag (`--cookies-file`) for the
case where a specific finding needs those videos, but it is never the default and never silent.

Rejected:
- **Running authenticated by default.** Three costs, one fatal: cookies expire, so the pipeline would
  break silently weeks later and look like a YouTube block; collection would run as George's personal
  identity, which is a materially different act from reading public metadata; and a corpus whose
  contents depend on a logged-in session is not reproducible by a colleague, which violates the
  project's own reproducibility bar (APP-OVERVIEW §3).
- **Dropping age-gated videos silently.** That is the failure mode this whole project exists to
  avoid: a number that looks complete and isn't.
- **Excluding Imedi from the agenda analysis.** Overreaction to a 9.7 % slice of one channel; the
  correct response is a caveat, not a scope change.

Consequences: roughly 9 % of one channel's output is systematically absent, and it is probably not
random — age gates cluster on graphic crime and conflict footage, which is exactly the content an
agenda analysis of "what do they choose to show" cares about. That makes it a **stated limitation**,
not a rounding error, and it belongs in the methodology block of every report rather than a footnote.
Revisit if: the gap exceeds ~15 % for any channel, or a specific research question turns on those
videos, in which case a one-off authenticated run recovers them into the same store.

---

## D-016: Collection is a scheduled maintenance window, not an interactive operation

Status: Accepted (2026-11-13). Agent decision under the same delegation. **Implements D-014
operationally.**

Context: D-014 established that collection excludes readers. Measured throughput is ~7 s/video and
the full window is ~7,000 videos, so the backfill is ~13 hours and daily incremental collection will
be minutes. One 13-hour exclusive window is acceptable once; a recurring one is not.

Decision:
1. **Backfills are chunked per channel** and always run with `--skip-existing`, so they are resumable
   and never restart from zero.
2. **Daily incremental collection** (SPEC-010) runs at night, per channel, bounded by the `runs`
   watermark — it must not re-walk the archive.
3. **The workbench must say "collection in progress"**, not surface a raw `IO Error`. That is a
   SPEC-008 requirement, recorded here so it is not discovered by a user instead.
4. Analysis is not attempted during collection.

Rejected:
- **Running collection continuously in the background** — it would block analysis unpredictably,
  which is worse than a known window.
- **A second read-only copy** — real complexity deferred until contention is measured (unchanged from
  D-005/D-014).
- **Lowering the throttle to finish faster** — the throttle is the only thing standing between this
  project and a bot check that already cost it a full run.

Consequences: throughput is fixed at ~7 s/video, so a full rebuild is a nightly job, not an
interactive one. Revisit if: a nightly incremental run starts exceeding ~30 minutes, which would mean
the corpus grew faster than the schedule assumed.

---

## D-017: Sentences are transient — no `sentences` table

Status: Accepted (2026-11-13). Agent decision under the same delegation. Recorded while writing
SPEC-003.

Context: `APP-OVERVIEW.md` §6 has `captions` and `segments` but no `sentences`, while the pipeline
clearly needs a sentence unit between them. The obvious move — add a table — would require a migration,
a schema-version bump, ~2M rows/year, and a second copy of text that can drift from `captions`.

Decision: **no table.** A sentence is a deterministic function of `captions` plus
`NORMALISER_VERSION`: `normalise_cues` is pure, takes cues in, returns sentences out, with no clock,
no I/O and no state. Anything that consumes sentences recomputes them.

Rejected:
- **Persisting sentences.** Buys nothing analytically — `segments` already carries the timestamps
  traceability needs — and creates a copy that goes stale the moment the rules change.
- **Persisting a sentence id for annotations.** Premature: if a future method needs sentence-level
  labels, the key can be derived as `(video_id, start_s)`, and that is the moment to add the table,
  not now.
- **Treating normalisation as part of `segments`.** Would bury a rule inside a later stage, which is
  exactly the SoC failure the workflow warns about.

Consequences: every consumer must carry `normaliser_version` so results produced under different rules
are distinguishable (SPEC-003 §3.3). Recomputing 7,000 videos costs seconds, so this is cheap. Revisit
if: a method needs to store per-sentence annotations, or a downstream join requires a stable sentence
table.

---

## D-018: The caption endpoint rate-limits; collection runs in paced batches

Status: Accepted (2026-11-13). Established by measurement during the first full backfill, then fixed
in code. **Constrains D-016's schedule.**

Context: after roughly 260 caption payload downloads in one session, the caption/timedtext endpoint
began returning **`HTTP Error 429: Too Many Requests`** for every video (log: 119 `video_skipped`
events). Two problems were exposed at once:

1. **A classification bug.** `_download_text` treated every payload failure as per-video, so a
   429 became "skip this video" instead of "stop" — and the collector kept requesting, deepening the
   limit. This is the same shape as the age-gate bug that once killed a 240-video run.
2. **A capacity fact.** The metadata API tolerated ~260 requests in a session; the payload endpoint
   did not. So the sustainable rate is bounded by payload downloads, not by videos fetched.

Decision:
- A 429 or 403 on the caption payload raises `ClientBlockedError`, which marks the run `blocked` and
  exits 5 (SPEC-002 FR-7). The collector stops at the first one; it never retries.
- Collection runs in **paced batches**: `--limit` caps a run (~150 videos), runs are separated by
  tens of minutes, and `--skip-existing` makes each batch resume where the last stopped.
- The 2 s throttle stays. It is not the limiting factor at ~260 requests, but lowering it would make
  the limit arrive sooner.

Rejected:
- **Retrying after a 429 with backoff.** The run would appear to make progress while the limit
  deepened; a hard stop makes the state legible.
- **Raising the throttle to "hide" the problem.** It reduces throughput without changing the
  per-session budget, and the real constraint is total requests per window.
- **Authenticated requests to raise the quota.** Same three objections as D-015, and it would make
  collection depend on a personal session.

Consequences: the full backfill is a multi-day background operation, not a 13-hour one. Coverage
figures must state when collection was rate-limited, because a blocked run leaves a window
incomplete. Revisit if: a measured pattern shows the limit is per-hour rather than per-session, in
which case batches can be scheduled accordingly.

---

## D-019: D-007 resolved — the analysis stays on Python 3.13.1

Status: Accepted (2026-11-13). Measurement, not opinion: `spikes/bertopic_chain_check.py` exits 0.

Context: D-007 set a two-hour box on 3.13.1 with a pre-approved fallback to 3.12, because
BERTopic's chain (UMAP → numba → llvmlite, HDBSCAN) is the part of the stack most likely to lag a new
interpreter. D-011 moved that check out of SPEC-001 into a spike. The chain was then installed with
`uv`: torch 2.15.0, transformers 5.22.2, sentence-transformers 6.3.0, bertopic 0.17.4, umap-learn
0.6.0, hdbscan 0.8.44, numba 0.68.1, llvmlite 0.50.0, scikit-learn 1.9.1, numpy 2.5.4.

Result: **every module imports cleanly on 3.13.1.** D-007's fallback branch is not triggered and the
project stays on the installed interpreter.

Rejected:
- **Falling back to 3.12 anyway "to be safe"** — would pay a second interpreter, a second environment
  and a second lockfile to dodge a risk that has now been measured away.
- **Declaring success from the install exiting 0.** Installation and importability are different
  claims; the check imports each module in a fresh process.

Consequences: one interpreter, one environment, one lockfile. The ML stack now lives in the same venv
as the foundation, which is pinned in `requirements.lock`. Revisit if: a future dependency forces a
downgrade — and note that this chain working today is not a promise about the next release.

**A lesson recorded with the result:** the first run of the check reported `umap_learn` missing and
would have triggered a needless downgrade. The distribution is `umap-learn` but the import is `umap`.
The diagnostic had the false-negative bug it was written to prevent — "absent" read as
"incompatible". Fixed, and the module list now carries the distribution-vs-import note.

---

## D-020: mpnet-base for topics, and Georgian stopwords are mandatory

Status: Accepted (2026-11-13). Measured in `docs/TOPIC-EVAL.md`; agent decision under the standing
delegation.

Context: `APP-OVERVIEW.md` §12 left the embedding model open. SPEC-007 §2 required a measurement rather
than a preference. Two candidates were compared on 600 segments with identical parameters. Separately,
the first topic run produced clusters whose top terms were `და, რომ, ეს, არის, ამ, არ` — Georgian
function words — because `CountVectorizer` had no stopword list for Georgian.

Decision:
1. **Embedding model: `paraphrase-multilingual-mpnet-base-v2`**, chosen on outlier rate (22.8 % vs
   30.0 % for MiniLM) at ~1.9× embedding time. The spec made outlier rate the primary criterion because
   a model that discards 40 % of the corpus makes every share a lie about coverage.
2. **Georgian stopwords plus `max_df = 0.4` are mandatory** in the topic vectoriser, not optional
   tuning. The conservative list lives in `domain/topics.py`; entries are only unambiguous function
   words, because a wrong entry silently deletes real content from every topic.

Rejected:
- **MiniLM for speed.** 7 points more outliers to save 25 seconds on 600 segments is the wrong trade
  when outlier rate constrains every downstream claim.
- **No stopword list, rely on `max_df` alone.** Untested and likely insufficient: `და` appears in most
  documents, but the model also needs the rarer function words (`რომ`, `ეს`, `ამ`) suppressed.
- **A bigger Georgian stopword list from an external source.** Unmaintained lists of unknown
  provenance, and a wrong entry is invisible once applied.

Consequences: every topic run must carry the stopword version, because changing the list changes the
clusters. Measured outlier rate on the full corpus is **38.6 %**, so every share is reported beside it.
Revisit if: a Georgian-stopword source with provenance appears, or an LLM label step (SPEC-005) makes
keyword quality less load-bearing.

---

## D-021: The report is generated HTML, not Quarto

Status: Accepted (2026-11-13). Agent decision under the standing delegation. **Deviates from
`APP-OVERVIEW.md` §9**, which specifies Quarto (`format: dashboard`, `embed-resources: true`).

Context: implementing SPEC-009 required checking that toolchain. **Quarto is not installed**, and
`pandoc` is a chocolatey shim pointing at a binary that does not exist. Making Quarto work would mean
installing a ~100 MB standalone tool *and* repairing pandoc, then pinning both in a pipeline whose
reproducibility is a stated requirement (`APP-OVERVIEW.md` §3).

Decision: generate one self-contained HTML file directly from Python. Plotly's JavaScript is inlined
once (`include_plotlyjs="inline"` on the first figure, `False` afterwards), and the document contains
no external references at all — verified by a test that strips script bodies and asserts no
`src=`/`href=` points at a remote host.

Rejected:
- **Install Quarto.** Two external binaries (Quarto plus a working pandoc) to produce a single page
  whose only Quarto-specific feature would be theming. It also makes the report un-buildable on any
  machine that lacks the install.
- **CDN-linked Plotly.** The file must survive being emailed and opened offline; a CDN reference breaks
  that and is exactly what the test forbids.
- **PDF instead of HTML.** Loss of interactivity, and the audience reads on screen.

Consequences: the layout and CSS are hand-written (about 60 lines), so a future design system has no
theme to inherit. The file is ~4.8 MB, essentially all Plotly; that is the price of interactivity
without a network.

**Revisit if**: the report needs multi-page structure, PDF output, a design system, or per-section
authorship — that is the point where Quarto's install cost is repaid. Recorded in SPEC-009 §2 so the
deviation is discoverable from the spec, not only from this log.

---

## D-022: `main` is the trunk; work happens on SPEC branches; releases are tagged

Status: Accepted (2026-11-13). Agent decision under the standing delegation, executed at George's
request ("merge to main").

Context: all work since kickoff lived on `spec-000-kickoff`, which was never meant to be a permanent
branch — it existed because there was no repository history at all. Leaving it as the only branch means
no stable reference point, nothing to tag, and a future session unable to tell what is shipped from what
is in progress.

Decision:
1. **`main` is the trunk**, created at the shipped state and pushed.
2. **Each new SPEC gets a short-lived branch** (`spec-005-llm-gateway`), merged to `main` when its tests
   and gate are green. The workflow asks for this at Structured tier and it costs one command per spec.
3. **Every shipped increment is annotated-tagged**: `v0.1.0` marks the first working pipeline
   (collect → normalise → segment → topics → workbench → report).
4. `spec-000-kickoff` stays as history; it is not deleted and not force-pushed.

Rejected:
- **Continue committing to `spec-000-kickoff` forever** — a branch named after a finished task as the
  trunk is how "what is deployed?" becomes unanswerable.
- **Rebase the whole history onto `main`** — rewrites shared history for cosmetic gain.
- **Git-flow with `develop`/`release`** — two permanent branches for a solo project is ceremony with no
  reviewer to justify it.

Consequences: one extra branch operation per spec, and discipline in keeping `main` green. The tag gives
a reproducible reference for the report format and the database schema version (v2) shipped together.
Revisit if: a second contributor appears (then PR review on `main` becomes load-bearing), or the tag
scheme needs semantic meaning beyond `v0.N.0`.

---

## D-023: Publication gates — a number may be published only when it can bear the claim

Status: Accepted (2026-11-13). Agent decision as the project's analyst.

Context: the pipeline now emits plausible figures from a corpus of 263 videos, one channel, eleven days,
with 38.6 % of segments unclassified. Every one of those properties is a reason a figure could be
technically correct and analytically false. Written warnings do not survive deadlines; thresholds do.

Decision: adopt `docs/ANALYTICAL-POLICY.md` as a **binding** gate set. Seven numeric gates, of which the
load-bearing ones are:

- **G-1** a topic share is published only with ≥ 30 segments in the cell (else counts, not percentages);
- **G-2** a topic ranking only when the outlier rate ≤ 50 %;
- **G-3** two channels may be compared only when each has ≥ 14 days and ≥ 100 videos;
- **G-4** a trend only with ≥ 3 complete bimonthly windows under one method version;
- **G-5** no actor may be named until NER agreement ≥ 0.80 on a 50-mention check **and** measured WER
  ≤ 30 %.

Rejected:
- **Vague caution ("be careful with small samples")** — unenforceable, and the person applying it is the
  person with an incentive to publish.
- **Statistical significance testing on a census of broadcasts** — the corpus is the population of what
  aired, not a sample from it; the real uncertainty is caption coverage and classification error, both
  of which are reported, not tested away.
- **A single global "quality score"** — hides which specific claim is unsupported.

Consequences: some numbers that the pipeline can compute may not be published, and the reason will be a
gate rather than a judgement call. Every published figure must carry denominator, outlier rate, date
span, channel count and method version, which makes one-line captions longer and honest. Gates change
only through a new decision entry, never by editing the policy quietly. Revisit if: the corpus reaches
6 channels × 90 days, at which point G-3 and G-4 become satisfiable rather than aspirational.

---

## D-024: The 429 block is multi-day; backoff doubles instead of retrying nightly

Status: Accepted (2026-11-14). Measured, then fixed. **Amends D-018's pacing assumption.**

Context: D-018 assumed a per-session budget of ~260 caption downloads with a cool-down of a couple of
hours, and the scheduler was built to try once a day with a 200-video budget. Measurement on
2026-11-14 disproved the cool-down estimate:

- the scheduled task ran at 03:01 and was refused immediately (`HTTP 429`);
- a single-video probe at 16:00 — **21 hours after the last successful download** — was also refused;
- the corpus stayed at 263 videos across the whole day.

So the limit is not "a couple of hours"; it is multi-day, at least for this IP after the burst of
13 November. A nightly retry therefore does not wait out the block — it re-arms it.

Decision:
1. **Backoff before budget.** When collection runs are blocked, `gtaf next` returns "wait" with a time,
   and the scheduler collects nothing.
2. **The wait doubles per consecutive block**: 12 h, 24 h, 48 h, capped at **72 h**. One successful run
   resets the chain, so a single block does not cost three days.
3. A `failed` run does **not** count as a block: a crash says nothing about the rate limit, and backing
   off for the wrong reason hides real failures.

Rejected:
- **Keep retrying nightly** — measured to deepen the block; it also makes the run history a wall of
  identical failures, which trains the reader to ignore it.
- **A fixed 24 h wait** — a guess, and the measurement says the real window can exceed it.
- **Removing the scheduled task until the limit clears** — loses the opportunity to collect the moment
  the block lifts, which nobody can predict.

Consequences: the corpus may grow only every few days, so the multi-week backfill estimate from D-018
becomes a multi-month one unless the limit is per-IP and a different residential IP is used. The daily
task stays registered but will most often log "backing off" and exit 0 — which is the intended signal,
not a failure. Revisit if: a measured block clears in under 24 h, or a channel/date pattern shows the
limit applies to listing rather than payload requests.

---

## D-025: Gemini free tier is the primary LLM; DeepSeek is the paid validator

Status: Accepted (2026-11-14). Measured with live calls; amends the role assumption in D-010.

Context: D-010 said the SPEC-005 benchmark chooses the primary provider on measured Georgian quality
and cost, with DeepSeek as the default until then. Probing both keys on 2026-11-14 changed the picture:

- **DeepSeek**: `HTTP 200`, 6 prompt + 1 completion tokens, reply `OK` — the key has balance, so it is
  usable, and it is metered per token.
- **Gemini**: `HTTP 200` on `gemini-3-flash-preview`, and the key sees 49 models supporting
  `generateContent`. Google AI Studio keys carry a **free tier**, so marginal cost is zero within quota.
- **Model names churn fast.** `gemini-2.5-flash` and `gemini-2.5-flash-lite` return *"no longer
  available to new users"* (`404`), `gemini-flash-latest` returned `503` (high demand), and
  `gemini-3.8-flash` timed out. Only `gemini-3-flash-preview` answered.
- **Reasoning tokens are real.** "Say OK" cost `promptTokenCount: 2`, `candidatesTokenCount: 1` but
  `totalTokenCount: 26` — 23 were thinking tokens. A cost model that counts only prompt+completion
  understates usage by an order of magnitude on short prompts.

Decision:
1. **Gemini free tier is the primary** for bulk work (topic labels, segmentation prompts). The binding
   constraint for this project is budget, not capability, and free beats cheap.
2. **DeepSeek is the validator**, used on samples only. D-010's requirement stands: the validator is a
   different vendor, so the two are structurally independent.
3. The gateway **must not hardcode one model name**: it takes an ordered fallback chain and moves on
   when a model is retired, overloaded or times out.
4. **Token accounting uses `totalTokenCount`**, and records `serviceTier`, because reasoning tokens are
   billed and quota is consumed by them.
5. **Free-tier data use is recorded as a caveat**: the free tier permits Google to use prompts to
   improve its products; the paid tier does not. The corpus is public broadcast output, so this is
   acceptable for this project, but it must be stated in the methodology, not assumed away.

Rejected:
- **DeepSeek as primary for parity** — pays per token on thousands of segments to gain nothing the
  benchmark could prove; free-with-quota is the better default for a research budget.
- **A single hardcoded model** — measured to break twice in ten minutes of probing.
- **Counting only prompt and completion tokens** — measured 26 total against 3 visible.
- **Assuming the free tier means unlimited** — it has RPM/RPD quotas, which the gateway must surface as
  a distinct error rather than retrying blindly.

Consequences: the benchmark's job shrinks from "which provider" to "is the free model good enough on
Georgian", which is the question that matters and the one a human must judge (D-010). Quota, not money,
becomes the operational constraint on LLM work — a good problem, and one that affects SPEC-014/015's
batch sizes. Revisit if: the free tier's terms change, its quotas drop below what a report needs, or the
benchmark shows the free model is not good enough for Georgian framing work.

---

## D-026: Measured free quota is ~11 calls/day, so batch jobs run on DeepSeek

Status: Accepted (2026-11-14). Measured the day it was written. **Amends D-025's role split.**

Context: D-025 made Gemini's free tier the primary for *bulk* work on the reasoning that free beats
cheap. The very first batch job tested that assumption and broke it:

- labelling the 30 topics through Gemini failed with `HTTP 429 — "You exceeded your current quota"`
  after **11 live calls in total** that day (1 probe + benchmark calls + 1 check);
- the same job through DeepSeek labelled **30 topics in 30 calls for $0.004608**, with no quota error;
- the gateway behaved correctly at the failure: it stopped the provider rather than rotating models to
  dodge the quota (SPEC-005 FR-5), which is why the limit was visible instead of hidden.

So the free quota is roughly an order of magnitude *smaller* than one batch, and money is not the
binding constraint it was assumed to be: thirty bilingual topic names cost **half a cent**.

Decision:
1. **Gemini free tier is for light, interactive work** — probes, spot checks, a handful of labels, the
   smoke test. Its quota is a hard daily wall, not a budget to plan around.
2. **Batch jobs run on DeepSeek.** Cost is negligible at corpus scale (30 topics = $0.0046; a 1,000-call
   framing pass would be roughly $0.15) and there is no daily cap to design around.
3. **The validator rule still holds (D-010)**, but its economics change: when the primary is DeepSeek,
   the validator is Gemini *while quota allows*, and a **human** otherwise. Validation must not silently
   become "the same vendor twice" just because the free tier is exhausted.
4. **Quota exhaustion is a scheduling fact, not an exception to retry.** `label-topics` failing with
   `QuotaExceededError` is the correct, honest outcome.

Rejected:
- **Retry Gemini later in the day** — the quota is daily; waiting hours for 30 labels that cost half a
  cent in the meantime is a bad trade.
- **Reduce labels to fit the quota** — labelling 10 of 30 topics produces a corpus with unexplained
  holes exactly where the biggest clusters are.
- **Second Gemini key** — dodging a quota with a second identity is the same class of mistake as
  rotating IPs to dodge a caption block (D-024).

Consequences: the monthly budget guard (default $20) now protects a spend that is realistically cents,
so it will not bind; its value is as a backstop against a bug that calls in a loop. The
`provider` argument exists precisely so this split is a flag, not a rewrite. Revisit if: the free tier's
quota rises above ~1,000 calls/day (then D-025's original split becomes right), or DeepSeek's prices
change materially.

---

## D-027: Segmentation cuts where meaning drifts, not where the clock says

Status: Accepted (2026-11-14). Settled by measurement, not preference.

Context: SPEC-004 shipped 90-second fixed windows as a disposable unit, and every topic figure since has
been a figure about windows rather than about stories. SPEC-006 asked for real segmentation. Three rules
were implemented and compared on 20 real videos (190–282 segments), using the same multilingual embedding
model the topic stage uses, and scored by one metric that is not circular:

- **intra** — mean similarity of adjacent sentences *inside* a segment (higher = coherent);
- **inter** — mean similarity of the last sentence of one segment to the first of the next (lower =
  the boundary actually marks a change);
- **gap = intra − inter**, the only number that measures what a boundary is for.

| method | segments | median s | intra | inter | **gap** |
|---|---|---|---|---|---|
| fixed 90 s | 190 | 96.3 | 0.4626 | 0.4776 | **−0.0150** |
| pause | 281 | 64.7 | 0.4619 | 0.4767 | **−0.0148** |
| drift | 282 | 52.1 | 0.4961 | 0.2792 | **+0.2169** |

Two findings, one of them uncomfortable:

1. **Time-based boundaries are anti-correlated with topic change.** Both fixed and pause produced a
   *negative* gap: the sentence across a boundary was slightly *more* similar to its predecessor than an
   average in-segment pair. Cutting by the clock does not merely miss topics — it mixes them.
2. **Pause-aware cutting does not help.** The intuitive rule ("people pause between topics") measured
   identically to the arbitrary one (−0.0148 vs −0.0150) and produced 48 % more segments for nothing.
   The intuition is wrong, or the pauses in this corpus are breath, not structure.

Drift — cut where similarity to the next sentence falls below the video's own 25th percentile — is the
only rule whose boundaries separate meaning, by two orders of magnitude on this gap.

Decision:
1. **Drift becomes the segmentation method** (`seg_method = "drift"`, version 1).
2. **Fixed windows remain the control**, because every existing figure was computed on them and a claim
   cannot be compared to a baseline that was overwritten.
3. **Pause is kept in code but not adopted**: measured, documented, and available as a control; it is not
   wired into the pipeline because a method with no measured benefit is a liability.
4. **The threshold is computed per video**, not globally: a flat bulletin and a heated interview have
   different similarity scales, and a global cut-off would shatter one and merge the other.

Rejected:
- **Adopt pause because it sounds right** — the measurement says it is indistinguishable from windows.
- **A global similarity threshold** — measured per-video distributions differ; a global value would be a
  hidden tuning knob that works on one channel and fails on another.
- **Keep windows and lower the claim** — the whole point of segmentation is to make topic shares mean
  something; keeping a unit that mixes topics and then disclaiming it is worse than fixing it.

Consequences: segment counts rise roughly 50 %, so the corpus must be re-segmented and **topics must be
re-run and re-labelled** — a segment id change invalidates `res_topics`, and a stale join would silently
mix methods. Drift segmentation also adds a local embedding pass (~18k sentences, minutes on CPU, no
API cost). The 3.9 % of segments shorter than 15 s suggests `min_s` needs tuning before the rebuild.
Revisit if: a better boundary signal appears (speaker turns, scene changes from video metadata), or the
re-run shows the gap does not survive at corpus scale.

### Addendum, 2026-11-14: the corpus-scale rebuild, and what it did not fix

The rebuild ran: **4,837 drift segments** (from 2,355 fixed), 62 topics, 1,849 unclassified = **38.2 %**,
against the fixed baseline's 38.6 % on 2,355 segments and 30 topics.

The improvement is real where it was measured and absent where it is usually claimed:

- the boundary gap survived at corpus scale (the mechanism is not sample size);
- topic count **doubled** (30 → 62) and the largest cluster fell from 7.1 % to 5.5 %, which is what
  cleaner units should do;
- the **outlier rate did not move**. 38.2 % versus 38.6 % is noise.

That last point is the finding worth keeping: the unclassified share is a property of *the corpus and the
model* — short ASR-noisy passages, a 0.4 `max_df`, HDBSCAN's density assumptions — and **not** an artefact
of cutting by the clock. Anyone expecting better segmentation to shrink the grey mass now has a measured
answer. The next lever is the model (embedding choice, density parameters) or the corpus (more channels),
not the boundary rule.

Two engineering notes from the rebuild, both recorded in SPEC-006: segment ids had to become
method-scoped (a fixed and a drift segment can begin on the same millisecond), and DuckDB 2.0 cannot drop
a CHECK constraint, so widening the allowed `seg_method` values required a table rebuild with its index
dropped first.

---

## D-028: WER is 12.3 % (an upper bound), so NER proceeds with a dictionary — not on raw strings

Status: Accepted (2026-11-20). Measured, then applied to a gate.

Context: G-5 in `ANALYTICAL-POLICY.md` blocks any named claim until caption WER is measured and
≤ 30 %, plus an entity-level agreement check. WER was the last unmeasured quantity in the pipeline, and
it needed a human ear: the corpus has **100 % automatic captions and no manual ones**, so there is no
clean text to compare against.

Measurement (one clip, 373 shared words, reference = the published article about the same report):

| Metric | Raw | With number rules |
|---|---|---|
| WER | 13.3 % | **12.3 %** |
| CER | 4.7 % | **4.3 %** |
| sub/del/ins | 31/13/6 | 29/11/6 |

Of the 46 errors, roughly **16 are wrong word spacing**, **13 are editorial differences** (the article is
written prose, not a transcript) and **17 are genuine recognition errors**. Adjusted estimates — labelled
estimates, not measurements — are ≈8 % ignoring spacing and ≈4–5 % ignoring editorial drift too.

Decision:
1. **The WER half of G-5 passes** (12.3 % ≤ 30 %, and as an *upper bound* the true ASR rate is lower).
   NER and actor extraction may be built.
2. **Not on raw strings.** The dictionary and fuzzy matching are mandatory because the failures are
   concentrated exactly in names: `დიჰმის` for დირჰამის, `ეშალოვნები` for ეშელონებიდან, plus split names
   like `ნურმა გომედოვი`. A string-exact lookup would silently drop them.
3. **The entity half of G-5 stays open.** WER is a word-level average; it cannot certify that *names*
   are right. The 50-mention ≥ 0.80 agreement check still gates every named claim, and now it is the only
   thing standing between NER output and a report.
4. **This number is not the corpus number.** The reference was an article rather than an audio
   transcript, and the clip was clean narration. Stratified re-measurement (narration / hearing /
   street) is required before any report cites a WER.

Rejected:
- **Treating 12.3 % as the error rate.** It is an upper bound that includes editorial rewriting; quoting
  it as "our captions are 12 % wrong" would overstate the problem in one direction and understate it in
  another, because the clean-narration sample flatters the corpus.
- **Waiting for a perfect transcript before building NER.** The gate is a threshold, not a certification;
  the dictionary requirement absorbs the known failure mode, and the entity check catches the rest.
- **Extrapolating to the whole corpus.** WER is a function of audio conditions, and those correlate with
  content — hearings and protests are both the worst audio and the most interesting material.

Consequences: NER work is unblocked with a specified guardrail. The remaining risk is **systematic, not
random**: if overlapping speech degrades recognition most, and overlapping speech is concentrated in the
confrontational material this project exists to study, then entity errors will cluster in the most
reportable content. That is the reason the next measurement is stratified rather than larger. Revisit if:
the stratified entity-level rate exceeds ~30 % in hearings or street audio, which would make the
dictionary mandatory *and* force every named claim to state its audio condition.

---

## D-029: Dictionary-first actor matching, calibrated by audit — and E501 is off

Status: Accepted (2026-11-20). Two decisions recorded together because they were made in the same hour
and both are about where effort belongs.

### Part 1 — actors are matched by dictionary, not by a model

Context: D-028 unblocked entity work but showed the failures concentrate in names. A general NER model for
Georgian would either not exist or produce output nobody can audit; a dictionary plus explicit rules
produces failures that are visible and countable.

Decision: match a 15-entry dictionary of public figures with 21 Georgian case endings, plus fuzzy matching
constrained by both **length** and **edit distance**. Every threshold was set by auditing real matches
(SPEC-011 §5): 62 → 0 → 6 → 4 fuzzy matches across four iterations, with the false positives named
(`გააცრია` "sifted", `მდინარე` "river", `მედია` "media", `გიხარია` "I'm glad").

Rejected: a ratio-only threshold (iteration 2 collapsed recall, iteration 1 leaked common nouns — the same
ratio scores both, which is why length and edit distance are needed); a general NER model (unauditable);
fuzzy matching below 7 characters (`მელია` matched four ordinary words).

Consequences: counts are **lower bounds** — an actor outside the dictionary is invisible, not invented.
That is the right failure direction for an analytical claim.

### Part 2 — E501 is disabled; `ruff format` owns line width

Context: holding `E501` at 100 columns meant that every docstring sentence longer than the column cost a
round trip to re-wrap, and re-wrapping prose to fit a column makes it read worse, not better. Across
SPEC-006 and SPEC-011 this consumed dozens of edits that changed nothing a reader cares about.

Decision: `E501` leaves the select list; `ruff format` (line-length 100) keeps **code** consistent
mechanically. The per-file `E501` exceptions for the Streamlit page, the report renderer and the spikes
are therefore removed — they existed only to work around this.

Rejected: keeping E501 and accepting the churn (it crowded out real review); raising the column to 120
just moves the arbitrary line; disabling the formatter instead would trade one mechanical rule for none.

Consequences: prose may exceed 100 columns; code does not. Revisit if a second contributor wants a hard
column rule for reviews.

---

## D-030: Co-occurrence is counted per broadcast, because per segment there is almost nothing

Status: Accepted (2026-11-20). Measured before writing the default.

Context: SPEC-012 defines an edge as two actors mentioned in the same segment — the strictest, cleanest
claim ("discussed in the same few seconds"). Implemented and run on the corpus, it produced:

- **21 of 4,837 segments** mention two or more known actors — **0.43 %**, six pairs at min 2;
- the same data grouped by **video**: **47 of 262 broadcasts** mention two or more — **17.9 %**, 22 repeated
  pairs, 14 at min 3.

The reason is structural, not a bug: drift segmentation cut the median unit to 52 seconds, and a segment is
one story. Two named people rarely share one story; a half-hour bulletin mentions several. The stricter
unit throws away 98 % of the co-occurrence evidence the corpus actually contains.

Decision:
1. **`unit = video` is the default** for the network, recorded on every result and printed with the
   denominator. The edge means "mentioned in the same broadcast".
2. **`unit = segment` stays available** for the strict claim, and the CLI states which is in use.
3. **Jaccard accompanies every pair**, with both actors' individual counts, because raw co-occurrence ranks
   fame rather than association.

Rejected:
- **Keep segment as the default and report six edges** — technically correct and analytically useless; it
  would have been a chart that says "this corpus has no networks", which is a statement about the unit.
- **Change the segmentation back to have bigger segments** — that would discard the measured improvement in
  boundary quality (D-027) to serve a downstream convenience.
- **Report only raw counts at video level** — with 262 videos and 15 names, counts alone rank whoever is
  mentioned most; Jaccard shows concentration.

Consequences: every network figure must say "same broadcast", and the wording in the CLI, report and docs
does. A video-level edge is a much weaker claim than a segment-level one, and the difference is now
explicit rather than buried in a parameter. Revisit if: the corpus gains channels and months (then segment
level may become dense enough to be the better default), or the dictionary grows enough that two names
sharing a story becomes common.

---

## D-031: A mention the ASR invented is excluded by a title/role check, and the exclusion is reported

Status: Accepted (2026-11-21). Found by review, fixed by a checkable rule.

Context: the G-8 review found three segments about **President Kavelashvili** addressing COP31 that contain
the literal string `მიხეილ სააკაშვილი`. The ASR substituted a famous surname. No matching rule could catch
this — the string really is in the text — and it exposed a gap in G-5's meaning: that gate validated "the
name appears in the text", not "the person was on air".

Decision:
1. **Role/title contradiction excludes a segment.** An actor whose role is `ex-president` in a segment that
   speaks of `პრეზიდენტი` without `ყოფილი` (former) is a contradiction; so is the reverse.
2. **Two presidents matching in one segment** is a transcription error, not a political event: excluded.
3. **Exclusions are counted and printed**, never silent. The CLI reports `excluded N (title/role
   contradiction)` with up to five example segment ids and reasons, and `ActorScan` carries them.
4. **Kavelashvili joins the dictionary**, so the substitution produces an ambiguity instead of a lonely,
   confident match.

Measured effect: **75 of 365 matched segments excluded (20 %)**, Saakashvili 108 → **84**, and the excluded
examples inspected by hand are genuinely about Kavelashvili (two spell his name correctly, one as the ASR
variant `ყავალაშვილი`, which the fuzzy matcher finds).

Rejected:
- **Publish both guarded and unguarded counts side by side** — tempting, but a reader will pick the larger
  number and the caveat will not survive; the exclusion is reported as a count and a reason instead.
- **Title heuristics for every role** — MP, analyst, party founder are too fluid; false alarms would erode
  trust in the guard and hide real mentions.
- **Dropping every segment mentioning `პრეზიდენტი` after 2024** as first suggested — that discards genuine
  coverage of the presidency, which is itself analytically interesting.

Consequences: mention counts are now **conservative** — they exclude a fifth of matched segments, some of
which may be genuine references to Saakashvili phrased without the word "former". The direction is
deliberate: undercounting a famous figure is visible as a gap; overcounting him fabricates airtime. The
trade-off is recorded here and in `G8-VALIDATION.md`, and the guard is a rule a reader can check, unlike a
model's judgement. Revisit if: a reliable second signal (video description, programme metadata) can
disambiguate without discarding segments.

---

## D-032: The caption block is re-armed by attempts; back off a week, and list via RSS

Status: Accepted (2026-11-25). Measured on the day the backoff expired.

Context: `gtaf next` released collection on 2026-11-25 after the 72-hour cap, and the attempt returned
`429` again — eleven days after the original block. Probing found something more specific than "a long
cool-down":

- a **single hand-made caption request** for a Formula video returned `HTTP 200` and 105 KB of `json3`;
- a **collect run** (listing, then the same video) returned `429` on its first caption fetch;
- once the run had failed, even single requests 429ed for a while.

So the limiter behaves like a **budget that every attempt re-arms**, and our own retry schedule was the thing
keeping it closed: a daily task that tries 120 videos is not waiting out a block, it is renewing it.

Decision:
1. **Backoff base 24 h, cap one week** (168 h), replacing 12 h/72 h. A run that fails must not come back the
   next day to fail again.
2. **Listing prefers the channel RSS feed** (`feeds/videos.xml`), which carries the newest ~15 uploads and
   costs no caption quota; yt-dlp's listing is used only when more than 15 are requested.
3. **One attempt is one small request set.** The scheduler's job is to probe gently, not to drain the budget.

Rejected:
- **Retry daily until it works** — measured to be the cause of the eleven-day block.
- **Drop the scheduled task entirely** — loses the chance to collect the moment the block lifts.
- **Rotate IPs or add cookies to dodge the limit** — D-015 declined evasion for age gates for the same
  reason: a pipeline that depends on evading a limiter breaks silently later.

Consequences: collection may now stay idle for a week at a time, so the opposition channels that the G-8
review needs (Formula, TV Pirveli — already configured, zero videos) may not arrive this month. The RSS path
is still a real improvement: it removes the heaviest request from every run and is tested. Revisit if: a
measured window shows the limiter is time-based after all, or a paid/authenticated route becomes available.

---

## D-033: The block is at the IP level — only a different egress IP helps

Status: Accepted (2026-11-26). Measured with a second, independent client.

Context: after D-032 changed the retry shape, a direct question remained — is our code path the problem, or
the IP? Two independent clients were tested against the same videos:

| Client | Result |
|---|---|
| our yt-dlp path (metadata + caption payload) | `HTTP 429` on the caption fetch, both channels |
| `youtube-transcript-api 1.2.5` (independent library, its own protocol) | `IpBlocked` on the same two videos |
| a single hand-made request after 11 days idle (25 Nov) | `200 OK`, then `429` on the next |

The second client is decisive: it does not share our code, our headers or our request shape, and it reports
the block explicitly as **IpBlocked**. Our implementation is not the cause.

Decision:
1. **Accept the IP block as an external constraint.** No further tuning of clients, throttles or listing is
   expected to help; D-032's weekly backoff stays.
2. **Add proxy support** (`gtaf collect --proxy`, `gtaf probe --proxy`), wired into both the yt-dlp options and
   the caption fetch. A different egress IP is the one lever the evidence supports.
3. **Add `gtaf probe`** — one caption request, no listing — so a human can test a proxy or another network
   without spending a run. It distinguishes three states: blocked, reachable-but-no-captions, and working.

Rejected:
- **Try another transcript library as the fix** — measured: it reports the same block.
- **Rotate user agents or headers** — the second client already sends its own; the block is not fingerprint-based.
- **Automate proxy rotation into the pipeline** — it is a paid service and an evasion decision that belongs to
  the project owner, not a default.

Consequences: collection resumes only when the egress IP changes (proxy, VPN, mobile hotspot) or YouTube lifts
the block. Everything downstream that needs more data — opposition channels, the incumbent-criticism test —
is gated on that. Revisit if: a proxy is configured and `gtaf probe` returns OK, or a hotspot attempt succeeds.

### Addendum, 2026-11-26: the "make it look like a home PC" levers were tested and do not help

The suggestion was that YouTube treats our requests as coming from a server, and that imitating a home PC
fixes it. Five variants were tried on one blocked Formula video; every one still returned `429` on the caption
payload, and none produced a `json3` file:

| Variant | Command flags | Result |
|---|---|---|
| browser TLS fingerprint | `--impersonate chrome` (with `curl_cffi` installed) | 429 |
| JS runtime for tokens | `--js-runtimes node`, plus impersonation | 429 |
| IPv4 only | `--force-ipv4`, plus the above | 429 |
| alternate player clients | `--extractor-args youtube:player_client=mweb,ios,web_embedded` | 429 |
| independent client | `youtube-transcript-api 1.2.5` | `IpBlocked` |

Two facts make the "server IP" theory unlikely on this machine. The public address is **212.58.102.238,
AS16010 Magticom Ltd, Tbilisi** — a residential ISP, not a hosting provider — and no proxy environment
variable is set (`HTTP(S)_PROXY`, `ALL_PROXY` all unset). So YouTube is not objecting to the network's
reputation; it is capping **this address after heavy use**, which is the volume behaviour D-018 measured.

The one untested local lever that genuinely changes the session from "anonymous client" to "a person's
browser" is **cookies from a signed-in browser** (`--cookies-from-browser` or an exported `cookies.txt`). That
requires the owner's decision — D-015 declined cookies for age gates precisely because they expire and fail
silently — so it is proposed rather than assumed.

---

## D-034: Two corpora, one pipeline — web publications become the primary source, broadcast stays as the reference

Status: Accepted (2026-11-26). Requested as a major architectural decision by the project owner.

Context: the broadcast corpus is frozen. YouTube blocks transcript access from this IP at the transport layer
(D-033: 429 in our client, `IpBlocked` in an independent one, and five client-side workarounds all fail). The
corpus has not grown since 14 November: **263 videos, one channel, 11 days**. Everything analytical is capped
by that — including the question the dashboard exists to answer, whether a model can see criticism of an
incumbent, which needs an opposition source.

The same two channels publish text on their own sites, and those sites are reachable now:

| Site | Reachable | Listing | robots.txt | Programs present |
|---|---|---|---|---|
| imedi.ge | yes, 106 KB archive page | `/archive` | `Allow: /`, disallows `/api/`, `/preview/` | yes — `ქრონიკა`, `გადაცემ` sections |
| formulanews.ge | yes, 70 KB listing | `/Category/All` | disallows `/tag`, `/news/%` (ambiguous; no RSS) | not yet inspected |

So the decision is not "scraping instead of YouTube" but **which corpus carries which claim**.

Decision:
1. **Two corpora, never merged.** `publications` (web articles and programme pages) and `segments` (broadcast
   transcripts) are separate tables with separate units. Every figure states its corpus; no share, count or
   comparison mixes them.
2. **Web becomes the primary source for agenda and framing** while broadcast is blocked, because it is the only
   corpus that can grow — and because it contains the opposition channel that the bias question needs.
3. **Broadcast stays as the reference corpus.** It is the only ground truth about what actually aired, and it
   is what a future unblocked collection extends. It is not deleted and not deprecated.
4. **A concordance study gates the substitution.** Before any web figure may be described as what the channel
   *broadcast*, measure the overlap: Imedi web vs Imedi broadcast over 3–13 November, comparing topic mix and
   actor mentions. If agreement is low, the web corpus is a different product and must be described as
   "what the site published", never as airtime.
5. **Unit of analysis is the publication**, not the segment: one article, or one programme-page item. Programme
   pages are first-class because the brief prioritises news and political programmes, and the site labels them.
6. **Storage respects copyright and robots.** Title, URL, publication time, source, programme, a short excerpt
   and an embedding are stored; the body text is transient (a git-ignored cache), used for analysis and not
   redistributed. Imedi is fetched fully (robots allows); **Formula starts headline-only**, because its
   `robots.txt` disallows `/news/%` and the intent is unclear — the owner can lift that restriction.

Rejected:
- **Wait for YouTube** — 11 days of waiting produced nothing, and the block is transport-level.
- **Rotating residential proxies now** — unverified for this block, a recurring cost, and an evasion decision
  that belongs to the owner; the `--proxy` path exists for when they choose it.
- **Treat web text as equivalent to the broadcast** — the tempting shortcut. A site article and a bulletin
  segment differ in register, length and audience; assuming equivalence is exactly the unmeasured leap this
  project's gates exist to prevent.
- **Drop the broadcast corpus** — it is the only evidence about actual airtime, and the only thing a future
  collection extends.

Consequences: the project is now **media monitoring of two channels across two media**, with broadcast as the
reference corpus rather than the sole input. The stance-bias question becomes answerable within days instead of
weeks. The cost is a new obligation: every published number must name its corpus, and the report gains a
corpus-provenance line. Revisit if: YouTube unblocks and broadcast grows, or the concordance study shows the
two corpora disagree so much that they must be reported as separate products.

---

## D-035: Publication stance is labelled on the excerpt, and the labels are length-sensitive

Status: Accepted (2026-11-26). Measured on ~800 stored publications.

Context: the web corpus reached 797 publications (400 TV Pirveli, 393 Imedi, 4 via listing RSS) and the stance
pipeline ran on four actors. Two results conflict, and the conflict is the finding:

| Actor | Imedi (pro-government) | TV Pirveli (opposition) |
|---|---|---|
| Ivanishvili | critical 1 | **critical 4, unclear 5** |
| Kobakhidze (PM) | supportive 1, neutral 5 | neutral 16, unclear 7, **critical 0** |
| Bochorishvili (FM) | supportive 2, neutral 22 | neutral 2, unclear 1 |

So the model **does** produce `critical` for a government-side figure when the text is polemical (Ivanishvili,
4 of 9 in the opposition outlet) — which answers the question that motivated the web corpus. It produces none
for the prime minister in the same outlet, which at first looked like the same blindness we were testing for.

Reading the texts says otherwise. The TV Pirveli articles about Kobakhidze are **reports of what he said**
(`"კაცურიც არ არის ეს ყველაფერი"`, `კობახიძე ადასტურებს…`, `…იხუმრა`). An outlet that quotes a politician
without editorialising is not criticising him, and `neutral` is a defensible label. The outlet's own polemic
appears in other pieces — the Ivanishvili ones — and there the model found it.

One methodological check was run: for six articles labelled `neutral`, the full body (up to 3,000 characters)
was fetched and relabelled. **All six moved to `unclear`** — not to `critical`. More text made the model less
decisive, not more critical, because a full article contains other speakers' statements and the model stops
being sure whose stance it is reading.

Decision:
1. **Publication stance is labelled on title + a 400-character excerpt.** It is what the pipeline stores, it
   keeps cost predictable, and the full-text experiment shows no gain in the direction that matters.
2. **The length sensitivity is recorded as a known weakness.** A label is a statement about the stored text,
   not about "the article"; where an analysis needs the full body, it must say so and re-measure.
3. **`unclear` on publications is not treated as evidence of neutrality.** With a 400-character input the model
   produces `unclear` for 7 of 23 PM articles; a share that large is a boundary problem, matching the 66.7 %
   cross-vendor disagreement on this class measured earlier (SPEC-016).

Rejected:
- **Store the full body to label it** — the experiment shows it degrades the label to `unclear`, and it would
  mean storing full article text, which D-034 avoids on copyright grounds.
- **Report the PM's zero `critical` as model blindness** — the texts do not support it; that would be a
  conclusion the data does not carry.
- **Merge publication and broadcast counts into one stance share** — forbidden by D-034, and the two now
  visibly differ in kind.

Consequences: publication stance is usable for **cross-leaning comparison within the web corpus**, and it is
not interchangeable with broadcast stance. The Ivanishvili result is the first evidence that the model can see
criticism of the incumbent side; the PM result is a reminder that "no criticism labelled" usually means "no
criticism written". Revisit if: a human labels 30 web publications to give the publication stance its own G-8
figure, or a longer excerpt shows a different pattern.

### Addendum, 2026-11-26: the excerpt was too short, and the labels moved

The excerpt cap was raised from 400 to **1,500 characters** after the concordance study showed the 400-character
setting was biasing it (D-036). Relabelling on the longer text changed the counts, in the direction the reading
of the texts predicted:

| Actor | Source | At 400 chars | At 1,500 chars |
|---|---|---|---|
| Ivanishvili | TV Pirveli (opposition) | critical 4, unclear 5 | **critical 7, unclear 14**, neutral 1, supportive 1 |
| Kobakhidze | TV Pirveli (opposition) | critical 0, neutral 16, unclear 7 | **critical 0**, neutral 16, unclear 7 |

So the earlier "all six moved to `unclear`" finding was an artefact of how the body was extracted in that
experiment — raw paragraph joining put the sidebar in the text. With the navigation-aware extractor, more text
finds **more** criticism where the criticism exists, and still finds none where the outlet only quotes the
politician. D-035's decision stands; its 400-character setting does not.

---

## D-036: Website and broadcast are concordant on the 3–13 November window — after fixing the excerpt length

Status: Accepted (2026-11-26). First measurement of the concordance that D-034 §4 requires before web figures
may be called airtime.

Context: the comparison uses Imedi only, because it is the only channel with both corpora. Window 3–13 November
2026: **4,837 broadcast segments** against **125 web publications** whose sitemap `lastmod` fell in the window.
The metric is the Spearman correlation of per-actor mention shares (same matcher in both corpora), over the 14
actors that appear in at least one of them.

Result: **rho = 0.736**, above the 0.7 threshold — the verdict is "site attention tracks airtime on this window".

The number is only reportable because of a correction worth recording. The first run, on 400-character
excerpts, gave **rho = 0.651** and the verdict "not airtime". A sensitivity check re-extracted the same 125
pages at 1,500 characters and rho rose to **0.736**. Broadcast segments are compared on up to 2,000 characters
of speech; comparing them against a 400-character web excerpt systematically depresses web mention shares, and
the "failure" was an artefact of the measurement, not a property of the channel.

For reference, a naive full-page extraction gave zero web mentions for every actor, because Imedi pages carry
about 9,600 characters of other stories below the article; the navigation-aware extractor is what makes the
comparison meaningful at all.

Decision:
1. **Web excerpts are 1,500 characters**, not 400. Applies to concordance and to publication stance, so the two
   measurements describe the same input.
2. **The concordance verdict is window-specific and actor-bounded.** It licenses the sentence "on 3–13 November,
   Imedi's site attention tracked its airtime across 14 actors". It does not license "the site equals the
   broadcast" in general, and it says nothing about Formula, whose broadcast side does not exist.
3. **Re-run the concordance whenever either side grows substantially.** A single window with 125 publications is
   a check, not a certificate.

Rejected:
- **Report 0.651 as the result** — it measured the excerpt setting, not the channel.
- **Report 0.736 without recording the 0.651 run** — the first number is the evidence that the parameter
  matters, and hiding it would make the final figure look sturdier than it is.
- **Apply the verdict to Formula** — no broadcast corpus exists for it (D-033); that remains a separate gap.

Consequences: the project can now use Imedi web data as a *stated* proxy for its airtime on this window, with
the correlation printed next to the figure. Every other channel's web data stays "what the site published".
Revisit if: a second window or a larger sample moves rho below 0.7, which would withdraw the licence.

---

## D-037: The publication G-8 failed on `critical`, and the review sheet was defective

Status: Accepted (2026-11-26). First human review of publication stance.

Context: a human reviewer labelled 30 publications against the model. Two things came out of it, and the first
is about my instrument, not the model.

**The sheet did not say which target each row was labelled for.** The sample pooled Kobakhidze and Ivanishvili,
and `write_sample` omitted the `target` column, so the reviewer had to assume one. The reported 21/30 = 70 %
therefore mixes two questions: rows whose stored label was about Ivanishvili were scored against a human
labelling of Kobakhidze. **70 % is not a G-8 figure and is not recorded as one.**

What the review did establish, and what was done about each:

| Finding | Status |
|---|---|
| `critical` assigned from the article's overall tone, not its target: 4 of 5 critical labels sat on pieces attacking Ivanishvili or "the regime" that never named Kobakhidze | **Fixed in prompt v3** — target pinning, such text is `unclear` |
| Self-praise in reported speech labelled inconsistently (`supportive` once, `neutral` twice for the same genre) | **Fixed in prompt v3** — measured: `supportive` 1 → 0 on the sample |
| Model misses criticism actually aimed at Kobakhidze: human found 4 in 30, model caught 1 (later 0) | **Open** — v3 did not fix it |
| Mild support goes uncaught (a defence of his refusal of Western demands labelled `unclear`) | **Open** |
| "Check whether the model receives the title" | **Checked: it does** — `text = f"{title}. {excerpt}"` in `stance_web.py`. The row was seen and judged `neutral`, which is a judgement, not a missing input |

Decisions:
1. **The review sheet carries a per-row `target`**, and scoring is **per target** with its own floor. A pooled
   sheet without targets is now refused rather than scored.
2. **Prompt v3** adds target pinning and the reported-self-praise rule (see `STANCE-RULES.md` §0).
3. **`human_label` was not the problem and stays empty by default** — the model column sits beside it; the defect
   was the missing target, not a leading label.
4. **G-8 for the publication corpus is recorded as FAILED**, on the class that matters. The model does not label
   as `critical` the criticism a human reader finds in the opposition outlet's coverage of the prime minister.
   Treat publication stance as indicative, never as a validated measurement.

Rejected:
- **Report 70 % as the web G-8** — two questions were averaged into one number, and the sheet that produced it
  could not be scored correctly.
- **Count the four Ivanishvili-attack labels as correct** — under a Kobakhidze target they are wrong; under an
  Ivanishvili target they may be right. Without the target column the row cannot be judged at all, which is why
  the instrument, not the model, was the first thing to fix.
- **Treat prompt v3 as the fix for under-detection** — measured: Kobakhidze `critical` remains 0 in the
  opposition outlet after v3. The rule that moved labels was the target pin, which makes the model *more*
  conservative, not more sensitive.

Consequences: the web corpus's stance numbers must be published with "model-labelled, G-8 failed" attached.
Improving implicature detection needs either a stronger model on this task or a prompt built around quoted
questions and headline framing, and that is a separate experiment. Revisit if: the re-run review on the
target-aware sheet reaches 0.80 overall with `critical` above 50 %.

---

## D-038: The negative wording of the target rule caused the recall collapse; v4 states it positively

Status: Accepted (2026-11-26). Follows D-037, on a second human review.

Context: the v3 review scored **19/30 (63 %)**, or 21/30 if `neutral` and `unclear` are merged. The reviewer's
diagnosis was specific and is the reason this decision exists: the rule "label only if the target is named or
clearly implicated" was read by the model as **"only if the article is mainly about him"**. So instead of
rejecting off-target criticism, the model rejected criticism that names the target whenever the article had
another focus. `unclear` went from 7 to 9 of 23 on the Kobakhidze sample, and recall collapsed: of **11**
critical publications it caught **4**, and **0 of 2** supportive.

Two things were also confirmed as fixed: `neutral` became reliable (11 of 12 neutral labels correct) and the
self-praise quote-headlines became consistently neutral.

Decision — the prompt states the rule **positively** (`stance-v4`):

> If the text names the target and attributes an action, motive or quality to him, label the stance of **that
> attribution** — the article does not need to be mainly about him.

plus the single named exception (text that never names and never clearly implicates the target is `unclear`),
and **five few-shot examples drawn from this batch**, two of them supportive, as the reviewer proposed. A
sentence was also added making the **headline** part of the evaluated text ("if the headline says he 'joked' or
'lied', that is a stance and must be labelled").

Measured on the same 52 publications:

| Target / source | v3 | v4 |
|---|---|---|
| Kobakhidze / TV Pirveli `critical` | **0** | **3** |
| Kobakhidze / TV Pirveli `unclear` | 9 | **1** |
| Ivanishvili / TV Pirveli `critical` | 6 | **14** |
| Ivanishvili / TV Pirveli `unclear` | 15 | **6** |
| Ivanishvili / Imedi `supportive` | 0 | **1** |

Spot-checked against the reviewer's own list: v4 recovers **all three** Kobakhidze pieces they named (the
Khukhashvili "eating Mdinaradze means eating Kobakhidze", the Kharazishvili honour, the "joked about the threat"
headline) and **all four** Ivanishvili pieces (Goszewska's sanctions demand, Khukhashvili's metaphor, the baobab
story, the unkept Ponichala promise), plus the Zarkua defence as `supportive`.

On the reviewer's third suggestion — one label per target, so a piece can be critical of both — the pipeline
already works that way: stance is rendered and stored **per target**, so the Khukhashvili article now carries
`critical` under both Ivanishvili and Kobakhidze. No code change was needed; what was missing was a sample that
said which target each row belonged to (D-037).

Rejected:
- **Treat v4 as validated** — it is not. The counts moved in the direction the reviewer predicted and match the
  cases they named, but the labels were not re-reviewed by a human. Until they are, the web-corpus G-8 stays
  FAILED and these numbers are a hypothesis with evidence, not a passing gate.
- **Merge `neutral` and `unclear` to lift the score from 63 % to 70 %** — convenient, and it would hide the
  boundary that the review was specifically checking.
- **Add examples without a positive rule** — examples alone leave the model inferring the rule from five cases,
  and the misreading came from the rule's wording.

Consequences: the sheet was regenerated for a third review (`reports/g8-web-review-v4.csv`, with the target
column and v4 labels). If that review reaches 0.80 overall with `critical` recall above half, the publication
corpus earns its first G-8 pass. Revisit if: the re-review scores `critical` poorly again, which would say the
problem is the model's reading of implicature, not the prompt's wording.

---

## D-039: v4 scores 26/30 on the sheet it was tuned on — conditional pass, not a gate

Status: Accepted (2026-11-26). Third review, same 30 publications, human labels unchanged from the previous run.

Context: the reviewer kept their labels and re-scored v4 against them: **26/30 = 87 %** (27/30 if a borderline
row is counted). Ivanishvili 11/12, Kobakhidze 15/18. `critical` recall rose from 4 of 11 to **10 of 11**, and
every case the reviewer had named — Goszewska, Khukhashvili, the baobabs, the Ponichala promise, the
Kharazishvili honour, the "joked" headline — is now labelled `critical`. `neutral` stayed clean, so the fix
introduced no false positives. Zarkua's defence became the one `supportive` hit.

That is above the 0.80 gate. It is **not** recorded as a pass, for the reviewer's own reason and it is decisive:
**these are the same 30 publications that v2, v3 and v4 were all tuned against**, and v4's examples were drawn
from them. 87 % measures the fitting.

The four residual disagreements, all informative:

| Row | Human | Model | Reading |
|---|---|---|---|
| #24 Minsk audience with "Kobakhidze's and Putin's representatives" | critical | neutral | the one real miss — criticism of a named action of his |
| #14 Kartvelishvili defending the refusal of Western demands | supportive | neutral | support expressed as **defence** is still invisible; only praise is caught |
| #12 "after years of war propaganda, Ivanishvili's team…" | unclear | critical | borderline; the model's call is defensible |
| #23 Minsk press release | unclear | neutral | no practical difference — neither label carries a stance |

Decision:
1. **`review-web --exclude-reviewed`** drops every publication that appeared in an earlier
   `g8-web-review*.csv`, so a held-out draw cannot reuse tuned material. The first such draw excluded 37
   publications and produced `reports/g8-web-heldout.csv` (40 rows).
2. **The web-corpus G-8 stays CONDITIONAL**: v4 passes on tuned material, and the held-out run decides.
3. **`supportive` is declared unmeasurable on this corpus** until a source with commentary exists. Measured
   over 8 targets and roughly 200 labelled publications, `supportive` totals **three** rows. The reason is
   structural, not a prompt defect: Imedi has no opinion section (its categories are all news), TV Pirveli's
   programme pages carry video and no prose, and our own v3 rule converts the most common praise genre —
   reported self-praise — into `neutral` by design. A 40-row held-out draw therefore contains one supportive
   row, which cannot support a per-class rate.

Rejected:
- **Record 87 % as the pass** — the sample was chosen, and the prompt was fitted, against it.
- **Re-tune on the held-out sheet if it fails** — that would repeat the same error one level down; a failed
  held-out run means the fix does not generalise, and the honest response is a new source or a different model.
- **Force more `supportive` rows by sampling by label** — that biases the agreement figure toward the rare class,
  which is the failure mode D-038's sampling rule exists to prevent.

Consequences: the publication corpus is now at "87 % on tuned material, held-out pending", and its `supportive`
class is documented as untestable rather than reported as zero. Revisit if: the held-out sheet scores at or
above 0.80 with `critical` recall above half, which would let the conditional pass become a pass for the two
classes the corpus can measure.

---

## D-040: Held-out run passes at 92.5 %, but four pipeline defects explain most residual error — and each gate sample becomes tuning material

Status: Accepted (2026-11-27). Fourth review, first on material no prompt had seen.

Context: the held-out sheet scored **37/40 = 92.5 %** (neutral 30/31, unclear 4/4, supportive 1/1,
**critical 2/4**). The reviewer's own reading is the accurate one: *"a pass, with fixes — the sample is easy,
31 of 40 rows are neutral Imedi headlines."*

The two wrong `critical` labels were **not** model errors. Both came from the pipeline:

| Defect | Evidence | Fix |
|---|---|---|
| Probe/teaser text pollutes the excerpt | row 17's only Ivanishvili line was a teaser for another story; also rows 21, 22, 23, 34 | `extract_excerpt` stops at a related-article heading and drops short teaser lines after the lead |
| Icon geometry read as prose | a TV Pirveli page's first "paragraph" was **12,858 characters of `<path d="M18.759…">`** | paragraphs containing SVG data or under 50 % Georgian are rejected |
| Vocative surname never matched | row 32, "კობახიძევ, ქვეყანა შენი და შენი პარტიის დუქანი არ არის!" — the most direct criticism in the batch | `-ევ`, `-ეს`, `-ით` added to `ENDINGS` |
| Street name read as a person | row 25, a water-outage notice listing "კობახიძის" as a street | a surname followed by a token starting `ქუჩ`/`გამზირ` is skipped |
| One article, several targets | Beselia's piece produced `critical` for Ivanishvili, Mdinaradze **and** Garibashvili, though Garibashvili appears only as the victim | prompt v5: label the target's own attribution, not the text's overall tone, with the Beselia example |

Measured after the fixes (v5, on the same corpus):

| Target | v4 critical | v5 critical |
|---|---|---|
| Kobakhidze / TV Pirveli | 3 | **5** (the vocative row is now among them) |
| Ivanishvili / TV Pirveli | 14 | **16** |

**The victim-role defect is not fixed.** Both remaining Garibashvili `critical` labels are on passages that cast
him as the target of someone else's action ("if Ivanishvili jailed Garibashvili…", "Ivanishvili might feed
Mdinaradze to Garibashvili"). The v5 instruction states the victim case explicitly and the model still labels
`critical`; that is now a model limitation, not a pipeline one.

Decision:
1. **The corpus is split by id hash into tuning (70 %) and holdout (30 %).** Every gate run uses
   `--partition holdout`; the tuning half is what prompts may be adjusted against.
2. **A partition, not an exclusion list, is the durable fix.** `--exclude-reviewed` worked, but each new review
   sheet then becomes tuning material too — measured here: v4 scored 87 % on its sheet, v5 was aimed at that
   same sheet, and the next gate had nothing untainted. A hash split cannot be consumed by iteration.
3. **The gate stays CONDITIONAL.** 92.5 % on an easy sample, with `critical` at 2/4 and `supportive` at one row,
   does not clear a class-balanced threshold.

Rejected:
- **Call 92.5 % a pass** — the sample was 78 % neutral, `critical` recall is 50 %, and `supportive` rests on one
  row.
- **Keep gating on excluded sheets** — it degrades as fast as we iterate.
- **Tune the prompt on the new holdout sample** — that would reproduce the same failure one level down.

Consequences: `reports/g8-web-holdout-pure.csv` holds 30 rows drawn from 54 held-out labelled publications
(critical 5, neutral 21, supportive 1, unclear 3). Scoring it gives the first figure that is neither tuned
material nor an exhausted sheet. Revisit if: the holdout sheet reaches 0.80 overall and 0.60 on `critical`
recall, which would be the first defensible pass for the two measurable classes.

---

## D-041: 27/30 on held-out material; three repo-level defects fixed, and the label drift was a prompt change, not randomness

Status: Accepted (2026-11-27). Fifth review.

Context: the holdout sheet scored **27/30 = 90 %** (neutral 20/20, critical 4/5, supportive 1/2, unclear 2/3) on
a sheet that carried real stance: 5 `critical` and 2 `supportive` rows. Combined with the previous 37/40, the
reviewer's conclusion is that the model itself is above the gate and what remains is pipeline work.

The reviewer also reported that the same publication id changed label between runs (supportive → neutral at the
same 0.80 confidence) and asked whether to force temperature 0 or take a majority of three.

**Measured: the model is deterministic here.** Three identical calls to the same prompt returned the same label
three times (`critical`, `critical`, `critical`). The drift came from the **prompt version change** from v4 to
v5 between the two runs, which is exactly the alternative the reviewer raised. The consequence is a rule, not a
code change: labels from different `prompt_version` values are never compared, and the stored version is shown
whenever a change is reported.

Pipeline fixes in this increment:

| Defect | Verification |
|---|---|
| Vocative surname | the Kupradze article ("კობახიძევ, ქვეყანა შენი და შენი პარტიის დუქანი არ არის!") now matches **kobakhidze** and carries `critical` under v5. The reviewer's "still only under Mdinaradze" matched a sheet drawn before that row was labelled |
| Homonyms | `ადიკო ივანიშვილი` and `ბერა ივანიშვილი` no longer map to Bidzina; a bare surname still matches, because dropping it would erase most of the corpus |
| Related-article teasers | extraction is bounded to the CMS body container (`page__usercontent`), so teaser paragraphs outside it cannot enter the excerpt |
| SVG geometry | re-ingesting both sources left **0** excerpts containing markup; average excerpt is 672 characters |

Corpus after re-ingest: **1,415 publications** (Imedi 821, TV Pirveli 594), all dated, 233 labelled under v5.

Decision:
1. **The publication G-8 is a CONDITIONAL PASS** for `critical` and `neutral` (4/5 and 20/20 on the last two
   holdout sheets), and **unmeasured** for `supportive`.
2. **A final stance-rich check runs before labelling the full corpus**, on a sheet drawn from the holdout
   partition, excluding every previously reviewed publication, and **enriched across model labels**. The
   enrichment is disclosed because it invalidates the corpus-level rate while making per-class recall readable.
3. **No majority-of-three voting** — the model was measured deterministic, and three calls per item would
   triple cost to fix a problem that does not exist. Revisit only if a future probe shows disagreement.

Rejected:
- **Change the temperature** — it is already 0 on both transports; the probe shows the sampler is not the source.
- **Require a first name before accepting a bare surname** (the reviewer's stricter option) — measured: in this
  corpus nearly every reference is the bare surname, so the rule would remove most of the signal to catch a
  small set of namesakes. The narrower rule (drop only known conflicting first names) removes the false
  positives without the collateral loss.
- **Gate on a random sheet** — it came out 26/30 neutral and could not test `critical` recall at all.

Consequences: `reports/g8-web-final-enriched.csv` holds the 30-row final check (model: critical 11, neutral 11,
supportive 2, unclear 6). If it clears, the corpus is labelled in full and the report gains a G-8 line with its
class coverage stated. Revisit if: the enriched sheet shows `critical` recall below half, which would point at
implicature rather than at plumbing.

---

## D-042: My container fix emptied 14 of 30 excerpts; title-only labelling is now refused, and two surname rules landed

Status: Accepted (2026-11-27). Regression caught by the reviewer, on the batch that followed D-041.

Context: the enriched sheet scored 25/30, but **14 of 30 rows had an empty excerpt, all TV Pirveli** — and those
rows were judged from titles alone. The cause was mine, not the site's:

> `_article_region` cut the page at the next `class="page__` marker. On TV Pirveli that marker is
> `page__comments`, which sits **inside** the article container, so the region came out **65 characters** long
> and `extract_excerpt` returned nothing.

Two of the reviewer's misses follow directly from title-only labelling: a piece about Ivanishvili forcing his
son out came back `unclear` (it was `critical` with text), and a Kavelashvili pardons piece came back `critical`
of Ivanishvili on a teaser line alone.

Fixes:
1. **The container end is a related/comments/footer block**, not the next `page__` marker. Verified on the live
   page: the excerpt for the same article is **541 characters** of real prose.
2. **Title-only labelling is refused.** `label_publication_stance` skips a publication whose excerpt is shorter
   than 120 characters and reports the count (`skipped without body text`). Measured: **108** publications.
3. **A namesake taints the whole text.** Dropping only the matched token still let a later bare surname through,
   so a story about Adiko Ivanishvili was counted as being about Bidzina. If a distractor first name precedes
   any surname in the text, the actor is skipped for that publication.
4. **Confusable surnames are not fuzzy-matched.** "ზურაბაშვილი" (the PM's representative to Russia) was matched
   to "ზურაბიშვილი" (the former president) — one edit apart, and two unrelated stories were labelled as if they
   concerned her. The pair is now bridged by no ending and no fuzzy rule.

Corpus after re-ingest: TV Pirveli **611** publications with **27** empty excerpts (4.4 %), Imedi **821** with
**78** (9.5 %). Those are video-heavy or index pages; they are stored for the record and excluded from stance.

The re-run sheet (`reports/g8-web-final-enriched.csv`, same seed and partition) now has **no row under 150
characters**: 30 rows, TV Pirveli 20 / Imedi 10, model labels critical 12, neutral 12, supportive 2, unclear 4.

Open, and not fixed here:
- **Row 16 (Cheishvili)** has now been labelled supportive, neutral and neutral across three runs on the same id.
  The determinism probe says the sampler is stable, so this is version-to-version drift on a genuinely hard
  case: praise of the target embedded in an attack on the opposition. It needs its own example in the prompt.
- **Row 21 (Tsilosani)** uses Georgian sarcasm of the ისეთი…როგორიც form ("such a political prisoner as Mikheil
  Saakashvili") and reads as `neutral`. One construction deserves one prompt example.
- **Row 26's Zurabishvili/teaser miss** should disappear with text restored; this sheet tests that.

Decision: **the next gate run uses this sheet**, and no further prompt change lands until it is scored — the
fixes here were pipeline repairs, not prompt tuning, which is what keeps the sheet honest. Revisit if: the
restored-text run still misses `critical` on rows whose text is present, which would move the question from
plumbing back to the model.

---

## D-043: The publication gate passes at 28/30 with exact labels; name matching is now strict, and stale labels are impossible

Status: Accepted (2026-11-28). Sixth review, on the sheet whose text had been restored.

Context: **28/30 = 93 %, exact matches, no merging of `neutral` and `unclear`.** Every stance judgement on the
text itself was correct, including five the earlier runs got wrong: Saakashvili's "Ivanishvili destroyed
everything", "the bandit Bidzina", the outlet calling something Kobakhidze's "scandalous statement", Kupradze's
vocative piece, and Chotorlishvili's defence. The reviewer's conclusion: **the model passes the gate; what
remains is name matching.**

Both remaining disagreements were pipeline, and both were the same root cause: **labels outlived the text they
were computed on.** A `critical` label for Ivanishvili survived a re-extraction that removed his only mention
(it had been a related-article teaser), and namesakes were still matched.

Fixes, all verified on the stored corpus:

| Rule | Verification |
|---|---|
| Labels die with the text they described | `upsert_publication` deletes a publication's stance rows when its body hash changes; migration 013 stores `text_hash` so staleness is detectable. Re-labelled from scratch: 257 rows, no stale ones |
| Bidzina needs his first name or a known alias | `REQUIRED_FIRST_NAMES`; alias list extended to "ბიძინა", "ოცნების დამფუძნებელი", "საპატიო თავმჯდომარე". Corpus check: **0** Ivanishvili labels whose text lacks all of them |
| Zurabashvili is not Zourabichvili | the lookalike surname taints the actor for the whole text, because the outlet spells the same person's name both ways in one article. Corpus check: **0** Zourabichvili labels on texts that mention Zurabashvili |
| Republished articles are stored once | `duplicate_by_body` skips a second URL with an identical body; **0** duplicate body hashes remain across 1,432 publications |

The cost is stated rather than hidden: the strict Ivanishvili rule reduced his labelled publications from 45 to
**24**. That is the price of "0 name collisions", and it is a recall loss in the incumbent-side counts — the
trade the reviewer asked for, recorded so a future reader does not mistake the smaller n for a shrinking corpus.

Corpus: **1,432 publications** (Imedi 821, TV Pirveli 611), 257 stance rows over 9 targets, 108 publications
skipped from stance because they carry no body text.

Rejected:
- **Keep the loose surname rule and accept namesake noise** — measured: it put Adiko's concert into Bidzina's
  counts, and Bidzina is the single most quoted figure in the corpus.
- **Recompute labels lazily at read time** — a label would then change meaning without any record; deleting on
  text change keeps every stored label a statement about stored text.
- **Keep both copies of a republished article** — one opinion would carry double weight in every share.

Consequences: the publication pipeline is gate-ready. The next step is the 12-row spot check
(`reports/g8-web-spotcheck.csv`) to confirm the name rules did not break ordinary cases, then the full-corpus
labelling run and the report line stating G-8 with its class coverage. Revisit if: the spot check shows ordinary
mentions disappearing, which would mean the strict rules over-tightened.

---

## D-044: Spot check 12/12; the first name alone was a false friend, and the dedupe key needed normalisation

Status: Accepted (2026-11-28). Spot check passed, then the full corpus was labelled.

Context: the 12-row spot check came back **12/12**, and the three rows the reviewer had flagged (Adiko
Ivanishvili, the pardons article with no Ivanishvili in it, the Zurabashvili pair) were gone. Two new defects
appeared, both mine:

| Defect | Cause | Fix |
|---|---|---|
| Bidzina Giorgobiani counted as Bidzina Ivanishvili | I had put **"ბიძინა" alone in the alias list**, so the first name matched as an actor of its own | bare first name removed from aliases; a required first name must now stand **next to** the surname (gap ≤ 1 token) or appear in a multi-word alias |
| The republished article survived dedupe | the two copies differed in typographic quotes („…” vs „…“) and in Imedi's leading stamp ("უკან 25 ნოემბერი 2026, 10:13") | `dedupe_key` normalises quotes, strips the leading stamp and collapses whitespace; the key is title + first 200 characters, as the reviewer asked |
| Multi-word aliases never matched | `match_token` compares single tokens, so "ოცნების დამფუძნებელი" could never match | phrase aliases are now searched in the joined text and recorded as `alias` mentions |

Full-corpus labelling (v5, cleaned text, strict names): **1,699 publications**, **283 stance rows** over 9
targets, **121** publications skipped for having no body text.

| Leaning | critical | neutral | supportive | unclear |
|---|---|---|---|---|
| opposition (TV Pirveli) | 32 | 92 | 1 | 14 |
| pro-government (Imedi) | 26 | 112 | 5 | 1 |

The pro-government column's 26 `critical` labels are not a contradiction: Imedi criticises opposition figures,
and Saakashvili is one of the nine targets.

Final check sheet: `reports/g8-web-random20.csv` — 20 random rows, minimum excerpt **540 characters**, model
labels critical 3, neutral 15, supportive 1, unclear 1.

Rejected:
- **Accept a bare first name as an alias** — it matched a different politician with the same first name, which
  is the same class of error the surname rules exist to prevent.
- **Dedupe on title alone** — two different articles can share a headline.
- **Dedupe on the full body** — it missed a republication whose tail differed, which is what the 200-character
  key is for.

Consequences: the publication corpus is fully labelled and its numbers may be reported with "model-labelled,
G-8 conditional" attached. Revisit if: the 20-row check scores below 0.80, or the strict name rules visibly drop
ordinary mentions once the report is read.

---

## D-045: Final gate 20/20; the first web finding; and the concordance licence is withdrawn

Status: Accepted (2026-11-28). Seventh review, on the fully labelled corpus.

Context: the final random 20-row check came back **20/20**, including 4 `critical` and 1 `supportive` row, with
no wrong-person rows, no teaser text and no duplicates. Four checks, four passes: 37/40, 27/30, 28/30, and
32/32 across the last two.

### 1. The first substantive finding

| Figures | Outlet | n | `critical` | `supportive` |
|---|---|---|---|---|
| Government figures (7) | Imedi (pro-government) | 107 | **0 (0.0 %)** | 4 |
| Government figures (7) | TV Pirveli (opposition) | 117 | **29 (24.8 %)** | 1 |
| Opposition figures (2) | Imedi (pro-government) | 37 | **26 (70.3 %)** | 1 |
| Opposition figures (2) | TV Pirveli (opposition) | 22 | **3 (13.6 %)** | 0 |

Each outlet evaluates its own side favourably and the other side unfavourably, and the cleanest single number
is the first row: **107 Imedi items naming a government figure, none labelled critical**, against 29 of 117 in
the opposition outlet. In the other direction Imedi is sharply critical of Saakashvili (26 of 37), which rules
out "the model cannot label criticism" as the explanation for its own zero.

### 2. The concordance licence is withdrawn

Re-measuring site-versus-broadcast after the name-matching fixes gives **rho = 0.673**, below the 0.7 threshold,
where D-036 recorded **0.736**. The change is not the channel: the strict first-name and lookalike rules moved
**both** sides. Broadcast Ivanishvili share fell from 0.45 % to 0.33 %, Kobakhidze rose from 1.94 % to 2.27 %,
and web shares moved further still.

So D-036's conclusion — "on 3–13 November Imedi's site tracked its airtime" — **does not survive the pipeline
change**. It was a statement about a measurement, not about the outlet, and it is withdrawn. Every web figure is
again described as "what the site published". Re-measure only after the matcher is frozen, and record the
matcher version beside the number.

### 3. Codebook: "the convict" stays neutral

Imedi calls Saakashvili "the convict"; `stance-v5` reads it as legal status and labels it `neutral`, and the
reviewer agreed the reading is defensible. If it should count as `critical` framing, the rule belongs in
`STANCE-RULES.md` and the prompt must move to v6 — which requires a fresh holdout and a new gate. Doing that
now would invalidate the 20/20 just obtained, so it is recorded as an open codebook question, not applied.

Rejected:
- **Keep the 0.736 concordance licence** — the number was produced by a superseded matcher.
- **Quietly report 0.673 without noting the withdrawal** — a licence that changes with the tool must be stated
  as version-bound.
- **Change the prompt to catch one epithet** — one codebook line is not worth a full re-validation cycle, and
  the reviewer did not ask for it.

Consequences: `docs/WEB-FINDINGS.md` carries the finding and its limits; the web report states the G-8 position
(28/30 exact, 20/20 random, critical recall 4/5, `supportive` as a count only); the concordance section now
reports "below threshold". Revisit if: a frozen matcher restores rho above 0.7 on the same window, or the
codebook question about epithets is decided with a v6 prompt.

---

## D-046: Matcher frozen; the concordance stays withdrawn; a third outlet joins without a leaning; `supportive` is genuinely rare

Status: Accepted (2026-11-28). The three follow-ups the reviewer asked for.

### 1. The matcher is frozen and named

`MATCHER_VERSION = "matcher-2026-11-28"` is now printed beside every concordance figure. Re-measured on the
frozen matcher, Imedi's site-versus-broadcast correlation is **rho = 0.673** — still below the 0.7 threshold, so
D-036's licence stays withdrawn and the withdrawal is final rather than "pending re-measurement". The lesson is
recorded in the code: a mention-derived number names the matcher that produced it, and is re-measured rather
than carried forward when the matcher changes.

### 2. A third outlet, with its leaning deliberately unassigned

Rustavi 2 was added (`/ka/news/372678` style article URLs, 43 items on its listing). Its leaning is **not**
something this code may invent: `sources.leaning_assigned` is `false` for it, and the report must exclude it
from leaning comparisons until the owner records one. The placeholder value `independent` exists only because
the column's constraint allows three words — the flag says plainly that it is not an editorial judgement.

Ingest result: 43 discovered, **16 stored with text**, 27 pages returned no usable text (video-heavy or blocked
article pages). That yield is poor and is reported as such.

### 3. `supportive` did not grow, and the reason is structural

Three independent outlets were ingested to look for commentary that would carry support:

| Outlet | Publications | With text | Stance rows on our nine targets |
|---|---|---|---|
| Netgazeti | 32 | 31 | 1 (neutral) |
| Publika | 1 | 1 | 1 (critical) |
| Civil.ge | 0 | 0 | 0 |
| Rustavi 2 | 16 | 16 | 2 (1 critical, 1 neutral) |

Corpus-wide `supportive` remains **six rows**: five in Imedi, one in TV Pirveli. The conclusion is not "keep
collecting until supportive appears" — hard-news sites rarely publish praise, and the one genre that would
(self-praise) is labelled `neutral` by rule. So `supportive` stays a count, never a rate, and the honest next
step for it is an opinion/commentary corpus, which none of these sites publishes as text.

Label totals by source after the additions: Imedi 153, TV Pirveli 139, Rustavi 2 2, Publika 1, Netgazeti 1.

Rejected:
- **Give Rustavi 2 a leaning to complete a 3×3 table** — that is the one thing the schema's provenance rule
  exists to prevent.
- **Count a zero from Civil.ge as evidence** — its feed returned ten items and its robots/listing gave the
  ingest nothing; a zero here measures the collector, not the outlet.
- **Report `supportive` as a share of the corpus** — six rows cannot carry a percentage.

Consequences: the corpus is four outlets and 1,767 publications, two of which (Rustavi 2, the independents) are
too thin for leaning claims. The finding in D-045 stands on the two outlets that have a recorded leaning.
Revisit if: the owner assigns Rustavi 2's leaning and it collects at a useful rate, or a commentary source is
added for the `supportive` class.

---

## D-047: The web-monitoring pivot is accepted, and approval delegation ends here

Status: Accepted (2026-12-01). Recorded by the agent executing SPEC-021, at the project owner's direction.

Context: on 2026-11-28 George decided (Option B) to accept the pivot that D-034 began, and asked for it to be
turned into documents. SPEC-021 is that request in spec form; its FR-1 requires exactly this entry — quote the
decision, name the parts of D-034 it supersedes, and state that approval delegation has ended.

Decision, quoted from SPEC-021 §1:

1. The project is officially **monitoring of Georgian TV channels' websites**. Web publications are the primary
   corpus.
2. Broadcast (YouTube) stays as a **frozen reference corpus** (D-034 §3). No effort goes into unblocking it
   unless George reopens the question.
3. Coverage widens back to the **six channels** of the original scope: Imedi, TV Pirveli, Rustavi 2, POSTV,
   GPB (First Channel), Formula.
4. **Framing (M5) and narratives return to the plan.** Stance work stays as one supporting method, not as the
   project's question.

What this supersedes in D-034: D-034 framed the web corpus as the *substitute* standing in while broadcast was
blocked ("media monitoring of two channels across two media"), with the concordance study (D-034 §4) deciding
whether web figures could be described as airtime. That framing is withdrawn. Web publications are now the
primary corpus in their own right across all six channels, not a stopgap. D-034's structural rules are unchanged
and remain binding: the two corpora are never merged (D-034 §1), the unit of analysis is the publication
(D-034 §5), and storage respects copyright and robots (D-034 §6). The concordance licence is already withdrawn
by D-045, so no substitution claim remains to carry.

Approval delegation ends here. Decisions recorded "by the agent under George's delegation" or "under the standing
delegation" (D-004, D-015, D-019, D-022 and the entries that follow them) were made while George had delegated
architectural and analytical approvals. That delegation is now revoked: from D-047 onward the agent never sets a
`.status` file to `approved` — only George does, after reading the document.

Rejected:
- **Keeping web as a stopgap until YouTube unblocks** — eleven days of waiting produced nothing (D-033), and the
  web corpus already holds an opposition outlet and grows daily.
- **Staying at two web outlets** — the original scope is six channels; a silent reduction changes the research
  question (principle 4).
- **Keeping stance as the project's primary question** — stance is a supporting method under framing, not the
  agenda/framing/narratives question the brief exists to answer.
- **Continuing agent-led approvals** — the delegation served its purpose through the foundation specs; with the
  brief rewritten and three analytical specs drafted, approval returns to George.

Consequences: every later spec depends on the rewritten brief (`ANALYSIS-BRIEF.md` v2.0), which is in `planning`
until George approves it. The five "waiting for George" items are listed in `docs/STATUS.md`. Revisit if: George
reopens broadcast collection, in which case D-034 §2's "while blocked" condition returns and the
primary/secondary split is re-argued.

---

## D-048: Six outlet leanings recorded; Formula full-text ingest permitted; Analysis Brief v2.0 approved

Status: Accepted (2026-12-03). Recorded by the agent at George's direction. The leanings are George's
editorial judgements (the owner's), not the agent's; the agent recorded them without deciding them.

Context: three questions from the SPEC-021 waiting list were open to George: the leaning for Rustavi 2,
POSTV, GPB and Formula (D-046 left Rustavi 2 unassigned, and the SPEC-021 DL-3 feasibility table left
POSTV, GPB and Formula unrecorded); the Formula `robots.txt` `Disallow: /news/%` ambiguity; and the
Analysis Brief v2.0. George resolved all three on 2026-12-03.

Decision:

1. **Outlet leanings — George's editorial judgement:**

   | Outlet | Leaning |
   |---|---|
   | Imedi | pro-government (existing) |
   | TV Pirveli | opposition (existing) |
   | Rustavi 2 | pro-government |
   | POSTV | pro-government |
   | GPB (1tv.ge) | pro-government |
   | Formula | opposition |

   Rustavi 2's `leaning_assigned` flag may become `true` once SPEC-020 implements the field; recorded here
   so the implementation can set it without a further decision.

2. **Formula `robots.txt`.** George decides that `Disallow: /news/%` does not cover article pages at
   `/News/<id>`. Full-text ingest of `/News/<id>` is permitted. This supersedes D-034 §6 "Formula starts
   headline-only". Conditions:
   - obey every other `robots.txt` line literally (`/tag`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw`);
   - at least 2 s between requests;
   - re-read `robots.txt` at every ingest;
   - stop and ask George if `robots.txt` changes.

3. **Analysis Brief v2.0** was approved by George on 2026-12-03.

Rejected:
- **A pooled pro-vs-opposition share.** With four pro-government outlets and two opposition, one pooled
  share averages the majority side and hides the 4:2 imbalance; comparisons stay per outlet, or per side
  with the outlet counts shown.
- **The agent assigning any leaning.** Leanings are editorial judgements and remain George's; the agent
  only records them.

Consequences: the six outlets now split **four pro-government (Imedi, Rustavi 2, POSTV, GPB) against two
opposition (TV Pirveli, Formula)**, so side comparisons must be per outlet, or per side with outlet counts
shown — never a pooled share that hides the 4:2 imbalance. Formula moves from headline-only to full text
subject to the conditions above. SPEC-020 implements the new outlets, their leanings, and Rustavi 2's
leaning; it stays in `planning` until George approves it. Revisit if: Formula objects to full-text ingest,
or its `robots.txt` is clarified.

---

## D-049: GPB's own `witv/posts` feed is accepted as FR-8's mechanism for GPB

Status: Accepted (2026-12-04). Recorded by the agent at George's direction. The substitution had already been
implemented and marked "George may veto the substitution" in SPEC-020's Implementation Status; George accepted
it instead of vetoing it.

Context: SPEC-020 FR-8 gives each new outlet a discovery mechanism for walking back to 2026-10-01. Its GPB row
named archive pages (`/arqivi/`) and category sections (`/akhali-ambebi/<category>/`). Measured 2026-12-04,
neither paginates: `/arqivi/` is a category index with no direct article links, `/akhali-ambebi/page/2/` and
`/page/100/` re-serve the same ~147 links, every Yoast/WP sitemap variant returns HTTP 500, the WordPress date
archives (`/2026/12/03/`, `/2026/10/01/`) return 404, and `wp/v2/news` and `wp/v2/types` return 404. What the
outlet's own listing markup declares is a feed:
`<div data-latest-news-feed data-endpoint="https://1tv.ge/wp-json/witv/posts" …>`. It returns twelve items per
call (a larger `per_page` is ignored), newest first, each carrying `post_permalink` and `post_date_gmt`;
`offset=6000` reaches 2026-09-29. The walk (`gpb-feed`) therefore uses that feed, and the deviation was recorded
in SPEC-020 rather than made silently.

Decision:

1. **The `witv/posts` offset walk is GPB's FR-8 mechanism.** It supersedes the archive/category row instead of
   deviating from it. The walk keeps FR-5's two-second floor, FR-10's request cap, and the resumable cursor in
   `data/backfill/gpb.json` like the other two outlets.
2. **GPB's `published_at` comes from the feed's `post_date_gmt`**, so GPB cards carry minute precision under
   FR-9 without a per-article date fetch.
3. **If the feed disappears, changes shape, or stops carrying `post_date_gmt`**, GPB's ingest and backfill stop
   and George is asked. No further mechanism is substituted without a decision.

Rejected:
- **Vetoing the feed and leaving GPB unwalked.** The six-outlet window would become a five-outlet table, and GPB
  is its largest contributor by far (5,552 of the window's 10,239 publications, ~90 a day) — see
  `docs/COVERAGE-REPORT1.md`.
- **Waiting for a sitemap or a WP REST route.** Both were measured on 2026-12-04; neither exposes the `news`
  post type.
- **Trading the two-second floor for a faster walk.** The floor is FR-5's, not a tuning parameter.

Consequences: SPEC-020's FR-8 GPB row records the feed with this decision as its authority, and the substitution
is no longer marked for veto. The feed is the outlet's own published interface, so the walk requests nothing the
site does not offer its readers. The GPB walk cost **6,556 requests** — 492 feed calls (offset 0 … 5,904, twelve
items each) plus an article fetch per publication for full text, counted across every resumed chunk — and reported
`complete` with `oldest_date = 2026-09-30`. Revisit if: `witv/posts` is dropped or reshaped; or another outlet
needs the same kind of substitution, which is its own decision, not this one applied by analogy.

## D-050: George's answers to SPEC-023's five open questions; the extractor change is approved with a single-version body cache

Status: Accepted (2026-12-05). Recorded by the agent at George's direction. SPEC-023 itself stays at `planning` —
approving a spec is a separate act, and only George sets `SPEC-023.status` to `approved`.

Context: SPEC-023 (§9) put five questions to George rather than deciding them in code: Rustavi 2's `robots.txt` names
only a Googlebot group, Imedi's archive can be walked card-only or article-per-card, the Rustavi 2 low-yield defect
needs a change to the shared body extractor, the walks could cache bodies as they store, and the 2026-10-01 window
start may not be reachable on every outlet. The extractor question is the loaded one: `extract_body` is shared, the
cache holds **333 bodies** written by the current rules, and `data/web-body/` carries no version of any kind
(measured 2026-12-05), so a change made quietly would leave a corpus that cannot be told apart from itself.

Decision:

1. **Rustavi 2's `*/date/*` disallow is honoured anyway** (A1). Read literally under RFC 9309 no group names this
   agent and nothing is disallowed; the project still never requests a path matching it. Reading a robots file as
   inapplicable because a `*` group is missing is the cleverness SPEC-020 FR-5 exists to prevent.
2. **Imedi is walked card-only** (A2): `?page=N` to ≈ page 695 (≈ 23 min at the 2 s floor) storing dated headlines,
   with bodies arriving later through the shared `gtaf ingest-web --bodies` pass. Switching to article-per-card is an
   Ask First boundary, not a tuning change — it multiplies the request count by ~20.
3. **The extractor change (SPEC-023 FR-7) is approved inside SPEC-023**, with two conditions and one measurement, all
   binding: it is implemented and tested **before** the full body pass; the 333 cached bodies are **re-fetched** with
   the new extractor and **the extractor version is recorded per cached body**; and the **no-body rate per source is
   measured on the same 25-article sample before and after** (Imedi 7/25, POSTV 8/25 as measured today).
4. **Body caching inside the walks is approved** (A4): the walks write each fetched article's prose as they store it,
   which closes the STATUS follow-up that the backfill path needs a second pass.
5. **The window start stays 2026-10-01** (A5); an outlet that cannot reach it reports the shortfall as
   `coverage_from`, never as an estimate.

Rejected:
- **A separate spec for the extractor change.** It is inseparable from the backfill that triggers it: the 333 bodies
  must be re-read before the pass, so the ordering lives with the walks, in SPEC-023's required-order section. A
  separate spec would have let the change land after the pass.
- **Re-fetching without recording a version.** The cache would stay a mix with no way to prove it is not one.
- **Leaving the 333 bodies on the old extractor.** Every future body figure would then rest on two extraction rules,
  and FR-7 changes the text of every outlet sharing the teaser rule (POSTV, GPB, Formula included), not only Rustavi 2.
- **Filling Imedi's missing October with guessed or excerpt-derived dates.** A day not seen stays absent (FR-2).

Consequences: `write_once` keeps refusing to overwrite a body — the version re-fetch is the single, bounded exception,
and it refuses any publication that has a `publication_topics` row (0 rows today, so all 333 are replaceable). No
schema change: the version lives beside the body in the cache (FR-13), never in a table. The full body pass may not
start until the cache is single-version, and its run reports the version distribution it read. If a fit runs before
the re-fetch, only unfitted bodies may be re-fetched and the document must state the split rather than average two
versions. Revisit if: a fit runs first; the extractor changes again (bump the version, repeat the FR-14 measurement);
or Imedi's article bodies turn out to be needed per publication, which reopens A2 as its own decision.

## D-051: The two Windows scheduled tasks are disabled while broadcast collection is frozen

Status: Accepted (2026-12-05). Recorded by the agent at George's direction. George disabled both tasks; the agent
verified the state (`Get-ScheduledTask` → `GTAF daily collection: Disabled`, `GTAF daily validation: Disabled`) and
did not change any trigger, action or principal.

Context: two Task Scheduler entries drove the pipeline unattended — **`GTAF daily collection`** (02:30 daily, YouTube
broadcast captions through `scripts/run_daily_collection.ps1`) and **`GTAF daily validation`** (04:00 daily,
`scripts/run_daily_validation.ps1`). Broadcast collection has been frozen since D-033, so the collection task cannot
succeed: its last recorded run returned **result 1 (failure)** on 2026-12-05 08:44 — a fired-late 02:30 run, and the
wrapper script maps the two *expected* non-zero exits (4 = database locked, 5 = YouTube-blocked) to 0, so a 1 is a
real error rather than either of those. The 04:00 validation task's last result was 0.

The second reason is contention. The database has exactly one writer and a lock collision fails loudly (exit 4, D-005).
SPEC-023's web walks run for hours per outlet and hold that writer for the length of each bounded run; a 02:30 or 04:00
task firing mid-walk would either fail itself or abort the walk. Two unattended jobs racing for one file is not a
schedule, it is an intermittent failure with no owner.

Decision: both tasks stay **Disabled**. Nothing is scheduled on this machine, web collection is manual (a daily web
ingest is SPEC-024's subject, and scheduling it is that spec's separate act), and a long walk may therefore run
unattended without a second process reaching for the database.

Rejected:
- **Keeping collection enabled and letting the lock collision sort it out.** The collision is loud by design, but it
  would abort whichever job lost, hours into a walk, with nobody watching.
- **Rescheduling to a quieter hour.** There is no quiet hour: a walk is 2–4 hours per outlet and the runs chain.
- **Deleting the tasks.** They are the record of how this pipeline was driven and they carry the working action,
  principal and log path; re-enabling is one command, recreating them is guesswork.

Consequences: broadcast collection stays frozen (D-033) and its corpus does not grow; validation likewise. No scheduled
job writes `logs/app.jsonl`, so a gap in that log is expected rather than a symptom. Revisit if broadcast collection is
reopened: re-enable both tasks only after re-checking the YouTube block (SPEC-010) and confirming no walk is running.


## D-052: A rate block rests the outlet for the chain session; Rustavi 2 walks at a 6 s floor

Status: Accepted (2026-12-07). Recorded by the agent. The rule is entirely in code -- `application/politeness.py`,
a cooldown marker on the backfill cursor, and `RateLimitError` raised by the fetcher. No requirement is reversed;
this adds a politeness guard the backfill was missing.

Context: on 2026-12-06 the SPEC-023 backfill walked Rustavi 2 into an HTTP 429 and kept walking into it. The walk had
no memory of the block: each process started fresh, fetched the same page, got 429, stopped, and the next process (and
the schedule) immediately tried the same page again. A single block never turned into a pause. The log shows the
first 429 at **2026-12-06 20:57:35 local** and the last blocked run ending **21:57:23Z** -- about 60 consecutive runs
across ~1 hour, each spending a request only to be refused. That is the defect: a host that asked for quiet received
a steady drumbeat of requests instead.

The immediate cost is the measured hour of wasted requests. The structural cost is the one that matters: any outlet
can rate-limit, and none should be walked back into the wall for the length of a chain session.

Decision:
- The fetcher maps **HTTP 429 and 503** to a new `RateLimitError` (a subclass of `HttpBlockedError`) and reads
  `Retry-After` -- delta-seconds or an HTTP-date -- into `retry_after`. A **403 stays a plain `HttpBlockedError`**: a
  rate block and a permission block are different facts and are not conflated.
- When a rate block ends an outlet's run, the run writes `rate_limited_at` (the run's instant) and the outlet's
  `retry_after` onto that outlet's backfill cursor. The cooldown is `RATE_LIMIT_COOLDOWN` (6 h) measured from
  `rate_limited_at`. Because it lives on the cursor, it survives the process: a later run reads the marker, not the
  exception.
- A run that starts inside the cooldown spends **zero requests** -- no listing head, no article page -- and returns
  the resume instant. The chain skips the outlet and moves to its next step rather than resuming the wall.
- A **clean run clears the marker**, so the outlet is walked normally next time; the cooldown is not a permanent block.
- A per-outlet delay floor (`OUTLET_DELAY_OVERRIDES`, currently `rustavi2` at 6 s) is applied through `delay_for`,
  which returns the larger of the caller's `--delay` and the floor. A manual delay can slow an outlet further, never
  speed a resting one.
- Every stop path funnels through `_Counters.record_stop`, so no branch can record a rate block without arming the
  cooldown, and a distinct `ingest.source_rate_limited` event is logged alongside the existing `ingest.source_stopped`.

Rejected:
- **Treat 429 like 403 and just stop the walk.** That is exactly the observed defect: stopping the process does not
  stop the next process, and the chain retries within the hour.
- **Sleep inside the process for the cooldown.** A 6 h sleep holds the single database writer and blocks the rest of
  the chain; the other outlets are ready to walk now.
- **Exponential backoff on the same page.** Still spends requests against a host that asked for quiet, and still
  cannot distinguish "slow down" (429/503) from "go away" (403).
- **Guess a Retry-After when the header is absent.** "Never guess a classification": a 503 with no header records no
  number and rests for the project's own floor.

Consequences: a 429 or 503 now costs one refused request and then six hours of silence for that outlet, and the
chain's remaining steps run instead of being blocked on a wall. The cooldown is per outlet, so one resting outlet does
not stall the others. Revisit if outlets still rate-limit inside a normal session at the delay floor -- the floor or
the cooldown length is then the lever, not the mechanism.

## D-053: The first deliverable is a one-month pilot; the two-month cadence resumes after it

Status: Accepted (2026-12-09). Decided by George in session. **Supersedes D-003's first-window wording only**: the
two-month cadence, the six-reports-a-year rhythm and the M6 requirement for fixed-length comparison periods all
stand as D-003 wrote them.

Context: D-003 fixed a report every two months, and named its own cost -- "the first report's period [is] a silent
assumption". Nobody since has said which window is the first one, so the assumption stayed silent while the corpus
grew. It can no longer stay silent: the corpus starts 2026-10-01 and its first month is not uniform. Imedi holds
**no publication dated 2026-10-01 ... 2026-11-03** (SPEC-022 A1 §2.1; measured 2026-12-09, its first November
publication is 2026-11-04 11:13), and the one route that reaches into that hole is partial and decaying (SPEC-023
§10.2: the Internet Archive's index holds ~a quarter of it, and an id listed on 2026-12-07 already answered "news
not found" on 2026-12-09). A first window of 2026-10-01 ... 2026-11-30 would therefore lead with a month in which
the largest pro-government outlet is silent for a reason that is ours, and every later "change versus previous
period" figure would inherit that hole as its baseline.

Decision:

- The **first deliverable is a pilot report for 2026-11-01 ... 2026-11-30** -- one calendar month, all six outlets.
- **Bimonthly reports follow from 2026-12-01 ... 2027-01-31**, then every two months (2027-02-01 ... 03-31, and so
  on): D-003's cadence resumes at the second report.
- **The pilot is the baseline period.** "Change versus the previous period" in every later report compares against
  2026-11-01 ... 2026-11-30. No period before it is a baseline, and the pilot itself carries no change figures.
- **Imedi's 2026-11-01 ... 11-03 gap is stated, never filled by estimate.** The pilot reports Imedi on 27 of the
  30 days and names the three missing ones in its coverage block. Rows recovered later through the Internet Archive
  carry `discovery_source = archive` and are **excluded from every pilot share** (SPEC-023 §10.2 route A, which
  George approved for exactly this purpose on 2026-12-09).
- **The window is a parameter.** Neither window is hardcoded: the pilot month and the two-month periods are
  arguments to the same run, and every figure carries its window (SPEC-022 FR-6/FR-20, SPEC-019 field 9).
- In the report series **the pilot is report 1**, which is what "the baseline period" means in SPEC-019 and in
  ANALYSIS-BRIEF §6: reports 1 and 2 carry no narrative cards, report 2 (2026-12-01 ... 2027-01-31) is the first
  "change versus previous period" report, and cards begin with report 3 (2027-02-01 ... 03-31).

Rejected:

- **First window = 2026-10-01 ... 2026-11-30** (D-003 read literally, two calendar months). Its first half is the
  month the pipeline cannot see Imedi in, and that footnote would be carried by report 1 and by every comparison
  measured against it.
- **Leave the baseline implicit** ("report 1 is whatever the first report turns out to be"). The baseline is the
  denominator of every change figure; an implicit baseline is the silent assumption D-003 already priced.
- **Wait for October to be filled, then report two months.** The fill is partial (~a quarter, SPEC-023 §10.2.3), it
  decays day by day, and waiting spends reachable history to protect a window shape.
- **A separate "pilot" that is not report 1** (so numbering starts clean at 2026-12-01). It would leave the project
  with two baselines -- the pilot's and report 1's -- and no rule for which one a change figure means.

Consequences: the pilot window holds **13,072** six-outlet publications measured 2026-12-09 (12,797 with a cached
body, 97.90 %; five of the six cover all 30 days, Imedi 27), so a one-month pilot is a smaller denominator than a
two-month report and every share must show it. D-003's fixed-length rule applies to every comparison from report 2
onward, where every window is two months; the **single** exception is report 2 versus the pilot, which compares a
two-month window against a one-month baseline -- **shares are comparable, absolute counts are not**, and that
asymmetry is stated wherever the two are placed side by side. `docs/COVERAGE-REPORT-PILOT.md` is the pilot's
coverage evidence; the first real topic fit runs on this window once the §4.3 measurement settles `EMBED_STRATEGY`
and `FIT_SAMPLE`. Revisit if: the audience wants the pilot repeated on a two-month window (then report 2's change
figures would need re-basing), or if Imedi's October gap is ever filled far enough that a 2026-10-01 baseline
becomes the better one -- that would be a new decision, not a reinterpretation of this one.

## D-054: Route A fills Imedi's October gap — archive-discovered rows, marked and kept out of pilot shares

Status: Accepted (2026-12-09). Decided by George in session, on the evidence recorded in SPEC-023 §10.2 (the
amendment text was written the same day; §10.2.6 is the decision). No approved requirement is reversed: this adds a
discovery mechanism (SPEC-023 FR-17) in front of the article-page read FR-16 already approved.

Context: Imedi has **no publication dated 2026-10-01 ... 2026-11-03**. Four routes were measured (§10.2): the id
route is **dead** — every URL shape answers HTTP 200 with a Next.js shell that carries no `<h1>`, no stamp and no
prose, and only the exact slug serves an article; the live id walk can therefore store undated empty rows, which is
worse than a gap (route C). The sitemap route reaches 2026-10-05 and no further, and its tail drops (route D). The
Internet Archive's CDX index, by contrast, holds **1,298 distinct article ids / 1,547 URLs inside the hole's id band
(476,269 … 480,815)** — about a quarter of the missing month — with those pages captured while they were live.

Decision:

- **Route A is the route.** The saved CDX URL list is the discovery source; each URL is fetched **at the live
  outlet**, politely (2 s, robots honoured, D-052's 429/503 cooldown), and the page's **own** stamp and body are
  stored through SPEC-023 FR-16.1/16.3. `web.archive.org` is never requested for a page: the Archive supplies the
  list, not the text.
- **Every such row is marked `discovery_source = 'archive'`** (migration 020, default `native` so no existing row
  needs a backfill) and **excluded from every pilot share** ([D-053](#d-053-the-first-deliverable-is-a-one-month-pilot-the-two-month-cadence-resumes-after-it)):
  the pilot's denominator stays the corpus the outlet's own mechanisms reached.
- **An absent page is a hole, not an undated row** (FR-17.1): the A1 template check applies, and the capture
  timestamp is never used as a publication date (FR-17.2).
- **Five mid-band ids are replayed before the walk** (477,xxx … 480,xxx). The two October articles measured were
  both 2026-10-05 ids — the one October day the corpus already covers — so the behaviour across the days that are
  actually missing is still untested.
- **Sequencing:** the SPEC-022 §4.3 measurement finishes first (it owns the machine and decides the method), then
  this walk in four capped runs of ~400 requests, then the first topic fit on the pilot window.

Rejected:

- **Route B (replay through `web.archive.org`)** — the decode probe was never run (George's limit was index queries
  only), it would make a second host the source of the text, and archive.org answers 429 to polite clients at this
  cadence. Kept in the record as the fallback for the remainder if A's yield disappoints.
- **Route C (synthesize URLs and walk the id space)** — measured dead: 4,416 requests for shells, and the shells
  would store undated rows with no prose, i.e. invent a corpus.
- **Route D alone** — it cannot reach 2026-10-01 ... 10-04 at all.
- **Wait for a better source.** An id captured on 2026-12-07 answered "news not found" by 2026-12-09; the list is a
  decaying asset and waiting spends it.

Consequences: about a quarter of Imedi's missing month becomes dateable evidence, and it does **not** change the
pilot's figures by construction — the pilot reports Imedi on 27 of 30 days either way (D-053). The recovered rows are
reported beside the pilot, never inside it, which is also the honest way to present them: they are a sample of what
the outlet published, not an equally-sampled corpus. Revisit if: route A's live yield falls below roughly half the
list (the decay is then faster than the walk, and route B's probe becomes the next measurement), or if it recovers
enough to justify offering George a re-based 2026-10-01 baseline — a new decision, not a reinterpretation of D-053.

## D-055: The web agenda embeds whole articles and is fitted balanced — `chunk_mean` + `balanced`

Status: Accepted (2026-12-09). Decided by George in session, on the §4.3 measurement that finished 2026-12-10 00:37
(`docs/WEB-TOPIC-EVAL.md` §3–§5, `logs/web-topic-eval.md`). Settles the last two provisional values of SPEC-022 §5
(`EMBED_STRATEGY`, `FIT_SAMPLE`), which §4.3 step 6 requires a `decisions.md` entry to fix.

Context: the measurement ran once, on the widest window the corpus holds (2026-10-01 … 2026-11-30, **19,797**
publications with a cached body, model `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`). Its
decisive input fact: the embedding window is **128 tokens** and **97.2 %** of bodies exceed it (median body 1,706
characters), so `title_lead` truncates nearly every article to its opening few hundred characters. The strategies,
same publications, same seed:

| strategy | topics | outlier rate | median topic size | wall s |
|---|---:|---:|---:|---:|
| S1 `title_lead` | 123 | 42.1 % | 54 | 1,783.6 |
| S2 `chunk_mean` | 139 | 33.6 % | 58 | 8,842.4 |
| S3 `title_only` (control, never stored — D-042) | 110 | 42.3 % | 64 | 687.3 |

`title_lead` vs `chunk_mean` assignment stability: **19.7 %**. The fit sample, measured on `title_lead` with a
balanced cap of **692** (4,184 of 19,797 publications): pooled **123 topics / 42.1 % / median 54**, balanced **28
topics / 27.5 % / median 66**; pooled-vs-balanced stability **18.6 %**. Per-outlet outlier rates under the two
samples (pooled → balanced): formula 37.7 → 27.9, gpb 36.5 → 25.3, imedi 39.2 → 26.3, netgazeti 38.7 → 22.6, postv
49.6 → 22.0, publika 0.0 → 0.0, rustavi2 40.3 → 30.8, tvpirveli 52.4 → 33.2 — a lift for every outlet, including
the largest.

Decision:

- **`EMBED_STRATEGY = "chunk_mean"`.** The whole article is what the agenda clusters on; a strategy that embeds
  only the first 128 tokens of 97 % of its inputs is measuring openings.
- **`FIT_SAMPLE = "balanced"`.** Every outlet's per-outlet outlier rate falls and the largest outlets fall with
  them; the cap stays derived at run time (`FIT_BALANCED_CAP = largest outlet count ÷ outlets`, SPEC-022 §5) rather
  than being pinned to this window's 692.
- **The combination was not measured directly.** `balanced` was measured on `title_lead`, not on `chunk_mean`; the
  first real fit on the pilot window **is** its measurement, and it is reported as such.
- **Pre-registered fallback.** If the first fit's overall outlier rate exceeds **27.5 %** (the `title_lead` +
  `balanced` row), the fit is repeated as **`title_lead` + `balanced`** and both numbers are reported before
  anything else is built on the agenda. The threshold is fixed here, before the run, so it cannot be chosen after
  seeing the result.
- **Both switches stay one line each** in `application/methods.py`, beside `ACTIVE_SEG_METHOD`, and the values used
  are recorded on every run (`runs.params_json`, `method_version = webtopic-<model>-<strategy>-1`).

Rejected:

- **`title_lead`** — 42.1 % outliers and the best stability figure is *against* the full-text strategy (19.7 %
  identical), so the agreement it needs to claim is not there; on 97.2 % of inputs it reads the lede.
- **`title_only`** — the control, refused as an agenda since D-042.
- **Waiting for a `chunk_mean` + `balanced` measurement before choosing** — the balanced comparison already took
  the machine for its own fit, and George's rule is that the first real fit is the measurement of the pair.
- **Choosing `pooled` because it was measured on both strategies** — pooled is 42.1 % outliers and is largely the
  vocabulary of the largest outlet (§4.3 step 5); being *measured* is not the same as being *better*.

Consequences: the first real fit (pilot window 2026-11-01 … 2026-11-30, native rows only, D-053) runs with
`chunk_mean` + `balanced` and takes hours rather than minutes on this CPU (the measurement's `chunk_mean` fit was
8,842 s for 19,797 publications), which is the price of embedding whole articles once per fit. Its outlier rate is
checked against the 27.5 % fallback above; its numbers and the 20-topic G3 sample go to
`docs/WEB-TOPIC-EVAL.md` and `docs/WEB-TOPIC-COHERENCE.md`, and **no topic figure is published while G3 is
pending** (SPEC-022 FR-19). Revisit if: the fallback triggers, or if G3 finds the clusters are templates rather
than subjects, in which case the text strategy is the first lever and the model second.

## D-056: G3 FAIL on the pilot fit — the web topic clusters are not yet subjects

Status: **Recorded by George, 2026-12-11.** The verdict on run `9997e97f…` (pilot window 2026-11-01 … 2026-11-30,
`chunk_mean` + `balanced`, 16 topics, 10,333 assignments). This is SPEC-022 FR-18/FR-19's whole-run verdict, the
first one recorded; it replaces the *pending* state of that run and says nothing about any later fit.

Verdict: **G3 FAIL — no topic figure is published from this run.**

Per topic, as George judged them from `docs/WEB-TOPIC-COHERENCE.md` (topic ids are that file's ids):

- **Coherent subjects** — 2, 4, 9, 8, 7, 11, 15, 13. Together roughly **22 %** of the run's assignments.
- **Template / mixed / incoherent** — 0 (the giant topic, mixed), 1 (a catch-all, incoherent), 3, 6, 5, 12,
  14 (a condolence template), 10 (carries the `1tvმეცნიერება` channel tag).

Diagnosed causes, in the order they cost the most:

1. **The fit sample was too small for the corpus.** `balanced` capped each outlet at 692, so the clustering saw
   2,318 publications and then assigned 10,333. Four outlets' full output had to land in clusters shaped by a
   fifth of their vocabulary, and the largest cluster absorbed 41 % of the corpus — a catch-all is what a sample
   that thin produces.
2. **Outlet boilerplate was inside the text that was embedded.** Title suffixes (`| TV პირველი - …`,
   `| Rustavi2`), hashtags and channel tags (`#1TVSPORT`, `1tvმეცნიერება…`), and undecoded HTML entities
   (`&nbsp;`, `&quot;`) carried no subject but plenty of shared vocabulary, and the per-topic term lists show
   them.
3. **The G3 sampler flattered the clusters it was meant to test.** It printed the newest headlines only, so a
   template that recurs daily (a condolence notice) looked like a subject seen three times on one day, and a
   catch-all looked varied because its newest members differ.
4. **Exact duplicates inside an outlet** (the same wire text republished under several ids) were fitted as
   independent observations, inflating whichever cluster matched them — and they are one document, not several.

Decision: the fit is re-run under **SPEC-022 Amendment A4** (approved by George, 2026-12-11), which cleans the
text before embedding and c-TF-IDF, collapses exact within-outlet duplicates for the fit, raises the balanced
cap to 2,000 per outlet with `min_topic_size` 15, and replaces the G3 sample with two representative documents
plus five random headlines per topic and the outlet mix. G3 is then re-run on the new fit; **this verdict is not
a statement about that fit.**

Rejected:

- **Publishing the eight coherent topics as the agenda** ("G3 conditional" in reverse). Fourteen of sixteen
  judged topics fail, and the eight that pass hold 22 % of the assignments: a conditional agenda built on this
  fit would describe a fifth of the corpus and would still be shaped by the template clusters the sampler hid.
- **Re-labelling only** — the labels were not the defect; the clusters were.
- **Switching the embedding model first** — the text strategy (D-055) and the sampling defects above are cheaper
  levers and are the ones the evidence names.

Consequences: FR-19 stays in force — no topic figure from run `9997e97f…` may appear as a finding in any report.
`docs/WEB-TOPIC-COHERENCE.md` is regenerated by the A4 refit, and the new sample goes back to George for a second
G3 verdict, recorded as its own entry. The A4 changes are method changes, so the refit's `method_version` and
`chunker_version` differ from this run's and the two fits are never compared as if they were the same method.

## D-058: G3 on the A4 refit — NOT PASSED YET, and the defect is GPB's section labels

Status: **Recorded by George, 2026-12-12.** The verdict on run `4b591d54…` (window 2026-11-01 … 2026-11-30,
`chunk_mean` + `balanced` under A4, 127 topics, 12,769 distinct documents). It replaces the *pending* state of that
run and says nothing about any later fit.

Verdict: **not passed yet.** 15-16 of the 20 sampled topics are coherent subjects — about **80 %** of sampled
assignments, against 8 of 16 (~22 %) for the fit A4 replaced.

The defect that survives: **GPB section labels survive cleaning.** `მთავარი პოლიტიკა` and `მთავარი მსოფლიო` appear
among the top terms of topics 1, 5 and 14, which are 95-100 % GPB. The label is what the cluster matched on, so GPB's
coverage of a subject splits away from the same subject in the other outlets — topic 14 against topic 11. Topic 12 is
a condolence genre carrying a wrong label.

Diagnosed cause: A4 removed the boilerplate it *named* (title suffixes, hashtags, channel tags, entities). GPB's
section label is printed inside its own page text and was never named, and no hand-written list keeps up with an
outlet that prints another one. The rule has to come from the window.

Decision: the fit is re-run under **SPEC-022 Amendment A5** (approved by George, 2026-12-12), which measures
per-outlet boilerplate from the window itself — n-grams of 1-4 tokens present in at least 20 % of one outlet's
documents and at most 1 % of every other outlet's — strips them before embedding and c-TF-IDF, shows the list per
outlet in `docs/WEB-TEXT-CLEANING.md` for review, and bumps `CHUNKER_VERSION` to 3 and `text_cleaning` to `a5-v1`.
The amendment was implemented tests first.

Amended the same day, after the first measurement run: an outlet with fewer than **50** documents in the window
(`BOILERPLATE_MIN_OUTLET_DOCUMENTS`) is not measured and not used as a comparator, and its text is left intact. At
n = 1 the rule degenerates — publika's single article made every word of it 100 % of that outlet, 1,660 "phrases"
were listed, and stripping reduced the body to one token. The floor is a property of the measurement: an outlet
below it is reported as *not measured* with its document count, never as *measured and clean*.

Amended again after George's review of the measured list (**SPEC-022 §A5.5**): the rule considers n-grams of **2-4**
tokens — a single token is never stripped automatically, however often it recurs — the byline date stamp
(`უკან 11 დეკემბერი 2026, 23:09`) is removed by a pattern in every window rather than by a measured token, and the
phrase list a fit strips is frozen under `data/boilerplate/` with its `sha256` in `runs.params_json`, so a pilot
report cites a list no later window can move. `CHUNKER_VERSION` becomes **4** and `text_cleaning` becomes `a5-v2`.

Amended a fourth time on George's approval of GPB's **numeric** stamp (**SPEC-022 §A5.6**, 2026-12-12): the shape
`10:51, 01.11.2026` is removed by its own pattern, anchored on the clock time and the dotted date, because 5,899 of
GPB's 5,945 cached bodies carry it and no body of any other outlet carries it at all. `CHUNKER_VERSION` becomes **5**
and `text_cleaning` becomes `a5-v3`. This cleaning is **frozen for the pilot and every later window**; any further
change needs a new decision.

Rejected:

- **Naming GPB's labels in the cleaner** — the same fix as A4 that just failed: a list of strings cannot cover an
  outlet's whole vocabulary of furniture, and the next label is invisible until G3 catches it again.
- **Dropping GPB's body text, or fitting GPB separately** — the comparison across outlets is the deliverable
  (FR-1); the defect is the text, not the outlet.
- **Accepting the fit at 80 %** — three of twenty topics are still one outlet's furniture, and the two that split a
  shared subject (14, 11) misstate the agenda even where each half is internally coherent.

Consequences: `docs/WEB-TOPIC-COHERENCE.md` is regenerated for the lower-outlier strategy and the count of topics
that are ≥ 90 % one outlet is reported beside it, so the next G3 reads the same arithmetic as this one. FR-19 stays
in force — no topic figure from run `4b591d54…` or from the A5 fits is published while G3 is open. The verdict on the
A5 fit is recorded as its own entry.

## D-057: The A5 side-by-side — `chunk_mean` + `balanced` keeps the lower outlier rate, and this cleaning is frozen

Status: Accepted (2026-12-12). Decided by George in session on the A5 side-by-side SPEC-022 §A5.4 requires: both
strategies re-fitted on the pilot window under the **a5-v2** cleaning, identical settings, each run citing its own
frozen phrase list. It settles the strategy the pilot fit uses and closes D-055's pre-registered fallback.

Context: A5 changed the text the model reads (§A5.5: 2–4-token measured strip, byline date stamps removed by
pattern), so the D-055 comparison could not be assumed to survive it. Window **2026-11-01 … 2026-11-30**, native
rows only (D-053): 13,105 stored publications, **12,829** with a cached body (97.9 %), 9,175 in the `balanced` fit
sample, 12,829 assigned, 276 without a body left untopiced (FR-5). Model
`sentence-transformers/paraphrase-multilingual-mpnet-base-v2`, seed unchanged, no provider (`--provider` omitted), so
labels are NULL and the runs cost nothing.

| | `chunk_mean` + `balanced` | `title_lead` + `balanced` |
|---|---|---|
| run | `bcf0ad950c8b4ef7be85108905fc2147` (14:15:10–15:38:21) | `dc9142f802f64bcfad374beed942d916` (15:38:22–16:10:59) |
| topics that survived the floor | **128** | 112 |
| outliers of 12,829 modelled | 4,248 | 4,645 |
| outlier rate | **33.1 %** | 36.2 % |
| texts cut at the embedding window | **0.0 %** | 64.1 % |
| duplicate rate (FR-10) | 0.63 % | 0.63 % |
| body coverage (floor 75 %) | 97.9 % | 97.9 % |
| topics ≥ 90 % one outlet | **0 of 128** | **0 of 112** |
| wall time | 83 min | 33 min |

Each fit measured and stripped the list for the text **it** reads: `chunk_mean` froze
`data/boilerplate/b5230af5e0e2fe7f.json` (sha256 `b5230af5e0e2fe7f2d50dfe962fafd1000f60a6fc6ef1559c95089d4c8970b0f`;
gpb 433 phrases, postv 21), `title_lead` froze `data/boilerplate/15365edec5429c73.json` (sha256
`15365edec5429c7326aff8e8e344ff46b01422655c63f3010f0bf8739b460309`; gpb 44, postv 21). The detector runs on the
strategy's rendered text, and `title_lead` keeps only `TITLE_LEAD_CHARS` of a body, so a schedule block beyond that
cut is never proposed as a phrase — a difference of the strategy's window, not of the rule. Both runs are `a5-v2`,
`chunker_version` 4, and their `method_version` differs only in the strategy field.

The defect D-058 diagnosed is gone under both strategies: **no topic in either fit is ≥ 90 % one outlet**, against
three GPB-furniture topics in run `4b591d54…` under A4. The A5.5 strip and the date-stamp pattern did what the review
asked, so the strategy choice is decided on the remaining evidence — the outlier rate and what the model is fed.

Decision:

- **`EMBED_STRATEGY = "chunk_mean"`, `FIT_SAMPLE = "balanced"`** — D-055 stands unchanged, now measured under the
  cleaned text. The pilot fit runs on this pair.
- **D-055's pre-registered fallback is closed.** It required the pair to be repeated as `title_lead` + `balanced` and
  both numbers reported if the outlier rate exceeded 27.5 %. It is reported, at 33.1 % vs 36.2 %, and `chunk_mean`
  keeps the lower rate: no fallback switch.
- **The cleaning is frozen.** `a5-v3` (§A5.6, GPB's numeric stamp included) is the text of the pilot fit and every
  later window. Any further change to the cleaning needs a new decision — a window that re-cleaned its text after
  seeing its own topics would no longer be measuring the corpus.
- **The single-outlet count is reported beside every coherence sample** (`SINGLE_OUTLET_SHARE = 0.90`,
  `outlet_dominance`), counted over every topic of the run, not only the 20 sampled ones, so the next G3 reads the
  same arithmetic that cleared the A4 defect.

Rejected:

- **`title_lead`** — 3.1 points more outliers, 16 fewer topics, and 64.1 % of its documents are cut to the model's
  first 128 tokens; the fit that reads whole articles is the fit whose topics can be about the article. Its 50-minute
  saving per fit is not a criterion on a machine that fits once per window.
- **Choosing on stability between strategies** — the two fits partition the corpus differently by construction
  (§4.3 step 3, D-055); agreement cannot rank two genuinely different inputs.
- **Keeping the A4 boilerplate rule without re-measuring** — the phrases are window evidence, and a rule whose effect
  is unseen under the new text would have left the G3 question open.
- **Re-cleaning the text per report** — the cleaning is frozen at the fit that produced the figures; a per-report
  clean would make two reports of one window incomparable.

Consequences: the pilot fit is `chunk_mean` + `balanced`, `a5-v3`, window 2026-11-01 … 2026-11-30, no provider, and
its cold run re-embeds every publication under `chunker_version` 5. `docs/WEB-TOPIC-COHERENCE.md` is regenerated from
that fit with the ≥ 90 %-one-outlet count and list, and FR-19 still keeps every topic figure out of reports until
George records G3 — his verdict is the next entry, not this one.

## D-059: G3 PASS on the A5 pilot fit — the pilot's topics are subjects, with recorded limits

Status: **Recorded by George, 2026-12-12.** The verdict on run `8585f1fb18ae44a5b64c442bdea3a0e7` (window
2026-11-01 … 2026-11-30, `chunk_mean` + `balanced` under A5, `a5-v3`, chunker 5, 122 topics, 8,500 assigned
publications). It replaces the pending state of that run and says nothing about any later fit.

Verdict: **PASS.** 20 of 20 sampled topics are *coherent subject*; none is *template/mixed* and none is
*incoherent*. No topic of the run carries 90 % or more of its publications from one outlet (0 of 122, D-057's
count). The defect D-058 diagnosed — GPB's section labels surviving into the clusters — is gone under the measured
per-outlet cleaning of D-057, so the pilot corpus measures subjects rather than outlets' furniture.

Recorded limits, which every figure from this run must carry:

- **Only the 20 largest topics were judged** — 4,102 of 8,500 assigned publications (48.3 %). The remaining 102
  topics (4,398 assignments) were not read, and no claim is made about them.
- **The outlier share is 33.7 %** — a third of the window's publications fall to the outlier bucket and carry no
  topic. That is a property of the fit, not of the sample, and the hierarchy step inherits it.
- **No label has been generated** — `label_ka` is `NULL` for all 122 topics, so every heading in the G3 file reads
  "no label". Labels are checked separately before any report prints them (FR-16 keeps a keyword guess out of the
  heading).
- **The sample was rebuilt, not re-fitted** — after the fit's own document write was refused, the sample was
  rebuilt from the stored run (`gtaf agenda-coherence --run 8585f1fb…`, SPEC-022 A5.7) with the run's own stored
  vectors judging representatives, so it is the sample the fit would have written.

Merge candidates George hands to the hierarchy step (his, not the agent's): topics **1 and 4** (the Ponichala event
and the condolences that followed it) and topics **10 and 17** (police/crime). They are candidates for the theme
level, not merges performed in the topics.

Rejected: none — the verdict is a pass, and a conditional verdict (named topics excluded) would have required a
topic whose figures are not published; the run has none.

Consequences: FR-19 is satisfied for this run — its topic figures may be cited, each with the limits above, and
the exclusion list is empty because the verdict is a pass and not a conditional. `docs/WEB-TOPIC-COHERENCE.md`
prints the verdict in place of the pending notice, quoted from `G3_VERDICTS_BY_RUN_PREFIX`
(`src/gtaf/domain/agenda.py`), so a regeneration cannot silently drop it. The next steps are DeepSeek labels for
the 122 topics and the hierarchy merge to roughly 20-30 themes; both are proposed to George, neither is run.

## D-060: labels for the pilot run, and the theme level deferred to A6

Status: **Recorded by George, 2026-12-12.** Two answers about what happens between the G3 pass (D-059) and the
pilot report.

**1. Labels are produced by a new command, DeepSeek first.** `gtaf agenda-labels --run <id> [--provider
deepseek] [--validator-provider gemini] [--relabel]` labels an already-stored run: it reads the run's own
`web_topics` rows and stored headlines, renders the fit's own prompt (`webtopic-label-v1`), and writes
`label_ka`/`label_en` plus the matching `publication_topics` labels through the existing gateway — `llm_calls`
cache, budget pre-flight before the first call, and `NULL` on an unparsable reply (FR-15, FR-16). It is a
labelling pass, not a method change: no assignment, vector or metric of the run is touched. All 122 topics of
run `8585f1fb18ae44a5b64c442bdea3a0e7` are labelled with **DeepSeek** (deepseek-chat), the vendor SPEC-022 §10
already names as the validator; measured cost for 122 prompts of ten terms and three headlines is
≈ USD 0.0157, worst case under USD 0.05.

**2. Cross-vendor validation is attempted once, on the 20 G3 topics.** Gemini re-labels the twenty largest
topics (FR-17's different vendor, D-010). **No retry**: if Gemini's free-tier quota is unavailable the run
records the agreement as `NULL` — *not measured*, never *zero* — and the check moves to a human instead.
`docs/WEB-TOPIC-LABELS-REVIEW.md` then lists, for each of those twenty topics, the proposed `label_ka` /
`label_en`, its top terms and its two representative headlines, with an empty verdict line (`ok` / `rename
to: …`). **A human-validated label is what the pilot report may publish**; an unread label is not published as
a topic's name (FR-16's rule, applied to a model that can be wrong in a fluent way).

**3. The theme level (hierarchy to ~20-30 themes) is deferred until after the pilot report.** No theme level
exists in SPEC-022; it is new scope that needs an amendment — *A6* — and three method choices that are
George's, not the agent's: the cut (fixed `k` versus a distance threshold), whether the two known must-links
are hard or soft, and whether a theme assignment is exclusive and whether themes are stored. Until he decides,
the pilot reports **the 20 G3-judged topics plus an "other topics" line** and the **33.7 % outlier line**, and
the merge candidates he noted — topics **1 + 4** (Ponichala and the condolences that followed) and **10 + 17**
(police/crime) — stay recorded as candidates handed to A6, not merges performed.

Rejected: labelling during a refit (the fit costs hours and the labels $0.016; re-fitting to get names would
confuse a labelling change with a method change); retrying an exhausted Gemini quota (SPEC-005 FR-5: a 429 is
not retried); publishing DeepSeek labels straight into the report (two vendors that never met, or a human who
did, must see the name first).

Consequences: the pilot run stops being "LABEL_KA NULL for all 122 topics" (D-059's third limit) and carries
names a person has read or an agreement figure, whichever the quota allows. A6 — not this entry — authorises
any theme level, and the 33.7 % outlier share stays visible in the pilot report either way.

---

## D-061: a report names its run, the validator reads JSON, and the Formula halt was not a rule change

Status: **Recorded by George, 2026-12-12.** Three answers and one read-only investigation, given after the pilot run
was labelled (D-060).

**1. A share figure names the fit it came from.** `gtaf agenda-shares` gains an optional `--run <id>`; without it the
command still reads the newest stored run, so nothing that already works changes. The pilot report must cite
`8585f1fb18ae44a5b64c442bdea3a0e7`, and "the newest run" stops being that run the moment a later fit is stored — a
number whose denominator is chosen by *when it was printed* is not reproducible (G-6). Selecting by id reads that
run's own window and its own `reportable` gate, so a named run that is not stored is a config error (exit 2) rather
than a silent fall back to a different fit. Built test-first: three use-case tests (named run, unknown id, the named
run's window) and two CLI tests (forwarded, and the flag omitted).

**2. The label validator accepts a JSON reply.** `parse_topic_label` keeps the `KA:` / `EN:` two-line format as
primary — it is what the prompt asks for — and, when neither line is present, reads a JSON object with a string
`label_ka` (and optional `label_en`), fences and surrounding prose tolerated. A non-string or blank `label_ka` is
**not** coerced: the label stays `NULL`, exactly as before (FR-16, "never guess"). Reason: every Gemini reply measured
on 2026-12-11 was `{"label_ka": …}`, so a line-only parser read all six as empty; had the sample reached ten, FR-17
would have reported a **0 % agreement built from a parsing failure**, which is the worst kind of wrong number — a
defensible-looking one. No new provider calls were made for this change; FR-17 stays `NULL` (six of twenty prompts
answered, no retry, SPEC-005 FR-5) and the human review of `docs/WEB-TOPIC-LABELS-REVIEW.md` remains the gate.

**3. Formula's "robots changed" was investigated read-only, and no rule had changed.** The 2026-12-11 daily run
refused Formula and exited 1. One `robots.txt` request (the project's own `GTAF-web-monitor/1.0` User-Agent, no other
Formula page fetched, no header or code change) returned a 156-byte file whose normalised sha256 is
`7584eb05d61aad5429d2a06af1e9a5311a81cb1bb1728d0e6f7f39b8e07ae924` — identical to `sources.robots_hash`, i.e. the file
we last accepted. Its rules are D-050's rules unchanged: `User-agent: *` disallows `/?m=46&kw`,
`/index.php?m=46&kw`, `/tag`, `/news/%`, `/video/%`, plus an `Allow: /` group for `facebookexternalhit` that does not
apply to us; `/News/<id>` and `/Category/All` are not disallowed under either reading. The refused read's body was
never stored, so a failed read and a file that changed and reverted cannot be told apart; a failed read is the
plausible one, because `robots_text()` maps any `FetchError` to `None` and the gate hashes that as
`ROBOTS_ABSENT_HASH`, making **unreadable** indistinguishable from **changed**. Evidence recorded in SPEC-024's
Implementation Status. **Nothing was changed**: whether that gate should separate the two states is George's
decision, and the refusal stands until he makes it.

**4. The judged documents stay as judged.** `docs/WEB-TOPIC-COHERENCE.md` is **not** regenerated: it is the evidence
D-059 passed G3 on, and a later fit's sample would describe a different run. `docs/STATUS.md`'s stale SPEC-024 row
(`planning`) is corrected to `approved` and merged, with the manual run's figures and the Formula finding.

Rejected: making `--run` required (breaks the existing read of the newest run for no gain); rewriting the label
prompt to refuse JSON (the vendor's reply format is not ours to fix, and the parse is the honest place to accept it);
treating the Formula halt as a parser problem and retrying the robots read until it succeeds (that is a workaround for
a refusal, and a refusal is a signal, not an error to paper over); regenerating the coherence sample to "keep it
current" (it would silently replace judged evidence).

Consequences: a report can cite its run and be reproduced; a JSON-answering validator can no longer be read as
disagreement; and one known conflation in the daily gate is documented and waiting on George rather than being fixed
quietly. The cost is that `agenda_shares` now has two ways to choose a run, so every caller that means "this run"
must say so — the pilot report does.

---

## D-062: the pilot's twenty topic labels, the rule they follow, and where a reviewed label is stored

Status: **Recorded by George, 2026-12-12.** The verdicts on the G3 sample of run
`8585f1fb18ae44a5b64c442bdea3a0e7` — the gate D-060 §2 put before the pilot report — together with the rule a
published label follows and the storage question the verdicts exposed.

**1. The verdicts: nine accepted, eleven renamed.** All twenty verdict lines of
`docs/WEB-TOPIC-LABELS-REVIEW.md` are now filled. Accepted as proposed: topics **2, 5, 1, 9, 10, 7, 20, 14, 35**.
Renamed, in both languages, because `gtaf agenda-shares` prints the stored Georgian label
(`web_topics.label_ka`) while an English heading in the pilot report needs a name reviewed just as closely:

| topic | published EN | published KA |
| --- | --- | --- |
| 0 | Constitutional Court case against opposition parties | საკონსტიტუციო სარჩელი ოპოზიციური პარტიების წინააღმდეგ |
| 3 | Russia–Georgia relations and the Minsk dialogue | რუსეთ-საქართველოს ურთიერთობები და დიალოგი მინსკში |
| 4 | Condolences after the Ponichala explosion | სამძიმარი ფონიჭალის ტრაგედიის გამო |
| 15 | Sport and national teams | სპორტი და ეროვნული ნაკრებები |
| 6 | Georgia–Azerbaijan relations | საქართველო-აზერბაიჯანის ურთიერთობები |
| 8 | Beşiktaş fans incident in Batumi | ბეშიქთაშის გულშემატკივრების ინციდენტი ბათუმში |
| 17 | Arrests for fraud and theft | დაკავებები თაღლითობისა და ქურდობის ბრალდებით |
| 12 | Metropolitan Iob and the government | მიტროპოლიტი იობი და ხელისუფლება |
| 25 | Protests and strikes in Europe | საპროტესტო აქციები და გაფიცვები ევროპაში |
| 11 | "USAID files" and colour-revolution allegations | „USAID-ის ფაილები“ და ფერადი რევოლუციების ბრალდებები |
| 16 | Tsotne Ivanishvili and Hong Kong University | ცოტნე ივანიშვილი და ჰონგ-კონგის უნივერსიტეტი |

The published name is the verdict's. DeepSeek's `label_ka`, `label_en` and every topic's top terms stay in the
document unchanged: the proposal, the keywords and the verdict together are the audit trail, so a later reader can
see which words a person replaced and why.

**2. A published label describes the topic neutrally and does not adopt an outlet's framing.** The rule is George's,
and these verdicts are its first application. Topic 11 is the case that named it: DeepSeek's "Criticism of USAID and
color revolutions" repeats the frame of the outlets that ran the story — that the files are a criticism *of* USAID,
and that "colour revolutions" is a fact — whereas the published name quotes the story's own artefact ("USAID files")
and calls the revolution claim an allegation. A label names the subject a reader would find in the corpus; it does
not take a side, and it does not borrow the vocabulary of the side that published it.

**3. Validity: DeepSeek was factually wrong on 2 of the 20** — topics **8** and **17** — and that is the evidence for
FR-16's rule, not an anecdote. Topic 8 was named "Turkey-Georgia football match in Batumi" for a Beşiktaş v Hapoel
club fixture whose cluster is the crowd incident and the arrests after it; topic 17 was named "Organized crime and
arrests" for single-defendant fraud and theft cases. Both names were written from the top terms without reading the
headlines, and both read fluently — which is exactly why an LLM label is **not published unreviewed**. The
cross-vendor agreement is still `NULL` (six of twenty prompts answered, no retry, SPEC-005 FR-5), so this
twenty-topic review is the run's only validation. The error rate is recorded as 2/20 with both cases named, never as
a percentage to quote on its own.

**4. The reviewed labels are not in the database, and the schema does not allow them to be — proposal, awaiting
approval.** `web_topics(run_id, topic_id, label_ka, label_en, keywords, n_publications, n_fit_sample,
method_version)` keeps exactly one label pair per topic, and no table anywhere holds a web topic's label history
(`information_schema` checked 2026-12-12). Writing the verdicts there would overwrite DeepSeek's proposal, which is
the record §3 measures, so **nothing has been written**. What is proposed:

- **Migration 023, append-only:** a table `web_topic_label_reviews(run_id, topic_id, reviewed_on DATE, reviewer
  TEXT, verdict TEXT CHECK (verdict IN ('ok','renamed')), label_ka TEXT NOT NULL, label_en TEXT, review_source
  TEXT NOT NULL, PRIMARY KEY (run_id, topic_id, reviewed_on), FOREIGN KEY (run_id, topic_id) REFERENCES
  web_topics(run_id, topic_id))`. One row per verdict; a re-review is a new row, never an update, so an earlier
  verdict stays readable beside the one that replaced it.
- **Write path:** `gtaf agenda-labels review --run <id> --from docs/WEB-TOPIC-LABELS-REVIEW.md --reviewer george
  --reviewed-on <date>` parses the document's own verdict lines — the doc is the input, so the record and the store
  cannot disagree — and refuses a topic with no verdict, or a `rename to:` without both languages. It makes no model
  call: a reviewed name is a person's words, copied.
- **Read path:** `agenda_topic_labels` and `stored_web_topics` return the newest review row's labels where one
  exists and `web_topics`' own pair otherwise, so `agenda-shares --run` and the report print the reviewed name while
  the proposal stays where it is. Two tests carry the rule: a reviewed label wins over the proposal, and a topic with
  no review row still prints its proposal.
- **Until it is approved:** no migration, no column, no row, no write. `docs/WEB-TOPIC-LABELS-REVIEW.md` is the
  record the pilot report is written from, and the printer still shows DeepSeek's name for the eleven renames.

Rejected: overwriting `label_ka`/`label_en` in place (it deletes the proposal that §3 measures, and D-060 §1 made
those columns the labeller's); keeping the verdicts in `runs.params_json` (018's own argument — a reader that parses
JSON is a reader that will one day be skipped, and a label is read by the report); re-running the labeller with the
human names as a prompt (that pays a model to copy a person's words, and lets it edit them); publishing the eleven
renames while the names live only in a markdown file (the file is the record now, but a figure read from the printer
would still say "Turkey-Georgia football match").

Consequences: the twenty G3 topics have human names to publish, and the pilot report can print them from this entry
and its document; the eleven DeepSeek names that will *not* be printed are named above, with the two factual errors
that proved the review was worth doing. The debt is one schema change: until George approves migration 023, the
database cannot tell a reviewed label from a proposed one, so the report's headings and the stored run disagree for
eleven topics — visibly, here, rather than silently.

## D-063: an unreadable `robots.txt` is not a changed one — four rulings, one measurement, one draft amendment

Status: **Recorded by George, 2026-12-12.** Four rulings given after the 2026-12-11 run refused Formula (D-061 §3), and
one read-only measurement he asked for in the same breath. **Nothing is implemented**: the amendment is drafted and its
`.status` file says `draft`.

**1. The four rulings, as given.**

- **Unreadable is its own state.** A `robots.txt` that cannot be read (network error or 5xx) is retried **once** after
  the politeness delay; if it is still unreadable, that outlet is **skipped for this run** and recorded as
  `robots_unreadable` — **not** `changed`. The run's outcome is `partial`: **exit 0**, with a warning in `docs/STATUS.md`
  and `ALERTS.md`.
- **Three consecutive runs, same outlet, unreadable → alarm**, by FR-10's logic (marker file, `ALERTS.md` block,
  STATUS banner, non-zero exit).
- **4xx follows RFC 9309**: treat the file as imposing no restrictions, but **record it and raise an alert** — all six
  outlets served a `robots.txt`, so one answering 4xx is news.
- **A real hash change keeps today's behaviour** — block the outlet (Formula halts and asks George) — and **alarms
  immediately** rather than waiting for a streak.

**2. What that changes in the record.** "Could not read" and "changed" stop sharing one branch: the first is a skip,
a `partial` run and a delivered warning; the second is a halt. A failed read no longer writes `absent` over a stored
hash, so a file's later return cannot read as a second change. The per-outlet unreadable streak lives in
`data/collection-health.json` — FR-10's own file — so no migration and no new table (SPEC-024 §1's non-goal stands).
A `partial` run does not count as a failure and does not clear a standing alert, and a readable change on any outlet
alarms at once while the halt stays Formula's.

**3. The amendment is drafted and gated.** [`SPEC-024-A1-robots-gate.md`](../specs/SPEC-024-A1-robots-gate.md), with
`SPEC-024-A1.status` = `draft`. It amends SPEC-024's §2 boundaries, FR-6 exit codes, FR-10 failure states and FR-10.1
delivery, and — as implemented — the shared gate behind SPEC-020 FR-12 and every SPEC-023 walk. FR-A1.1 … FR-A1.9 are
the rule; **seventeen tests are named (E19 … E35) and are to be written first and watched fail before any code
exists**; the implementation plan names one new module (`application/robots_gate.py`), a typed read in
`domain/web.py` and `infrastructure/web_fetch.py`, and the daily/health/CLI wiring. Three readings his rulings did not
cover are listed in §A1.5 for confirmation — a 429/503 counts as `unreadable`; a 4xx alerts only when a file was
previously held; "alarm immediately" applies to every outlet while the halt stays Formula's. Until the status file says
`approved`: no code, no test, no request.

**4. The measurement: 429 is Formula's real output, not a collection gap.** Read-only, database only, no request to
`formulanews.ge`, window 2026-11-01 … 11-30: **432** stored publications, **432** distinct `/News/<id>` ids, min id
**135107**, max id **135551**, span **445**, **97.08 %** of the span held. The counter advanced 15.3 ids a day and the
record holds 14.4 a day, in near-contiguous runs — 419 of 431 consecutive pairs are adjacent ids, the median gap is one,
the largest three, and no gap exceeds 100. Thirteen ids in the span were never published, each bracketed by two stored
publications minutes apart. October has the same shape (465 held of a 487 span, 95.48 %). The **429** is the cached-body
count of the same 432 rows (§1 of the coverage report): the three rows without a cached body are three individual pages
— `News/135185`, `News/135442`, `News/135468` — not a run of them. The full table is
[`COVERAGE-REPORT-PILOT.md` §8](../COVERAGE-REPORT-PILOT.md); the one limit it carries is that it proves `/News/<id>`
coverage, not the absence of a page type this project never lists.

Rejected: **recording an unreadable file as `unchanged` and proceeding** (it would crawl under a document we did not
read, and "I could not read it" is not "the rules are the same"); **writing `absent` on a failed read**, which is
today's behaviour and makes the file's return a second false change; **a schema for the streak**, when FR-10's health
file already holds run state and the spec's non-goal forbids a new table; **alarming on the first unreadable run**,
which George's own second ruling sets at three.

Consequences: the daily job can no longer invent a rule change, and a transient failure costs one retry, one skipped
outlet and one delivered warning instead of a halt and a human decision. The debt is the draft's approval: until
George flips `SPEC-024-A1.status`, the false "changed" verdict stays reachable, and the 2026-12-11 Formula refusal
stands in the record as an unreadable read reported as a change.

---

## D-064: the reviewed labels are stored — migration 023, the review command, and G3 printed where a verdict exists

Status: **Recorded by George, 2026-12-12**, in the answers that closed D-062 §4 (storage approved as proposed),
the stale G3 caveat in `agenda-shares` (make it conditional on the recorded verdict), and the read-only Formula
check (reported to him; no change asked). Written down here 2026-12-13 with what shipped.

**1. D-062 §4 is implemented as proposed, tests first.** `tests/test_topic_label_reviews.py` was written and seen
to fail (`ModuleNotFoundError`) before any code existed; it now holds 22 tests over the parser, the store, the
migration and the two command paths. Then:

- **Migration `023_web_topic_label_reviews.sql`, append-only** (schema **23**): a table
  `web_topic_label_reviews(run_id, topic_id, reviewed_on DATE, reviewer, verdict CHECK IN ('ok','renamed'),
  label_ka NOT NULL, label_en, review_source NOT NULL)`, primary key `(run_id, topic_id, reviewed_on)`, foreign
  key to `web_topics(run_id, topic_id)`. One row per verdict; a re-review is a new date, never an update, so the
  verdict it replaced stays readable beside it. `web_topics` is not touched: its pair stays the labeller's
  proposal, which is what D-062 §3 measured.
- **Write path** `application/topic_label_review.py` + `gtaf agenda-labels review --run <id> --from <document>
  --reviewer george --reviewed-on <date>`: the parser reads the document's own `## topic <id>` sections and
  refuses a section with no `verdict:`, a `rename to:` without both languages, a topic reviewed twice, a topic the
  run does not store, and an unknown run — all before the first row is written. No model is called: a reviewed
  name is a person's words, copied. An `ok` verdict copies the document's proposal lines rather than re-typing a
  name. Re-running the same document on the same date records nothing new and says how much was already there.
- **Read path:** `agenda_topic_labels` and `stored_web_topics` return the newest review row's `label_ka` where one
  exists and `web_topics.label_ka` otherwise, so `agenda-shares --run` and the coherence sample print the reviewed
  name. Two tests carry the rule, plus one that the proposal column is unchanged afterwards.

**2. The pilot's twenty verdicts are in the database.** Run `8585f1fb18ae44a5b64c442bdea3a0e7`, reviewed
**2026-12-13** by `george`, source `docs/WEB-TOPIC-LABELS-REVIEW.md`: **20 rows — 9 `ok`, 11 `renamed`**, read off
the document's verdict lines with no hand entry. Verified after the write, read-only: every row's `label_ka` is
what `agenda_topic_labels` and `stored_web_topics` return (0 mismatches), every renamed row differs from the
untouched proposal, and `docs/WEB-TOPIC-LABELS-REVIEW.md` remains the audit trail of what DeepSeek proposed and
what the review changed. The document's own "How this file is used" section was updated to say so.

**3. The stale G3 caveat is now conditional, through one shared path.** `agenda-shares` printed "G3 is pending"
unconditionally, which was false for the pilot run since D-059. `presentation/agenda_md.g3_status_lines()` is now
the single source of both the markdown file's G3 section and the printer: a run with a recorded verdict prints
`G3 status: RECORDED` and the verdict verbatim, a run without one still prints `G3 status: PENDING` and the FR-19
sentence. The pilot verdict text in `G3_VERDICTS_BY_RUN_PREFIX` was extended to carry D-059's **four** recorded
limits explicitly (20 largest topics of 4,102/8,500 assignments; 33.7 % outliers; no label existed at verdict time,
with D-062's review noted; rebuilt not re-fitted), because the printer now shows them to whoever reads a figure.
This is a quote completed, not a verdict edited: the PASS, the date and the decision are D-059's.

**4. The Formula measurement was reported, not acted on.** George asked for a read-only check of the 429. It is
recorded in D-063 §4 and `COVERAGE-REPORT-PILOT.md` §8: 432 stored publications across 97.08 % of the id span, 429
with cached bodies, three individual pages without — Formula's own output, not a collection gap. Nothing about the
robots gate changed; `SPEC-024-A1.status` is still `draft` and awaits George.

Rejected: **overwriting `web_topics.label_ka` with the verdicts** (it deletes the proposal D-062 §3 measures, and
the two facts must stay distinguishable); **a `reviewed_on`-less key with `ON CONFLICT DO UPDATE`** (an update is
how an earlier verdict disappears; the date in the key makes a re-review an append); **parsing the document with a
looser fallback for a missing language** (a half verdict would publish a proposal as a review); **leaving the
`agenda-shares` caveat hard-coded and special-casing the pilot run id in the printer** (two definitions of one
fact, and the second would drift); **re-typing D-059's limits into the CLI string only** (the markdown file would
then state less than the terminal about the same run).

Consequences: `agenda-shares --run 8585f1fb… --week 2026-11-23` now prints the eleven reviewed names and twelve
proposal names, and states the pilot's PASS with its four limits instead of a pending notice. The cost is one
schema bump (23) and one command that must be run against a database the code has migrated; a later review of the
same topics is a new row with a new date, and the readers pick the newest without any code change.



---

## D-065: SPEC-024 A1 is implemented — one robots.txt read, four states, and a warning instead of a false halt

Status: **Approved by George** when he set `SPEC-024-A1.status` to `approved` (2026-12-13), together with the
three readings of §A1.5 accepted as drafted. Implemented 2026-12-13, tests first.

**1. The readings George kept.** (a) A **429/503 counts as `unreadable`**, not as a 4xx: allow-all on the
strength of a rate block would read a refusal as permission, so it costs one retry and, if it persists, a skip.
(b) A **4xx alerts only when a file was previously held**: a lost file is news, a 404 on an outlet that never had
one is ordinary first contact — recorded, not alerted. (c) **"Alarm immediately" on a readable change applies to
every outlet; the halt stays Formula's** — the other five honour the new file and record its hash, as before.

**2. The code, in the order the spec's §A1.6 named.** `domain/web.py` gains `RobotsRead` (body, status, failure
class) and `classify_robots_read()` — pure, four states, and a failure never yields `ROBOTS_ABSENT_HASH`.
`BrowserFetcher.robots_read()` makes exactly one attempt and caches only an answer (a failure is not cached, so
one timeout cannot answer every later question in the process). `application/robots_gate.py` is the single gate:
read → one retry → classify → record, used by `ingest_source`, the daily loop and `backfill._robots_gate`. The
retry goes through the same fetcher, so the ≥ 2 s floor applies and `BudgetedFetcher` charges it to the run's
budget. `sources.robots_hash` is written only from a body.

**3. The record.** `robots_unreadable` is its own outlet status and `partial` its own run outcome (exit 0,
`daily_exit_code("partial", None) == 0`). FR-10's counter and `last_success_at` are untouched by a partial run,
and a partial run clears no standing alert. The health file gains `robots_unreadable_streak`,
`robots_unreadable_since` and `robots_no_rules_lost` — no migration, no new table (FR-A1.9). Three consecutive
unreadable runs raise FR-10's alarm with reason `robots_unreadable_3runs` (marker, ALERTS block, banner, exit 1);
a readable change raises `robots_changed` at once. `docs/STATUS.md` carries a `> **COLLECTION WARNING**` banner
that is rebuilt from the record every run and removed by the first run in which the file reads.

**4. Tests.** `tests/test_spec024_a1_robots_gate.py` holds E19–E35, written and watched failing (the module
import failed on `WARNING_LINE_PREFIX`) before the code existed. One pre-existing assertion was widened because
the approved spec extends the record: `test_fr10_health_record_holds_counters_and_instants_only` now names the
three new keys — still counters and instants only, still no headline, body or URL.

Rejected: **a second application gate for the walks** (two paths is how the record came to disagree with itself);
**caching a failed read** (the 2026-12-11 failure would then answer every later question in the same process);
**writing `absent` for a 4xx** (it makes the file's return a second change and halts Formula for nothing);
**counting `robots_unreadable` as a failure or a `blocked` outlet** (it is neither a real error nor a refusal —
FR-A1.8); **retrying a 4xx** (an answer is not a failure, and three attempts is a crawl).

Consequences: the 2026-12-11 refusal can no longer be produced by an unreadable read, and a real Formula change
still halts exactly as it did. The cost is at most six extra requests per run (6 outlets × 1 retry) against the
budget's ~10 % headroom, and a run can now end `partial` — a state every reader of the summary and the health file
has to know about.

has to know about.

---

## D-066: SPEC-025's six-TV outlier share is corrected editorially from 33.7 % to 33.8 %

Status: **Editorial correction by George's instruction** (2026-12-18); `SPEC-025.status` remains `approved`.

**The correction.** In `docs/specs/SPEC-025-pilot-report.md`, §3 (Scope of data) and FR-10 now read **33.8 %**
instead of 33.7 % for the share of publications not assigned to any topic over the six TV outlets. The data is
4,319 outliers over 12,797 modelled publications, which is 33.7501 %; under the spec's own §4 display rule
(percent, one decimal, `Decimal` half-up) that displays as 33.8 %. The 20-named-topic share (4,085 / 12,797 =
31.9 %) is unchanged.

**Why this is editorial.** FR-10 already required the outlier share to be read from the data and never
hard-coded, and the generated draft report printed 33.8 %; only the parenthetical prose in §3 and FR-10
disagreed with the spec's arithmetic. No requirement, threshold, assertion or acceptance criterion changed, and
the status stays `approved`.


---

## D-067: SPEC-025's KA review is applied — KA decimal comma, reviewed strings and seven label corrections

Status: **Approved by George** on 2026-12-18 in `reports/pilot-2026-11/ka-review-output.md` (§1, §2, §3.1
and §3.4); `SPEC-025.status` remains `approved`.

**The decision.** The approved KA review is applied without weakening FR-11a. The presentation layer
formats numbers for display: `localise_number(lang, value)` changes the decimal point to a comma only
for `ka`, so `report.ka.html` shows `33,8 %` and `<0,1 %`, while `report.en.html` and every CSV keep
the decimal point. Domain number formatters stay language-neutral, and SVG geometry coordinates are
never touched. The string table takes the approved KA values (placeholders unchanged), the three
approved EN strings replace their awkward originals, and the seven `label_ka` corrections reach the DB
only through `gtaf agenda-labels review` as new dated rows (reviewer `george`, reviewed-on
`2026-12-18`, `label_en` unchanged).

**Why presentation.** Decimal punctuation is a reading convention, not a change to the figure. A
language-aware formatter at the edge keeps the digestible CSV values machine-readable and keeps
`domain/pilot_report.py` free of display policy. FR-11 now records the exception explicitly.

**Tests.** E11b covers the KA boundaries (`0,0 %`, `<0,1 %`, `0,1 %`, `12,3 %`) and asserts that the
rendered KA page uses commas while the EN page and `agenda.csv` keep points. The review strings and
label rows are checked through the existing FR-11a hash gate and the `agenda-labels review` command.

Rejected: **making the domain formatter language-aware** (presentation policy would leak into
arithmetic); **decimal commas in CSV** (breaks numeric parsing); **editing `web_topics.label_ka`
directly** (violates D-062 §4 and D-064); **recording `ka_review.json` before the final review** (the
hash record follows the approved text, not the draft).


---

## D-068: the repository's Low integrity label is reset to Medium

Status: **Recorded by George's instruction** (2026-12-18); no code change.

**The finding.** On 2026-12-18 George found an explicit **Low** integrity label on the repository root,
inherited by `.venv\Scripts\python.exe` and all files below it. The parent folder and the `-parallel`
worktree carried no such label; the origin is unknown.

**The reset.** George reset the whole tree to **Medium** with an elevated `icacls` run on 2026-12-18.

**Consequence.** Tomorrow's daily collection run should now exit `0` and update `collection-health.json`.

