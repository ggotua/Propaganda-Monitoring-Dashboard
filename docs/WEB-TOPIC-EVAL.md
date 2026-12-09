# WEB-TOPIC-EVAL — SPEC-022 §4.3 text strategy, §4.4 backfill reachability, §10 G3

Status: **measurement in progress** (run restarted 2026-12-09, output `logs/web-topic-eval.md`). The backfill is
complete (19,797 in-window publications carry a cached body) and the §4.3 measurement is running over them.
Section 3 (the input the model sees) is measured and filled below; Sections 4–5 (strategy and pooled/balanced fit
numbers) are pending the running fit and will be copied from `logs/web-topic-eval.md`. The 2026-12-07 run stopped
after `title_lead` without writing the remaining rows; this restart runs all three strategies and both fit samples
in one pass, and the loader this time filters `status = 'active'` (A1, FR-A1.3) — the population is unchanged,
because no retired row ever had a body.

Original protocol note (2026-12-04): Every number table below is empty on
purpose. The measurement in §4.3 fits three strategies over a *backfilled* body corpus; that corpus does
not exist yet, so nothing here can be answered without inventing figures — and an invented figure in this
document would choose the pipeline's input text by preference, which §4.3 forbids.

Two consequences a reader must carry:

- `EMBED_STRATEGY = "title_lead"` and `FIT_SAMPLE = "pooled"` in `src/gtaf/application/methods.py` are
  **provisional placeholders**, not results. They name what a fit runs with until this document is filled
  in. No claim that `title_lead` beats `chunk_mean`, or that `pooled` beats `balanced`, may be made from
  them.
- The run still records what it actually used: `method_version` on the run, `web_topic_metrics` beside the
  figures, and the `agenda.fit` event. A provisional switch is visible to a reader of any figure it
  produced; it is not silently presented as settled.

---

## 1. What is missing, and why (§4.4 first)

The measurement needs article bodies. `publications` stores `excerpt`, `body_chars` and `body_hash`; the
body text itself was discarded at ingest until this stage added the cache at `data/web-body/<id>.txt`
(git-ignored, D-034 §6). The stored publications therefore have **no** cached body, and a fit on titles
alone is refused (D-042, §4.3 step 6).

The backfill is the prerequisite and it needs the live sites: `robots.txt` honoured, **at least 2 s
between requests per source** (SPEC-020 FR-5), never a disallowed path. It cannot run in a sandboxed shell
with no network, so it has not run.

## 2. Backfill reachability report — to be filled by the first real backfill

Command (per source, at the 2 s rate; `--bodies-limit` bounds one run):

```
gtaf ingest-web --bodies --source imedi     --bodies-limit 200 --delay 2
gtaf ingest-web --bodies --source rustavi2  --bodies-limit 200 --delay 2
gtaf ingest-web --bodies --source formula   --bodies-limit 200 --delay 2
```

Each run prints a `BackfillResult` per source. Record it here, one row per outlet:

| outlet | stored | attempted | recovered | no_body | blocked | failed | already_cached | reachable share |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |

`no_body` and `failed` are kept apart because they say different things: a page that answered with no
prose is a site change (that publication can never enter the corpus as text), a fetch failure is a network
change (it may be recoverable next time). Only the first is evidence about reachability.

**Re-check owed:** §16 answer 1 makes every threshold in §5 provisional until the backfill completes; this
table is the evidence that closes that condition, and `MIN_PUBLICATIONS = 200` is re-read against these
counts, not against the pre-backfill snapshot in §1 of the spec.


### 2.1 Imedi day coverage: an empty October, and why (§4.4 reachability)

Measured 2026-12-09 with `scripts/imedi_days.py` (read-only: the database and the saved snapshot, no
network request, no walk started).

Over the 61-day window Imedi has publications on **28 days** — 3,755 rows, 91 of them now retired. The 33
missing days are **contiguous: 2026-10-01 … 2026-11-03**. The corpus starts on 2026-11-04; the only earlier
rows are three articles dated 2026-10-05.

The cause is the **snapshot, not the route**:

- The saved snapshot `data/raw/imedi-sitemap/imedi-sitemap-2026-12-07T1110Z.xml` holds exactly 5,000 article
  ids, spanning 476,269 … 485,920.
- The route finished rather than skipping: its cursor reads `{"next_position": 476268, "requests_total":
  4979, "oldest_date": "2026-10-05", "complete": true, "stalled_reason": null}`. Position 476,268 is exactly
  `id_min − 1`, so the walk visited every id in the snapshot from the newest down to the floor and stopped
  because nothing was left to read.
- The snapshot is a **rolling window of the newest ~5,000 URLs** and is sparse below 480,816. Stored ids run
  480,816 (2026-11-04) → 485,879 (2026-12-07) without a gap; the only ids under that (476,269 / 476,276 /
  476,298) are all dated 2026-10-05. Between 476,400 and 480,815 the snapshot holds **no** ids at all, so no
  walk of it could have recovered 2026-10-06 … 2026-11-03. At ~150 articles a day, 5,000 URLs is ≈33 days of
  archive — exactly the 33 missing days.
- 354 ids that the snapshot does hold were never stored, and 91 stored rows are `gone`. Those 354 sit inside
  the *covered* date range (smallest missing id 480,830), so they are not the cause of the October hole; the
  likeliest reading is that they were holes at discovery time (a 404, or the absent template of FR-16.2).
  That reading is **not re-verified**, because A1.4 forbids a new walk without George's word.

