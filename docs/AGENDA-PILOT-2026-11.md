# AGENDA PILOT — the November 2026 fit

**Internal evidence, not a finding.** SPEC-022 FR-19 holds until George records G3: no topic figure in this file
may be presented in a report as a result. The numbers are here so the run can be judged; the sample he judges is
[`WEB-TOPIC-COHERENCE.md`](WEB-TOPIC-COHERENCE.md).

- **Run:** `9997e97fc4354177b63af627dfec6cca`, stage `web_topics`, **status `ok`**, 2026-12-11 10:28:39 → 12:23:07 UTC
  (14:28 → 16:23 local, **1 h 54 min** wall clock).
- **Method:** `webtopic-bertopic-paraphrase-multilingual-mpnet-base-v2-1+chunk_mean-chunk_mean-1` — `chunk_mean`
  embeddings (D-055), `balanced` fit sample, `min_topic_size = 25`, embedding window 128 tokens.
- **Window:** 2026-11-01 … 2026-11-30, the pilot baseline period (D-053).
- **Labels:** DeepSeek `deepseek-chat`, 16 calls, **USD 0.0024**. George raised this run's cap to USD 50 because the
  FR-15 pre-flight prices the whole window as 12,829 *calls* (USD 43.12) while a fit makes one call per topic.

## 1. Outlier rate against D-055's fallback rule

D-055: refit with `title_lead` + `balanced` **only if** the pilot window's overall outlier rate exceeds **27.5 %**.

| | value |
|---|---|
| modelled | 12,829 |
| outliers | 2,496 |
| **overall outlier rate** | **19.46 %** |
| threshold (D-055) | 27.5 % |
| verdict | **no fallback** — `chunk_mean` stands |

### Per outlet

| outlet | stored | with body | modelled | outliers | rate |
|---|---:|---:|---:|---:|---:|
| Imedi | 3,661 | 3,640 | 3,640 | 642 | 17.6 % |
| Rustavi 2 | 3,323 | 3,289 | 3,289 | 623 | 18.9 % |
| GPB | 2,707 | 2,695 | 2,695 | 699 | **25.9 %** |
| TV Pirveli | 1,841 | 1,841 | 1,841 | 321 | 17.4 % |
| POSTV | 1,108 | 903 | 903 | 134 | 14.8 % |
| Formula | 432 | 429 | 429 | 71 | 16.6 % |
| Netgazeti | 32 | 31 | 31 | 6 | 19.4 % |
| Publika | 1 | 1 | 1 | 0 | 0.0 % |

No outlet crosses 27.5 %. GPB is closest at 25.9 % and is the only outlet where a pooled rate could hide a real
failure, so it is the one to watch if the rule is ever revisited.

### The other gates the run reports

| metric | value | reading |
|---|---|---|
| body coverage | 0.9789 (12,829 / 13,105) | above `MIN_BODY_COVERAGE = 0.75` |
| duplicate rate | 0.00626 | 82 rows |
| truncation share | **0.0** | `chunk_mean` truncates nothing by construction — the reason it won §4.3 |
| reportable | **true** | the SPEC-022 gate passed |

## 2. What the fit found

16 topics, **short of the 20-topic G3 sample** — the run found fewer topics than `COHERENCE_SAMPLE_TOPICS`, and the
coherence file says so in its own words rather than padding the sample.

| | fit sample (clustering input) | assignments in the window |
|---|---:|---:|
| assignments | 2,318 | **10,333** |
| topics | 16 | 16 |
| smallest topic | 27 | 94 |
| median topic | 64.5 | **221.5** |
| largest topic | 909 | **4,263** |

The largest topic is **41 % of every assignment in the window** — a concentration George should weigh in G3, because
one undifferentiated cluster can carry a figure without representing an agenda.

### Defect found while verifying — fixed 2026-12-11 (SPEC-022 A2)

`web_topics.n_publications` recorded a topic's size **inside the balanced fit sample** (2,318 documents), not its
size in the corpus (10,333 assignments), so the coherence file printed `Publications: 909` for the topic holding
4,263 publications — a 4.7× understatement placed in front of the G3 reader. Amendment **A2** (`SPEC-022` §20,
approved by George 2026-12-11) makes the assignment count the topic's size everywhere, keeps the sampled size
beside it in a new `web_topics.n_fit_sample` column (migration `021`, schema 21), gives the largest topic ten
headlines, and adds `gtaf agenda-coherence` so the sample can be rebuilt from a stored run with no refit. The
stored pilot run was repaired from its own assignments and verified (10,333 = 12,829 − 2,496); the sample in
[`WEB-TOPIC-COHERENCE.md`](WEB-TOPIC-COHERENCE.md) was regenerated that way — no model ran, no label was bought.

