# STATUS — GTAF

Last updated: **2026-12-04** (SPEC-020 FR-8 backfill **complete** for POSTV, GPB and Formula; `docs/COVERAGE-REPORT1.md`
written for 2026-10-01 … 2026-11-30; **D-049** accepts GPB's own `witv/posts` feed as its FR-8 mechanism; branch
pushed, not merged).
Branch: **`backfill-report1`** (cut from `main`, which already carries the SPEC-020 merge), not yet merged.
Tracking `origin` (`github.com/ggotua/Propaganda-Monitoring-Dashboard`).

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
| SPEC-014 (framing) · SPEC-019 (narrative cards) | **`planning`** — drafts, awaiting George |
| SPEC-020 (new-outlet ingest) | **`approved`** by George; **implemented** 2026-12-03 (schema v16, POSTV/GPB/Formula full text, D-048 leanings, Formula robots conditions); FR-9 redate run 2026-12-04 (all undated rows now dated); FR-8 backfill **complete** 2026-12-04 — POSTV 5,658 requests to 2026-09-30, GPB 6,556 to 2026-09-30 (feed route accepted, D-049), Formula 1,078 to 2026-09-29, all three cursors `complete`; `docs/COVERAGE-REPORT1.md` written from the completed walks |
| SPEC-021 (this replan) | **`approved`** by George; executed |
| Analytical policy | In force (D-023); gates G-1…G-8 |

## Waiting for George

1. **G1** — approve SPEC-014 and SPEC-019 (SPEC-020 is approved and implemented).
2. Confirm that the API key once pasted into `.env.example` (2026-11-13) has been **rotated**.
3. **Whether to chase the coverage gaps.** Imedi's October and Nov 15–22, TV Pirveli's real publication dates, and the
   two independent sites' one-to-three-day feeds are each a *new mechanism* per outlet — a spec before code, as with
   every other ingest route. `docs/COVERAGE-REPORT1.md` §5 and §7 say why re-querying cannot close them.

## API keys — standing reminder

Keys belong only in `D:\Data analysis\Propaganda Dashboard2\.env` (gitignored, unreadable by the harness).
`.env.example` must stay empty; `tests/test_env_template.py` fails otherwise. On 2026-11-13 a live key was pasted
into `.env.example`; it never entered a commit, but it appeared in a session transcript and should be rotated
(waiting item 2 above).

## Next

1. **FR-9 redate is done** (2026-12-04): `gtaf ingest-web --redate` filled every undated row — GPB 7, Formula 18
   (POSTV already 0) — so all three outlets now carry `published_at`.
2. **FR-8 backfill is complete** (2026-12-04). Each outlet walked its own mechanism with the cursor in
   `data/backfill/<id>.json`; all three report `complete`:

   | Outlet | Mechanism | Requests spent | Cursor position | Earliest `published_at` | Stored |
   |---|---|---|---|---|---|
   | POSTV | `?p=<id>` (`postv-id`) | 5,658 | 20542 | 2026-09-30 | 2,247 |
   | Formula | `category=all&row=<N>` (`formula-load-more`) | 1,078 | 1012 | 2026-09-29 | 976 |
   | GPB | `wp-json/witv/posts` (`gpb-feed`) | 6,556 | 5904 | 2026-09-30 | 5,876 |

   GPB's route is a substitution for the row FR-8 named (its archive and category sections do not paginate); George
   accepted it on 2026-12-04 as **D-049**, so nothing here is still awaiting a veto.
3. **The coverage report is written:** [`COVERAGE-REPORT1.md`](COVERAGE-REPORT1.md), window 2026-10-01 … 2026-11-30,
   per outlet per week. Its headline is a coverage finding, not a content one: **GPB, POSTV and Formula hold a
   publication on all 61 days; Imedi holds 9, TV Pirveli 2, Rustavi 2 2, and the independents 1–3.** Imedi's October
   and its Nov 15–22 are missing because its `/archive` stops ~two weeks back, TV Pirveli's dates are sitemap `lastmod`
   stamps rather than publication times, and Publika/Netgazeti carry one to three days of feed. Closing those gaps is
   new work (a mechanism per outlet) and needs its own spec before any code is written.
4. Then SPEC-014 (framing) and SPEC-019 (narrative cards) on the approved brief (v2.0).
