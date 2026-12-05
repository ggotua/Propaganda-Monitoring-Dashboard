# STATUS — GTAF

Last updated: **2026-12-05** (SPEC-022 web agenda and the SPEC-020 FR-8 backfill work are **integrated** on branch
`integrate-backfill` — schema v18, `gtaf agenda` / `agenda-shares`, the body cache at `data/web-body/`, and the
completed POSTV/GPB/Formula backfill with `docs/COVERAGE-REPORT1.md`; the §4.3 strategy measurement and the **G3**
coherence verdict remain George's; presentation stack pinned so the workbench tests and strict types both pass;
branch pushed, not merged).
Branch: **`integrate-backfill`** (from `main`, which carries the SPEC-014 framing + SPEC-022 web-agenda merge, with
`backfill-report1` merged in), not yet merged to `main`. Tracking `origin`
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
| New outlets measured | POSTV (`postvmedia.ge`) **feasible** · GPB (`1tv.ge`) **feasible** · Formula **feasible (George, D-048)** — see [`SOURCE-FEASIBILITY.md`](SOURCE-FEASIBILITY.md) |
| Leaning | recorded by George (D-048): Imedi / Rustavi 2 / POSTV / GPB **pro-government**, TV Pirveli / Formula **opposition** |
| Stance (supporting) | model-labelled, G-8 conditional; `supportive` structurally rare (6 rows) |

## Gate state

| Item | Status |
|---|---|
| D-047 (pivot + approval delegation ended) | **Recorded** (2026-12-01) |
| D-048 (leanings + Formula robots + brief approval) | **Recorded** (2026-12-03) |
| D-049 (GPB's `witv/posts` feed is its FR-8 mechanism) | **Recorded** (2026-12-04) |
| Analysis Brief v2.0 | **`approved`** by George (2026-12-03) |
| SPEC-014 (framing) | **`approved`** by George; **implemented** 2026-04-12 on branch `spec-014-framing` (schema v17, `gtaf framing` / `gtaf frame-validate`, 49 framing tests) — blocked on `publication_topics`, which SPEC-022 (below) writes; the table stays empty until the first agenda fit runs |
| SPEC-019 (narrative cards) | **`planning`** — draft, awaiting George |
| SPEC-020 (new-outlet ingest) | **`approved`** by George; **implemented** 2026-12-03 (schema v16, POSTV/GPB/Formula full text, D-048 leanings, Formula robots conditions); FR-9 redate run 2026-12-04 (all undated rows now dated); FR-8 backfill **complete** 2026-12-04 — POSTV 5,658 requests to 2026-09-30, GPB 6,556 to 2026-09-30 (feed route accepted, D-049), Formula 1,078 to 2026-09-29, all three cursors `complete`; `docs/COVERAGE-REPORT1.md` written from the completed walks |
| SPEC-021 (this replan) | **`approved`** by George; executed |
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
   every other ingest route. `docs/COVERAGE-REPORT1.md` §5 and §7 say why re-querying cannot close them.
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