Consequence for the report window: Imedi's October is unreachable through the sitemap route. Recovering it
would need a different discovery mechanism (archive-listing pagination, or a rate-limited id walk across the
476,400–480,815 gap) — a strategy decision, not a re-run of the same command.

## 3. What the model sees (§4.3 step 1) — to be filled

Per outlet, over the report window, read from the fit rather than from memory: median and quartiles of
`body_chars`, title length, and the truncation share (the fraction of publications whose body exceeds the
model's input window, read from the loaded model's `max_seq_length` and its own tokenizer).

Measured 2026-12-07 over the whole window (the spike aggregates the window's documents rather than splitting
per outlet):

| scope | n | body_chars p25 | median | p75 | title chars median | over the 128-token window |
|---|---:|---:|---:|---:|---:|---:|
| all in-window outlets | 19,797 | 1,009 | 1,706 | 2,459 | 136 | **19,249 (97.2 %)** |

The decisive input fact: the embedding window is **128 tokens**, but **97.2 %** of bodies exceed it (median
body 1,706 characters). `title_lead` therefore truncates almost every article to the model's first 128 tokens;
`chunk_mean` embeds the whole body in chunks and averages. This is the input-side evidence for the preliminary
recommendation in Section 4; the fit that confirms (or refutes) it is still running.

## 4. The three strategies (§4.3 steps 2–3) — to be filled

Same publications, same seed, one run each. `title_only` (S3) is a **control**: its failure is evidence,
and it never writes `publication_topics` (`gtaf agenda` refuses it, D-042).

**Preliminary recommendation (input-based, to be confirmed by the fit table below):** `EMBED_STRATEGY =
"chunk_mean"`. Reason: 97.2 % of bodies exceed the 128-token window (Section 3), so `title_lead` would embed
only the opening few hundred characters of nearly every article and fold the rest to zero — the full article is
what the agenda should cluster on. `title_lead` remains the fallback only if `chunk_mean`'s outlier rate or its
S1↔S2 stability is materially worse in the fit. `FIT_SAMPLE` remains `"pooled"` unless the balanced run below
lifts a small outlet without reshuffling a large one. **The numbers that settle both are the pending fit rows.**

| strategy | topics | outlier rate | median topic size | wall time (s) |
|---|---|---|---|---|
| S1 `title_lead` | pending | pending | pending | pending |
| S2 `chunk_mean` | pending | pending | pending | pending |
| S3 `title_only` (control, never stored) | pending | pending | pending | pending |

Stability, which matters more than the outlier rate (§4.3 step 3):

| comparison | share of publications with an identical assignment |
|---|---|
| S1 vs S2 | |

A strategy that halves the outlier rate but reshuffles 40 % of assignments has moved the noise, not
improved the model.

## 5. Balanced against unbalanced (§4.3 step 5) — to be filled

Same winning strategy, fitted twice: `pooled` (every publication with a body) and `balanced` (each
outlet's most recent publications up to `FIT_BALANCED_CAP`, then **all** publications assigned against
that model).

| fit sample | outlier rate per outlet (imedi / rustavi2 / formula / …) | stability vs pooled | topics |
|---|---|---|---|
| `pooled` | | — | |
| `balanced` | | | |

Neither is automatically better: a balanced fit can lift a small outlet's coverage while moving a large
outlet's assignments. The winner and the cap it used belong in `docs/steering/decisions.md` as their own
entry (an ADR is required by §4.3 step 6; this document records the numbers, the ADR records the choice).

## 6. Reading the labels under the winner (§4.3 step 4, §10) — to be filled

The 20-topic coherence sample is written by every fit to `docs/WEB-TOPIC-COHERENCE.md` and inspected for
the format-cluster failure of §4.2.2 (greetings, thanks, footers, "read also" teasers). The verdict is
George's; the file states `G3 status: PENDING` until a `decisions.md` entry records it, and FR-19 keeps
topic figures out of reports until then.

## 7. What may not be claimed while this document is empty

- That `title_lead` is the right input, or that `pooled` is the right fit sample. Both are provisional.
- Any stability figure, any truncation share, any per-outlet reachability share. None was measured.
- Any G3 judgement. The sample file exists as a writer; the check is a human gate nobody has performed.

What may be claimed: the strategies are implemented behind one switch each (`EMBED_STRATEGY`,
`FIT_SAMPLE` in `application/methods.py`), the switches are recorded on every run, the control strategy
cannot write an agenda, and the measurement is reproducible with the commands below.

## 8. Reproduction, in order

```
# 1. bodies (2 s per request per source; this is the long step)
gtaf ingest-web --bodies --delay 2 --bodies-limit 200

# 2. one window, once per strategy, same seed
gtaf agenda --start 2026-10-01 --end 2026-11-30 --strategy title_lead --coherence-out .tmp/c-s1.md
gtaf agenda --start 2026-10-01 --end 2026-11-30 --strategy chunk_mean --coherence-out .tmp/c-s2.md

# 3. the control, which correctly refuses to store
gtaf agenda --start 2026-10-01 --end 2026-11-30 --strategy title_only   # exit 2

# 4. the winning strategy, both fit samples
gtaf agenda --start 2026-10-01 --end 2026-11-30 --strategy <winner> --fit-sample pooled
gtaf agenda --start 2026-10-01 --end 2026-11-30 --strategy <winner> --fit-sample balanced

# 5. the per-publication comparison of two fits (stability, not eyeballing)
python spikes/web_topic_eval.py --help
```

Every number above comes from a run's stored `web_topic_metrics` / `web_topic_outlet_metrics` rows and its
`agenda.fit` event; nothing in this document is computed by hand.
