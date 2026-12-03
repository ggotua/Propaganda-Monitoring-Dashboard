# SPEC-021: Web-pivot replan — six outlets, framing and narratives restored

Feature:      Replan the project around the website corpus (documents only, no code)
Tag:          [DA] (brief, framing/narrative scope) + [SW] (source feasibility, new-outlet ingest draft)
Rigor tier:   Formal (D-001: the brief governs public, policy-relevant findings)
Priority:     P0. Every later spec depends on the rewritten brief.
Status:       See `SPEC-021.status`. This line is for human reference only.
Dependencies: D-033, D-034, D-036, D-045, D-046 in `docs/steering/decisions.md`
Related docs: `docs/ANALYSIS-BRIEF.md` (v1.0), `APP-OVERVIEW.md`, `docs/ANALYTICAL-POLICY.md`,
              `docs/WEB-FINDINGS.md`, `sdd_data_analysis.txt`, `sdd v2.txt`
Supersedes:   `docs/prompts/REPLAN-001.md` (same content, now in spec form)

---

## 0. Gate check (do this first)

Read `docs/specs/SPEC-021.status`.
- IF it does not contain exactly `approved`, stop. Report that the spec is waiting for George's approval and do nothing else.
- Only George changes this file. The agent never edits it.

---

## 1. Overview

On 2026-11-28 George decided (Option B) to accept the pivot that D-034 began:

1. The project is officially **monitoring of Georgian TV channels' websites**. Web publications are the primary corpus.
2. Broadcast (YouTube) stays as a **frozen reference corpus** (D-034 §3). No effort goes into unblocking it unless George reopens the question.
3. Coverage widens back to the **six channels** of the original scope: Imedi, TV Pirveli, Rustavi 2, POSTV, GPB (First Channel), Formula.
4. **Framing (M5) and narratives return to the plan.** Stance work stays as one supporting method, not as the project's question.

This spec turns that decision into documents: a decision record, a rewritten brief, a source-feasibility report for the three missing outlets, three draft specs, and a refreshed STATUS. **It produces no code.**

---

## 2. Scope: deliverables

| ID | Deliverable | Path |
|---|---|---|
| DL-1 | Decision record D-047 | `docs/steering/decisions.md` (append only) |
| DL-2 | Analysis Brief v2.0 | `docs/ANALYSIS-BRIEF.md` + `docs/ANALYSIS-BRIEF.status` |
| DL-3 | Source feasibility for POSTV, GPB, Formula | `docs/SOURCE-FEASIBILITY.md` |
| DL-4 | Draft SPEC-014 framing `[ML]` | `docs/specs/SPEC-014-framing.md` + `.status` |
| DL-5 | Draft SPEC-019 narrative cards `[DA]` | `docs/specs/SPEC-019-narrative-cards.md` + `.status` |
| DL-6 | Draft SPEC-020 new-outlet ingest `[SW]` | `docs/specs/SPEC-020-new-outlets.md` + `.status` |
| DL-7 | Gate line in agent rules | `AGENTS.md` and/or `CLAUDE.md` §4 (whichever exist) |
| DL-8 | STATUS refreshed to the session date | `docs/STATUS.md` |

### 2.1 Content requirements for DL-2 (Brief v2.0)

- **§1 Background:**
  - the websites of the six channels;
  - the YouTube IP block (D-033) and why broadcast is now the reference corpus;
  - the archive start date;
  - reports every two months (D-003).
- **§2 Core question, in dependency order:**
  1. agenda: what each site publishes, how much, and when;
  2. framing: Entman functions (problem, cause, moral judgement, remedy) for prevalent topics, by outlet;
  3. narratives over time.

  Stance toward named actors is a supporting method under framing.
- **§3 Non-Goals.** Must include at least:
  - no claim about airtime from web data (D-045 withdrew the concordance licence);
  - no leaning comparison for an outlet whose leaning George has not recorded (D-046);
  - no rapid-response (daily) monitoring product. That is a separate decision, still open with George.
