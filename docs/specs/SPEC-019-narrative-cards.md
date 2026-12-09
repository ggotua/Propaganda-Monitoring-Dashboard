# SPEC-019: Narrative cards

Feature:      Narrative cards — recurring frames across time and outlets
Tag:          [DA]
Rigor tier:   Formal (D-001 — narratives are a core brief question, policy-relevant)
Priority:     P0 — narratives return to the plan (D-047)
Status:       See `SPEC-019.status`. This line is for human reference only.
Dependencies: **SPEC-014 (framing)** — cards are built on its frame output; SPEC-015 (agenda dynamics) for time series
Related docs: D-047 (pivot), `docs/ANALYSIS-BRIEF.md` v2.0 §2/§6, `docs/ANALYTICAL-POLICY.md` (G-4/G-6)
Supersedes:   the "narrative codebook (deductive layer)" open item in `APP-OVERVIEW.md` §12

---

## 1. Overview

A narrative is a **recurring frame that persists over time and spreads across outlets**. Where SPEC-014 labels a
frame at a point in time, SPEC-019 answers "which frames persist, and do they spread" — the brief's third
question. The output is a **Narrative Card**, one per narrative, introduced from **report 3 onwards** (reports 1
and 2 carry no cards; report 1 is the baseline period).

**The windows are fixed by D-053 (2026-12-09).** Report 1 is the **pilot month 2026-11-01 … 2026-11-30** and is the
baseline; report 2 is **2026-12-01 … 2027-01-31** and carries the first `change versus previous period` figure;
report 3 (2027-02-01 … 03-31) is the first report with cards. The pilot is one month and every later window is two,
so field 9's first computation compares a two-month window against a one-month baseline — **shares are comparable,
absolute counts are not**, and the card states the lengths of both windows it compares.

A card has exactly these **nine fields**:

1. name (EN/KA);
2. a 2–3 sentence description;
3. Entman structure (problem, cause, moral evaluation, remedy);
4. main actors and their roles;
5. share by outlet;
6. first appearance, peak, cross-outlet spread, repetition;
7. 3–5 short quotes, each with its source URL;
8. validation agreement (second model plus George's sample check);
9. change versus the previous period (new / growing / stable / fading).

This spec declares its dependency on **SPEC-014**: fields 1–4 come from SPEC-014's frame output, field 6 from
SPEC-015's series, and fields 5/7/9 are computed here. No narrative may be built from frames SPEC-014 did not
validate.

### Non-Goals

- No cards in reports 1 and 2; report 1 (the pilot month, 2026-11-01 … 2026-11-30) is the baseline, not a
  narrative report (D-053).
- No deductive codebook in this spec — narratives are inductively recognised first (SPEC-014), then described.
- No narrative claim for an outlet without a recorded leaning (D-046), and no airtime claim (D-045).
- No causal reading of a narrative's spread.

## 2. Boundaries

✅ Always: state the periods compared; link every quote to its source URL; carry the denominator with every
share.

⚠️ Ask first: adding a deductive narrative definition; changing the card's nine fields.

🚫 Never: publish a card for an unvalidated frame; call two outlets a "spread" when only one shows the
narrative; renormalise a share to 100 % without stating the excluded share (G-7).

## 3. Acceptance criteria (EARS)

- **FR-1** THE SYSTEM SHALL build cards only from frames that passed SPEC-014's validation gate, and SHALL
  decline otherwise.
- **FR-2** WHEN a narrative appears in only one outlet, THE SYSTEM SHALL NOT describe it as "spread" and SHALL
  state the outlet count on the card.
- **FR-3** WHEN a narrative has fewer than `min_narrative_publications` publications in the window, THE SYSTEM
  SHALL NOT emit a card for it.
- **FR-4** THE SYSTEM SHALL compute field 9 (change) from the two most recent reporting windows as one of
  `new / growing / stable / fading`, using the `change_threshold` on the share difference, and SHALL state both
  windows' start, end and length (D-053: the first such comparison pairs a two-month window with the one-month
  pilot baseline).
- **FR-5** WHEN there is no previous window (first card), THE SYSTEM SHALL label field 9 `new`.
- **FR-6** THE SYSTEM SHALL render no cards for reports 1 and 2, and SHALL start cards at report 3 (ANALYSIS-BRIEF
  v2.0 §6); report 1 is the pilot month 2026-11-01 … 2026-11-30 (D-053).
- **FR-7** THE SYSTEM SHALL attach the validation agreement (field 8) to every card and SHALL NOT present a card
  without it.

## 4. Examples (EP + BVA)

| Case | Input | Expected |
|---|---|---|
| E1 (FR-3, lower) | narrative with 9 publications in window | no card |
| E2 (FR-3, on boundary) | 10 publications | card emitted (10 is `min_narrative_publications`) |
| E3 (FR-3, above) | 11 publications | card emitted |
| E4 (FR-2, spread) | narrative in 1 outlet | "spread" not claimed; outlet count = 1 |
| E5 (FR-2, spread) | narrative in 2 outlets | spread claim allowed |
| E6 (FR-4, fading) | share fell by more than `change_threshold` | `fading` |
| E7 (FR-4, stable) | share change within ±`change_threshold` | `stable` |
| E8 (FR-4, growing) | share rose by more than `change_threshold` | `growing` |
| E9 (FR-5) | no previous window | `new` |
| E10 (FR-6) | report number 2 | no cards |

Defaults: `min_narrative_publications = 10`, `change_threshold = 2` percentage points. Proposals; George may
change them at approval.

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1 validation gate | card builder reads SPEC-014's validated-frame output |
| FR-2 outlet count | card rendering + a unit test on the spread wording |
| FR-3, FR-4, FR-5 thresholds | §4 E1–E9; unit tests at the boundaries |
| FR-6 report-number gate | the report builder refuses cards for reports < 3 |
| FR-7 agreement on card | card schema requires field 8 |

## 6. Logging

Log `narrative.card` (name, window, publications, outlets, change), `narrative.skipped` (frame_id, reason),
`narrative.validated` (agreement, sample_size). Never log publication body text or full prompts.

## 7. Stage 6 validity: three ways this could mislead or break

1. **A two-window change read as a trend.** `growing`/`fading` compares two adjacent windows, which is a line
   between two points; the brief's own trend gate (G-4) needs three complete windows. *Mitigation:* field 9 is
   labelled a *change*, not a *trend*, and the card states which two windows are compared.
2. **A "spread" read as coordination.** Two outlets running the same frame is a descriptive fact, not evidence
   of synchronised messaging. *Mitigation:* the card says "appears in N outlets", never "coordinated".
3. **Quote selection read as representative.** The 3–5 quotes are chosen to illustrate the frame, not a random
   sample of it; a reader can over-read the selection. *Mitigation:* quotes are presented as illustration with
   their URLs, and field 6's repetition count, not the quotes, carries the quantitative claim.

---

## Implementation Status

STATUS: DRAFT — `SPEC-019.status` is `planning`. Nothing here authorises implementation until George approves it.
