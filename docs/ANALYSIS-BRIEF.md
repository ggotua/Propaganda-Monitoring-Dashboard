# Georgian TV Agenda & Framing — Analysis Brief

**Version:** 2.1
**Date:** 2026-12-09
**Status:** `approved` — v2.1 amends **windows and baseline only** (D-053), at George's direction of 2026-12-09.
See [ANALYSIS-BRIEF.status](ANALYSIS-BRIEF.status). Only George sets that file to `approved`; the earlier
delegation of approvals ended with [D-047](steering/decisions.md). The analytical content of v2.0 is unchanged.
**Analyst:** George
**System:** GTAF (Georgian TV Agenda & Framing) — see [APP-OVERVIEW.md](../APP-OVERVIEW.md)
**Rigor tier:** `[DA]`/`[ML]` = Formal SDD-DA; `[SW]` = Structured SDD-V2 ([D-001](steering/decisions.md))

---

## 1. Background & Context

Six Georgian broadcasters — Imedi, TV Pirveli, Rustavi 2, POSTV, GPB (First Channel) and Formula — publish text
on their own websites as well as video on YouTube. The archive begins **2026-10-01** and grows daily. Reporting
begins with a **one-month pilot for 2026-11-01 … 2026-11-30**, which is the **baseline period**; **two-month
reports follow from 2026-12-01 … 2027-01-31 and then every two months, six per year**
([D-003](steering/decisions.md), [D-053](steering/decisions.md)), for an audience of experts, activists,
politicians and diplomats. The window is a **parameter**, never a constant: the same run produces the pilot month
and every later two-month period.

As of 2026-11-26 the **broadcast corpus is frozen**: YouTube blocks transcript access from this project's IP at
the transport layer ([D-033](steering/decisions.md): a `429` in our client, `IpBlocked` in an independent one, and
five client-side workarounds all fail). The broadcast corpus has not grown since 14 November (263 videos, one
channel, 11 days). It is therefore kept as a **frozen reference corpus** — the only ground truth about what
actually aired, and the thing a future unblocked collection extends — but no effort goes into unblocking it unless
George reopens the question ([D-047](steering/decisions.md)).

The **primary corpus is the websites of the six channels** ([D-034](steering/decisions.md),
[D-047](steering/decisions.md)). Web publications are reachable now, contain the opposition outlet the bias
question needs, and grow daily. The unit of evidence is the **publication** (one article, or one programme-page
item); the unit of comparison is the **outlet-week**.

The question this project answers is not "what is propaganda?" but the narrower, checkable one: *what does each
channel publish, in what volume, and in what terms — and how do those choices differ between outlets and move over
time?*

---

## 2. The Core Question

The three questions are a **dependency order**, not a preference: framing cannot be compared until agenda tells
us which topics are prevalent enough to compare, and narrative persistence cannot be measured until frames are
stable enough to recognise across periods.

1. **Agenda (first deliverable).** For each outlet, what topics does it publish, in what volume, and when?
   Specifically: what share of an outlet's publications is given to each topic per week, and how does that share
   differ from other outlets covering the same week?

2. **Framing (second deliverable).** For the most prevalent topics, in what terms are they framed — the Entman
   functions of *problem, cause, moral judgement, remedy* — and does that framing differ systematically by outlet?

3. **Narratives over time (third deliverable).** Which recurring narratives appear, how long do they persist
   across outlets, and do they spread from one outlet to others?

**Stance toward named actors is a supporting method under framing**, not a question of its own. A stance label
(critical / neutral / supportive / unclear) contributes to the moral-judgement dimension of a frame; it is not the
project's primary output, and its figures remain subject to the stance gates in
[ANALYTICAL-POLICY.md](ANALYTICAL-POLICY.md).

---

## 3. Non-Goals

Explicitly excluded from this analysis — each a deliberate boundary, not an oversight:

- **No claim about airtime from web data.** The concordance licence that once allowed Imedi's site to be
  described as tracking its airtime was withdrawn ([D-045](steering/decisions.md): re-measured rho = 0.673, below
  the 0.7 threshold). Every web figure is described as "what the site published", never as airtime.
- **No leaning comparison for an outlet whose leaning George has not recorded.** Rustavi 2, POSTV, GPB and
  Formula have no recorded leaning ([D-046](steering/decisions.md)); they take part in volume counts but are
  excluded from any claim that depends on knowing which side they are on.
- **No rapid-response (daily) monitoring product.** Whether the project should also produce a daily/rapid
  monitoring output is a separate decision, still open with George.
- **No causal claims.** Nothing here establishes that a publication changed anyone's belief. All findings are
  descriptive and associational.
- **No channel "ratings" or ranking of propagandisticness.** No composite score placing the six outlets on a
  single axis of badness.
