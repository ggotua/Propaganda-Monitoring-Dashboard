# SPEC-014: Framing — Entman functions and inductive frame clusters

Feature:      M5 framing: per-publication Entman extraction, inductive frame clustering, validation
Tag:          [ML]
Rigor tier:   Formal (D-001 — framing feeds policy-relevant findings)
Priority:     P0 — framing returns to the plan (D-047)
Status:       See `SPEC-014.status`. This line is for human reference only.
Dependencies: SPEC-007 topics (the prevalent-topic filter); SPEC-013 stance (a supporting input under framing)
Related docs: D-047 (pivot), D-010/D-025/D-026 (providers + validator split), `docs/ANALYTICAL-POLICY.md` (G-8),
              `docs/ANALYSIS-BRIEF.md` v2.0
Supersedes:   the framing phase in `APP-OVERVIEW.md` §7 (M5), now web-first

---

## 1. Overview

Framing answers the brief's second question: for the most prevalent topics, in what terms does each outlet frame
them — the Entman functions of **problem, cause, moral judgement, remedy** — and does that framing differ by
outlet. It runs on **publications** (web corpus), not segments, and only on publications belonging to
**prevalent topics** (from the agenda/topics stage), so the LLM budget is spent where it is analytically
defensible.

The method is two-stage and inductive:

1. **Entman extraction** — for each publication in a prevalent topic, extract the four functions. A function that
   is not present in the text is `NULL`, never guessed (principles 3).
2. **Inductive frame clustering** — embed the extracted functions, cluster across the outlet-week slice, and
   label each cluster with a short EN/KA name. A cluster is the unit that becomes a "frame".

Stance (SPEC-013) is a **supporting input**: a stance label toward a named actor contributes to the
moral-judgement function; it is not a framing result on its own.

### Non-Goals

- No claim that a frame reflects airtime — these are publications (D-045 withdrawn the concordance licence).
- No deductive narrative codebook in this spec (that is SPEC-019, and only after the first inductive run).
- No frame labels for topics below the prevalent-topic threshold.
- No per-outlet frame comparison for an outlet without a recorded leaning (D-046).
- No causal or intent claims (ANALYSIS-BRIEF §3).

## 2. Boundaries

✅ Always: label every publication in a prevalent topic, or record it as skipped with a reason; carry the
denominator with every frame share; store the prompt version with every label.

⚠️ Ask first: changing `min_topic_publications` or `min_frame_size`; adding a deductive frame definition.

🚫 Never: guess a missing Entman function; publish a frame share below the analytical-policy gates; validate a
model with itself (validator is always a different vendor, D-010).

## 3. Acceptance criteria (EARS)

- **FR-1** WHEN a topic has fewer than `min_topic_publications` publications in an outlet-week, THE SYSTEM SHALL
  NOT run framing on it and SHALL mark it "framing not run — below threshold".
- **FR-2** THE SYSTEM SHALL extract the four Entman functions per publication, each `NULL` when absent, and
  SHALL store the prompt version with each label.
- **FR-3** WHEN a frame cluster has fewer than `min_frame_size` publications, THE SYSTEM SHALL NOT report it as a
  frame (it may appear as a count with a caveat, never as a share).
- **FR-4** WHEN the cross-vendor agreement on a frame-label sample is below the `min_agreement` threshold, THE
  SYSTEM SHALL mark the frame "not validated" and SHALL NOT publish a share for it.
- **FR-5** THE SYSTEM SHALL draw a validation sample of at least `min_validation_sample` publications per report
  window, labelled by a **different vendor** (D-010) and by George's sample check, and SHALL store the agreement
  rate next to every frame share.
- **FR-6** WHEN the estimated cost of a framing run exceeds the remaining monthly budget, THE SYSTEM SHALL refuse
  to start it (D-010) and SHALL log the estimate.
- **FR-7** THE SYSTEM SHALL publish no frame share without its denominator (publications), the outlet count, the
  date span and the method version (G-6).

