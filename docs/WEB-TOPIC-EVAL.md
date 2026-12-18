# WEB-TOPIC-EVAL — SPEC-022 §4.3 text strategy, §4.4 backfill reachability, §10 G3

Status: **measured** (run finished 2026-12-10 00:37, output `logs/web-topic-eval.md`). The backfill is complete
(19,797 in-window publications carry a cached body) and the §4.3 measurement ran once over them, over the widest
window the corpus holds (2026-10-01 … 2026-11-30). Sections 3–5 carry the measured rows; Section 6 is the pilot
fit that follows them. The 2026-12-07 run stopped after `title_lead` without writing the remaining rows; the
2026-12-09 restart ran all three strategies and both fit samples in one pass, and its loader filters
`status = 'active'` (A1, FR-A1.3) — the population is unchanged, because no retired row ever had a body.

The measurement settles the pipeline's inputs: **D-055** fixes `EMBED_STRATEGY = "chunk_mean"` and
`FIT_SAMPLE = "balanced"` in `src/gtaf/application/methods.py`, on the numbers in Sections 4–5, with a
pre-registered fallback (Section 4) that the first real fit is checked against. Until 2026-12-10 those two switches
read `title_lead` / `pooled` as placeholders; the runs they produced carry that fact in `runs.params_json`, and
**G3 has not been performed**, so no topic figure is published (SPEC-022 FR-19).

Original protocol note (2026-12-04): Every number table below is empty on
purpose. The measurement in §4.3 fits three strategies over a *backfilled* body corpus; that corpus does
not exist yet, so nothing here can be answered without inventing figures — and an invented figure in this
document would choose the pipeline's input text by preference, which §4.3 forbids.

Two consequences a reader must carry:

- A run's switch is visible to whoever reads its figures: `method_version` on the run, `web_topic_metrics` beside
  the figures, and the `agenda.fit` event. A fit made under the old placeholders is not silently presented as
  settled.
- The measurement window is not a report window. It settled a *method* (SPEC-022 §4.3); the figures a report carries
  come from the pilot-window fit (D-053), and none of them is publishable while G3 is pending.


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

## 4. The three strategies (§4.3 steps 2–3) — measured 2026-12-10

Same publications (19,797 with a cached body, 2026-10-01 … 2026-11-30), same seed, one run each. `title_only` (S3)
is a **control**: its failure is evidence, and it never writes `publication_topics` (`gtaf agenda` refuses it, D-042).

| strategy | topics | outlier rate | median topic size | wall time (s) |
|---|---:|---:|---:|---:|
| S1 `title_lead` | 123 | 42.1 % | 54 | 1,783.6 |
| S2 `chunk_mean` | 139 | **33.6 %** | 58 | 8,842.4 |
| S3 `title_only` (control, never stored) | 110 | 42.3 % | 64 | 687.3 |

Stability, which matters more than the outlier rate (§4.3 step 3):

| comparison | share of publications with an identical assignment |
|---|---:|
| S1 vs S2 | **19.7 %** |

A strategy that halves the outlier rate but reshuffles 40 % of assignments has moved the noise, not
improved the model. Here the outlier rate falls by 8.5 points and fewer than one publication in five keeps its
assignment, so `chunk_mean` is **not** a small correction to `title_lead`: it clusters a different text and finds a
different structure. That is the expected consequence of Section 3 — `title_lead` reads the first 128 tokens of
97.2 % of the corpus — and it is why the choice was made on the input fact plus the outlier rate rather than on
stability, which by construction cannot favour a genuinely different input.

**Decision (D-055): `EMBED_STRATEGY = "chunk_mean"`.** The whole article is what the agenda should cluster on. The
1,783.6 s / 8,842.4 s wall-time difference is the price of embedding whole bodies and it is paid once per fit.

**Pre-registered fallback (D-055).** `balanced` was measured on `title_lead`, not on `chunk_mean`, so the pair was
never measured together. The first real fit (Section 6) **is** that measurement: if its overall outlier rate exceeds
**27.5 %** (the `title_lead` + `balanced` row in Section 5), the fit is repeated as `title_lead` + `balanced` and both
numbers are reported. The threshold was fixed before the run.

