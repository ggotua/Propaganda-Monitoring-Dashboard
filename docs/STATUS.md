# STATUS — GTAF

Last updated: **2026-12-04** (SPEC-020 FR-8 backfill implemented as three resumable walks and running; coverage
report pending the walks; branch pushed, not merged).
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
| SPEC-014 (framing) · SPEC-019 (narrative cards) | **`planning`** — drafts, awaiting George |
| SPEC-020 (new-outlet ingest) | **`approved`** by George; **implemented** 2026-12-03 (schema v16, POSTV/GPB/Formula full text, D-048 leanings, Formula robots conditions); FR-9 redate run 2026-12-04 (all undated rows now dated); FR-8 backfill implemented 2026-12-04 (`postv-id`, `formula-load-more`, `gpb-feed`), walks running — coverage report waits on them |
| SPEC-021 (this replan) | **`approved`** by George; executed |
| Analytical policy | In force (D-023); gates G-1…G-8 |

## Waiting for George

1. **G1** — approve SPEC-014 and SPEC-019 (SPEC-020 is approved and implemented).
2. Confirm that the API key once pasted into `.env.example` (2026-11-13) has been **rotated**.

## API keys — standing reminder

Keys belong only in `D:\Data analysis\Propaganda Dashboard2\.env` (gitignored, unreadable by the harness).
`.env.example` must stay empty; `tests/test_env_template.py` fails otherwise. On 2026-11-13 a live key was pasted
into `.env.example`; it never entered a commit, but it appeared in a session transcript and should be rotated
(waiting item 2 above).

## Next

1. **FR-9 redate is done** (2026-12-04): `gtaf ingest-web --redate` filled every undated row — GPB 7, Formula 18
   (POSTV already 0) — so all three outlets now carry `published_at`.
2. **FR-8 backfill is implemented and running.** Each outlet walks its own mechanism, resumably:
   `gtaf ingest-web --backfill --source <id> --start 2026-10-01 --max-requests <n>` with the cursor in
   `data/backfill/<id>.json` (delete the file to start that outlet over).

   | Outlet | Mechanism | Where 2026-10-01 sits | Walk length |
   |---|---|---|---|
   | POSTV | `?p=<id>`, id by id (`postv-id`) | `?p≈20500`, measured `p=21000 → 2026-10-05`, `p=20000 → 2026-09-24` | ~5,600 requests ≈ 3 h |
   | Formula | `index.php?module=news_category&category=all&row=<N>` (`formula-load-more`) | `row≈900`, measured `row=1500 → 2026-08-28` | ~500 requests ≈ 20 min |
   | GPB | `https://1tv.ge/wp-json/witv/posts` (`gpb-feed`) | `offset≈5300`, measured `offset=6000 → 2026-09-29` | ~450 requests ≈ 15 min |

   The 2 s politeness floor ([FR-5](specs/SPEC-020-new-outlets.md)) makes this a multi-hour job, so it runs in
   `--max-requests`-bounded chunks rather than one pass; a walk is finished when its cursor says `complete`.
   **The six-outlet coverage report waits on the walks**: the reportable window is 2026-10-01 … 2026-11-30 and no
   outlet is back that far yet, so a table drawn today would report the backfill, not the outlets.
3. **GPB's FR-8 row has a substitute mechanism to confirm.** The spec named "archive pages (`/arqivi/`) and
   category sections", and neither paginates (measured 2026-12-04); the outlet's own `witv/posts` feed — declared
   in its `/akhali-ambebi/` markup — does. The walk uses the feed and the deviation is recorded in the spec's
   Implementation Status. **George may veto it.**
4. Then SPEC-014 (framing) and SPEC-019 (narrative cards) on the approved brief (v2.0).
