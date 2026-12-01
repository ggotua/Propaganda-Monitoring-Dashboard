# STATUS — GTAF

Last updated: **2026-12-01** (session of SPEC-021 execution). Branch: **`spec-021-web-pivot-replan`**,
not yet merged to `main`. Tracking `origin` (`github.com/ggotua/Propaganda-Monitoring-Dashboard`).

## Where the project stands

The project is now officially **monitoring of Georgian TV channels' websites** ([D-047](steering/decisions.md)).
Web publications are the primary corpus; broadcast (YouTube) stays as a **frozen reference corpus**
([D-033](steering/decisions.md): IP-level block), and no effort goes into unblocking it unless George reopens the
question. Coverage widens back to the **six channels**: Imedi, TV Pirveli, Rustavi 2, POSTV, GPB (First Channel),
Formula. Framing (M5) and narratives return to the plan; stance is one supporting method.

| Quantity | Value |
|---|---|
| Broadcast corpus | **263 videos**, Imedi only, 2026-11-03 … 2026-11-13 — **frozen** |
| Web corpus | **1,767 publications** across 4 outlets (Imedi 821, TV Pirveli 611, Rustavi 2 16, independents 34) |
| Web sources configured | imedi, tvpirveli, rustavi2, publika, netgazeti, civil, formula (headline-only) |
| New outlets measured | POSTV (`postvmedia.ge`) **feasible** · GPB (`1tv.ge`) **feasible** · Formula **needs George** (`robots.txt` `/news/%` ambiguous) — see [`SOURCE-FEASIBILITY.md`](SOURCE-FEASIBILITY.md) |
| Stance (supporting) | model-labelled, G-8 conditional; `supportive` structurally rare (6 rows) |

## Gate state

| Item | Status |
|---|---|
| D-047 (pivot + approval delegation ended) | **Recorded** (2026-12-01) |
| Analysis Brief v2.0 | **`planning`** — awaiting George |
| SPEC-014 (framing) · SPEC-019 (narrative cards) · SPEC-020 (new-outlet ingest) | **`planning`** — drafts, awaiting George |
| SPEC-021 (this replan) | **`approved`** by George; executed, pending his review of the waiting list |
| Analytical policy | In force (D-023); gates G-1…G-8 |

## Waiting for George

1. **G1** — approve `docs/ANALYSIS-BRIEF.md` v2.0 (flip `docs/ANALYSIS-BRIEF.status` to `approved`).
2. **G0** — record a leaning (or "none") for Rustavi 2, POSTV, GPB and Formula.
3. **G0** — decide every DL-3 row marked `needs George` (expected: Formula `robots.txt` `/news/%` — the live
   article path is `/News/<id>`, capital **N**, and `%` is not the standard `*` wildcard).
4. **G1** — approve SPEC-014, SPEC-019 and SPEC-020.
5. Confirm that the API key once pasted into `.env.example` (2026-11-13) has been **rotated**.

## API keys — standing reminder

Keys belong only in `D:\Data analysis\Propaganda Dashboard2\.env` (gitignored, unreadable by the harness).
`.env.example` must stay empty; `tests/test_env_template.py` fails otherwise. On 2026-11-13 a live key was pasted
into `.env.example`; it never entered a commit, but it appeared in a session transcript and should be rotated
(waiting item 5 above).

## Next (after George's decisions)

1. Flip `docs/ANALYSIS-BRIEF.status` to `approved` once George reads v2.0.
2. On G0 leaning + Formula `robots.txt` decisions, implement SPEC-020 to add POSTV and GPB (and Formula, if
   permitted) as sources, with `leaning_assigned = FALSE` until a leaning is recorded.
3. Then SPEC-014 (framing) and SPEC-019 (narrative cards) on the approved brief.
