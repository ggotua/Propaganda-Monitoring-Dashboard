# SPEC-025 — Pilot agenda report, November 2026 (EN/KA)

- Tag: [DA]
- Tier: **Formal**. The report is a finding that goes to a client (Atlas), diplomats and experts.
- Author: AI Architect (#1). Owner: George.
- Status gate: `docs/specs/SPEC-025.status`. It starts as `draft`, and only George sets it to `approved`.
- Depends on:
  - run `8585f1fb18ae44a5b64c442bdea3a0e7` (D-057);
  - G3 PASS (D-059);
  - reviewed labels (D-062, D-064);
  - leanings (D-048);
  - pilot window (D-053);
  - coverage (`docs/COVERAGE-REPORT-PILOT.md`).
- If the number SPEC-025 is already taken, use the next free number and say so. Do not renumber anything else.

## 1. Purpose

Turn the stored, verified November topic model into a **reproducible, bilingual report**. The report answers three questions for a non-technical reader:

1. **What was on the agenda?** That is, which subjects the six TV channels' websites published about in November 2026, and how much.
2. **Where do the camps differ?** That is, which subjects the pro-government outlets published far more about than the opposition-leaning outlets, and the reverse.
3. **When did each subject peak?** This is a daily timeline.

The pilot is the **baseline** for the bimonthly reports that start with the window 2026-12-01 … 2027-01-31. The format set here is the format those reports reuse.

## 2. Non-Goals

- No framing or stance analysis. That is SPEC-014.
- No narrative cards. That is SPEC-019, from report 3 onward.
- No cross-outlet "echo" or near-duplicate metric. Identical statements across outlets may appear only as quoted example headlines.
- No theme hierarchy. That is A6, deferred by D-060.
- No dashboard and no hosting or publishing. The output is files in the repo.
- No LLM call of any kind, and no new labels.
- No claim about broadcast airtime. The source is the channels' websites.
- No topic other than the 20 G3-verified topics is named individually. The other 102 appear only as one aggregate row.
- No judgement of truthfulness. Generated text never uses the words "disinformation", "propaganda", "campaign" or "lie". Interpretation lives only in George's findings file (FR-8).

## 3. Scope of data

| Item | Value |
|---|---|
| Run | `8585f1fb18ae44a5b64c442bdea3a0e7`, read **by id** and never as "latest" |
| Window | 2026-11-01 … 2026-11-30 |
| Outlets in figures | Imedi, Rustavi 2, POSTV, GPB (**pro-government**, D-048); TV Pirveli, Formula (**opposition-leaning**, D-048) |
| Outlets excluded from figures | netgazeti, publika, civil and any other non-TV source. They are listed in the coverage section only. |
| Rows excluded | `status = gone`; `discovery_source = archive` |
| Denominator N(o) | Publications of outlet *o* in the window that the run **modelled** (with body), **including outliers** |
| Named topics | The 20 topics with a G3 verdict and a reviewed label: ids 0, 2, 5, 1, 3, 9, 4, 15, 10, 6, 8, 7, 17, 12, 25, 20, 11, 16, 14, 35 |
| Labels | The newest row in the label-review table (D-064) and nothing else. DeepSeek proposals never appear in the report. |
| Outlet display names | EN: `sources.name_en` from the DB. KA: entries in the string table (`outlet.<source_id>`). The KA names are covered by the FR-11a review. |
| Percent base for every figure | The six TV outlets only. That is 12,797 modelled publications: 4,319 not assigned to any topic (33.8 %) and 4,085 in the 20 named topics (31.9 %). The all-sources figures quoted in D-059 (4,102 of 8,500) are not used in the report. |
| Known limitation | `publication_topics` has no `run_id`. Assignments are read through the run's `method_version` and window, as the existing readers do. FR-2a guards against a later refit that reuses the same `method_version` and overwrites them. |

## 4. Definitions and arithmetic

For topic *t* and outlet *o*:

- **n(t,o)** is the number of publications of *o* that the run assigned to *t*.
- **Outlet share:** s(t,o) = n(t,o) / N(o).
- **Camp share:** S(t,c) is the **unweighted mean** of s(t,o) over the outlets of camp *c*. Each outlet counts equally, so a large outlet cannot speak for its camp.
- **Pooled share:** P(t) = Σₒ n(t,o) / Σₒ N(o) over the six outlets. It is shown in the agenda table only.
- **Camp gap** in percentage points is G(t) = 100 · (S(t,pro) − S(t,opp)).
- **Camp ratio** is R(t) = S(t,pro) / S(t,opp).
  - If S(t,opp) = 0 and S(t,pro) > 0, the report shows "pro-government outlets only".
  - In the reverse case it shows "opposition-leaning outlets only".
  - If both are 0, the topic is omitted from the camp table.
- **Split flag.** A topic is **split** when one opposition-leaning outlet has s(t,o) > S(t,pro) and the other has s(t,o) < S(t,pro). In that case the camp gap is not one camp's behaviour, and the report says so beside the topic.
- **Display.** Shares are shown in percent with one decimal place, rounded half-up with `Decimal`, never with float `round()`.
  - A value of exactly 0 shows as `0.0 %`.
  - A value above 0 that would show `0.0` shows as `<0.1 %`.
- **Totals row.** The agenda table always ends with two rows: "other topics (102)" and "not assigned to any topic". Together with the 20 named rows, the pooled shares sum to 100.0 % (± 0.1 rounding).

### Math Verification Gate — worked example (copy into tests)

Pro camp: A with N=1000 and n=50, so s=5.0 %; C with N=500 and n=25, so s=5.0 %. That gives S(pro) = 5.0 %.

Opposition camp: B with N=200 and n=2, so s=1.0 %; D with N=400 and n=0, so s=0.0 %. That gives S(opp) = 0.5 %.

Results:
- G = 4.5 pp.
- R = 10.0.
- Pooled shares: pro = 75/1500 = 5.0 %; opp = 2/600 = 0.333… %, displayed `0.3 %`.
- Split check: B (1.0 %) and D (0.0 %) are both below S(pro) = 5.0 %, so the topic is **not split**.

## 5. Requirements (EARS)

- **FR-1 (gate).** WHEN `report-pilot` is run, the system SHALL refuse with exit 2 and write no file in either of these cases:
  - `recorded_g3_verdict(run)` does not start with `PASS`. The verdict is kept in the domain map `G3_VERDICTS_BY_RUN_PREFIX` (D-059), not in the DB.
  - any of the 20 named topics has no review row, or its newest review row has an empty `label_en`.
- **FR-2 (run by id).** The system SHALL read only the run given by `--run`. IF the id is unknown, it SHALL exit 2 and write no file.
- **FR-2a (assignment integrity).** Before writing, the system SHALL check two things against the run's stored metrics:
  - for every topic, the assignments read through `method_version` + window equal `web_topics.n_publications`;
  - the sum over all topics equals the run's stored assigned total.

  IF either check fails, the system SHALL exit 2, name the first mismatching topic, and write no file. A failure means the assignments are no longer this run's.
- **FR-3 (scope).** The system SHALL compute every figure only from the six TV outlets in §3. It SHALL exclude `gone` and `archive` rows. It SHALL use N(o) as defined in §3.
- **FR-4 (agenda table).** The system SHALL produce, for the 20 named topics in descending pooled share, the following columns: rank, reviewed label, P(t), n(t), and s(t,o) for each of the six outlets. It SHALL then add the two totals rows from §4.
- **FR-5 (camp table).** The system SHALL produce, for the 20 named topics, S(t,pro), S(t,opp), G(t), R(t) or the "only" text, and the split flag. It SHALL be sorted by G(t) descending. The report SHALL show the five topics with the largest positive and the five with the largest negative G(t) as a separate highlighted list. In all cases the per-outlet values SHALL be visible beside the camp means.
- **FR-6 (timeline).** The system SHALL produce one small-multiple panel per named topic, with daily publication counts per camp (two lines) and a shared x-axis from 2026-11-01 to 2026-11-30. The caption SHALL state that the camps differ in volume and that the panels show timing, not size.
- **FR-7 (examples).** For each named topic, the system SHALL show 2 representative headlines (outlet, date, headline in Georgian). It SHALL recompute them deterministically from the run's stored vectors, using the same `representatives_from_vectors` path as `agenda-coherence`. The candidates SHALL be restricted to the six TV outlets. Representatives are not stored and SHALL NOT be parsed from `WEB-TOPIC-COHERENCE.md`. WHEN the English report is rendered, the headlines stay in Georgian, marked as original text. The system SHALL NOT machine-translate them.
- **FR-8 (findings).** The system SHALL include `findings.en.md` and `findings.ka.md` from the output folder verbatim as the "Key findings" section.
  - IF either file is missing, the system SHALL exit 2 unless `--draft` is given.
  - With `--draft`, every page SHALL carry a visible "DRAFT — not for circulation" banner.
- **FR-9 (traceability warning).** WHEN findings are included, the system SHALL list on stderr, and in `manifest.json`, every number in the findings text that appears in none of the generated tables. This is a **warning**, not a refusal.
- **FR-10 (methods & limits).** The report SHALL contain a fixed "How to read this / limits" section, generated from stored values. It SHALL cover at least the following:
  - the source is websites, not airtime;
  - the outlier share and the share held by the 20 named topics, both over the six TV outlets (33.8 % and 31.9 %, read from the data, not hard-coded);
  - that only 20 of 122 topics were verified;
  - that leanings are the project's classification (D-048);
  - that the opposition-leaning camp has 2 outlets and that Formula is the smallest, shown as "432 collected, 429 with text";
  - that Imedi is missing 2026-11-01..03;
  - POSTV's body coverage;
  - that labels were reviewed by a person, and that the model mislabelled 2 of 20 (D-062);
  - that the Georgian text was checked with George's Georgian skills (FR-11a);
  - that counts measure publications, so a statement repeated across outlets counts once per outlet.
- **FR-11 (bilingual).** The system SHALL write `report.en.html` and `report.ka.html` with identical figures and structure. All fixed text SHALL come from one string table with an `en` and a `ka` entry per key. A missing `ka` entry SHALL fail the build with exit 2 and the missing key named; it SHALL NOT fall back to English.
  **Amendment (2026-12-18, D-067).** In `report.ka.html`, displayed numbers SHALL use a decimal comma (`33,8 %`, `<0,1 %`); `report.en.html` and the CSV files SHALL keep the decimal point. This changes display formatting only; the figures and structure remain identical.
- **FR-11a (Georgian text is skill-reviewed).** All Georgian prose in the report SHALL be edited in Claude with George's Georgian skills before it is used. The exact skill names are:
  - text written directly in Georgian: `georgian-text-generation-skill`;
  - text translated from English: `georgian-postedit`;
  - final check of every Georgian text: `georgian-grammar`.

  This covers three things: every `ka` entry of the string table (outlet names included), `findings.ka.md`, and the 20 reviewed `label_ka` values. Headlines are quotations and are never edited.

  The pipeline cannot call these skills. It only enforces the record, kept in `<out>/ka_review.json`. All hashes are sha256 over UTF-8 with line endings normalised to `\n`, and no trailing newline for single values. The file has this shape:

  ```
  {"strings": {"<key>": "<sha256>", …},
   "labels_ka": {"<topic_id>": "<sha256>", …},
   "findings_ka_sha256": "<sha256>",
   "reviewed_on": "YYYY-MM-DD",
   "skills": ["georgian-text-generation-skill", "georgian-postedit", "georgian-grammar"]}
  ```

  Without `--draft`:
  - IF `ka_review.json` is missing, the system SHALL exit 2.
  - IF any current hash differs from the recorded one, the system SHALL exit 2. The message SHALL name the group and the item: the string key, the topic id, or `findings.ka.md`.

  With `--draft`, the build proceeds and the DRAFT banner of `report.ka.html` only (never `report.en.html`) SHALL gain one of two texts:
  - "Georgian text not yet reviewed" when the record is missing;
  - "Georgian text changed since review" when a hash differs.

  A corrected Georgian label SHALL reach the DB only through `gtaf agenda-labels review` (D-064). That command adds a new dated review row with reviewer `george`. Because the newest row wins, the corrected label is the one reported. There SHALL be no direct write to any label table.

  The helper command `gtaf report-pilot-ka-review --out <dir> --run <id> --reviewed-on YYYY-MM-DD [--db]` writes `ka_review.json` from the current files. It prints every hash it records. It exits 2, recording nothing, IF `findings.ka.md` is missing, IF any `ka` key is missing, or IF any of the 20 labels has no review row. It is run only when George says the review is done.
- **FR-12 (self-contained HTML).** Each report SHALL be a single UTF-8 file without a BOM, with `<meta charset="utf-8">`. It SHALL load no external URL. Charts SHALL be inline SVG written directly by the project's own presentation code with the standard library only. No new dependency, no matplotlib and no Plotly. Text SHALL stay `<text>` elements, never paths. The font stack SHALL include Georgian-capable fonts: "Noto Sans Georgian", "Sylfaen", "DejaVu Sans", sans-serif.
- **FR-13 (charts).** The two camps SHALL use one fixed, colour-blind-safe pair throughout: pro-government `#2b6cb0` and opposition-leaning `#c05621`. Lines and bars SHALL also carry direct text labels, so that colour is never the only cue. No party colours SHALL be used.
- **FR-14 (tables as data).** The system SHALL write the following files to `tables/` in UTF-8 with a header row, with shares as decimals to 6 places:
  - `agenda.csv`
  - `camps.csv`
  - `daily.csv`
  - `coverage.csv`
- **FR-15 (manifest).** The system SHALL write `manifest.json` with:
  - run id;
  - `method_version`;
  - frozen boilerplate list path and sha256;
  - git commit;
  - `--generated-on` date;
  - window, outlets and N(o);
  - the cleaning rule `a5-v3` and the boilerplate list path and sha256, read from `runs.params_json`;
  - the sha256 of every output file (the 2 HTML files and 4 CSV files) and of the inputs `findings.en.md`, `findings.ka.md` and `ka_review.json`. The manifest does not hash itself.
  - the FR-9 warnings.
- **FR-16 (determinism).** Given the same DB, run, findings files, `--generated-on` and git commit, two runs SHALL produce byte-identical outputs. The SVG SHALL carry no random ids and no metadata date. Numbers SHALL be formatted with fixed precision. Iteration order SHALL be explicit, never dict or set order. The system SHALL use no wall-clock time anywhere in the output.
- **FR-17 (neutral generated text).** Generated text SHALL describe what was published and SHALL NOT use the words listed in §2 Non-Goals. Camp names SHALL be written as "outlets the project classifies as pro-government / opposition-leaning" on first use in each language.
- **FR-18 (footer).** Every page SHALL end with: run id (first 8 characters), window, `--generated-on`, git commit (first 7 characters), and "Atlas project — Ilia Chavchavadze Center".
- **FR-19 (exit codes).**
  These follow the project contract in `conventions.md`; no new meaning is given to any code.
  - 0: done.
  - 1: unexpected error.
  - 2: refused or invalid input. This covers:
    - an unknown run;
    - the FR-1 gate;
    - the FR-2a integrity check;
    - findings missing without `--draft`;
    - a missing `ka` key;
    - FR-11a record missing or mismatched without `--draft`.

    The message always names the reason.
  - 3: unsupported schema version (unchanged).
  - 4: DB locked (D-005/D-014).

CLI: `gtaf report-pilot --run <id> --out reports/pilot-2026-11 --generated-on YYYY-MM-DD [--draft] [--db data/gtaf.duckdb] [--log-dir logs]`

## 6. Examples table (these become the tests: write them first and watch them fail)

| # | Case | Input | Expected |
|---|---|---|---|
| E1 | normal | Pilot run; PASS recorded; 20 reviewed labels; both findings files | exit 0; 2 HTML + 4 CSV + manifest written |
| E2 | invalid | Run with no G3 verdict | exit 2; no file written in `--out` |
| E3 | invalid | Topic 16 has no review row (and, separately, newest row with `label_en` NULL) | exit 2; message names topic 16 |
| E4 | invalid | `--run nosuchrun` | exit 2; no file written |
| E5 | boundary | `findings.ka.md` missing, no `--draft` | exit 2 |
| E6 | boundary | Same as E5, with `--draft` | exit 0; both reports contain "DRAFT — not for circulation" |
| E7 | math | §4 worked example (A, B, C, D) | S(pro)=0.050000, S(opp)=0.005000, G=4.5, R=10.0, split=false |
| E8 | boundary | S(opp)=0, S(pro)=0.012 | R shown as "pro-government outlets only"; G=1.2 |
| E9 | boundary | Both camp shares 0 | Topic absent from `camps.csv` |
| E10 | split | Opposition-leaning outlets s=0.040 and s=0.002; S(pro)=0.020 | split=true |
| E11 | display | s = 0, 0.00049, 0.0005, 0.12345 | `0.0 %`, `<0.1 %`, `0.1 %`, `12.3 %` |
| E12 | scope | netgazeti row assigned to topic 3 | Not counted in any n, N or P; netgazeti appears in `coverage.csv` only |
| E13 | scope | A `discovery_source = archive` row in the window | Excluded from n and N |
| E14 | totals | Pilot run | The 20 named rows + "other topics" + "not assigned" pooled shares sum to 1.000 ± 0.001 |
| E15 | determinism | Run twice with the same inputs | The sha256 of every output file is identical |
| E16 | bilingual | Remove one `ka` key from the string table | exit 2; message names the key |
| E17 | traceability | Findings contain "41 %" and no table holds 41 % | exit 0; warning lists "41 %" on stderr and in the manifest |
| E18 | neutral text | Render both reports | None of the §2 forbidden words appears outside the findings section |
| E19 | ka review | `ka_review.json` matches all three hashes; no `--draft` | exit 0 |
| E20 | ka review | One `ka` string edited after the review was recorded; no `--draft` | exit 2; the message names the string key |
| E20b | ka review | `findings.ka.md` edited after the review; no `--draft` | exit 2; the message names `findings.ka.md` |
| E20c | ka review | A new review row changes topic 3's `label_ka` after the record; no `--draft` | exit 2; the message names topic 3 |
| E20d | ka review | `findings.ka.md` converted LF→CRLF only, text unchanged | exit 0 (hashes use normalised line endings) |
| E21 | ka review | `ka_review.json` missing, with `--draft` | exit 0; `report.ka.html` banner contains "Georgian text not yet reviewed"; `report.en.html` banner does not |
| E21b | ka review | `ka_review.json` missing, no `--draft` | exit 2 |
| E21c | ka review | One string changed after the record, with `--draft` | exit 0; `report.ka.html` banner contains "Georgian text changed since review" |
| E22 | integrity | A topic's assignments read through `method_version` + window differ from `web_topics.n_publications` by 1 | exit 2; message names the topic; no file written |
| E23 | helper | `report-pilot-ka-review` with one `ka` key missing | exit 2; `ka_review.json` not written |
| E24 | examples | A topic whose nearest document is a Netgazeti publication | That document is not shown; both shown headlines come from the six TV outlets |

Test quality rules (a)–(d) of SDD-V2 item 23 apply. In particular, E7, E11 and E14 assert the exact values written above. They must never be recomputed by calling the function under test.

## 7. Report structure (both languages, same order)

1. Title: "What Georgian TV channels' websites put on the agenda — November 2026 (pilot)". Then a one-paragraph scope statement.
2. Key findings: George's text (FR-8).
3. What we monitored: the six outlets with camp and N(o), the window, body coverage, and the excluded sources and why (`coverage.csv`).
4. The agenda: the FR-4 table, plus one horizontal bar chart of P(t) for the 20 named topics.
5. Where the camps differ: the FR-5 highlighted lists, then the full camp table. Per-outlet dot plot per topic, camp means marked.
6. When subjects peaked: the FR-6 small multiples.
7. Example headlines: FR-7.
8. How to read this / limits: FR-10.
9. Method annex: pipeline in five sentences; run id; method version; cleaning rule `a5-v3` (D-063); boilerplate list path and sha256 from `runs.params_json`; decisions D-048, D-053, D-055, D-057 (the strategy choice), D-059, D-062, D-064; and how to reproduce (the exact CLI line).

## 8. Validity review (Stage 6): how this report could mislead, and the guard

| Risk | Guard |
|---|---|
| A reader takes web publication for TV airtime | The title says "websites". FR-10 states it first in the limits. |
| The 20 named topics are read as "the whole agenda" | The totals rows (FR-4, E14) always show the other 102 topics and the unassigned share, so the table adds up to 100 %. |
| A camp difference is really one outlet's quirk, since the opposition camp is 2 outlets and Formula is small | Unweighted camp means, per-outlet values always beside them, and the split flag (E10). N(o) is shown. |
| Leaning labels are read as objective fact | The "classifies as" wording (FR-17); D-048 is cited in the annex. |
| Repeated identical statements inflate a topic | FR-10 says counts are publications. Repetition is part of the agenda, and the report says so instead of hiding it. |
| A model label misnames a subject | Only human-reviewed labels are used (FR-1). The 2/20 error rate is disclosed (FR-10). |
| Generated text implies intent or falsity | The forbidden-word test (E18); interpretation is only in signed findings. |
| A number in the findings drifts from the data | The FR-9 traceability warning (E17). |
| Imedi's missing first three days bias Imedi | Shares are within-outlet, so the denominator is consistent; the gap is disclosed. |
| A later refit overwrites the assignments, and the report silently reads someone else's run | The FR-2a integrity check (E22). |
| Georgian text drifts after review | The FR-11a hashes (E20–E20c). |

Devil's advocate: "a topic covered only by pro-government outlets proves a coordinated campaign." The report cannot show coordination or intent. It shows salience and timing only. Any such claim belongs in the findings, with George's name on it.

## 9. Boundaries

- **Always:** read the run by id; keep the output UTF-8 and deterministic; tests first; ruff, mypy and pytest green before commit; commit to `report1-prep`.
- **Ask first:**
  - adding any dependency (none is needed: charts are hand-written SVG, FR-12);
  - any schema change;
  - any change to a frozen setting (cleaning A5, strategy, labels);
  - creating a git tag.
- **Never:**
  - call an LLM;
  - write to `web_topics` or the label tables directly (a corrected label goes only through `gtaf agenda-labels review`, FR-11a);
  - name a non-verified topic;
  - change a reviewed Georgian text without a new review (FR-11a);
  - record `ka_review.json` without George's word;
  - include non-TV sources in figures;
  - read `.env`;
  - push to `main` or force-push;
  - set any `.status` to approved.

## 10. Scalability and logging

- Input is about 12,800 publications and 122 topics. That is one aggregate query per table, with no per-topic query loop (no N+1).
- The output is about 1 MB.
- Log the events `report.started`, `report.gate_refused`, `report.written` and `report.traceability_warning` (run id, path, counts). Never log a body or a headline.

## 11. Requirements Mapping

| Req | Satisfied in | Checked by |
|---|---|---|
| FR-1 | application gate before any write | E2, E3 |
| FR-2 | CLI and repository `agenda_run(run_id)` | E4 |
| FR-2a | application integrity check before any write | E22 |
| FR-3 | repository scope query | E12, E13 |
| FR-4 | domain `agenda_rows()` | E1, E14 |
| FR-5 | domain `camp_rows()` | E7, E8, E9, E10 |
| FR-6 | domain `daily_counts()` and presentation chart | E1 |
| FR-7 | representatives recomputed from stored vectors, TV outlets only | E1, E24 |
| FR-8 | presentation, findings include | E5, E6 |
| FR-9 | presentation, number extractor | E17 |
| FR-10 | presentation, limits section from stored values | E1 (exact values asserted) |
| FR-11 | string table, `ka` completeness check; KA decimal comma in HTML | E16, E11b |
| FR-11a | `ka_review.json` hash check, helper command | E19, E20, E20b–d, E21, E21b–c, E23 |
| FR-12, FR-13 | presentation, HTML and SVG | E1, E15 |
| FR-14, FR-15 | writer and manifest | E1, E15 |
| FR-16 | writer and SVG settings | E15 |
| FR-17 | string table and text check | E18 |
| FR-18 | presentation footer | E1 |
| FR-19 | CLI exit mapping | E2–E6, E16, E20–E23 |

## 12. Delivery and sign-off

1. The agent restates this spec in its own words (Requirements Validation), lists its questions, and waits.
2. George sets `SPEC-025.status` to `approved`.
3. Tests first (all of E1–E24, including the lettered cases), then implementation. The first run is made with `--draft`.
4. George and the Architect review the draft and write `findings.en.md` and `findings.ka.md`. The Georgian review (FR-11a) happens in Claude:
   - the agent exports the `ka` strings and labels to one file;
   - the Architect edits that file with George's Georgian skills;
   - George approves;
   - the agent writes the edited text back and records `ka_review.json`.
5. The final run is made without `--draft`. Tag `pilot-2026-11` only after George asks for it.