- **No claims about intent.** The analysis describes what was published and in what terms; it does not infer why
  an editorial decision was made.
- **No speaker-level attribution beyond what the text carries.** A statement is presented as "said by X" only
  where the text itself names X in a reported clause.
- **No viewer-level or reach analysis.** Views, shares and audience demographics are out of scope; this measures
  output, not consumption.
- **No outlets beyond the six**, and no archive before 2026-10-01.
- **No video or audio analysis.** Text only; never frames of video, never voice tone.

---

## 4. Data Description

Facts in this section are traceable to existing documents. POSTV, GPB and Formula are **measured** in
[SOURCE-FEASIBILITY.md](SOURCE-FEASIBILITY.md) (2026-12-01) rather than marked "not yet measured".

| Property | Value | Source |
|---|---|---|
| Broadcast corpus | **263 videos**, Imedi only, 2026-11-03 … 2026-11-13; frozen | `docs/STATUS.md`, D-033 |
| Broadcast segmentation | 4,837 drift segments, 62 topics, 38.2 % unclassified | D-027 addendum |
| Web corpus | **1,767 publications** across 4 outlets (Imedi 821, TV Pirveli 611, Rustavi 2 16, independents 34) | D-046, D-044 |
| Web outlets measured for ingest | POSTV (`postvmedia.ge`), GPB (`1tv.ge`) → **feasible**; Formula (`formulanews.ge`) → **needs George** (robots.txt `/news/%` ambiguous), currently headline-only | `SOURCE-FEASIBILITY.md` |
| Programme pages | present for GPB (`/show/moambe/` and a full schedule list); Formula has a `/programs` section; POSTV publishes news articles and video "სიუჟეტები" but no text programme pages | `SOURCE-FEASIBILITY.md` |
| Outlet yield differs | Rustavi 2: 16 of 43 discovered pages carried usable text (video-heavy/blocked article pages) | D-046 |
| `supportive` class | structurally rare — 6 rows corpus-wide; hard news rarely carries praise and reported self-praise is `neutral` by rule | D-046 |

**Measured corpus at v2.1 (2026-12-09, read-only, schema 19):** **22,902 publications** across nine sources, of
which the **pilot month 2026-11-01 … 2026-11-30 holds 13,105** (six outlets 13,072; independents 33). Body coverage
on the pilot window is **97.90 %** for the six outlets. Five of the six outlets publish on all 30 days; **Imedi has
no publication dated 2026-11-01 … 11-03** — a stated gap, with no rows dated earlier than 2026-11-04 11:13 — so the
pilot reports Imedi on 27 of 30 days. The per-outlet figures, the per-day table and the residual no-body rows are in
[COVERAGE-REPORT-PILOT.md](COVERAGE-REPORT-PILOT.md).

Every web figure is a statement about publications, not broadcasts. Body text is **cached from first collection**,
because pages get edited or removed, and the cache stays within D-034 §6: body text is transient, git-ignored and
never redistributed.

---

## 5. Analytical Approach

Phase order follows the dependency chain in §2. Each phase gets its own SPEC and its own `.status` gate;
`[SW]` phases run Structured SDD-V2, `[DA]`/`[ML]` phases run Formal SDD-DA. The earlier phase list is superseded:
with the web corpus primary, framing and narratives return to the plan, and stance is folded under framing.

| Phase | Question it answers | Input → output | Tag |
|---|---|---|---|
| P1 Collection | What was published, with what text? | site listings/RSS/sitemaps → `publications` | `[SW]` |
| P2 Agenda | What is covered, how much, when? | publications → topic shares per outlet-week | `[ML]` |
| P3 Agenda dynamics | How does coverage shift and spread? | topic shares → time series, spread metrics | `[DA]` |
| P4 Framing (M5) | In what terms, and does it differ by outlet? | prevalent-topic publications → Entman frame clusters | `[ML]` |
| P5 Narratives | Which narratives recur, spread and persist? | frame output → narrative cards | `[DA]` |
| P6 Stance (M4) | Supporting method: what stance toward which actor? | prevalent publications → attributed statements | `[ML]` |
| P7 Presentation | How is this shown and exported? | results → workbench + bilingual report | `[SW]` |

Statistical stance: descriptive first. Shares are proportions with the denominator always shown. No significance
testing is planned in v1 — the corpus is a census of published output, not a sample, and the relevant uncertainty
is coverage and classification error, both reported rather than tested away.

---

## 6. Output Deliverables

- **Workbench** — a Streamlit app (English UI) to pick outlets, period and programme type, run or refresh methods,
  set the prevalent-topic threshold, and compose chart blocks.
