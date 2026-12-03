# SPEC-020: New-outlet ingest — POSTV, GPB (First Channel), Formula

Feature:      Add POSTV, GPB (First Channel) and Formula to the web corpus as full-text sources, with George's recorded leanings
Tag:          [SW]
Rigor tier:   Structured
Priority:     P0 — widens coverage back to the six channels (D-047)
Status:       See `SPEC-020.status`. This line is for human reference only.
Dependencies: SPEC-018 (web corpus + `sources` schema), SPEC-021 DL-3 (`docs/SOURCE-FEASIBILITY.md`)
Related docs: D-047 (pivot), D-046 (leaning unassigned), D-048 (leanings + Formula robots), `docs/SOURCE-FEASIBILITY.md` (2026-12-01)

---

## 1. Overview

The web corpus currently ingests Imedi, TV Pirveli and Rustavi 2 (plus three thin independent feeds). D-047 widens
the scope back to the six channels, which requires adding the three outlets measured in SPEC-021 DL-3. DL-3's
verdicts decide what this spec may do:

| Outlet | DL-3 verdict | Action here |
|---|---|---|
| POSTV (`postvmedia.ge`) | feasible | add, full text, listing (`?cat=…` / `?p=<id>`), leaning pro-government (D-048) |
| GPB / First Channel (`1tv.ge`) | feasible | add, full text, listing (`/akhali-ambebi/…`, `/news/<slug>`), leaning pro-government (D-048) |
| Formula (`formulanews.ge`) | feasible (George, D-048) | add, full text, listing (`/Category/All` → `/News/<id>`), leaning opposition, with the D-048 robots conditions |

George recorded the leanings on 2026-12-03 (D-048), as editorial judgements attributed to him, never inferred by
the model: Rustavi 2 = pro-government, POSTV = pro-government, GPB (1tv.ge) = pro-government, Formula = opposition
(Imedi = pro-government and TV Pirveli = opposition were already set). Every outlet whose leaning is recorded here
is stored with `leaning_assigned = TRUE` and a `leaning_note` citing George (D-048). Rustavi 2 was added earlier
with `leaning_assigned = FALSE` (D-046); its leaning becomes pro-government and its `leaning_assigned` flag becomes
`TRUE` in this spec.

### Non-Goals

- No inference of a leaning — leanings are George's recorded editorial judgements (D-048), not the model's.
- No Formula full-text ingest outside the D-048 conditions (obey the other `robots.txt` lines literally, at least
  2 s between requests, re-read `robots.txt` at every ingest, stop and ask George if it changes).
- No merged broadcast/web figures (D-034 §1).
- No fetch of any robots-disallowed path, and no evasion (no proxy, no header spoofing).

## 2. Boundaries

✅ Always: re-check `robots.txt` at every ingest run; record per-outlet yield next to every volume figure; store
the recorded leaning with its provenance (George, D-048); keep at least 2 s between requests; obey Formula's other
`robots.txt` lines (`/tag`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw`) literally.

⚠️ Ask first: changing a source's `access_mode`; adding a source; raising scrape volume; any change to Formula's
`robots.txt` (stop and ask George).

🚫 Never: infer a leaning; fetch a disallowed path; set `leaning_assigned = TRUE` without George's recorded
leaning.

## 3. Acceptance criteria (EARS)

- **FR-1** THE SYSTEM SHALL ingest only sources whose DL-3 verdict is `feasible` or `headline-only`, and SHALL
  refuse any other.
- **FR-2** THE SYSTEM SHALL add POSTV, GPB and Formula as `full`-access sources with the D-048 leanings and
  `leaning_assigned = TRUE`, and SHALL set Rustavi 2's `leaning` to `pro-government` with `leaning_assigned =
  TRUE`; each leaning carries a `leaning_note` citing George (D-048).
- **FR-3** WHEN a source's `robots.txt` is re-fetched at ingest and it now disallows a path previously allowed,
  THE SYSTEM SHALL stop requesting that path and record the change.
- **FR-4** THE SYSTEM SHALL ingest Formula full text at `/News/<id>`, SHALL obey its other `robots.txt` lines
  (`/tag`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw`) literally, SHALL re-read `robots.txt` at every ingest,
  and SHALL stop and ask George if `robots.txt` changes.
