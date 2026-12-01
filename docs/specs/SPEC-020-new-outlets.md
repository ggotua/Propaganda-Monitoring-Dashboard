# SPEC-020: New-outlet ingest — POSTV, GPB (First Channel), Formula

Feature:      Add POSTV and GPB to the web corpus; keep Formula headline-only pending George
Tag:          [SW]
Rigor tier:   Structured
Priority:     P0 — widens coverage back to the six channels (D-047)
Status:       See `SPEC-020.status`. This line is for human reference only.
Dependencies: SPEC-018 (web corpus + `sources` schema), SPEC-021 DL-3 (`docs/SOURCE-FEASIBILITY.md`)
Related docs: D-047 (pivot), D-046 (leaning unassigned), `docs/SOURCE-FEASIBILITY.md` (2026-12-01)

---

## 1. Overview

The web corpus currently ingests Imedi, TV Pirveli and Rustavi 2 (plus three thin independent feeds). D-047 widens
the scope back to the six channels, which requires adding the three outlets measured in SPEC-021 DL-3. DL-3's
verdicts decide what this spec may do:

| Outlet | DL-3 verdict | Action here |
|---|---|---|
| POSTV (`postvmedia.ge`) | feasible | add, full text, listing (`?cat=…` / `?p=<id>`) |
| GPB / First Channel (`1tv.ge`) | feasible | add, full text, listing (`/akhali-ambebi/…`, `/news/<slug>`) |
| Formula (`formulanews.ge`) | needs George (robots.txt `/news/%` ambiguous) | **no change** — stays headline-only until George resolves the ambiguity |

The leaning field stays **unassigned** for every new outlet until George records it (D-046): the `sources.leaning`
column takes a placeholder value only because its `CHECK` constraint allows three words, and `leaning_assigned =
FALSE` says plainly that it is not an editorial judgement.

### Non-Goals

- No leaning assigned to POSTV, GPB or Formula — that is George's call.
- No Formula full-text ingest while its robots.txt `/news/%` is ambiguous.
- No merged broadcast/web figures (D-034 §1).
- No fetch of any robots-disallowed path, and no evasion (no proxy, no header spoofing).

## 2. Boundaries

✅ Always: re-check `robots.txt` at every ingest run; record per-outlet yield next to every volume figure; store
the leaning placeholder with `leaning_assigned = FALSE`.

⚠️ Ask first: changing a source's `access_mode`; adding a source; raising scrape volume.

🚫 Never: infer a leaning; fetch a disallowed path; set `leaning_assigned = TRUE` without George's recorded
leaning.

## 3. Acceptance criteria (EARS)

- **FR-1** THE SYSTEM SHALL ingest only sources whose DL-3 verdict is `feasible` or `headline-only`, and SHALL
  refuse any other.
- **FR-2** THE SYSTEM SHALL add POSTV and GPB as `full`-access sources with `leaning_assigned = FALSE` and a
  `leaning_note` stating the leaning is not recorded.
- **FR-3** WHEN a source's `robots.txt` is re-fetched at ingest and it now disallows a path previously allowed,
  THE SYSTEM SHALL stop requesting that path and record the change.
- **FR-4** THE SYSTEM SHALL NOT change Formula's `access_mode` from `headline` until George resolves the
  `/news/%` ambiguity.
- **FR-5** THE SYSTEM SHALL fetch at most one request per second per source and SHALL honour `robots.txt`
  (disallowed paths are never requested).
- **FR-6** THE SYSTEM SHALL record, per source per run, the yield (publications stored with text ÷ publications
  discovered), and SHALL flag a source whose yield is below `min_yield_pct` as "low yield".
- **FR-7** THE SYSTEM SHALL use POSTV's official domain `postvmedia.ge` (not `postv.ge`, which does not respond).

## 4. Examples (EP + BVA)

| Case | Input | Expected |
|---|---|---|
| E1 (FR-1) | source with DL-3 verdict `needs George` | refused — not ingested |
| E2 (FR-1) | source with verdict `feasible` | ingested |
| E3 (FR-1) | source with verdict `headline-only` | ingested, headline-only |
| E4 (FR-3) | robots.txt re-fetch adds `Disallow: /news/` | `/news/` requests stop; change logged |
| E5 (FR-4) | Formula, `access_mode = headline` | unchanged (no full-text ingest) |
| E6 (FR-6, below) | yield 39 % | flagged "low yield" |
| E7 (FR-6, on boundary) | yield 40 % | not flagged (40 is `min_yield_pct`) |
| E8 (FR-6, above) | yield 41 % | not flagged |
| E9 (FR-7) | POSTV configured with `postv.ge` | rejected at config validation |

Defaults: `min_yield_pct = 40` (Rustavi 2 measured 16/43 ≈ 37 %; the flag exists so a comparable yield is visible
rather than silent). Proposal; George may change it at approval.

## 5. Requirements mapping

| Requirement | Enforced by |
|---|---|
| FR-1, FR-2 verdict + placeholder leaning | config/migration for the `sources` rows |
| FR-3, FR-4, FR-5 robots + rate | the web fetcher (SPEC-018) re-checks robots at ingest |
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
3. **Six outlets read as six comparable outlets.** Adding POSTV and GPB makes a six-way table tempting, but the
   outlets differ in genre mix (POSTV is video-"სიუჟეტები"-heavy, Formula headline-only) and none of the three
   has a recorded leaning. *Mitigation:* leaning stays unassigned (D-046), and every cross-outlet figure carries
   per-outlet yield.

---

## Implementation Status

STATUS: DRAFT — `SPEC-020.status` is `planning`. Nothing here authorises implementation until George approves it.