## 3. Labels and the second vendor

- Primary labels: **16** topics, DeepSeek `deepseek-chat`, 6,714 input + 517 output tokens, **USD 0.0024**.
- **Cross-vendor validation: 0 labels.** `label_agreement` and `label_validator_model` are NULL. The second vendor is
  Gemini, whose free tier is exhausted, and SPEC-005 FR-5 forbids retrying a 429 or advancing the chain — so the run
  was launched without `--validator-provider` rather than let a validation call kill another two hours. FR-17 is
  **recorded as not measured**: the 16 labels are unvalidated. The `llm_calls` history shows Gemini at 19 calls /
  USD 0.00 against DeepSeek's 1,258 calls / USD 0.8901 (the latter accumulated since 2026-11-14, not by this fit).
- Budget reality check: this fit cost two thousandths of a dollar against a USD 20 monthly cap. Money is not the
  constraint on this pipeline; quota policy is.

## 4. Why the two earlier attempts died

| attempt | started | ended | outcome |
|---|---|---|---|
| `d2b663530cf54951bbf416c77794a521` | 2026-12-10 18:47 UTC | 20:23 UTC (96 min) | **`failed` — `QuotaExceededError` HTTP 429** on the first label call, "You exceeded your current quota" (Gemini free tier). 12,829 publications embedded, every topic computed, all lost: the fit writes nothing until the labels return. |
| `c7d3d3646e1a4329a4e6313068cf5380` | 2026-12-11 04:58 UTC | killed 05:44 UTC (46 min) | **`failed` — `KeyboardInterrupt`**: the run shared the console with a shell command that was cancelled, and the cancel took the process with it. Not a code defect; a launch-hygiene defect. |
| `9997e97fc4354177b63af627dfec6cca` | 2026-12-11 10:28 UTC | 12:23 UTC (114 min) | **`ok`**, launched detached with its own console. |

The cost of a label failure is total, because the fit holds everything in memory and writes only at the end. That is
the deeper defect the two failures expose, and it outranks the quota: **any** transient provider error at label time
destroys up to two hours of deterministic work.

## 5. Proposals (not implemented — they need George's decision)

1. **Cache `chunk_mean` embeddings on disk.** Embedding is essentially all of the wall clock (114 min total, ~108 of
   them before the first label call) and is deterministic for a given (text, strategy, model, chunker). Proposal: a
   `publication_embeddings` store keyed by `(publication_id, model_id, strategy, chunker_version)` holding the 768-d
   vector as `FLOAT[768]`, written in batches of ~500 as the fit embeds; a re-fit loads what exists and embeds only the
   missing rows. A re-fit then costs seconds, a label failure stops being catastrophic, and §4.3-style comparisons
   become affordable to repeat. Storage ≈ 12,829 × 768 × 4 B ≈ 39 MB per window. BERTopic's own `save`/`load` is not a
   substitute: it caches the *fit*, so it cannot serve a different `balanced` sample or `min_topic_size`.
2. **Write the run in stages.** Today `web_topic_metrics` and `web_topics` appear only at the end. Persist topics and
   assignments before labelling, mark the run `labelling`, then patch the labels in — a provider failure then costs
   the labels only, and a reader sees an unlabelled fit instead of nothing.
3. **Batch the label calls.** 16 topics = 16 sequential calls ≈ 12 s, so batching is not needed now; at 150 topics it
   will be, and one call per N topics (bounded by the label prompt) is the cheap version of the same fix.
4. **Launch hygiene, now standing practice.** Long jobs run detached with their own console, a PID and one check
   command — written down in `.clinerules` (commit `f3891be`), and the reason attempt 3 survived while attempt 2 did not.

## 6. What is still outstanding

- **G3** — George reads [`WEB-TOPIC-COHERENCE.md`](WEB-TOPIC-COHERENCE.md) (16 topics × top terms × headlines, ka
  labels; ten headlines for the largest topic) and records a verdict in `docs/steering/decisions.md`. Only then may a
  topic figure appear as a finding.
- **FR-17's second-vendor agreement** — unmeasured; it needs a working second vendor (a reset Gemini quota or a paid
  one).
- ~~The `n_publications` count defect in §2~~ — fixed 2026-12-11 by SPEC-022 **A2**; the stored run is repaired and
  the sample rebuilt without a refit.
- The pilot's second defect — a fit writes nothing until the labels return (embedding cache + staged writes) —
  recorded, not implemented.


## 7. The A4 refit (2026-12-12)

A4 was implemented, tested and merged (`0fabd27`); the pilot window was then refit as run
`4b591d54dfd8462396d025345c083b5f`, stage `web_topics`, **status `ok`**, 2026-12-12 06:17:40 → 06:19:40 UTC
(10:17:40 → 10:19:40 local, **2 min**). Same window and `balanced` sample as §1 — the only differences are A4's.