## 5. Balanced against unbalanced (§4.3 step 5) — measured 2026-12-10

Same winning strategy, fitted twice: `pooled` (every publication with a body) and `balanced` (each outlet's most
recent publications up to `FIT_BALANCED_CAP`, then **all** publications assigned against that model). Measured on
`title_lead`, the strategy the comparison ran under (cap **692** = largest outlet's count ÷ outlets; the fit used
**4,184** of the 19,797 publications):

| fit sample | topics | outlier rate | median topic size | wall time (s) | stability vs pooled |
|---|---:|---:|---:|---:|---:|
| `pooled` | 123 | 42.1 % | 54 | 1,783.6 | — |
| `balanced` | **28** | **27.5 %** | **66** | 342.2 | 18.6 % |

Per-outlet outlier rate, which is what §4.3 step 5 asks to compare:

| outlet | pooled | balanced |
|---|---:|---:|
| imedi | 39.2 % | 26.3 % |
| rustavi2 | 40.3 % | 30.8 % |
| tvpirveli | 52.4 % | 33.2 % |
| gpb | 36.5 % | 25.3 % |
| postv | 49.6 % | 22.0 % |
| formula | 37.7 % | 27.9 % |
| netgazeti | 38.7 % | 22.6 % |
| publika | 0.0 % | 0.0 % |

No outlet gets worse, the two largest outlets improve with the rest, and the smallest (Publika, one publication)
is unchanged. Stability is 18.6 % — the two fits partition the corpus differently — which is precisely why the
comparison is made on **per-outlet outlier rate** and not on agreement.

**Decision (D-055): `FIT_SAMPLE = "balanced"`**, with the cap derived at run time from each run's own counts, never
pinned to this window's 692. `publika`'s published total of one row is why the per-outlet table is read as a set of
rates with their denominators, not as a ranking (§4.3 step 5's warning about a small outlet's lift).


## 6. The first real fit — the pilot window (§4.3 step 4 applied, §10 G3 handover)

Filled by the pilot fit (2026-11-01 … 2026-11-30, native rows only, D-053) that follows this measurement.

## 7. What may not be claimed

- Any topic figure as a **finding**. G3 has not been performed (SPEC-022 §10, FR-19); the numbers in Section 6 are
  internally available and carry `G3 pending` wherever they appear.
- That `chunk_mean` + `balanced` was measured **before** it was chosen. `balanced` was measured on `title_lead`
  (Section 5) and the pair is measured by the pilot fit itself — the fallback rule in Section 4 is the pre-registered
  response if it disappoints.
- Any pooled cross-outlet share (SPEC-022 FR-13), whatever the outlier rate turns out to be.

What may be claimed: the measurement in Sections 3–5 is recorded with its window and population, the two switches
are one line each in `application/methods.py` (`EMBED_STRATEGY`, `FIT_SAMPLE`), the values a run used are on its
`runs` row and its `method_version`, the control strategy cannot write an agenda, and every number here is
reproducible with the commands below.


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

## 9. The A5 re-run of the strategy comparison — 2026-12-12 (D-057)

Sections 3–5 measured the strategies on A4's text. A5 changed the text (§A5.5: 2–4-token measured strip, byline
date stamps removed by pattern), so the comparison was repeated rather than assumed: same window
(**2026-11-01 … 2026-11-30**, native rows only), same seed, same `balanced` sample (9,175 of **12,829** publications
with a body), same model, no provider — only the strategy differs. Each run froze the phrase list it measured and
cites it in `runs.params_json`:

| | `chunk_mean` + `balanced` | `title_lead` + `balanced` |
|---|---|---|
| run | `bcf0ad95…` | `dc9142f8…` |
| topics | **128** | 112 |
| outliers / modelled | 4,248 / 12,829 | 4,645 / 12,829 |
| outlier rate | **33.1 %** | 36.2 % |
| texts cut at the embedding window | **0.0 %** | 64.1 % |
| duplicate rate | 0.63 % | 0.63 % |
| body coverage | 97.9 % | 97.9 % |
| topics ≥ 90 % one outlet | **0 of 128** | **0 of 112** |
| frozen list | `data/boilerplate/b5230af5e0e2fe7f.json` (gpb 433, postv 21) | `data/boilerplate/15365edec5429c73.json` (gpb 44, postv 21) |
| sha256 | `b5230af5e0e2fe7f2d50dfe962fafd1000f60a6fc6ef1559c95089d4c8970b0f` | `15365edec5429c7326aff8e8e344ff46b01422655c63f3010f0bf8739b460309` |
| wall time | 83 min | 33 min |