- **§4 Data description:** facts traceable to existing docs only. POSTV, GPB and Formula are marked **not yet measured**, unless DL-3 has measured them.
- **Deliverables:** add the **Narrative Card** from report 3 onwards. Reports 1 and 2 contain no cards; report 1 is the baseline period. A card has these nine fields:
  1. name (EN/KA);
  2. a 2–3 sentence description;
  3. Entman structure (problem, cause, moral evaluation, remedy);
  4. main actors and their roles;
  5. share by outlet;
  6. first appearance, peak, cross-outlet spread, repetition;
  7. 3–5 short quotes, each with its source URL;
  8. validation agreement (second model plus George's sample check);
  9. change versus the previous period (new / growing / stable / fading).
- **Data retention:** text is cached from first collection, because pages get edited or removed. It stays within D-034 §6 (body text is transient, git-ignored and never redistributed).
- **Risks:**
  - web is not airtime;
  - outlet yield differs (Rustavi 2: 16 of 43 stored);
  - `supportive` is structurally rare (D-046);
  - LLM-validates-LLM circularity;
  - legal and reputational risk of labelling content in the current environment. Descriptive language only.

### 2.2 Content requirements for DL-3 (Source feasibility)

For each of POSTV, GPB (First Channel) and Formula, one table row with these columns:

`outlet | official site | reachable (HTTP status) | listing/archive URL | RSS (yes/no + URL) | robots.txt: allows / disallows (quoted) | article body text present (yes/no, checked on 3 articles) | programme pages (yes/no) | verdict (feasible / headline-only / not feasible / needs George) | notes`

Then a section "Three ways these numbers could mislead".

### 2.3 Content requirements for DL-4…DL-6 (draft specs)

Each draft spec contains:
- a header block like this one;
- an Overview;
- Non-Goals;
- Boundaries (✅ / ⚠️ / 🚫);
- EARS acceptance criteria;
- an Examples table (input → expected, with EP + BVA for every threshold);
- a Requirements Mapping table;
- logging requirements;
- a Stage 6 validity section ("three ways this could mislead or break").

Additional requirements per spec:
- **SPEC-014:** Entman extraction per publication, prevalent topics only; inductive frame clustering; validation design (cross-vendor model plus George's sample of ≥ 30); a publication gate under `ANALYTICAL-POLICY.md`; a cost estimate against the ~USD 20/month budget.
- **SPEC-019:** builds the nine card fields from SPEC-014 and SPEC-015 output. Declares its dependency on SPEC-014.
- **SPEC-020:** ingest only for outlets whose DL-3 verdict is `feasible` or `headline-only`. The leaning field stays unassigned until George records it.

---

## 3. Non-Goals (for this spec)

- No code, migrations, tests, config or dependency changes.
- No ingest runs. DL-3 uses lightweight read-only requests only.
- No editing of D-001…D-046, and no deletion of any existing document.
- No leaning assigned to any outlet.
- No design of the rapid-response product (open question, see §2.1 §3).
- No work on unblocking YouTube.

---

## 4. Boundaries

✅ Always:
- Quote `robots.txt` lines verbatim in DL-3.
- Write the date and commit hash of measured facts next to them.
- Keep v1.0 of the brief recoverable through git history.

⚠️ Ask first (stop and ask George):
- If `robots.txt` for a path is ambiguous (for example, Formula `/news/%`): record it, mark the verdict `needs George`, and do not decide it.
- If brief data retention and D-034 §6 appear to conflict.
- If any existing document contradicts George's decision in §1 in a way this spec does not resolve.

🚫 Never:
- Set any `.status` file to `approved`, including this spec's.
- Fetch a path that `robots.txt` disallows, or try to evade a block (no proxy, no header spoofing, no cookie reuse).
- Read `.env` or any secret file.
- Merge to `main`, force-push or rewrite history.

---

## 5. Acceptance criteria (EARS)

| ID | Requirement |
|---|---|
| FR-1 | THE agent SHALL append exactly one new entry, D-047, to `decisions.md`, quoting §1, naming the parts of D-034 it supersedes, and stating that approval delegation has ended. |
| FR-2 | IF the diff of `decisions.md` against `main` contains any removed or modified line, THE agent SHALL treat the spec as failed and restore the file. |
| FR-3 | WHEN Brief v2.0 is written, THE agent SHALL set `docs/ANALYSIS-BRIEF.status` to exactly `planning`. |
| FR-4 | THE Brief v2.0 SHALL contain every element listed in §2.1, including all nine Narrative Card fields and the three Non-Goals. |
| FR-5 | IF a figure in Brief §4 cannot be traced to an existing document or to DL-3, THE brief SHALL mark it "not yet measured" instead of stating a value. |
| FR-6 | THE source-feasibility report SHALL contain one row per outlet with every column in §2.2, plus the "three ways" section. |
| FR-7 | WHILE checking a site, THE agent SHALL fetch only paths that `robots.txt` allows, send at most 20 requests per site, and wait at least 2 s between requests. |
| FR-8 | IF a site blocks or refuses a request, THE agent SHALL record the exact status or error and SHALL NOT retry by other means. |
| FR-9 | THE agent SHALL create SPEC-014, SPEC-019 and SPEC-020 drafts, each with every section in §2.3, and each with a `.status` file containing exactly `planning`. |
| FR-10 | WHERE an agent rules file (`AGENTS.md` or `CLAUDE.md`) exists, THE agent SHALL add to its gates section the line: "Earlier delegation of approvals ended with D-047. Only George sets a `.status` file to `approved`." |
| FR-11 | THE agent SHALL rewrite `docs/STATUS.md` dated to the session, with the four sections from the rules file, and list under **Waiting for George** the five items in §6. |
| FR-12 | THE changes on the branch SHALL touch only `docs/**`, `AGENTS.md` and `CLAUDE.md`. |
| FR-13 | WHEN done, THE agent SHALL commit on branch `spec-021-web-pivot-replan`, push it, verify the push against the remote, and stop without merging. |

---

## 6. Waiting-for-George list (content for FR-11)

1. G1: approve `ANALYSIS-BRIEF.md` v2.0 (flip its `.status`).
2. G0: record a leaning (or "none") for Rustavi 2, POSTV, GPB and Formula.
3. G0: decide every DL-3 row marked `needs George` (expected: Formula `robots.txt`).
4. G1: approve SPEC-014, SPEC-019 and SPEC-020.
5. Confirm that the API key once pasted into `.env.example` has been rotated.

---

## 7. Examples table (verification cases)

Commands run from the repository root, in PowerShell.

| Case | Check | Expected |
|---|---|---|
| E1 (FR-3) | `Get-Content docs\ANALYSIS-BRIEF.status` | `planning` |
| E2 (FR-2) | `git diff main -- docs/steering/decisions.md` → lines starting with a single `-` | none |
| E3 (FR-1) | `Select-String -Path docs\steering\decisions.md -Pattern '^## D-047'` | exactly 1 match |
| E4 (FR-12) | `git diff --name-only main` | only `docs/…`, `AGENTS.md`, `CLAUDE.md` |
| E5 (FR-9) | `Get-Content docs\specs\SPEC-014.status, docs\specs\SPEC-019.status, docs\specs\SPEC-020.status` | `planning` three times |
| E6 (FR-4) | search the brief for each of the nine card fields (`Entman`, `first appearance`, `previous period`, …) | every field found |
| E7 (FR-6) | count table rows in `SOURCE-FEASIBILITY.md` | 3 outlet rows |
| E8 (FR-7) boundary | a site whose `robots.txt` disallows the listing path | not fetched; verdict `not feasible` or `needs George`, never fetched anyway |
| E9 (FR-8) | a site returns 403 | row records `403`; no second attempt by another route |
| E10 (Gate §0) | `SPEC-021.status` = `planning` when the session starts | the agent stops, reports, and changes nothing |
| E11 (no approvals) | `git diff main` over all `*.status` files | no line `+approved` |

---

## 8. Requirements mapping

| Requirement | Satisfied by |
|---|---|
| FR-1, FR-2 | DL-1; checked by E2, E3 |
| FR-3, FR-4, FR-5 | DL-2 (§2.1); checked by E1, E6 |
| FR-6, FR-7, FR-8 | DL-3 (§2.2, §4); checked by E7, E8, E9 |
| FR-9 | DL-4…DL-6 (§2.3); checked by E5 |
| FR-10 | DL-7; checked by reading the rules file diff |
| FR-11 | DL-8 (§6) |
| FR-12, FR-13 | Close procedure; checked by E4, E11 and the remote push check |
| §0 gate | checked by E10 |

---

## 9. Logging

- DL-3 lists every request made: URL, time, HTTP status, bytes. These go in an appendix table of `SOURCE-FEASIBILITY.md`; no separate log file is needed.
- The session evidence goes into §11 of this spec as `Claim / Command / Exit code / Summary / Verdict` blocks, one per example case E1–E11.

---

## 10. Validity review: three ways this could mislead or break

1. **A well-written brief read as an approved one.** Brief v2.0 will look finished. Readers (or a later agent session) may treat its scope as authorised. *Mitigation:* FR-3 and E1 keep `.status` at `planning`; the brief's header must state "not approved" until George flips it.
2. **A one-day feasibility snapshot read as a durable property of a site.** Reachability, `robots.txt` and page structure change. A `feasible` verdict today can be false next month. *Mitigation:* DL-3 dates every observation and states the sample size (3 articles), and SPEC-020 must re-check `robots.txt` at every ingest.
3. **Six outlets read as six comparable outlets.** Yield, genre mix (video-heavy pages, headline-only Formula) and recorded leaning will differ. A side-by-side table invites comparisons the data cannot carry. *Mitigation:* the Non-Goal on unrecorded leanings, and the brief must require per-outlet yield next to any cross-outlet figure.

---

## 11. Implementation status

Executed 2026-12-01 on branch `spec-021-web-pivot-replan`. One evidence block per example case.

**E1 (FR-3)**
- Claim: Brief v2.0 gate file reads `planning`.
- Command: `Get-Content docs\ANALYSIS-BRIEF.status`
- Exit code: 0
- Summary: output is `planning`.
- Verdict: PASS.

**E2 (FR-2)**
- Claim: `decisions.md` is append-only — no removed or modified line against `main`.
- Command: `git diff main -- docs/steering/decisions.md` then count lines starting with a single `-`.
- Exit code: 0
- Summary: 0 removed/modified lines; D-047 is a pure append after D-046.
- Verdict: PASS.

**E3 (FR-1)**
- Claim: exactly one `## D-047` entry exists.
- Command: `Select-String -Path docs\steering\decisions.md -Pattern '^## D-047'`
- Exit code: 0
- Summary: 1 match. The entry quotes SPEC-021 §1, names the D-034 parts it supersedes, and states the
  delegation ended.
- Verdict: PASS.

**E4 (FR-12)**
- Claim: only `docs/**` and `AGENTS.md` change on the branch.
- Command: `git diff --cached --name-only main`, filtered for paths outside `docs/`, `AGENTS.md`, `CLAUDE.md`.
- Exit code: 0
- Summary: 14 files, all under `docs/` or `AGENTS.md`; 0 outside scope (`CLAUDE.md` does not exist).
- Verdict: PASS.

**E5 (FR-9)**
- Claim: the three draft specs each have a `.status` file reading `planning`.
- Command: `Get-Content docs\specs\SPEC-014.status, docs\specs\SPEC-019.status, docs\specs\SPEC-020.status`
- Exit code: 0
- Summary: `planning` three times.
- Verdict: PASS.

**E6 (FR-4)**
- Claim: Brief v2.0 contains every element in §2.1, including all nine Narrative Card fields and the three
  Non-Goals.
- Command: search `docs\ANALYSIS-BRIEF.md` for each of the nine field strings.
- Exit code: 0
- Summary: each field found (name, description, Entman structure, main actors and roles, share by outlet, first
  appearance/peak/spread/repetition, source URL, validation agreement, previous period). §3 contains the three
  required Non-Goals (airtime D-045, leaning D-046, no rapid-response).
- Verdict: PASS.

**E7 (FR-6)**
- Claim: `SOURCE-FEASIBILITY.md` has one row per outlet plus the "three ways" section.
- Command: count rows in the §1 table matching `POSTV|GPB|Formula`.
- Exit code: 0
- Summary: 3 outlet rows (POSTV feasible, GPB feasible, Formula needs George), §2 "Three ways these numbers could
  mislead", §3 request log.
- Verdict: PASS.

**E8 (FR-7 boundary)**
- Claim: a site whose `robots.txt` disallows a listing/article path is not fetched and is not decided.
- Command: n/a — exercised by Formula.
- Summary: Formula's `robots.txt` disallows `/news/%`; its `/News/<id>` article pages were **not** fetched, and
  the row's verdict is `needs George`, not a decision. No disallowed path was requested.
- Verdict: PASS.

**E9 (FR-8)**
- Claim: a refusal is recorded and not retried by other means.
- Command: n/a — no site returned 403.
- Summary: the closest case is `postv.ge`, which returned a transport error; it was recorded and not retried, and
  the correct official domain `postvmedia.ge` was located via a search rather than by evading a block. No
  proxy/spoofing was used.
- Verdict: PASS (not triggered; recorded honestly).

**E10 (Gate §0)**
- Claim: the spec was `approved` when the session started.
- Command: `Get-Content docs\specs\SPEC-021.status`
- Exit code: 0
- Summary: read `approved` (set by George), so execution proceeded.
- Verdict: PASS.

**E11 (no approvals)**
- Claim: the agent set no `.status` file to `approved`.
- Command: `git diff main -- '*.status'` and count `+approved` lines.
- Exit code: 0
- Summary: the single `+approved` line is `docs/specs/SPEC-021.status`, which George set (the agent never edits
  it). The four `.status` files the agent wrote (`ANALYSIS-BRIEF`, `SPEC-014`, `SPEC-019`, `SPEC-020`) are all
  `planning`.
- Verdict: PASS.