- **FR-5** THE SYSTEM SHALL fetch at most one request per 2 seconds per source and SHALL honour `robots.txt`
  (disallowed paths are never requested).
- **FR-6** THE SYSTEM SHALL record, per source per run, the yield (publications stored with text ÷ publications
  discovered), and SHALL flag a source whose yield is below `min_yield_pct` as "low yield".
- **FR-7** THE SYSTEM SHALL use POSTV's official domain `postvmedia.ge` (not `postv.ge`, which does not respond).

## 4. Examples (EP + BVA)

| Case | Input | Expected |
|---|---|---|
| E1 (FR-1) | source with a DL-3 verdict other than `feasible`/`headline-only` | refused — not ingested |
| E2 (FR-1) | source with verdict `feasible` | ingested |
| E3 (FR-1) | source with verdict `headline-only` | ingested, headline-only |
| E4 (FR-3) | robots.txt re-fetch adds `Disallow: /news/` | `/news/` requests stop; change logged |
| E5 (FR-4) | Formula, article `/News/<id>`, `robots.txt` unchanged | full-text ingested; `/tag`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw` not requested |
| E5b (FR-4) | Formula `robots.txt` changes at ingest | ingest stops; George asked |
| E6 (FR-6, below) | yield 39 % | flagged "low yield" |
| E7 (FR-6, on boundary) | yield 40 % | not flagged (40 is `min_yield_pct`) |
| E8 (FR-6, above) | yield 41 % | not flagged |
| E9 (FR-7) | POSTV configured with `postv.ge` | rejected at config validation |

Defaults: `min_yield_pct = 40` (Rustavi 2 measured 16/43 ≈ 37 %; the flag exists so a comparable yield is visible
rather than silent). Proposal; George may change it at approval.

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1, FR-2 verdict + recorded leaning (D-048) | config/migration for the `sources` rows |
| FR-3, FR-4, FR-5 robots + rate + Formula conditions | the web fetcher (SPEC-018) re-checks robots at ingest |
| FR-6 yield | a per-run yield column + the low-yield flag |
| FR-7 domain | config validation asserts the POSTV base URL |

## 6. Logging

Log `ingest.source` (source_id, discovered, stored_with_text, yield_pct, requests, robots_status),
`ingest.robots_changed` (source_id, old, new), `ingest.refused` (source_id, reason). Never log article body text.

## 7. Stage 6 validity: three ways this could mislead or break

1. **Feasibility read as yield.** DL-3 marked POSTV and GPB `feasible` on a 3-article sample, not on a full
   listing crawl; a site whose article pages carry text can still have a low stored/discovered yield once crawled
   at scale (Rustavi 2: 16/43). *Mitigation:* FR-6 reports yield on every run and flags low yield.
2. **A robots.txt snapshot read as permission forever.** DL-3 recorded `robots.txt` on 2026-12-01; a site can
   change it the next day, and an ingest that trusts the old snapshot would fetch a now-disallowed path.
   *Mitigation:* FR-3 re-checks `robots.txt` at every ingest.
3. **Six outlets read as six comparable outlets.** Adding POSTV, GPB and Formula makes a six-way table tempting,
   but the outlets differ in genre mix (POSTV is video-"სიუჟეტები"-heavy), and the leanings split four
   pro-government against two opposition (D-048). *Mitigation:* side comparisons are per outlet, or per side with
   the outlet counts shown — never a pooled share that hides the 4:2 imbalance (D-048) — and every cross-outlet
   figure carries per-outlet yield.

---

## Implementation Status

STATUS: DRAFT — `SPEC-020.status` is `planning`. Nothing here authorises implementation until George approves it.