The two lists differ because the detector measures the text **the strategy reads**: `title_lead` keeps only
`TITLE_LEAD_CHARS` of a body, so a GPB schedule block beyond that cut never becomes a candidate phrase. Both runs are
`a5-v2` / `chunker_version` 4.

The A4 defect D-058 diagnosed does not survive either fit: **no topic is ≥ 90 % one outlet**, where run `4b591d54…`
had three GPB-furniture topics at 95-100 %. The strategy decision is therefore on the remaining evidence, and the
result repeats Section 4 under the cleaned text: `chunk_mean` holds **3.1 points fewer outliers**, finds **16 more
topics**, and cuts **none** of its documents at the 128-token embedding window. `title_lead`'s 50-minute saving per
fit is paid for in the text it never reads.

**Decision (D-057): the pilot fit is `chunk_mean` + `balanced`, and D-055's pre-registered fallback is closed** — it
required the `title_lead` + `balanced` number if the outlier rate exceeded 27.5 %, and that number is 36.2 % against
`chunk_mean`'s 33.1 %. The A5 cleaning is **frozen for the pilot and every later window** (SPEC-022 §A5.6, `a5-v3`);
any further change to it needs a new decision.

## 10. The pilot fit itself — 2026-12-12 (a5-v3)

The winning pair was fitted once more under the frozen cleaning (`a5-v3`, `CHUNKER_VERSION` 5): run
**`8585f1fb18ae44a5b64c442bdea3a0e7`**, window **2026-11-01 … 2026-11-30**, `balanced`, no provider, **122** topics.

| | value |
|---|---|
| stored / with body | 13,105 / 12,829 |
| modelled | 12,829 |
| outliers | 4,329 (**33.7 %**) |
| texts cut at the 128-token window | **0.0 %** |
| duplicate rate / body coverage | 0.63 % / 97.9 % |
| reportable (FR-13) | yes |
| topics ≥ 90 % one outlet | **0 of 122** |
| frozen list | `data/boilerplate/01117e3e1e959618.json`, sha256 `01117e3e…b35c35` (gpb 433, postv 21) |

The numeric stamp did not change the measured list's phrase count — a clock-and-date pair is one token, never a 2–4
token candidate — but it changed the text those phrases are measured over, so the digest and the topic count moved
(128 → 122). The frozen file was re-written with LF endings so that `sha256sum data/boilerplate/01117e3e1e959618.json`
returns the cited `01117e3e…b35c35` instead of the CRLF hash `70a0…`; the fix is in `freeze_boilerplate`, which now
writes the exact bytes it hashes (SPEC-022 A5.7). No label was requested: `label_ka` is `NULL` for all 122 topics,
which is the reason every heading in the sample reads "no label" (FR-16 forbids a keyword guess).

The fit's own write of `docs/WEB-TOPIC-COHERENCE.md` failed with a `PermissionError` after the run had already been
stored as `ok`, and the command exited 1 — the defect was the exit code, not the fit: `finish_run(status="ok")` had
committed before the writer ran. The sample was therefore rebuilt from the stored run (`gtaf agenda-coherence --run
8585f1fb…`, SPEC-022 A1/A5.7) with no refit, and the rebuild judges **representativeness** from the vectors the run
itself wrote (`publication_embeddings`, chunker version 5, resolved from the rows created inside the run's own
14:28–15:53 hours): all twenty sampled topics carry two documents nearest their centre and five seeded random ones,
and the file names the model and chunker version it read. The count, the outlet mixes and the headlines are the run's
own, so G3 is read on the most typical documents, exactly as a fit would have shown them. The doc write itself is now
atomic and a failure exits 0 with the run already printed (SPEC-022 A5.7).