| | value |
|---|---|
| stored / with body | 13,105 / 12,829 |
| unique documents after the within-outlet dedupe | 12,769 (60 exact duplicate rows collapsed) |
| **embeddings reused from the A3 cache** | **12,769** |
| **embeddings computed** | **0** |
| topics | **127** (smallest 17, largest 573 publications) |
| assignments in the window | 8,401 |
| outliers | **4,428 (34.52 %)** |
| label calls / cost | 127, all cache hits, **USD 0.0000** |
| reportable | **true** |

Two minutes against §4's 114: the A3 cache served every vector, so this run only clustered. The *first* post-A4 run
(`8684e03ba6fe45f2932ca25dc1fca02c`, 2026-12-11 19:51 → 21:25 UTC, 94 min) had to embed all 12,769 itself — A4 bumps
`CHUNKER_VERSION` to 2, so no A3 vector matched — and it is that cache that made this second run cheap.

### Per outlet

| outlet | stored | with body | modelled | outliers | rate |
|---|---:|---:|---:|---:|---:|
| Imedi | 3,661 | 3,640 | 3,640 | 1,254 | 34.5 % |
| Rustavi 2 | 3,323 | 3,289 | 3,289 | 1,082 | 32.9 % |
| GPB | 2,707 | 2,695 | 2,695 | 973 | 36.1 % |
| TV Pirveli | 1,841 | 1,841 | 1,841 | 641 | 34.8 % |
| POSTV | 1,108 | 903 | 903 | 321 | 35.6 % |
| Formula | 432 | 429 | 429 | 145 | 33.8 % |
| Netgazeti | 32 | 31 | 31 | 11 | 35.5 % |
| Publika | 1 | 1 | 1 | 1 | 100 % |

The rate is now flat across outlets (32.9 – 36.1 %, Publika's single publication aside). §1's GPB outlier, 25.9 % against
17.4 % at TV Pirveli, is gone: whatever separates out is no longer outlet-specific.

### What moved against §1

- **16 → 127 topics**, assignments 10,333 → 8,401 and outliers 2,496 → 4,428. Only **50** of the extra outliers are the
  size floor (the four formerly sub-15 topics: `8684e03…` 4,378 → 4,428 here); the remaining rise is what HDBSCAN
  returned as noise under `min_topic_size = 15` over a 2,000-per-outlet balanced sample. Whether that is A4 working as
  intended or a parameter that now needs revisiting is G3's question, not this file's.
- Outlier rate **19.46 % → 34.52 %**, so D-055's **> 27.5 % fallback is triggered by this fit**: the rule reads "refit
  with `title_lead` + `balanced` only if the pilot window's outlier rate exceeds 27.5 %", and 34.52 % does. That refit
  is a methodological decision for George — D-055 set the threshold against pre-A4 text, and whether cleaned text moves
  the threshold with it is exactly the kind of call this file may not make.
- **The floor holds.** The run before the floor fix (`8684e03…`) produced 131 topics and left four of them below
  `min_topic_size = 15` once the count was taken over the window instead of the fit sample; the fix demoted exactly
  those four, hence 127 topics, 8,401 assignments and 50 more outliers than `8684e03…` (4,378, 34.13 %). No topic in the
  stored fit is smaller than 17 publications.

### The reading, and the deliberate absence of a verdict

These numbers make A4's effect measurable; they do not settle G3. §1's failure was that the *labels* described templates
and channel boilerplate rather than subjects, and that is a property of the clusters, not of their count — a refit that
finds more, smaller clusters can be better or worse for it. **The sample to judge is the new one**: 20 topics sampled
largest-first from the 127 (the sampler's target), each with 2 representative + 5 random headlines and its outlet mix,
in [`WEB-TOPIC-COHERENCE.md`](WEB-TOPIC-COHERENCE.md); the pre-A4 sample that D-056 judged is in git at `b66d5b8`.

### The outage that followed

The refit finished at 10:19:40 local, and the machine's clean power-off at **11:31:54** (event 1074 from `winlogon` on
behalf of SYSTEM, no Kernel-Power 41 — a mains cut ended by a battery-critical shutdown) came 72 minutes later, so it
interrupted no fit: nothing in the workspace was written between 10:19:42 and 11:32. The audit found exactly one
`running` row — a 2026-11-13 YouTube collect with no end time — and closed it as `failed`; the System log shows the
machine booted that day at 05:24 and recorded no shutdown until after 11-15, so that row is a collector abandoned during
the IP block (D-033), not a casualty of any outage.

