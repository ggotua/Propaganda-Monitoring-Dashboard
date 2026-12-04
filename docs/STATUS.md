# STATUS — GTAF

Last updated: **2026-12-04** (SPEC-020 FR-9 redate pass run; FR-8 backfill reachability measured; branch pushed,
not merged).
Branch: **`spec-020-new-outlets`** (from `decisions-048-leanings`), not yet merged to `main`. Tracking `origin`
(`github.com/ggotua/Propaganda-Monitoring-Dashboard`). SPEC-014 framing was built in the parallel worktree on branch
**`spec-014-framing`** (also unmerged).

## Where the project stands

The project is now officially **monitoring of Georgian TV channels' websites** ([D-047](steering/decisions.md)).
Web publications are the primary corpus; broadcast (YouTube) stays as a **frozen reference corpus**
([D-033](steering/decisions.md): IP-level block), and no effort goes into unblocking it unless George reopens the
question. Coverage widens back to the **six channels**: Imedi, TV Pirveli, Rustavi 2, POSTV, GPB (First Channel),
Formula. Framing (M5) and narratives return to the plan; stance is one supporting method.

| Quantity | Value |
|---|---|
| Broadcast corpus | **263 videos**, Imedi only, 2026-11-03 … 2026-11-13 — **frozen** |
| Web corpus | **1,807 publications** across 9 sources (six channels: Imedi 1,029 · TV Pirveli 670 · Rustavi 2 16 · POSTV 16 · GPB 25 · Formula 18; independents 33) |
| Web sources configured | imedi, tvpirveli, rustavi2, postv, gpb, formula (all `full`), publika, netgazeti, civil |
| New outlets measured | POSTV (`postvmedia.ge`) **feasible** · GPB (`1tv.ge`) **feasible** · Formula **feasible (George, D-048)** — see [`SOURCE-FEASIBILITY.md`](SOURCE-FEASIBILITY.md) |
| Leaning | recorded by George (D-048): Imedi / Rustavi 2 / POSTV / GPB **pro-government**, TV Pirveli / Formula **opposition** |
| Stance (supporting) | model-labelled, G-8 conditional; `supportive` structurally rare (6 rows) |

## Gate state

| Item | Status |
|---|---|
| D-047 (pivot + approval delegation ended) | **Recorded** (2026-12-01) |
| D-048 (leanings + Formula robots + brief approval) | **Recorded** (2026-12-03) |
| Analysis Brief v2.0 | **`approved`** by George (2026-12-03) |
| SPEC-014 (framing) | **`approved`** by George; **implemented** 2026-04-12 on branch `spec-014-framing` (schema v17, `gtaf framing` / `gtaf frame-validate`, 49 framing tests) — blocked on `publication_topics`, which no stage writes yet |
| SPEC-019 (narrative cards) | **`planning`** — draft, awaiting George |
| SPEC-020 (new-outlet ingest) | **`approved`** by George; **implemented** 2026-12-03 (schema v16, POSTV/GPB/Formula full text, D-048 leanings, Formula robots conditions); FR-9 redate run 2026-12-04 (all undated rows now dated) |
| SPEC-021 (this replan) | **`approved`** by George; executed |
| Analytical policy | In force (D-023); gates G-1…G-8 |

## Waiting for George

1. **G1** — approve SPEC-014, SPEC-019 and SPEC-020.
2. **Framing's input table is empty.** SPEC-014 is implemented, but `publication_topics` (migration 017) is written
   by nothing: no stage assigns a topic to a web publication. `gtaf framing` refuses (exit 2) rather than infer a
   topic from a title. Needs a decision: have the agenda stage write `publication_topics`, or keep framing blocked.
3. Confirm that the API key once pasted into `.env.example` (2026-11-13) has been **rotated**.

## API keys — standing reminder

Keys belong only in `D:\Data analysis\Propaganda Dashboard2\.env` (gitignored, unreadable by the harness).
`.env.example` must stay empty; `tests/test_env_template.py` fails otherwise. On 2026-11-13 a live key was pasted
into `.env.example`; it never entered a commit, but it appeared in a session transcript and should be rotated
(waiting item 2 above).

## Next

1. **FR-9 redate is done** (2026-12-04): `gtaf ingest-web --redate` filled every undated row — GPB 7, Formula 18
   (POSTV already 0) — so all three outlets now carry `published_at`. See the Implementation Status in
   `docs/specs/SPEC-020-new-outlets.md` for the numbers.
2. **FR-8 backfill to 2026-10-01** is the remaining SPEC-020 work. Reachability measured 2026-12-04:
   - POSTV — reachable via `?p=<id>` range (2026-10-01 ≈ `?p≈20500`).
   - Formula — reachable via `/Category/All` load-more (`index.php?module=news_category&category=all&row=<N>`).
   - GPB — **not reachable** via any measured mechanism (sitemap 500, date archives 404, `/page/N/` inert, REST
     API excludes the `news` post type); needs a new path before its backfill can run.
   The walk itself has not been executed yet.
3. Then SPEC-014 (framing) and SPEC-019 (narrative cards) on the approved brief (v2.0).
