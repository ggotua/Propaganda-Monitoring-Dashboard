# SPEC-022: Web agenda — one topic model across six outlets

Feature:      Agenda (P2) — topic assignment for web publications, the input framing waits on
Tag:          `[ML]`
Rigor tier:   Formal (D-001 — the brief's first deliverable; Stage 5 validity review is mandatory, not advisory)
Priority:     P0 — SPEC-014 (framing) is implemented and cannot run without the table this spec fills
Status:       See `SPEC-022.status`. This line is for human reference only.
Dependencies: SPEC-007 (the topic chain and D-020), SPEC-018 / SPEC-020 (web publications, full text),
              SPEC-014 (the consumer: `MIN_TOPIC_PUBLICATIONS = 30`), migration 017 (`publication_topics`,
              created empty and written by nothing)
Related docs: `docs/ANALYSIS-BRIEF.md` v2.0 §2.1 and §5 (P2 Agenda) · `docs/ANALYTICAL-POLICY.md` (G-1, G-2,
              G-3, G-6, G-7) · `docs/TOPIC-EVAL.md` (SPEC-007's measurements) · D-020, D-034 §6, D-035, D-042,
              D-048, D-013
Supersedes:   nothing. It closes the dependency gap recorded at the end of `SPEC-014-framing.md`.

---

## 1. Overview

SPEC-014 extracts Entman frames for *prevalent* topics, and its prevalence rule reads
`publication_topics`. That table exists (migration 017) and is empty: nothing in the pipeline assigns a
topic to a web publication, so `gtaf framing` refuses with exit 2 rather than infer a topic from a
headline. This spec builds the stage that fills it.

The stage is the brief's first deliverable (P2 Agenda, §2.1): *for each outlet, what topics does it
publish, in what volume, and when?* Its output is used twice — by SPEC-014 as the gate on what may be
framed, and by the report as weekly topic shares per outlet.

Three design decisions carry the spec:

1. **One topic model is fitted across all six outlets together**, so the outlets share one topic space
   and a topic id means the same thing in every outlet. Six per-outlet models would produce six
   incomparable vocabularies and make "the same topic in two outlets" a manual mapping — which is the
   comparison the brief exists to make.
2. **The unit is the publication** — title plus cached body text — not a broadcast segment. A
   publication is the unit of evidence D-034 §5 fixed, and it is not interchangeable with a 30-second
   segment (D-034 §1). Web-specific parameters are chosen by measurement (§4.3), not carried over by
   assumption.
3. **The window is the report period** (D-003's two-month cadence; the first report is the one-month pilot
   2026-11-01 … 2026-11-30, D-053). A fit is versioned, and re-fitting later is a new run with a new
   `method_version`, because a topic model's clusters are not stable objects across corpus growth (§15, risk 1).

### Volume at hand — an illustrative *pre-backfill* snapshot (`docs/STATUS.md`, 2026-12-04)

> **Illustrative only.** The table below is a point-in-time snapshot taken *before* the body backfill
> (§4.4). It is here to show the shape of the corpus — two large outlets, four small ones, a 4:2 leaning
> split — and **no figure in this spec is computed from it**. The stage reads the corpus and computes the
> numbers at run time (§7 FR-6, FR-20): every outlet's publication count over the window, its with-body
> count, and the reachability of SPEC-014's `MIN_TOPIC_PUBLICATIONS`. Each row below is replaced by a
> measured row on the first run, and the whole table is re-checked once the backfill completes (§16).

| Outlet | Leaning (D-048) | Publications stored | Share of corpus |
|---|---|---|---|
| Imedi | pro-government | 1,029 | 57 % |
| TV Pirveli | opposition | 670 | 37 % |
| GPB (First Channel) | pro-government | 25 | 1.4 % |
| Formula | opposition | 18 | 1.0 % |
| Rustavi 2 | pro-government | 16 | 0.9 % |
| POSTV | pro-government | 16 | 0.9 % |
| Independent sites (publika, netgazeti, civil) | none | 33 | 1.8 % |
| **Total** | **4 pro-government / 2 opposition** | **1,807** | |

Two facts in that table drive requirements and must not be smoothed away:

- **The leaning split is 4:2 and the volume split is 1,029 : 688.** Any pooled "pro-government vs
  opposition" share would be Imedi's share with a cohort label on it. §9 forbids the pooled figure.
- **Four outlets carry a few dozen publications each, against more than a thousand for the largest.** A
  single model fitted on the pooled corpus will find topics for the two large outlets and assign the
  small ones to whatever few topics match, or to outliers. The per-outlet outlier rate is therefore a
  *reported* figure (§7 FR-6), and an outlet whose entire window is smaller than one topic's floor is a
  fact about coverage, not a finding about the outlet. Which outlets those are is measured at run time
  from the per-outlet window counts, not read off the snapshot above.

The success test is one sentence: *a reader can see, for a named week and a named outlet, how many
publications carried each topic, out of how many publications that outlet stored that week, with the
unclassified remainder stated.*

## 2. Non-Goals

- **No merged corpus.** A publication is never mixed with a broadcast segment in one figure, one share
  or one model (D-034 §1).
- **No airtime claim.** The output describes what a site published, never what a channel aired (D-045
  withdrew the concordance licence).
- **No sentiment, stance, frames or narratives.** Framing is SPEC-014's stage, downstream of this one.
- **No trend or change claim.** Two adjacent weeks are not a trend (G-4); the report's trend language is
  gated elsewhere.
- **No deterministic topic taxonomy.** The topics are inductive per fit; the spec does not promise stable
  topic ids across windows, and every number is labelled with its `method_version`.
- **No cross-outlet claim for an outlet with no recorded leaning** (D-046). Such an outlet contributes
  volume counts but is excluded from any leaning-based sentence.
- **No daily product** — the rapid-response question is open with George (ANALYSIS-BRIEF §3).
- **No re-fetch of article bodies at analysis time.** The body used for a fit is the cached body (§4.4),
  so a figure stays reproducible after a page is edited.

## 3. Boundaries

✅ **Always**: state the denominator and the unclassified share with every figure (G-6, G-7); record
`method_version`, model name and every parameter on the run; keep the outlier rate next to every share;
show per-outlet yield beside any cross-outlet table; keep body text out of the database and out of logs.

⚠️ **Ask first** (stop and ask George): changing `MIN_TOPIC_SIZE_WEB`, `MAX_OUTLIER_RATE` or
`MIN_BODY_COVERAGE` after a figure computed under them has been cited anywhere; publishing a grouped
pro-government/opposition share at all; changing stopwords or `max_df` after the first fit (D-020 is the
record of what that costs); fitting on title-only text.

🚫 **Never**: write an outlier (`topic_id = -1`) into `publication_topics`, where a downstream stage could
frame "unclassified"; assign a topic from a title alone (D-042's precedent — title-only labelling is
refused); renormalise shares to 100 % without stating the excluded remainder; present a keyword list as a
topic name; fit one model per outlet and compare the results as if they were the same topics; tune
`min_topic_size` by looking at the chart you want.

## 4. Reuse of the SPEC-007 chain, and where web text differs

### 4.1 Reused unchanged

The topic chain is not rebuilt. Every element below is reused as-is, with its decision record, so a
reader of `TOPIC-EVAL.md` can compare the two corpora on the same method:

| Element | Value reused | Record |
|---|---|---|
| Embedding model | `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` (768-d) | D-020; chosen on measured outlier rate, not size |
| Vectoriser | `CountVectorizer(ngram_range=(1,2), min_df=3, max_df=0.4)` with the Georgian stopword list | D-020 |
| Dimensionality reduction | UMAP `n_neighbors=15`, `n_components=5`, `min_dist=0.0`, cosine, seed 42 | SPEC-007 §3 |
| Clustering | HDBSCAN, `cluster_selection_method="eom"`, `prediction_data=True` | SPEC-007 §3 |
| Outliers | kept as `topic_id = -1`, counted, reported — never silently dropped | SPEC-007 §3 |
| Determinism | the seed lives on UMAP and HDBSCAN, not on BERTopic (which takes no seed) | SPEC-007, deviation 1 |
| Versioning | `method_version` on every assignment row | D-009 |

The stopwords are the load-bearing part of D-020: without them the model clustered Georgian *grammar*.
That finding was invisible in every metric and only the keywords exposed it, so the coherence read in
§10 is not optional.

### 4.2 Three differences the web corpus forces

1. **Length.** A broadcast segment is ~30 s of speech (tens of words). An article is hundreds of words.
   The embedding model has a fixed input window, so a long article is **truncated** unless a strategy is
   chosen. This is measured (§4.3), never assumed.
2. **Register.** Written news, not transcribed speech. SPEC-007's validity question 2 ("does ASR noise
   become the signal?") inverts: there is no ASR noise, but there *is* boilerplate — footers, "read also"
   teasers, share prompts, photo credits, quoted agency copy — plus editorially evaluative headlines.
   SPEC-007's own failure (a 51-segment cluster of greetings and thanks, i.e. a *format* wearing a
   topic's clothes) is the model for what to look for here: the check is whether a cluster's top terms
   describe a subject or a template.
3. **Duplication.** Wire copy is republished across outlets, and `ingest-web` dedupes only *within* a
   source (`duplicate_by_body`). The same article under two outlets is legitimate evidence about both
   outlets, but it is **not** two independent draws, and it inflates a topic's share twice. The run
   reports the cross-outlet duplication rate (§7 FR-10) and does not merge the rows.

### 4.3 The length question, measured

The measurement question is: *what text does the model actually see, and does the choice change the
topics?* Protocol, recorded in `docs/WEB-TOPIC-EVAL.md`:

1. **Describe the input.** Per outlet, over the report window: median and quartiles of `body_chars`,
   title length, and the **truncation share** — the fraction of publications whose body exceeds the
   model's input window. The window is read from the loaded model (`max_seq_length`) and recorded on the
   run; it is not quoted from memory. Token counts come from the model's own tokenizer.
2. **Fit three strategies** on the same publications, same seed, and record outlier rate, topic count,
   median topic size and wall time for each:
   - **S1 `title_lead`** — title plus the first `TITLE_LEAD_CHARS` characters of the body;
   - **S2 `chunk_mean`** — split the body into window-sized chunks, embed each, and use the mean vector;
   - **S3 `title_only`** — the title alone (the control; expected to fail, and its failure is evidence).
3. **Measure stability, not just outliers.** For S1 and S2, the share of publications whose topic
   assignment is identical under both. A strategy that halves the outlier rate but reshuffles 40 % of
   assignments has not improved the model, it has moved the noise.
4. **Read the labels.** The 20-topic coherence sample (§10) is inspected under the winning strategy for
   the format-cluster failure of §4.2.2.
5. **Compare a balanced fit with the unbalanced one.** The corpus is uneven (§1), so a pooled fit is
   largely the vocabulary of the largest outlet. Fit the winning strategy **twice**: (a) *unbalanced* —
   every publication with a body; (b) *balanced* — a sample with an **equal cap per outlet**
   (`FIT_BALANCED_CAP`, §5), taking each outlet's most recent publications up to the cap, and then
   assign **all** publications against the fitted model. Compare the two on **outlier rate per outlet**
   and **assignment stability** (the share of publications whose topic assignment is identical between
   the two fits). Neither is automatically better: a balanced fit can lift a small outlet's coverage at
   the cost of moving a large outlet's assignments, and a fit that reshuffles assignments without
   reducing outliers per outlet has moved noise, not improved the model. The winner — and the cap it
   used — is recorded in `docs/WEB-TOPIC-EVAL.md` and a `decisions.md` entry. `FIT_SAMPLE` is the single
   switch, in `application/methods.py` beside `ACTIVE_SEG_METHOD` and `EMBED_STRATEGY`.
6. **Record the decision.** The winning strategy, the winning fit sample and all numbers go into
   `docs/WEB-TOPIC-EVAL.md` and a `decisions.md` entry; the losing options stay in the document with
   their numbers. `EMBED_STRATEGY` is the single switch for the text, in `application/methods.py`.

`title_only` (S3) is fitted **as a control only**. It never writes `publication_topics`: D-042 already
established that labelling a publication from its title measures the headline, not the article.

**Which window the measurement runs on, and which window uses it.** The measurement (§4.3) runs once, on the
widest window the corpus holds (2026-10-01 … 2026-11-30, the window `docs/WEB-TOPIC-EVAL.md` measures): its job is
to settle a *method*, and a method is not a property of a month. The values it settles are then applied to the
**pilot window 2026-11-01 … 2026-11-30**, which is the first real fit and the report series' baseline (D-053). No
number from the measurement run reaches a report: the run that produces report 1's figures is a fit on the pilot
window with the settled `EMBED_STRATEGY` and `FIT_SAMPLE`.

### 4.4 The body text does not exist yet — this spec creates the cache

D-034 §6 decided that body text is *transient — a git-ignored cache, used for analysis and not
redistributed*. That cache was never built: `publications` stores `excerpt`, `body_hash` and
`body_chars`, and the body itself is discarded at ingest. **A topic fit on titles alone is refused
(§4.3, D-042), so the cache is this stage's dependency and this stage builds it.**

- `gtaf ingest-web` writes each retrieved body to `data/web-body/<publication_id>.txt` (git-ignored —
  listed in `.gitignore` alongside `data/raw`), once, and never redistributes it.
- **Backfill is a first-class task, not a footnote.** The publications already stored when this spec was
  drafted have no cached body. Recovering them means re-requesting article pages under SPEC-018's rules
  and SPEC-020 FR-5 — `robots.txt` honoured, **at least 2 s between requests per source**, never a
  disallowed path — so the backfill is bounded, logged, and reports a count of bodies it could **not**
  recover (page gone, blocked, no body on the page).
- **Formula is full text, like every other outlet.** D-048 permits article pages at `/News/<id>` (capital
  `N`, which `Disallow: /news/%` does not cover) and supersedes D-034's decision to start Formula with
  headlines only. Formula bodies enter this cache, this fit and the framing gate exactly as the other
  outlets' do, at the same 2 s rate; where the backfill cannot recover a body, Formula is counted like
  any other outlet (FR-5, FR-6).
- A publication without a cached body is **left without a topic**, counted, and reported
  (`body_coverage`). It is not guessed from its title and it is not silently dropped.

## 5. Configuration

Proposed values. Every one is a policy knob: George may change any of them at approval, and after that
changing one is an Ask-First act (§3). All of them are **provisional**: each is re-checked against the
per-outlet counts the first real run measures and again once the body backfill completes (§16, answer 1),
and no rationale below depends on a snapshot number.

| Parameter | Proposed | Why this number |
|---|---|---|
| `MIN_TOPIC_SIZE_WEB` | **15** (was 25; A4) | SPEC-007 used 15 for 2,355 short segments. 25 was chosen for a sample of ~2,300 publications; A4 fits up to 2,000 per outlet, so a cluster of 15 *distinct* documents is no longer the coincidence it was. The rationale is about unit count and heterogeneity, not any snapshot figure: it is re-checked against the per-outlet window counts the run measures (§1, §22). |
| `MIN_PUBLICATIONS` | **200** | SPEC-007's refusal floor (its FR-6), applied to the publications the run actually finds with body text. Below this order of magnitude, clustering produces a confident-looking model of nothing. Provisional: re-checked after the backfill, when the window count is measured. |
| `MIN_BODY_COVERAGE` | **0.75** | Below three quarters the agenda would describe a minority of stored publications; the run still writes assignments but marks shares non-reportable. |
| `MAX_OUTLIER_RATE` | **0.50** | ANALYTICAL-POLICY G-2, applied at the run level: above half unclassified, the output is coverage, not shares. |
| `EMBED_STRATEGY` | `chunk_mean` (settled by the §4.3 measurement — D-055) | The switch is settled by measurement: `chunk_mean` 33.6 % outliers against `title_lead`'s 42.1 %, and 97.2 % of bodies exceed the model's window. |
| `TITLE_LEAD_CHARS` | **1,200** | A title plus roughly the first three paragraphs: enough to carry the article's subject, short enough to sit inside the model window for most articles. Checked against the measured length distribution (§4.3 step 1). |
| Text cleaning | outlet title suffixes, hashtags/channel tags and HTML entities removed before embedding **and** c-TF-IDF; `CHUNKER_VERSION = 2` (A4) | The pilot's term lists carried `Rustavi2`, `1tvმეცნიერება` and `&nbsp;`: shared vocabulary that describes the outlet, not the story (D-056). The cleaner is one function, so keywords and embeddings cannot see different text (§22.2). |
| `FIT_SAMPLE` | `balanced` (settled by the §4.3 measurement — D-055) | `pooled` fits every publication with a body; `balanced` fits an equal per-outlet sample and then assigns all publications. Measured: 27.5 % outliers / 28 topics against pooled's 42.1 % / 123, and every outlet's rate falls. |
| `FIT_BALANCED_CAP` | **`FIT_BALANCED_CAP_MAX = 2000`**, applied as `min(2,000, largest outlet count)` (A4; supersedes the derived `largest ÷ outlets`) | The pilot's derived cap was 692 — 2,318 of 12,829 publications — and a fit sample a fifth of the corpus produced a catch-all holding 41 % of the assignments (D-056). The ceiling is a memory/time bound, not a balance: an outlet below it contributes all of its window. Recorded on the run so the fit is reproducible. |
| UMAP / HDBSCAN | 15 / 5 components, `min_dist=0.0`, cosine, `eom`, seed 42 | SPEC-007 §3, unchanged. |
| Outliers | stored as a count on the run; **not** written to `publication_topics` | §3 Never. |
| `method_version` | `webtopic-<model>-<strategy>-1` | D-009: a re-run with a different strategy must not look like the same method. |
| `LABEL_PROMPT_VERSION` | `webtopic-label-v1` | Prompt changes invalidate the label cache (SPEC-005). |
| Window | the report period — the pilot month **2026-11-01 … 2026-11-30** first, then D-003's two months (D-053) | The unit of delivery, and long enough that weekly cells can be computed by grouping, not by a second fit. The window is a parameter, never a constant. |

## 6. Data model and write protocol

Migration **018** (append-only; 017 is not edited). Names are proposals; the requirement is what the
tables must make possible, not the spelling.

```sql
CREATE TABLE web_topics (
    run_id          TEXT NOT NULL REFERENCES runs(run_id),
    topic_id        INTEGER NOT NULL,
    label_ka        TEXT,
    label_en        TEXT,
    keywords        TEXT[] NOT NULL DEFAULT [],
    n_publications  INTEGER NOT NULL CHECK (n_publications >= 0),
    method_version  TEXT NOT NULL,
    PRIMARY KEY (run_id, topic_id)
);

CREATE TABLE web_topic_metrics (
    run_id                 TEXT PRIMARY KEY REFERENCES runs(run_id),
    window_start           DATE NOT NULL,
    window_end             DATE NOT NULL,
    n_stored               INTEGER NOT NULL,
    n_with_body            INTEGER NOT NULL,
    n_modelled             INTEGER NOT NULL,
    n_outliers             INTEGER NOT NULL,
    outlier_rate           REAL NOT NULL CHECK (outlier_rate >= 0 AND outlier_rate <= 1),
    body_coverage          REAL NOT NULL CHECK (body_coverage >= 0 AND body_coverage <= 1),
    duplicate_rate         REAL NOT NULL CHECK (duplicate_rate >= 0 AND duplicate_rate <= 1),
    embedding_window       INTEGER NOT NULL,
    truncation_share       REAL,
    reportable             BOOLEAN NOT NULL,
    coherence_sample       INTEGER NOT NULL,
    label_agreement        REAL,
    label_validator_model  TEXT
);

CREATE TABLE web_topic_outlet_metrics (
    run_id         TEXT NOT NULL REFERENCES runs(run_id),
    source_id      TEXT NOT NULL REFERENCES sources(source_id),
    n_stored       INTEGER NOT NULL,
    n_with_body    INTEGER NOT NULL,
    n_modelled     INTEGER NOT NULL,
    n_outliers     INTEGER NOT NULL,
    outlier_rate   REAL NOT NULL,
    PRIMARY KEY (run_id, source_id)
);
```

**Write protocol.** `publication_topics` (017) stays the *current assignment* table — one row per
publication that carries a topic, `method_version` and `assigned_at` on every row — and it is written
atomically per fit: the previous generation's rows are deleted and committed, then the new rows are
inserted, per D-013's two-transaction rule and DuckDB 2.0's FK behaviour. A reader therefore never sees
a half-written generation, and a failed fit leaves the previous assignments intact or none — never a
mixture. `publication_topics` gains no `run_id`: the table holds exactly one generation, and the
generation is identified by `method_version` plus the `runs` row.

Why the metrics live in their own tables rather than in `runs.params_json`: they are read by a gate
(`reportable`), and a gate that has to parse JSON is a gate that will one day be skipped. `runs.params_json`
still carries the full parameter set and the model names, as SPEC-007 FR-4 requires.

## 7. Acceptance criteria (EARS)

**The fit**

- **FR-1** WHEN `gtaf agenda` runs over the report window, THE SYSTEM SHALL fit **one** topic model over
  the publications of **all configured outlets together** and SHALL NOT fit a model per outlet.
- **FR-2** THE SYSTEM SHALL create one `runs` row (stage `web_topics`, status `ok` only on success,
  `failed` on an exception) with the model, the strategy, every parameter and the label cost recorded.
- **FR-3** THE SYSTEM SHALL write one `web_topics` row per discovered topic and one `publication_topics`
  row per publication that carries a topic, each carrying `method_version`.
- **FR-4** WHEN a publication is an outlier, THE SYSTEM SHALL count it, store it in `web_topic_metrics`
  and `web_topic_outlet_metrics`, and SHALL NOT write it to `publication_topics`.
- **FR-5** WHEN a publication has no cached body, THE SYSTEM SHALL leave it without a topic, SHALL count
  it as unmeasured, and SHALL NOT assign a topic from its title.
- **FR-6** THE SYSTEM SHALL report, per outlet: stored, with-body, modelled, outlier count and outlier
  rate — so an outlet whose window is too small to enter the model is visible rather than absent.
- **FR-7** WHEN the window holds fewer than `MIN_PUBLICATIONS` publications with body text, THE SYSTEM
  SHALL refuse to fit, exit 2, name the shortfall and write no run row.
- **FR-8** WHEN `body_coverage` is below `MIN_BODY_COVERAGE`, THE SYSTEM SHALL still write the
  assignments and SHALL mark the run `reportable = FALSE` with the coverage figure.
- **FR-9** WHEN `outlier_rate` exceeds `MAX_OUTLIER_RATE`, THE SYSTEM SHALL mark the run
  `reportable = FALSE` and every printed share SHALL be labelled coverage-only (G-2).
- **FR-10** THE SYSTEM SHALL compute and report the cross-outlet duplication rate (publications whose
  content fingerprint matches a publication of another outlet) and SHALL NOT merge those rows.
- **FR-11** WHEN `gtaf agenda` runs twice with the same parameters, inputs and seed, THE SYSTEM SHALL
  produce an identical topic count and identical assignments (determinism).

**The figures**

- **FR-12** WHEN weekly topic shares are printed, THE SYSTEM SHALL use **that outlet-week's own**
  denominator, SHALL print numerator and denominator, and SHALL print the unclassified share beside them.
- **FR-13** THE SYSTEM SHALL NOT compute a pooled pro-government/opposition share. Where outlets are
  grouped, THE SYSTEM SHALL print each outlet's figure, name the 4:2 split (D-048) and state the
  volume split that makes a pooled figure Imedi's figure.
- **FR-14** THE SYSTEM SHALL print `method_version`, the window, the outlet count and the outlier rate
  with every figure (G-6).

**The labels and the gates**

- **FR-15** THE SYSTEM SHALL label every topic in Georgian and English through the LLM gateway, SHALL
  record the cost, and WHEN the estimated cost would exceed the remaining monthly budget, SHALL refuse
  before opening the run (no run row, exit 2).
- **FR-16** WHEN a label call fails or returns an unparsable reply, THE SYSTEM SHALL store `NULL` labels
  for that topic and SHALL NOT invent a label from the keywords; the topic stays usable as a cluster and
  is excluded from any figure that names it.
- **FR-17** THE SYSTEM SHALL re-label a sample of topics with a **different vendor** (D-010) and record
  the agreement and the validator model on the run.
- **FR-18** THE SYSTEM SHALL write a coherence sample — at least `COHERENCE_SAMPLE_TOPICS` topics, each
  with its top terms and three example headlines — to `docs/WEB-TOPIC-COHERENCE.md`, for George's **G3**
  check.
- **FR-19** WHILE G3 has not been recorded as passed, THE SYSTEM SHALL NOT present any topic figure as a
  finding in a report; the figures remain internally available with the statement that G3 is pending.

**The input to SPEC-014**

- **FR-20** THE SYSTEM SHALL NOT define its own prevalence floor. It SHALL compute every outlet's
  publication count over the window **from the corpus at run time** (never from a stored snapshot), SHALL
  write assignments so that SPEC-014's `MIN_TOPIC_PUBLICATIONS = 30` per outlet-week can be evaluated,
  and SHALL report how many `(topic, outlet, week)` cells clear it and which outlets cannot reach 30
  publications in the whole window.

## 8. The threshold that feeds SPEC-014

SPEC-014's prevalence rule is `MIN_TOPIC_PUBLICATIONS = 30` publications of one topic, in one outlet, in
one week (`domain/framing.py`). This stage does not revisit that number; it makes it *evaluable* and it
reports the arithmetic honestly, because on web data the floor is demanding. **The stage computes the
arithmetic, it does not recite it.**

The table below is the same **pre-backfill snapshot** as §1 and is **illustrative only**: it shows the
shape of the problem — how far the smaller outlets' whole-window volume sits below one week's floor — and
it is not an input to any figure. The run computes each outlet's window count, its with-body count, and
whether an outlet-week can reach 30 **from the corpus at run time** (FR-6, FR-20) and prints the result;
after the backfill the measured counts replace every number in this table.

| Outlet | Publications in the whole window (snapshot) | Can an outlet-week reach 30? |
|---|---|---|
| Imedi | 1,029 | yes — a topic with 3 % of a 120-publication week clears it |
| TV Pirveli | 670 | yes, for a large topic |
| GPB | 25 | **no** — the entire window is below the floor |
| Formula | 18 | **no** — the snapshot count is below the floor; Formula is full text (D-048), so the run measures it like any other outlet |
| Rustavi 2 | 16 | **no** |
| POSTV | 16 | **no** |

So the expected output of the first real fit is a **per-outlet reachability line computed at run time**:
for each outlet, its window count and whether 30 publications of one topic in one week is arithmetically
possible at all. Outlets for which it is not are named, with the reason — a coverage fact that has
nothing to do with framing — and that is printed by the run, never hard-coded from this snapshot and
never discovered later. It is also the honest answer to "why is framing only on some outlets?" — whatever
that set turns out to be once the counts are measured.

## 9. Weekly shares per outlet

The brief's question is "what share of an outlet's publications is given to each topic per week, and how
does that share differ from other outlets covering the same week?" (`ANALYSIS-BRIEF.md` §2.1). The
command `gtaf agenda-shares --week <YYYY-MM-DD>` prints, read-only:

```
outlet      week        topic                  n    denominator   share    unclassified
imedi       2026-10-05  China visit           41    118           34.7 %   28.0 %
imedi       2026-10-05  (unclassified)        33    118           28.0 %
tvpirveli   2026-10-05  EU / US / Russia      29     96           30.2 %   21.9 %
stored 1,807 · with body 1,240 · modelled 1,205 · outliers 331 (27.5 %) · method webtopic-… · window …
per-outlet yield: imedi 96 % · tvpirveli 88 % · gpb 0 % (no body) · formula 84 % · …
```

Rules the output obeys:

1. **A denominator per outlet-week**, from that week's stored publications — not the period total, not
   the corpus total (SPEC-015's rule, applied to a different unit).
2. **A week with no publications prints as 0 with its zero denominator**, not as a missing row.
3. **The unclassified remainder is a row, not a footnote** (G-7), and shares are never renormalised.
4. **Yield travels with the table** (§7 FR-6): a 34 % share of an outlet that stored 16 publications is
   five publications, and a reader must see that before comparing it with Imedi's 41.
5. **No pooled cohort figure** (§7 FR-13). The 4:2 split is named; each outlet stands alone; any grouped
   sentence must also state that Imedi is 57 % of the corpus.

## 10. Labels, and the G3 coherence check

**Labels ka + en.** Keywords are not topic names (SPEC-007 §1, `TOPIC-EVAL.md` §3). Each topic is
labelled through the LLM gateway (SPEC-005) in one call that returns a Georgian phrase and an English
gloss, with the top ten terms and three example titles as input (`LABEL_PROMPT_VERSION =
webtopic-label-v1`). A reply that cannot be parsed leaves `label_ka`/`label_en` `NULL` — never a keyword
promoted to a name (FR-16). The call is cached by prompt hash, so a re-run of the same fit costs nothing.

**Cross-vendor agreement (FR-17).** A sample of at least ten topics is re-labelled by a second vendor
(gemini proposes, deepseek validates — D-010). Agreement is recorded on the run; a label whose two
vendors disagree is not published as the topic's name, and the topic appears with its keywords instead.

**Labelling a stored run.** Labels are normally written during a fit, which leaves a run that was
fitted without a provider unlabelled forever. `gtaf agenda-labels --run <id> [--provider deepseek]
[--validator-provider gemini] [--relabel]` closes that gap: it reads the run's own `web_topics` rows and
its stored headlines, renders the same prompt the fit renders, and writes `label_ka`/`label_en` (and the
matching `publication_topics` labels) with the same gateway, cache, budget pre-flight and NULL-on-unusable
rules. It is a labelling pass over an existing run — it never refits, and `--validator-provider` records
the FR-17 check for the largest topics exactly as a fit would.

**G3 — George's coherence check (FR-18, FR-19).**

G3 here is the project owner's human coherence gate: *a sample of topics, each with example headlines, so
a person can judge whether the clusters are subjects rather than templates.* It is named G3 by George and
is **distinct from** ANALYTICAL-POLICY's `G-3` (the two-channel comparison gate, hyphenated), which also
binds this stage and is checked separately in §7 FR-13 and the report.

The check exists because SPEC-007's predicted failure materialised: one of its 30 broadcast topics was a
cluster of greetings and thanks — a *format* wearing a topic's clothes — and no metric revealed it. Web
text has more templates than broadcast speech: footers, "read also" teasers, photo credits, live-blog
stubs.

Mechanics:

- `docs/WEB-TOPIC-COHERENCE.md` is regenerated by every fit: for each of `COHERENCE_SAMPLE_TOPICS = 20`
  topics (largest first, plus every topic an outlet's figures would name), the label, the top ten terms,
  the size, and three **real headlines** with their outlet and date. **Since A4 (§22.2, FR-A4.6)** the sample
  shows two *representative* members plus five *random* headlines per topic and the topic's outlet mix, because
  newest-first headlines hid a template as a subject (D-056).
- George returns one of three verdicts per topic — *coherent subject*, *template/mixed*, *incoherent* —
  and a whole-run verdict: **G3 pass** (the subject-looking majority carries the figures),
  **G3 conditional** (named topics excluded, the rest usable), **G3 fail** (no figure published).
- The verdict is recorded as a `decisions.md` entry by George, like D-039/D-040 for the stance gates. The
  agent writes the sample and the numbers; it never records the verdict.
- A topic judged *template* is stored and shown as a format bucket, excluded from topic shares, and kept
  in the coverage line — the same treatment SPEC-007's t10 needed and did not get until review.

## 11. Cost estimate against the ~USD 20/month budget

This stage makes **no per-publication LLM call**: clustering is local (embeddings, UMAP, HDBSCAN), which
is what makes it cheap enough to re-run when the corpus grows.

| Item | Calls | Price | Cost |
|---|---|---|---|
| Topic labels (ka + en, one call per topic) | ≈ 60 topics | DeepSeek ≈ $0.00015/call (D-026: 30 labels = $0.004608) | ≈ **$0.009** |
| Cross-vendor label validation | 10 topics | same | ≈ $0.002 |
| Embeddings | 0 API calls | local model | $0 |
| **Total, plausible fit** | ≈ 70 | | **≈ $0.01** |
| **Ceiling, pathological fit** (200 topics, 20 validations) | 220 | | ≈ $0.033 |

Against a USD 20/month budget that is **0.2 %**, and two orders of magnitude below SPEC-014's framing
pass, because framing calls the model per publication and this stage calls it per topic. On the free-tier
Gemini chain the monetary cost is **$0** and the binding constraint becomes quota, not money; the run
refuses before opening if the estimate would overshoot the remaining budget (FR-15), so a quota
exhaustion cannot leave a half-labelled run behind.

## 12. Examples (equivalence partitioning + boundary value analysis)

Every threshold gets a below / at / above triple, and each row names the test that pins it. Expected
values are computed by hand in the test, never by the code under test.

| # | Requirement | Input | Expected |
|---|---|---|---|
| E1 | FR-7 (EP, too small) | 199 publications with body | refuse, exit 2, shortfall named |
| E2 | FR-7 (on boundary) | 200 | fit proceeds |
| E3 | FR-7 (above) | 201 | fit proceeds |
| E4 | FR-8 (below) | body_coverage 0.749 | assignments written, `reportable = FALSE` |
| E5 | FR-8 (on boundary) | 0.750 | `reportable = TRUE` |
| E6 | FR-8 (above) | 0.751 | `reportable = TRUE` |
| E7 | FR-9 (below) | outlier_rate 0.499 | `reportable = TRUE` |
| E8 | FR-9 (on boundary) | 0.500 | `reportable = TRUE` (the gate is *exceeds* 50 %) |
| E9 | FR-9 (above) | 0.501 | `reportable = FALSE`, shares labelled coverage-only |
| E10 | FR-4 (EP, outlier) | one outlier publication | no `publication_topics` row for it; counted in metrics |
| E11 | FR-4 (partition, inlier) | one clustered publication | exactly one `publication_topics` row, with `method_version` |
| E12 | FR-5 (EP, no body) | publication with body cache missing | no topic, counted in `n_stored - n_with_body` |
| E13 | FR-5 (partition, body present) | body cached, article text | topic assigned |
| E14 | §5 `MIN_TOPIC_SIZE_WEB` (below) | cluster of 24 publications | not a topic; its members are outliers |
| E15 | §5 (on boundary) | 25 | topic |
| E16 | §5 (above) | 26 | topic |
| E17 | §5 `TITLE_LEAD_CHARS` (below) | body of 1,199 chars | whole body used, no truncation |
| E18 | §5 (on boundary) | 1,200 | whole body used |
| E19 | §5 (above) | 1,201 | truncated at 1,200; truncation counted |
| E20 | FR-12 (EP) | outlet-week with 118 stored, 41 on a topic | share 41/118 = 34.7 %, denominator printed |
| E21 | FR-12 (EP, empty week) | outlet-week with 0 stored | row printed as 0 with denominator 0, not omitted |
| E22 | FR-12 (EP, all outliers) | outlet-week where every publication is an outlier | 0 % topics, 100 % unclassified, no division by zero |
| E23 | FR-13 (EP) | request for one pro-government/opposition share | refused; per-outlet figures + 4:2 split + volume split printed |
| E24 | FR-16 (EP) | gateway returns unparsable reply | `label_ka`/`label_en` NULL; no keyword promoted |
| E25 | FR-15 (EP, over budget) | estimate > remaining budget | exit 2, no `runs` row written |
| E26 | §10 cross-vendor sample (below) | 9 topics validated | below the sample floor: no agreement figure recorded |
| E27 | §10 (on boundary) | 10 | agreement recorded |
| E28 | FR-18 sample size (below) | 19 topics available | sample is every topic, flagged short of 20 |
| E29 | FR-18 (on boundary) | 20 | sample of 20 |
| E30 | FR-20 (below) | topic×outlet×week cell of 29 | reported as below SPEC-014's floor, not framed |
| E31 | FR-20 (on boundary) | 30 | reported as clearing the floor |
| E32 | FR-20 (above) | 31 | clearing the floor |
| E33 | FR-11 determinism | same inputs fitted twice | identical topic count and identical assignment map |
| E34 | FR-1 (EP) | six outlets with publications | one model; every outlet's publications appear in one assignment map |
| E35 | FR-3 (EP) | fit over 1,205 modelled publications | `sum(n_publications) == 1205 - n_outliers` |
| E36 | §9 rule 3 | run with 27.5 % outliers | unclassified row present; no renormalisation to 100 % |

Named tests (the shapes are fixed by convention; the exact names are the implementer's):

```
test_fit_refuses_below_the_publication_floor                      (E1)
test_body_coverage_of_exactly_three_quarters_is_reportable        (E4, E5)
test_outlier_rate_above_half_marks_the_run_unreportable           (E7, E8, E9)
test_outlier_is_counted_but_never_written_to_publication_topics   (E10)
test_publication_without_cached_body_is_left_unassigned           (E12)
test_cluster_below_the_size_floor_becomes_outliers                (E14, E15)
test_long_body_is_truncated_at_the_char_cap_and_counted           (E17, E18, E19)
test_weekly_share_uses_that_outlet_week_denominator               (E20, E21, E22)
test_pooled_cohort_share_is_refused                               (E23)
test_unparsable_label_stays_null                                  (E24)
test_budget_refusal_leaves_no_run_row                             (E25)
test_validation_sample_floor_is_ten_topics                        (E26, E27)
test_coherence_sample_covers_twenty_topics_with_three_headlines   (E28, E29)
test_prevalence_cell_of_thirty_clears_the_spec_014_floor          (E30, E31, E32)
test_same_inputs_produce_identical_assignments                    (E33)
test_shares_are_never_renormalised_when_outliers_exist            (E36)
```

**Math Verification Gate** (SDD-DA Stage 5): the share arithmetic is verified against a hand-worked
fixture — 41 of 118 = 34.745…% — written in the test as a literal, not computed by the function under
test; and the outlier rate is checked on a fixture whose true value is a repeating decimal
(331/1205 = 27.469…%), so a rounding bug becomes visible.

## 13. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1, FR-3, FR-11 | `application/agenda.py` use case; store round-trip on a migrated throwaway DB; determinism test |
| FR-2, FR-14 | `runs` row + `web_topic_metrics`; the printer refuses to print a share without them |
| FR-4, FR-5 | the writer skips outliers and body-less publications; both counted; E10, E12 |
| FR-6, FR-10 | `web_topic_outlet_metrics` + the duplication query; printed yield line |
| FR-7, FR-8, FR-9 | `domain/agenda.py` thresholds, applied before and after the fit; E1–E9 |
| FR-12, FR-13, FR-14 | `domain/agenda.py::weekly_shares` (pure, own denominators); E20–E23, E36 |
| FR-15, FR-16 | budget pre-flight before `start_run`; null-label path; E24, E25 |
| FR-17 | second-vendor call in the use case, agreement recorded on the run; E26, E27 |
| FR-18, FR-19 | coherence-sample writer; the report builder refuses topic findings while G3 is pending |
| FR-20 | `MIN_TOPIC_PUBLICATIONS` read from `gtaf.domain.framing`, never re-declared; E30–E32 |
| §4.3 measurement | `spikes/web_topic_eval.py`, `docs/WEB-TOPIC-EVAL.md`, one decision entry |
| §4.4 body cache | the ingest-web writer, the backfill command, and the unmeasured count |

## 14. Logging

Dotted, stable names (conventions: log events are an API). Never body text, never a full prompt, never a
secret.

| Event | Fields |
|---|---|
| `agenda.fit` | run_id, window, strategy, model, method_version, fit_sample, fit_balanced_cap, n_stored, n_with_body, n_modelled, topics, outliers, outlier_rate, body_coverage, duplicate_rate, embedding_window, truncation_share, reportable, cost_usd, seconds |
| `agenda.refused` | reason (`below_publications`, `budget`, `no_body_cache`, `no_publications`), the numbers behind it |
| `agenda.outlet` | run_id, source_id, n_stored, n_with_body, n_modelled, n_outliers, outlier_rate, reaches_min_topic_publications (bool) |
| `agenda.label` | topic_id, labelled (bool), vendor, model, cached, cost_usd — never the label prompt |
| `agenda.validated` | sample_size, agreement, vendor, model, short_of_floor (bool) |
| `agenda.g3_sample` | path, topics, headlines_per_topic |
| `agenda.shares` | week, outlets, cells, reportable |
| `agenda.body_missing` | publication_id, source_id, reason (`not_cached`, `blocked`, `gone`) |

## 15. Stage 6 validity: three ways this could mislead or break

1. **A shared topic space read as a shared agenda.** One model over six outlets makes the topics
   *comparable*, not equally *represented*. Imedi is 57 % of the corpus, so the space is largely Imedi's
   vocabulary; a topic that exists only in TV Pirveli's register can be pushed to the outlier side.
   *Mitigation:* the per-outlet outlier rate is a required figure (FR-6), and an outlet whose outlier
   rate is far above the corpus rate is flagged in the shares table rather than silently compared.
2. **A weekly share read as emphasis.** Web output is not airtime (D-045), and volume is not importance:
   an outlet that publishes 200 short items and one that publishes 40 long analyses are not measured on
   the same scale. *Mitigation:* every share carries its outlet-week denominator and its per-outlet
   yield; the report labels figures "what the site published"; no airtime language is permitted.
3. **Topic stability read as a durable taxonomy.** Re-fitting after the corpus grows will split, merge
   and renumber topics, so a "China visit" topic in October and one in December may not be the same
   cluster, and an id is not an identifier across windows. *Mitigation:* `method_version` on every row,
   the window on every figure, and cross-window comparison is out of scope here (SPEC-015/SPEC-019 own
   it, under G-4, with the stability question named).

Two failure modes found the hard way in SPEC-007 that this spec must not repeat: an inconvenient sample
(the first 600 rows) made the outlier rate look 16 points better than the corpus, and a model without
stopwords produced a beautiful model of Georgian grammar. Both were invisible in the metrics and visible
in the labels — which is why §4.1 keeps the stopwords, §4.3 samples across outlets instead of taking the
first N rows, and §10 reads the labels.

## 16. Decisions for George at approval — answered 2026-12-04

Each of these is a human decision; the spec proposes a default and will not proceed quietly past one.
George answered all five on 2026-12-04. The answers are recorded here as given; the spec stays in
`planning` until George approves it, and the agent does not record the approval.

1. **The threshold table (§5)** — `MIN_TOPIC_SIZE_WEB = 25`, `MIN_PUBLICATIONS = 200`,
   `MIN_BODY_COVERAGE = 0.75`, `MAX_OUTLIER_RATE = 0.50`, `TITLE_LEAD_CHARS = 1,200`.
   **Answer: accepted as provisional.** They hold for the first fit and are **re-checked after the body
   backfill completes**, against the per-outlet counts the run measures (§1, §8) rather than against any
   snapshot; changing one afterwards remains an Ask-First act (§3).
2. **G3** — the name and the mechanics in §10: sample size 20, three headlines each, verdict recorded as a
   `decisions.md` entry, and G3 pending blocks topic findings in reports (FR-19).
   **Answer: accepted as written.**
3. **The body backfill (§4.4)** — re-requesting the stored publications' article pages under SPEC-018's
   robots rules and **at least 2 s between requests per source** (SPEC-020 FR-5).
   **Answer: authorised, Formula included and on the same terms.** D-048 permits `/News/<id>`, so
   Formula's bodies are backfilled, cached, fitted and framed like the other outlets' — Formula is never
   restricted to its headlines in this spec.
4. **Grouped cohort figures (§7 FR-13)** — no pooled pro-government/opposition share.
   **Answer: confirmed, no pooled cohort share.** If one is ever wanted it needs its own weighted
   definition and a decision entry.
5. **Cross-outlet duplication (§4.2.3)** — republished wire copy kept as evidence for both outlets rather
   than collapsed to one row.
   **Answer: confirmed — kept for both outlets, with the duplication rate reported** (FR-10) beside the
   figures it affects.

## 17. Scalability

A corpus of the size in §1 embeds in seconds on CPU; at the current rate (~900 publications/month) a
two-month window is ~1,800, so the whole fit is minutes, dominated by UMAP/HDBSCAN rather than embedding.
`chunk_mean` (§4.3 S2) multiplies embedding work by roughly the article-length ratio; that is the strategy
to re-check first if the window grows. **Revisit if** a window exceeds ~10,000 publications: at that point
the fit needs batching and a `n_neighbors` sweep, exactly as SPEC-007 §8 recorded for the broadcast
corpus.

## 18. Proposed implementation order (bounded tasks, only after approval)

1. Body cache: `ingest-web` writes `data/web-body/<publication_id>.txt`; cache hit/miss and
   git-ignore tested. (FR-5's precondition.)
2. Backfill command + measured reachability report (how many of the stored publications' bodies can
   still be recovered, per outlet, and each outlet's window count), recorded in `docs/WEB-TOPIC-EVAL.md`.
3. `domain/agenda.py`: thresholds, `weekly_shares`, reportability, duplication rate — pure functions,
   tests E1–E9, E17–E23, E30–E36, no database and no model.
4. Migration `018_web_topics.sql`, repository store methods, round-trip test against a migrated
   throwaway database (the SPEC-014 pattern).
5. Web topic adapter behind a protocol, `EMBED_STRATEGY` switch, and `spikes/web_topic_eval.py` for
   §4.3 — the measurement runs before the default is fixed.
6. `application/agenda.py` use case + `gtaf agenda` (fit, write, print, refuse).
7. Labels (both languages) + cross-vendor validation; `agenda.label` / `agenda.validated` events.
8. `gtaf agenda-shares --week` (read-only) with denominators, yield and the no-pooling rule.
9. Coherence-sample writer → `docs/WEB-TOPIC-COHERENCE.md` → G3 handover to George.
10. Gates: `ruff`, `ruff format --check`, `mypy`, `pytest`; `docs/WEB-TOPIC-EVAL.md`; STATUS update.

---

## Implementation Status

STATUS: **IMPLEMENTED, with one gate left to the human (G3)**, and the §4.3 measurement settled 2026-12-10 (D-055). `SPEC-022.status` reads
`approved`; that approval was given by George (commit `docs(spec): approve SPEC-022 web agenda (George)`),
and every answer in §16 stands as recorded there.

| §18 task | State |
|---|---|
| 1. Body cache (`ingest-web` writes `data/web-body/<id>.txt`) | done — `infrastructure/web_body_cache.py`, git-ignored, cache hit/miss tested |
| 2. Backfill command + reachability report | command done (`gtaf ingest-web --bodies`, 2 s per source); **report not measured** — see `docs/WEB-TOPIC-EVAL.md` §2 |
| 3. `domain/agenda.py` pure functions, E1–E9, E17–E23, E30–E36 | done — no database, no model |
| 4. Migration `018_web_topics.sql` + store methods + round-trip | done — `web_topics`, `web_topic_metrics`, `web_topic_outlet_metrics`, FK and CHECK covered by tests |
| 5. Web topic adapter, `EMBED_STRATEGY`, `spikes/web_topic_eval.py` | adapter and switch done; **§4.3 measurement run 2026-12-10** over 19,797 bodies — D-055 settled both switches on it (`chunk_mean`, `balanced`) |
| 6. `application/agenda.py` + `gtaf agenda` (fit, write, print, refuse) | done — E1–E3, E7–E9 refusal paths tested |
| 7. Labels (ka + en) + cross-vendor validation, `agenda.label` / `agenda.validated` | done — §10 two-line reply, NULL on an unparsable reply, E26/E27 sample floor. **The pilot fit's FR-17 sample could not run**: the second vendor (Gemini) is quota-exhausted and a 429 is never retried (SPEC-005 FR-5), so the run carries `label_agreement = NULL` and is recorded as *not measured*, not as passing |
| 8. `gtaf agenda-shares --week` (read-only, own denominators, no pooling) | done — E20–E23, E36 |
| 9. Coherence-sample writer → `docs/WEB-TOPIC-COHERENCE.md` → G3 handover | done — `presentation/agenda_md.py` + `--coherence-out`; the file states the verdict as `PENDING` while none is recorded and quotes it verbatim once George records one (§22, FR-19) |
| 10. Gates and docs | `ruff`, `mypy`, `pytest` green; `docs/WEB-TOPIC-EVAL.md` written; this table and `STATUS.md` updated |

**Amendment A4 (§22) is implemented on branch `spec-022-a4-cleaning`, 2026-12-11, and not merged.** Tests first for
every rule (cleaning, within-outlet collapsing, the 2,000 cap, the 2 + 5 sampler), then the code; `ruff`, `mypy` and
`pytest` (718 tests) green on that branch. Not merged and **not applied** because the live database has one writer and
route A is walking it; the refit, the regenerated `WEB-TOPIC-COHERENCE.md`, the `gtaf agenda-cleaning` report of twenty
before/after pairs and the second G3 verdict all wait for that walk and for the SPEC-024 daily run to finish. The
`body coverage`/`outlier` gates, the thresholds A4 did not name, and `method_version`'s format are unchanged.

**One gate is George's, and it is not recorded here:**

1. **G3.** The coherence sample is written by every fit; the verdict, per topic and for the whole run, is
   George's and is recorded as a `decisions.md` entry. Until then FR-19 holds: the web report presents no
   topic figure as a finding.

**The §4.3 measurement is settled (2026-12-10, D-055).** It ran once over the widest window the corpus holds
(2026-10-01 … 2026-11-30, 19,797 publications with a body) and its numbers are in `docs/WEB-TOPIC-EVAL.md` §3–§5:
`chunk_mean` 139 topics / 33.6 % outliers against `title_lead`'s 123 / 42.1 % (stability 19.7 %), and `balanced` 28
topics / 27.5 % against `pooled`'s 42.1 % on `title_lead`. D-055 fixes `EMBED_STRATEGY = "chunk_mean"` and
`FIT_SAMPLE = "balanced"` in `application/methods.py`, with a pre-registered fallback at **27.5 %** for the first
pilot-window fit, which is the pair's own measurement. The `title_lead` / `pooled` values §5 still names are the
placeholders the measurement replaced; the switch is the authority, and every run records which value it used.

**The pilot-window fit ran 2026-12-11 (run `9997e97fc4354177b63af627dfec6cca`, `status = ok`, 1 h 54 min) and G3 still
owes a verdict.** Over 2026-11-01 … 11-30 it modelled **12,829** publications with 2,496 outliers — **19.46 %**, below
D-055's pre-registered **27.5 %**, so the fallback to `title_lead` + `balanced` is **not triggered** and the settled
pair stands (worst outlet GPB 25.9 %). It found **16 topics, fewer than `COHERENCE_SAMPLE_TOPICS = 20`**, which the
coherence file states rather than pads; labels came from DeepSeek for USD 0.0024. FR-19 binds: the sample in
`docs/WEB-TOPIC-COHERENCE.md` is a proposal until G3 is recorded. One defect the run exposed is **fixed** the same
day by amendment **A2** (§20): `web_topics.n_publications` had recorded a topic's size in the **balanced fit
sample** (2,318 in total) instead of its corpus assignments (**10,333**, median 221.5, largest 41 % of all
assignments), so the coherence file understated every size; the stored run was repaired (10,333 = 12,829 − 2,496),
the sample was rebuilt from it without a refit (`gtaf agenda-coherence`), and the largest topic now prints ten
headlines. The second defect remains open, recorded and not fixed: every failed attempt before this one lost a
complete fit at the label call because the run writes nothing until labels return. Full evidence, the failure
records and the proposed embedding cache: [`../AGENDA-PILOT-2026-11.md`](../AGENDA-PILOT-2026-11.md).



## 19. Amendment A1 (2026-12-07, George's decision) — "news not found" pages are not publications

**Status: approved by George, 2026-12-07.** Implemented tests-first against migration `019`.

Recorded from George's 2026-12-07 direction after the Coverage Report 1 measurement. This amends §4.4 and
§14; it changes **no** threshold in §5. Implementation is gated on the body-backfill chain finishing (the
database is single-writer, D-005) and is written **tests-first** against migration `019`.

### A1.1 The finding

Of Imedi's 112 in-window pages with no cached body, **91 are a dead link**: the id now answers an HTTP **200**
with the template `<title>სიახლე ვერ მოიძებნა</title>` ("news not found") and no article container. These 91
rows were stored as publications at discovery time. They are not publications, so counting them in any
denominator is wrong: it makes the outlet's coverage look worse than the retrievable corpus and inflates the
no-body count. (The other 21 are client-rendered weather stubs and two deleted-since-ingest articles; see A1.4.)

### A1.2 The rule

- **FR-A1.1 (not a publication).** A 200 response recognised by `domain.web.imedi_article_absent` (title is
  `სიახლე ვერ მოიძებნა` with no `publishedAt` / `<time>` / `datetime=` stamp) SHALL NOT be stored as a
  publication at ingest. `store_article` returns "stored 0" and the discovery counts it as a hole, exactly as
  a 404 is counted on the id walks (FR-16.2). The recogniser already exists; this makes the ingest paths
  honour it.
- **FR-A1.2 (existing rows are retired, not deleted).** The 91 already-stored rows SHALL be marked
  `status = 'gone'` via a new `publications.status` column (`'active' | 'gone'`, `NOT NULL DEFAULT 'active'`)
  added by migration `019_publication_status.sql` (schema **18 → 19**). Rows are never deleted: a stored row
  is evidence of what the crawler saw, and `agenda.body_missing` (§14) already names `gone` as a reason.
- **FR-A1.3 (excluded from every denominator).** Every population that counts publications — the coverage
  report, the agenda fit's `MIN_PUBLICATIONS` / `body_coverage` denominator, the weekly shares, and the
  per-outlet window counts — SHALL filter `status = 'active'`. One shared predicate/constant is used so no
  query can forget it (the same discipline as the `seg_method` filter on `segments`).
- **FR-A1.4 (weather stubs are structural, not gone).** Client-rendered daily-weather stubs and
  deleted-since-ingest articles whose page still **is** the stored publication are NOT `gone`; they stay in the
  denominator as structural no-prose (they legitimately have no prose to cache).
- **FR-A1.5 (companion metric, never a weaker gate).** Alongside `body_coverage` the run SHALL publish
  `body_coverage_text_bearing = bodies_with_prose ÷ (active_dated_in_window − structural_no_prose)`. The
  **gate** `body_coverage ≥ MIN_BODY_COVERAGE` stays on the full active denominator (never weakened).

### A1.3 Acceptance tests (written before implementation)

- `imedi_article_absent` is `True` for the saved not-found fixture and `False` for a body-bearing Imedi article.
- `store_article` on an absent-template page writes no publication and reports a hole (FakeStore, no DB).
- Migration 019 round-trip on a throwaway DB: `status` defaults to `'active'`; marking a row `'gone'` removes
  it from the coverage population **and** the agenda fit input, while the row stays present in the table.
- `body_coverage_text_bearing` equals the hand-computed value on a small fixed fixture.

### A1.4 What this amendment does NOT do

- It does not change `MIN_BODY_COVERAGE`, `MIN_PUBLICATIONS`, `MAX_OUTLIER_RATE` or any §5 threshold.
- It does not delete the 91 rows, and it does not re-walk Imedi. No new walk runs without George's word.

## 20. Amendment A2 (2026-12-11, George's decision) — a topic's size is its assignments in the window

**Status: approved by George, 2026-12-11.** Implemented tests-first against migration `021`.

Recorded after the pilot fit (`9997e97fc4354177b63af627dfec6cca`). It amends §6 (`web_topics`), §10 (the G3 sample)
and FR-18's headline count. It changes **no** threshold in §5, and it changes no fitting parameter: the model that
produced the pilot is the model this sample describes.

### A2.1 The finding

The pilot's topics were written with the size of the **balanced fit sample**, not the topic's size in the window:

| | stored (`web_topics.n_publications`) | assignments in the window (`publication_topics`) |
|---|---:|---:|
| all topics | 2,318 | **10,333** |
| median topic | 64.5 | **221.5** |
| largest topic | 909 | **4,263** |

The 2,318 is the number of publications the clustering actually read; the 10,333 is what the run then assigned.
G3 asks whether a topic is a subject, and a reader cannot answer that from a number that is 4.7× too small —
the largest topic looked like 7 % of the corpus when it was 41 %, which is precisely the concentration the
verdict has to weigh. The second topic was understated 7.6× (282 vs 2,155). E10/E35 already required
`sum(n_publications) == n_modelled - n_outliers`; the writer met it only because the pilot's earlier tests fitted
`pooled` corpora where the sample *is* the corpus.

### A2.2 The rule

- **FR-A2.1 (size means assignments).** `web_topics.n_publications` SHALL count the run's assignments to that
  topic over the whole window (`publication_topics` for the run's `method_version`, joined to the run's window
  and `status = 'active'`), outliers excluded. The engine's cluster size is never written there.
- **FR-A2.2 (the sampled size is kept beside it).** `web_topics` gains a nullable `n_fit_sample`
  (migration `021_web_topic_fit_sample.sql`, schema **20 → 21**) recording how many of those publications the
  clustering saw. `NULL` means *not recorded*, never zero. Rows written before 021 are backfilled from their
  old `n_publications` value by the migration; the pilot run's own `n_publications` was repaired from its stored
  assignments in the same step, and the repair is verified against E10/E35 (10,333 = 12,829 − 2,496).
- **FR-A2.3 (one definition, everywhere).** Every reader — the coherence sample, `gtaf agenda`'s summary, any
  report line — sizes a topic from `domain.agenda.assignment_counts`. The engine's `WebTopicSummary` field is
  renamed `n_fit_sample` so the sample count cannot be mistaken for a corpus count again.
- **FR-A2.4 (the largest topic is shown in more detail).** The sample's first (largest) topic SHALL print up to
  `LARGEST_TOPIC_HEADLINES = 10` headlines and its top terms; the remaining topics keep
  `HEADLINES_PER_TOPIC = 3`. Three headlines cannot separate a subject from a catch-all that happens to hold two
  fifths of the corpus.
- **FR-A2.5 (rebuild without refitting).** `gtaf agenda-coherence [--run <id>] [--out <path>]` SHALL rebuild the
  sample from a stored run, read-only: no model, no provider call, no run row. A presentation fix must not cost
  two hours and a label call to see. The rebuild counts sizes from the stored assignments, so a run whose
  `n_publications` was written under the old rule still prints the window's real counts.

### A2.3 Acceptance tests (written before implementation)

- `test_balanced_fit_stores_the_window_size_with_the_sample_size_beside_it` — a `balanced` run with a binding
  cap stores the corpus size and the sampled size separately, and `sum(n_publications) == n_modelled − n_outliers`.
- `test_coherence_sample_ranks_and_sizes_by_the_corpus_not_by_the_fit_sample` — ranking and both counts come from
  the assignments, not from the engine's summary.
- `test_coherence_sample_gives_the_largest_topic_ten_headlines` — ten for the largest topic, three for the rest.
- `test_assignment_counts_exclude_outliers` — `-1` is nobody's topic and never inflates a size.
- `tests/test_agenda_regen.py` — a rebuild from a stored run reproduces sizes, ordering, labels, headline caps and
  the newest-first order without a fit; an unknown run id is a `LookupError`, not an empty sample.
- `tests/test_migrations.py` — the chain reaches 21 and a second run applies nothing.

### A2.4 What this amendment does NOT do

- It does not refit the pilot, change `EMBED_STRATEGY`, `FIT_SAMPLE`, `chunk_mean`, `min_topic_size` or any
  threshold in §5: the stored clustering is the one George judges at G3.
- It does not make G3 pass, or any verdict. The sample still says `G3 status: PENDING`.
- It does not resolve the pilot's second recorded defect (a fit writes nothing until the labels return). The
  embedding cache and staged writes are a separate amendment.

## 21. Amendment A3 (2026-12-11, George's decision) — a fit survives a failed label call

**Status: approved by George, 2026-12-11.** Implemented tests-first against migration `022`.

It amends §6 (a new table), §7's write protocol and §14's logging expectations. It changes **no** threshold in
§5 and **no** fitting parameter: the clustering is the same, it is simply not thrown away when a provider fails.

### A3.1 The finding

Two pilot fits were lost at the label call — 2026-12-10 `QuotaExceededError` after 96 minutes, 2026-12-11 a
console `KeyboardInterrupt` after 46 minutes — and in both cases the run had written **nothing**: UMAP and
HDBSCAN had finished, the assignment existed in memory, and the process died while waiting for an LLM. The
same is true of `balanced` sampling: the pilot embedded 2,318 publications and assigned 12,829, all of it
recomputed from zero on the next attempt.

The two halves of a fit have very different costs and very different failure modes. Embedding and clustering
are local, expensive and deterministic (fixed seed); labelling is remote, cheap and the only part that can be
refused by someone else. Losing the first because the second failed is a design mistake, not bad luck.

### A3.2 The rule

- **FR-A3.1 (vectors outlive the fit).** `publication_embeddings` (migration `022`, schema **21 → 22**) SHALL
  keep one vector per ``(publication_id, model_id, strategy, chunker_version)``. A fit SHALL read what is stored
  and embed only the publications it does not have. A vector is valid only for the text, model and rule that
  produced it, so the key includes all three, and the chunking rule carries `CHUNKER_VERSION` which is bumped
  by whoever changes the split.
- **FR-A3.2 (cache is not a shortcut).** A cache hit must produce the same vector as embedding would: the
  wrapper passes through unchanged when no cache is wired, and the uncached path is the same code the pilot
  ran. `CachedChunkEmbedder` returns rows in input order and embeds a repeated id once.
- **FR-A3.3 (the fit is durable before the first provider call).** `run_agenda` SHALL write the topics
  (unlabelled), the assignments, the run's metrics row and the per-outlet rows **before** asking for the first
  label. A label failure then leaves a complete clustering behind, and the run is marked `failed` as before.
- **FR-A3.4 (labels complete the row).** Labels SHALL be written by update after the staging write:
  `web_topics.label_ka/label_en`, the assignment table's denormalised `topic_label`, and
  `web_topic_metrics.label_agreement/label_validator_model`. A run that never reaches this step shows `NULL`
  labels — never a guess (FR-16) — and `gtaf agenda-coherence` can still print its sample.
- **FR-A3.5 (the cache is not a result).** Cached vectors are an implementation detail of the fit: they are not
  a run, they set no watermark, they are not read by any report, and a vector deleted from the table costs
  time, never correctness.

### A3.3 Acceptance tests (written before implementation)

- `tests/test_agenda_cache.py` — a cold cache embeds everything and stores it; a warm cache embeds nothing; a
  partly warm cache embeds only the misses, in input order; a repeated id is embedded once; with no cache the
  wrapper is a pass-through.
- `tests/test_agenda_embeddings.py` — vectors round-trip and are invisible under another model, strategy or
  chunker version; a re-embed replaces the row instead of duplicating it; an unlabelled staged topic can be
  completed and its assignment rows relabelled; a run that failed at the labels still rebuilds its sample.
- `test_a_failed_label_call_leaves_the_fit_stored_and_the_run_failed` — the topic row, the assignments, the
  metrics and the outlet rows all exist after a failing labeller, and the run is `failed`.
- `test_the_fit_is_staged_before_the_first_label_call` — the write order is topics → assignments → metrics →
  outlets → labels → assignment labels → validation.
- `tests/test_migrations.py` — the chain reaches 22 and a second run applies nothing.

### A3.4 What this amendment does NOT do


- It does not add a command that re-labels a staged run without refitting. The rows are there for it, and the
  deliberate gap is that such a command changes the run's shape (a run that is `failed` would gain labels);
  that is George's call, not an implementation detail.
- It does not cache texts, only vectors, and it does not invalidate anything automatically: a changed corpus
  row (a corrected body) keeps its old vector until the embedding window changes or the row is deleted.
- It does not change what a fit measures, any §5 threshold, or the G3 procedure.

## 22. Amendment A4 (2026-12-11, George's decision) — clean the text, fit on documents, and sample the way G3 needs

Approved by George on 2026-12-11 with the verdict that produced it (D-056: G3 **FAIL** on run `9997e97f…`). It
answers the four diagnosed causes in that verdict and nothing else.

### A4.1 The finding

The pilot fit clustered 2,318 of 12,829 publications and assigned the rest. George judged 8 of its 16 topics coherent
subjects (~22 % of the 10,333 assignments); the rest were template, mixed or incoherent, the largest holding 41 % of
the corpus. Four defects were visible in the delivered sample:

1. **Outlet boilerplate was part of the embedded text.** Titles carried their outlet (`… | Rustavi2`,
   `… | TV პირველი - …`), bodies carried channel tags and hashtags (`#1TVSPORT`, `1tvმეცნიერება…`) and undecoded
   HTML entities (`&nbsp;`, `&quot;`, `&#39;`). Those strings are shared by almost every publication of an outlet, so
   they pull that outlet's whole output towards one cluster.
2. **Exact duplicates inside one outlet were fitted as separate documents.** The same text republished under several
   ids is one document; as several, it inflates whichever cluster matched it.
3. **The fit sample was thin.** `balanced` capped each outlet at the largest count ÷ 8 = 692, i.e. 2,318 of 12,829,
   then assigned four times as many publications from clusters shaped by a fifth of them.
4. **The G3 sampler flattered the clusters.** Newest-first headlines are the *least* typical members when a template
   recurs daily, and they let a catch-all look varied.

### A4.2 The rule (FR-A4.1 … FR-A4.7)

- **FR-A4.1 (clean before the model, both ways).** The text a publication is embedded from, and the text c-TF-IDF
  counts its terms over, is cleaned in one place — `build_topic_text` — so the two can never disagree. Cleaning:
  decode HTML entities (repeated up to three passes, so a double-encoded entity survives no longer); replace
  non-breaking and zero-width characters with a space; drop tokens that are hashtags (`#…`) or channel tags (a token
  whose case-folded form starts with `1tv`); drop a trailing outlet segment — the text after the last ` | `, ` - ` or
  ` — ` — when that segment (case-folded) contains a known outlet marker; collapse whitespace. It is idempotent, and
  it never empties a title: a title that is *only* boilerplate keeps its raw text, because an empty title is a claim
  that the publication is untitled.
- **FR-A4.2 (the cache sees the change).** Cleaning changes the text, so `CHUNKER_VERSION` becomes **2**: every cached
  vector keyed `1` describes text this method no longer uses and must not be read back. The run records
  `text_cleaning = "a4-v1"` in `runs.params_json` beside the strategy and the sample.
- **FR-A4.3 (one document per distinct text per outlet).** Publications with the same outlet and the same normalised
  text (cleaned title + body, case-folded, whitespace collapsed) are **one** document for the fit: one row enters the
  sample, and every publication of the group receives that row's topic. Duplicates across *different* outlets are
  **not** collapsed — republication by two outlets is evidence about both, and FR-10's duplication rate exists to show
  it. The number collapsed is printed and recorded (`n_within_outlet_duplicates`), and `n_modelled` still counts every
  publication, so the outlier rate and the per-outlet metrics keep their denominators.
- **FR-A4.4 (a sample worth the corpus).** `FIT_BALANCED_CAP_MAX = 2000`: the balanced cap is
  `min(2,000, largest outlet count)`, so an outlet below the ceiling contributes all of its window and no outlet
  contributes more than 2,000. Supersedes §5's derived `largest ÷ outlets` cap.
- **FR-A4.5 (a topic is smaller than it was).** `MIN_TOPIC_SIZE_WEB = 15` (was 25) — with four times the sample, a
  cluster of 15 distinct documents is no longer the coincidence 25 was picked to exclude. Supersedes §5's row.
- **FR-A4.6 (the G3 sample tests the topic, not its newest day).** Per topic: **2 representative** documents — the
  members with the highest membership probability, tie-broken newest first — plus **5 random** headlines drawn from
  the topic's whole membership across the window, stratified so that no outlet contributes a second headline before
  every other outlet of the topic has contributed one, seeded (`COHERENCE_SEED = 42`) so the sample is reproducible;
  no normalised title appears twice in one topic's sample. Each topic also shows its **outlet mix** (count and share
  over its whole membership). A1's ten-headline rule for the largest topic is superseded.
- **FR-A4.7 (the sample says what it could not compute).** A rebuilt sample (`agenda-coherence`, A1) has no vectors
  and therefore no probabilities: it marks its headlines as newest-first, and the markdown says that representatives
  need the fit. The pipeline never presents a newest-first list as representative.

### A4.3 Acceptance tests (written before implementation)

- `tests/test_agenda_cleaning.py` — entities decoded (`&nbsp;`, `&quot;`, `&#39;`, double-encoded); the trailing
  outlet segment dropped for each separator and marker; hashtag and `1tv…` channel tags dropped; cleaning idempotent;
  a title that is only boilerplate keeps its raw text; `build_topic_text` returns cleaned text for every strategy, so
  keywords and embeddings see the same text; the cleaning report shows a pair only when something was removed.
- `tests/test_agenda_dedup.py` — two publications with the same text in one outlet count as one document and share the
  canonical topic; the same text under two outlets is not collapsed; `n_modelled` counts every publication; the
  collapsed count is printed and in `params_json`; the fit's input holds no repeated text within an outlet.
- `tests/test_agenda_sampler.py` — exactly 2 representatives (probability order) and 5 random picks; no duplicate
  title; outlet strata respected before repeats; same seed ⇒ same sample; outlet mix sums to the topic's size; the
  rebuilt-from-store sample is marked newest-first.
- `tests/test_agenda.py` — `FIT_BALANCED_CAP_MAX` 2,000 is the cap and a small outlet contributes all its rows;
  `MIN_TOPIC_SIZE_WEB` is 15.
- `tests/test_agenda_cache.py` — the chunker version in the key is 2, so a vector cached under 1 is never returned.
- `tests/test_cli.py` — `agenda-cleaning` writes the before/after file and refuses an empty window.

### A4.4 What this amendment does NOT do

- It does not change the model, the strategy, UMAP's components, HDBSCAN's parameters or the seed. D-055's choices
  stand; the text they see changes.
- It does not change `method_version`'s format (§5): a re-fit stays `webtopic-<model>-<strategy>-1`, because this is
  the same method with a corrected input. Provenance is carried by `chunker_version` and `text_cleaning` in the run's
  parameters.
- It does not remove footer or "read also" boilerplate from bodies — only the named patterns. A body-level
  boilerplate strip is a separate measurement and would need its own before/after evidence.
- It does not re-open G3: it produces a sample for George to judge. No topic figure is published from the failed run,
  and none from the new one until he records its verdict (FR-19).
- It does not change the duplicate *rate* (§9, FR-10), which stays cross-outlet: collapsing is a fit-time device, not
  a definition change.

## 23. Amendment A5 (2026-12-12, George's decision) — strip the furniture the window measures

Approved by George on 2026-12-12 with the verdict that produced it (D-058: G3 **not passed** on run `4b591d54…`).

### A5.1 The finding

The A4 refit fixed most of what A4 named: 15-16 of the 20 sampled topics were coherent (~80 % of sampled
assignments). The defect that survived is narrower and visible in the top terms: **GPB section labels survive
cleaning** — `მთავარი პოლიტიკა`, `მთავარი მსოფლიო` — so topics 1, 5 and 14 are 95-100 % GPB and GPB's coverage of a
subject splits from the same subject in the other outlets (topic 14 against topic 11). Topic 12 is a condolence
genre carrying a wrong label. A4 removed the boilerplate it *named* (title suffixes, hashtags, channel tags); a
section label GPB prints on its own pages was never named, and a named list cannot keep up with an outlet that
invents another one.

### A5.2 The rule (FR-A5.1 … FR-A5.4)

- **FR-A5.1 (measure the phrases, do not guess them).** For each outlet, consider every token n-gram of **2-4**
  tokens present in the window's documents. A phrase is that outlet's boilerplate when it appears in at least
  **20 %** of the outlet's documents and in at most **1 %** of *every other* outlet's
  (`BOILERPLATE_MIN_OUTLET_SHARE`, `BOILERPLATE_MAX_OTHER_SHARE`, `BOILERPLATE_MIN_NGRAM`,
  `BOILERPLATE_MAX_NGRAM`). Counting is exact
  document frequency over case-folded tokens, pruned only by bounds that cannot change the answer (an n-gram is no
  more frequent than its rarest token, and a phrase whose token is below the ceiling cannot exceed it). Nothing is
  guessed from a phrase's shape: an outlet with no repeated phrase reports none, a phrase two outlets share is
  vocabulary they have in common and stays, and an outlet with no documents contributes nothing. A **single token is
  never a candidate**, however often it recurs (§A5.5): at that length the rule cannot tell furniture (`2026,`) from
  a subject (`ხუთშაბათი`), and a date stamp is removed by its own pattern instead.
  An outlet with fewer than **50** documents in the window (`BOILERPLATE_MIN_OUTLET_DOCUMENTS`) is **not
  measured**: at n = 1 every word of the one article is 100 % of that outlet, so the rule would strip the article
  itself (publika, first run). Such an outlet is listed with `measured = False`, no phrases and its text left intact,
  and it is **not a comparator** for the other outlets — 1 % of one document is a fraction of a document, not
  evidence that a phrase is shared vocabulary. The floor is a property of the measurement, not of the outlet: the
  same outlet is measured in any window where it clears 50 documents.
- **FR-A5.2 (the list goes to George first).** The phrases are written per outlet, longest first, with the evidence
  they were selected on — documents carrying the phrase, share of the outlet, and the highest share in any other
  outlet — into `docs/WEB-TEXT-CLEANING.md` (`gtaf agenda-cleaning`), beside A4's before/after pairs. The file is the
  review artefact: the list is shown before it is trusted, and an outlet with no phrase is stated as such rather than
  omitted. The list that a fit actually used is **frozen with the run** (§A5.5): written under `data/boilerplate/`
  as `<sha256[:16]>.json` and cited by `boilerplate_file` and `boilerplate_sha256` in `runs.params_json`.
- **FR-A5.3 (strip before embedding and before c-TF-IDF).** Each publication's text loses its **own** outlet's
  phrases — whole tokens, case-folded, longest match first, non-overlapping — before the embedder and the c-TF-IDF
  terms see it. The strip happens after A4's cleaning and before deduplication, so the duplicate rule
  (FR-A4.3) is unchanged. A text that is nothing but boilerplate keeps its words: an empty document would be a claim
  the pipeline cannot make. The run records how many texts changed (`boilerplate_texts_changed`) beside the phrase
  count per outlet (`boilerplate_phrases`), because a rule that matched nothing must not look like a rule that worked.
- **FR-A5.4 (the cache and the provenance see the change).** `CHUNKER_VERSION` becomes **4** and
  `text_cleaning = "a5-v2"` (§A5.5 moved the text a second time). Every vector keyed 3 describes text this method no
  longer reads and must not be used again. `method_version` keeps §5's format: this is the same method with a
  corrected input.

### A5.3 Acceptance tests (written before implementation)

- `tests/test_agenda_boilerplate.py` — a phrase in a fifth of one outlet's documents (10 of 50) and none of another
  is boilerplate; just under a fifth (9 of 50) is not; a single token is never a candidate even at 100 % of an
  outlet's documents; a phrase another outlet also uses is not; an outlet with no records is not an error; an outlet
  below the 50-document floor is listed with `measured = False`, no phrases and
  an untouched text, and cannot veto another outlet's phrase; 2-4-token phrases are found and a five-token phrase's
  own length-5 form is not; the list is longest first; each phrase carries its document count, outlet share and the
  highest other share; stripping removes every occurrence and nothing else; the longest match wins; stripping is
  case-folded; stripping can never empty the text; a text without the phrases is returned unchanged; the thresholds
  are 20 %, 1 %, 2-4 tokens and 50 documents; a date stamp is removed in every one of the twelve months, a date
  without a clock time stays, `უკან` alone stays and a second cleaning changes nothing; the fit hands the model the
  stripped text and records `a5-v2`, the phrase counts, the number of changed texts and the frozen file with its
  digest, while an under-floor outlet keeps its whole text; the frozen payload reproduces the phrases, the
  thresholds and the window, and the same window freezes the same bytes; the review file lists each outlet's
  phrases with their evidence, states an outlet with none, and states an outlet that was too small to measure.
- `tests/test_agenda_cache.py` — the chunker version in the key is 4, so a vector cached under 3 is never returned.
- `tests/test_agenda_dedup.py` — the run records `text_cleaning = "a5-v2"`.
- `tests/test_repository.py` — the frozen list is written content-addressed, re-freezing the same bytes writes one
  file, and the returned digest is the sha256 of exactly the file's content.

### A5.4 What this amendment does NOT do

- It does not change the model, the strategy, UMAP, HDBSCAN, the seed or the sample rule. A4's settings stand; the
  text they see loses one more layer of furniture.
- It does not replace A4's named patterns: both rules run, and the phrase measurement is what catches what no list
  names.
- It does not decide the D-057 comparison. A5 repeat-runs `chunk_mean + balanced` against `title_lead + balanced`
  under identical settings and reports them side by side; the choice between them, and G3 itself, remain George's.
- It does not publish a topic figure. FR-19 stands: nothing from run `4b591d54…` or from the A5 fits appears as a
  finding until George records a G3 verdict.

### A5.5 George's review of the phrase list (2026-12-12)

The FR-A5.2 gate was exercised on the 13,105 stored publications. The list is in `docs/WEB-TEXT-CLEANING.md`; George
answered it with four rulings, which are binding on every A5 fit:

1. **Furniture is stripped.** GPB's TV-schedule blocks and its section labels (`მთავარი მსოფლიო`,
   `მთავარი პოლიტიკა`) are approved as boilerplate, as is POSTV's tagline. The rule is unchanged; the approval is of
   the measurement it produced.
2. **A single token is never stripped automatically — only n-grams of two or more.** At one token the rule cannot
   tell furniture from a subject: imedi's `2026,` and GPB's `ხუთშაბათი` clear both thresholds because they are
   stamped on every article, but `ხუთშაბათი` is also a weekday a story can be about. `BOILERPLATE_MIN_NGRAM = 2`
   makes one-token phrases non-candidates, and the detector's guaranteed-property test pins it.
3. **The date stamp is removed by a pattern, not by the list** — Georgian `DD month YYYY, HH:MM`, with the leading
   navigation word `უკან` consumed only when a stamp follows it (`DATE_STAMP_PATTERN`). A measured token only covers
   the month a window happened to contain; the pattern works in every window. Measured before the rule was written:
   4,546 stored bodies carry exactly this shape, all behind `უკან` and all followed by the article's first word.
   A date without a clock time is prose and stays. Because the embedded text changes, `CHUNKER_VERSION` becomes 4
   and `text_cleaning` becomes `"a5-v2"`.
4. **The list is frozen per run.** The JSON the fit measured is written under `data/boilerplate/` (content-addressed,
   `<sha256[:16]>.json`) before the run row opens, and `runs.params_json` carries `boilerplate_file` and
   `boilerplate_sha256`; the pilot report cites both. A later window cannot move what a run says it stripped.

Reproducibility is therefore a property of the artefacts, not of a re-run: the window, the thresholds, the cleaning
version, each phrase with its evidence and the digest of the whole are all in one file whose hash is on the run.

The list is regenerated (`gtaf agenda-cleaning`) under `a5-v2` before the A5 fits; step 2 of the A5 programme is the
D-057 side-by-side under this rule, and G3 remains pending until George reads it.

### A5.6 George's approval of GPB's numeric stamp (2026-12-12)

A fifth ruling on the same review: GPB's byline stamp `10:51, 01.11.2026` is furniture and is removed by its own
pattern (`NUMERIC_DATE_STAMP_PATTERN`), **anchored on the clock time and the dotted date**. Measured before the rule
was written, read-only over the cached bodies (2026-12-12): **5,899 of GPB's 5,945** stored bodies carry the shape in
their first 400 characters, and **no body of any other outlet carries it at all** (imedi, rustavi2, tvpirveli, postv,
formula: 0). It is an outlet's byline, not a shared date convention.

The pattern is the pair, exactly as the ruling states: a clock time alone, a dotted date alone, the date written
before the time, and a stamp glued to a longer figure all stay. When a page carries both this stamp and the Georgian
one, the two are cut in reading order, so the recorded list stays a transcript of the text.

Because the embedded text changes, `CHUNKER_VERSION` becomes **5** and `text_cleaning` becomes `"a5-v3"`. The A5.5
freeze still applies — each run cites the list it measured — and **this cleaning is frozen for the pilot and every
later window**: any further change to it needs a new decision.

Acceptance tests, written before the implementation (`tests/test_agenda_boilerplate.py`): the shape is removed; the
comma spacing is free; a time alone, a dotted date alone, the reversed order and a time carrying a case suffix stay;
a stamp glued to a longer number is not half-deleted; both stamp shapes in one text are cut in reading order; a
second cleaning changes nothing; and the two version values move together (`text_cleaning = "a5-v3"`,
`CHUNKER_VERSION = 5`).

### A5.7 The single-outlet count and the representative sample in a rebuild (2026-12-12)

D-057's count is counted over **every** topic of the run, so a rebuild that covered only the twenty sampled topics
could not print it: the first version of the G3 file said the rebuild "cannot count" it. It can. The run's
assignments are stored with their outlet (`publication_topics` joined to `publications`, inside the run's own window
and method version), so `agenda-coherence` now counts the per-topic outlet mix and the single-outlet share from them
— `outlet_dominance_from_mixes` in the domain, `stored_topic_outlets` in the repository, one shared code path with
the fit. A rebuild therefore reports the same figure the fit would have, the per-topic "Outlet mix" line included,
and no topic is refitted to find out.

The same holds for **representativeness**. The vectors a fit computed are stored (`publication_embeddings`, A3), and
the run names the generation it embedded with (`model_id`, `chunker_version` in `params_json`); a run that predates
that field is resolved by the generation whose rows were written inside its own hours — and when two generations
fall inside one run, or none does, the answer is *unknown* and every headline is marked `newest` rather than judged
against another text rule. With the vectors, the rebuild calls `representatives_from_vectors`, the single definition
the clustering engine delegates to (`WebTopicsEngine.representatives`), then `sampled_headlines`, the function the
fit uses: two documents nearest each topic's centre, five drawn with seed 42, outlet-stratified. The file names the
model and chunker version it read and how many sampled topics fell back to `newest`. A rebuild therefore prints the
sample the fit would have printed, and G3 can be read on a run whose doc write failed.

Because a fit costs hours and its document write must not undo it, `_write_coherence_sample` now renders first,
writes `<name>.tmp` beside the destination and moves it into place with `os.replace`: a refused or interrupted write
leaves the previous complete sample untouched. A failed write is **not** an error — the run is stored, so
`gtaf agenda` prints the run (id included) **before** writing, reports the failure on stderr, logs
`agenda.coherence_write_failed` with the run id, path and reason (never a caption body or a secret), and exits **0**.
`agenda-coherence` does the same. Rebuilding later is `gtaf agenda-coherence --run <id>`.

The frozen phrase list is written with `write_bytes` for the payload's own bytes: `Path.write_text` translates `\n`
to `\r\n` on Windows, so the file no longer hashed to the `boilerplate_sha256` the run cites (A5.5).

Acceptance tests, written first (`tests/test_agenda_dominance.py`, `tests/test_agenda_regen.py`,
`tests/test_agenda_md.py`, `tests/test_agenda_embeddings.py`, `tests/test_agenda.py`, `tests/test_repository.py`): the
mix-only form returns exactly the rows the assignment form returns; a topic with no assignments is dropped rather
than reported at 0 %; a rebuilt sample names the dominant outlet, counts a split topic as not single-outlet, breaks an
outlet tie by name, and fills each sampled topic's outlet mix; a rebuild with stored vectors picks the two nearest the
centre and five seeded random headlines, marks `newest` only the topics that hold no vector and counts them, and
equals `coherence_entries` for the same inputs; the engine returns what `representatives_from_vectors` returns; a
run that recorded no triple is resolved from the generation written inside its hours, and two generations inside one
run are refused rather than guessed; a refused document write keeps the previous file, logs the event and exits 0 with
the run id already printed; and the frozen list's bytes hash to the digest the run records.







