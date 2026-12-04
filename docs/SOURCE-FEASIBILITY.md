# SOURCE-FEASIBILITY — POSTV, GPB (First Channel), Formula

**Date:** 2026-12-01 (single session, one-day snapshot)
**Method:** lightweight read-only `GET` requests via the workspace's web fetcher. Only paths that `robots.txt`
allows were fetched; Formula's `/news/…` article pages were **not** fetched (see its row). At most 20 requests
per site; no proxy, no header spoofing, no retry-by-another-route on a refusal.
**Related:** `docs/steering/decisions.md` D-034, D-046, D-047, D-048 · `docs/specs/SPEC-020-new-outlets.md`

## 1. Measurements

| Outlet | Official site | Reachable (HTTP status) | Listing/archive URL | RSS | robots.txt: allows / disallows (quoted) | Article body text (3 articles) | Programme pages | Verdict | Notes |
|---|---|---|---|---|---|---|---|---|---|
| **POSTV** | `https://postvmedia.ge` | **200 OK** | `https://postvmedia.ge/?cat=18` (news), `?cat=19` (politics), `?cat=20` (economy); articles are `?p=<id>` | **No** — `/feed/` and `/feed` return `404` (WordPress feeds disabled) | **No `robots.txt`** (`/robots.txt` → `404`), so nothing is disallowed | **Yes** — 3 articles (`?p=25788`, `?p=25809`, `?p=25804`) each carry 2–3 paragraphs of Georgian prose | **No** — news articles plus video "სიუჟეტები" (`?siuzheti=<slug>`); shows are video/YouTube, no text programme pages | **feasible** | Official domain is `postvmedia.ge`, **not** `postv.ge` (which does not respond). Leaning not recorded. WordPress `?p=` URLs, no RSS, no paginated archive. |
| **GPB (First Channel)** | `https://1tv.ge` | **200 OK** | `https://1tv.ge/akhali-ambebi/<category>/` sections; articles at `/news/<slug>`; archive at `/arqivi/` | **No** — `/feed` returns the HTML homepage (200), not an XML feed | **No `robots.txt`** (`/robots.txt` → `404`), so nothing is disallowed | **Yes** — 3 articles (`erovnuli-banki…`, `irakli-kobakhidze-sakonstitucio…`, `mark-rute…`) each carry full multi-paragraph prose with author attribution | **Yes** — `/show/moambe/` plus a full programme schedule (მოამბე, ახალი დღე, ბიზნესპარტნიორი, დღის თემა, …) | **feasible** | Leaning not recorded. Articles are clean `/news/<slug>` pages; the schedule list satisfies the political-programme priority. |
| **Formula** | `https://formulanews.ge` | **200 OK** | `https://formulanews.ge/Category/All` (headlines with category + relative time, **no summaries**); articles at `/News/<id>` | **No** — `/feed` returns `404` | Present; disallows: `/?m=46&kw`, `/index.php?m=46&kw`, `/tag`, `/news/%`, `/video/%` (plus `User-agent: facebookexternalhit / Allow: /`) | **Full text permitted** — George decided (D-048) that `Disallow: /news/%` does not cover `/News/<id>` article pages | **Yes** — `/programs` (გადაცემები) section exists; listing footer lists "საინფორმაციო გადაცემები", "ანალიტიკური სტატიები" | **feasible (George, D-048)** | `robots.txt` `Disallow: /news/%` was ambiguous twice over: `%` is not the standard `*` wildcard, and the live article path is `/News/<id>` (capital **N**). George resolved it (D-048): the disallow does **not** cover article pages, so full-text ingest is permitted — obeying every other `robots.txt` line literally, at least 2 s between requests, re-reading `robots.txt` at every ingest, and stopping to ask George if it changes. D-034's "Formula starts headline-only" is superseded. |

## 2. Three ways these numbers could mislead

1. **A one-day snapshot read as a durable property of a site.** Reachability, `robots.txt` and page structure
   change; a `feasible` verdict today can be false next month. *Mitigation:* every observation here is dated
   2026-12-01, the article-body check is a 3-article sample, and SPEC-020 must re-check `robots.txt` at every
   ingest rather than trust this table.

2. **"Feasible" read as "high yield" or "comparable".** POSTV and GPB are `feasible` because their article pages
   carry body text, but the *yield* (what fraction of listed pages actually carry usable text) is unmeasured at
   scale. Rustavi 2 measured 16 of 43 (D-046), and POSTV mixes text articles with video "სიუჟეტები". A
   side-by-side outlet table invites a comparison the yield data cannot carry. *Mitigation:* SPEC-020 reports
   per-outlet yield next to every volume figure.

3. **The Formula `robots.txt` line read as a settled block.** `Disallow: /news/%` uses `%`, which is a literal
   percent character, not the standard `*` wildcard — and the live article path is `/News/<id>` (capital **N**).
   Depending on how the site's crawler rules are interpreted, the disallow may not cover article pages at all, or
   it may cover all of them. George resolved this on 2026-12-03 (D-048): the disallow does **not** cover article
   pages, so full-text ingest at `/News/<id>` is permitted, subject to the D-048 conditions (obey the other
   `robots.txt` lines literally, at least 2 s between requests, re-read at every ingest, stop if it changes).

## 3. Request log (appendix, per SPEC-021 §9)

Each row is one `GET`. Time is local session time (approx.); byte counts were not captured by the fetch tool for
most requests and are marked `—`.

| # | URL | Status | Outcome |
|---|---|---|---|
| 1 | `https://postv.ge/robots.txt` | transport error | domain does not respond (not POSTV's site) |
| 2 | `https://postv.ge/` | transport error | domain does not respond |
| 3 | `https://www.postv.ge/` | transport error | domain does not respond |
| 4 | `https://duckduckgo.com/html/?q=…` | 200 | located the official site `postvmedia.ge` |
| 5 | `https://postvmedia.ge/robots.txt` | 404 | no robots.txt present |
| 6 | `https://postvmedia.ge/` | 200 | full homepage; category links and article teasers |
| 7 | `https://postvmedia.ge/feed/` | 404 | no RSS |
| 8 | `https://postvmedia.ge/feed` | 404 | no RSS |
| 9 | `https://postvmedia.ge/?p=25788` | 200 | article body text present |
| 10 | `https://postvmedia.ge/?p=25809` | 200 | article body text present |
| 11 | `https://postvmedia.ge/?p=25804` | 200 | article body text present |
| 12 | `https://1tv.ge/robots.txt` | 404 | no robots.txt present |
| 13 | `https://1tv.ge/` | 200 | full homepage; section and programme links |
| 14 | `https://1tv.ge/feed` | 200 | HTML homepage, not an XML feed → no RSS |
| 15 | `https://1tv.ge/news/erovnuli-banki…/` | 200 | article body text present |
| 16 | `https://1tv.ge/news/irakli-kobakhidze-sakonstitucio…/` | 200 | article body text present |
| 17 | `https://1tv.ge/news/mark-rute…/` | 200 | article body text present |
| 18 | `https://formulanews.ge/robots.txt` | 200 | disallows `/tag`, `/news/%`, `/video/%`, `/?m=46&kw`, `/index.php?m=46&kw` |
| 19 | `https://formulanews.ge/feed` | 404 | no RSS |
| 20 | `https://formulanews.ge/Category/All` | 200 | listing: headlines, category, relative time; no summaries |
| 21 | `https://formulanews.ge/Category/All` | 200 | (HTML) confirmed article path is `/News/<id>` (capital N) |