## 4. Examples (EP + BVA)

| Case | Input | Expected |
|---|---|---|
| E1 (FR-1, lower boundary) | topic has 29 publications in an outlet-week | not framed; "below threshold" |
| E2 (FR-1, on boundary) | topic has 30 publications | framed (30 is the default `min_topic_publications`) |
| E3 (FR-1, above boundary) | topic has 31 publications | framed |
| E4 (FR-3, lower boundary) | frame cluster of 9 publications | count only, never a share |
| E5 (FR-3, on boundary) | frame cluster of 10 publications | reportable (10 is the default `min_frame_size`) |
| E6 (FR-3, above boundary) | frame cluster of 11 publications | reportable |
| E7 (FR-4, below) | cross-vendor agreement 0.79 on the sample | "not validated" |
| E8 (FR-4, on boundary) | agreement 0.80 | validated (0.80 is `min_agreement`, G-8) |
| E9 (FR-4, above) | agreement 0.81 | validated |
| E10 (FR-5, sample floor) | validation sample of 29 | run refused — sample too small |
| E11 (FR-5, on floor) | sample of 30 | run proceeds (30 is `min_validation_sample`) |
| E12 (FR-6, budget) | remaining budget $0.10, run estimate $0.15 | run refused, estimate logged |

Defaults: `min_topic_publications = 30` (mirrors G-1), `min_frame_size = 10`, `min_agreement = 0.80` (G-8),
`min_validation_sample = 30`. These are proposals; George may change them when he approves the spec.

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1, FR-3 thresholds | §4 E1–E6; unit tests at the boundaries |
| FR-2 Entman extraction + prompt version | storage of `res_framing` with `prompt_version` |
| FR-4, FR-5 validation + cross-vendor | the validator module (SPEC-016); D-010 |
| FR-6 cost refusal | the LLM gateway budget guard (SPEC-005) |
| FR-7 denominators + G-6 | report renderer refuses missing scope fields |

## 6. Logging

Log `framing.run` (slice, publications, prompt_version, cost_usd), `framing.skipped` (reason, count),
`framing.cluster` (cluster_id, size, label_en/ka), `framing.validated` (sample_size, agreement, vendor). Never log
publication body text or a full prompt at info level (conventions).

## 7. Cost estimate (against the ~USD 20/month budget)

Measured in D-026: 30 bilingual labels cost $0.004608 on DeepSeek, i.e. ≈ **$0.00015 per call**. A framing pass is
Entman extraction (one call per prevalent-topic publication) plus cluster labelling (one call per cluster). A
two-month window across six outlets is on the order of a few thousand publications; even at 2,000 extraction calls
the cost is ≈ **$0.30**, and cluster labelling adds cents. Framing is therefore **well within budget**, and the
real constraint is the cross-vendor validation topology (D-010), not money.

## 8. Stage 6 validity: three ways this could mislead or break

1. **Inductive clusters read as a codebook.** Inductive frames are data-driven groupings, not a stable taxonomy;
   re-running after the corpus grows can split or merge clusters, so a "frame" is not a durable object across
   windows. *Mitigation:* clusters are versioned with `method_version` and the prompt version; SPEC-019's
   narrative cards require stable frames and re-check this.
2. **Entman extraction read as complete.** A publication that does not state a remedy or a cause produces `NULL`
   for that function; a frame built only from `problem`+`moral judgement` is thinner than a full Entman frame and
   must not be presented as equivalent. *Mitigation:* frame output reports which functions are present, and a
   frame missing two or more functions is reported as a partial frame.
3. **A low `supportive`/`critical` base rate flatters the agreement figure.** A validation sample dominated by
   `neutral` frames can clear 0.80 while saying nothing about the rare classes the finding actually turns on.
   *Mitigation:* the sample is drawn per frame cluster (not pooled), and per-class agreement is reported next to
   the overall figure.

---

## Implementation Status

STATUS: DRAFT — `SPEC-014.status` is `planning`. Nothing here authorises implementation until George approves it.
