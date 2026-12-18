# site/ — public pilot report

`index.html` (English) and `index.ka.html` (Georgian) are the bilingual landing pages for the
November 2026 pilot. They link to:

- `report.en.html`, `report.ka.html` — byte-for-byte copies of
  `reports/pilot-2026-11/report.en.html` and `report.ka.html`;
- `expert-brief.en.html`, `expert-brief.ka.html` — the expert briefs rendered from
  `reports/pilot-2026-11/expert-brief.en.md` and `expert-brief.ka.md`, with Figure 1 generated from
  `reports/pilot-2026-11/tables/camps.csv`.

Regenerate the landing pages, report copies, and brief pages with:

```powershell
.venv\Scripts\python.exe scripts\build_pilot_site.py
```

`archive/` keeps the earlier prototype page and its README, with a one-line note; do not delete it.

Every page is UTF-8 with `<meta charset="utf-8">`, uses relative links only, loads no external URL
and no script, and carries the footer "Atlas project — Ilia Chavchavadze Center". The Pages workflow
`.github/workflows/pages.yml` publishes this folder on every push that changes `site/**`.