- **Report** — one self-contained bilingual HTML dashboard per reporting window, with a methodology block,
  validation figures and an "AI-generated, verify against source" notice linking to the publication URL. Report 1
  is the **pilot month 2026-11-01 … 2026-11-30** and the **baseline period**; report 2 covers
  **2026-12-01 … 2027-01-31** and carries the first "change versus previous period" figures; from report 2 onward
  every window is two months ([D-053](steering/decisions.md)). The one comparison of a two-month window against
  the one-month pilot compares **shares**, not absolute counts, and says so.
- **Narrative Card** — from report 3 onwards. Reports 1 and 2 contain no cards; report 1 is the baseline period
  (the pilot month, D-053).
  A card has these nine fields:
  1. name (EN/KA);
  2. a 2–3 sentence description;
  3. Entman structure (problem, cause, moral evaluation, remedy);
  4. main actors and their roles;
  5. share by outlet;
  6. first appearance, peak, cross-outlet spread, repetition;
  7. 3–5 short quotes, each with its source URL;
  8. validation agreement (second model plus George's sample check);
  9. change versus the previous period (new / growing / stable / fading).
- **Raw text retained** on disk, and a methodology page in every report, so any figure can be traced to a
  publication and its URL.

---

## 7. Success Criteria

The analysis is complete for a window when:

1. Every publication in the window from the six outlets is either in the dataset or in a logged exclusion list
   with a stated reason — no silent gaps.
2. Each outlet's topic share is reported with its denominator (publications), and a reader can see how many items
   that rests on.
3. Every LLM-derived figure carries a validation figure and its agreement rate, with a cross-vendor validator.
4. Every chart in the report is traceable to a query a colleague can re-run.
5. A colleague can reproduce one window from the `docs/` folder alone, without asking a question.
6. George can state the main cross-outlet difference in one sentence.

---

## 8. Risks & Assumptions

| # | Risk | Why it matters | Mitigation |
|---|---|---|---|
| R1 | **Web is not airtime.** A site article and a bulletin differ in register, length and audience. | Claims about "coverage" could be read as claims about airtime. | Every web figure says "what the site published"; no airtime claim (D-045). |
| R2 | **Outlet yield differs.** Rustavi 2 yielded 16 of 43 pages; POSTV/GPB/Formula yields are unmeasured at scale. | A side-by-side outlet table invites comparisons the data cannot carry. | Per-outlet yield reported next to every cross-outlet figure. |
| R3 | **`supportive` is structurally rare** (6 rows corpus-wide). | A rate on 6 rows is meaningless and invites the wrong comparison. | `supportive` stays a count, never a rate. |
| R4 | **LLM-validates-LLM circularity.** A second model agreeing with the first is not ground truth. | Agreement figures would overstate confidence. | Cross-*vendor* validation only; George spot-checks a sample; the circularity is named in the methodology. |
| R5 | **Legal and reputational risk of labelling content.** | Descriptive labels of a government-aligned outlet can read as accusations. | Descriptive language only; the analytical-policy gates stay binding; no intent claims. |
| R6 | **Pages change or disappear.** | A figure computed today may not be re-computable next month. | Body text cached from first collection (D-034 §6); date and commit hash recorded with measured facts. |

**Assumptions stated as assumptions, not facts:** that the websites' published text is a meaningful proxy for
what an outlet chooses to emphasise; that the pilot month is long enough to calibrate the pipeline and that two
months afterwards is long enough for a frame to be visible and short enough to be current (D-053); and that the
three unmeasured-at-scale outlets collect at a rate that satisfies the analytical-policy gates.

---

## 9. Related Documents

- [APP-OVERVIEW.md](../APP-OVERVIEW.md) — system master plan
- [steering/decisions.md](steering/decisions.md) — D-033/D-034 (two corpora), D-045/D-046 (concordance withdrawn,
  leaning unassigned), D-047 (this pivot), D-053 (the pilot month and the baseline)
- [ANALYTICAL-POLICY.md](ANALYTICAL-POLICY.md) — the binding publication gates
- [SOURCE-FEASIBILITY.md](SOURCE-FEASIBILITY.md) — POSTV/GPB/Formula measurement (2026-12-01)
- [COVERAGE-REPORT-PILOT.md](COVERAGE-REPORT-PILOT.md) — the pilot window's coverage, per outlet and per day
- [WEB-FINDINGS.md](WEB-FINDINGS.md) — first web-corpus findings and their limits
- [STATUS.md](STATUS.md) — session state and the "waiting for George" list

| Spec | Title | Status |
|---|---|---|
| SPEC-014 | Framing (Entman, inductive clustering) | ⏳ planning (draft) |
| SPEC-019 | Narrative cards | ⏳ planning (draft) |
| SPEC-020 | New-outlet ingest (POSTV, GPB, Formula) | ⏳ planning (draft) |
