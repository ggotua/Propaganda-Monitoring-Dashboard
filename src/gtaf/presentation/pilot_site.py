"""Static public site for the pilot report and expert briefs.

The site is deliberately small and self-contained: no external URL, no script, inline CSS only,
and SVG written with the standard library using the same helpers and colours as the pilot report.
The figure reads ``reports/pilot-2026-11/tables/camps.csv`` so every bar and label is traceable to
the committed table, and the two brief pages render the source markdown without rewording it.
"""

from __future__ import annotations

import csv
import html
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from gtaf.application.pilot_strings import STRING_TABLE
from gtaf.domain.pilot_report import format_percent
from gtaf.presentation.pilot_report import (
    OPP_COLOUR,
    PRO_COLOUR,
    _svg_open,
    _svg_text,
    localise_number,
)

FIGURE_TOPIC_IDS: tuple[int, ...] = (11, 4, 5, 25, 16, 1)
"""The six topics shown in the brief's Figure 1, in the brief's table order."""

FOOTER_TEXT = "Atlas project — Ilia Chavchavadze Center"
"""Required client-facing attribution, repeated on every new page."""

SITE_STYLE = """
:root { color-scheme: light; }
body { margin: 0; background: #f7f6f3; color: #1d1d1b; font-family: Georgia, 'Times New Roman', serif; }
html[lang="ka"] body { font-family: 'Noto Sans Georgian', 'Sylfaen', 'DejaVu Sans', sans-serif; }
main { max-width: 960px; margin: 0 auto; padding: 36px 28px 72px; }
a { color: #1f4e79; }
.lang { display: flex; gap: 14px; justify-content: flex-end; font-size: 14px; margin-bottom: 18px; }
.lang a { text-decoration: none; border-bottom: 1px solid transparent; padding-bottom: 2px; }
.lang a[aria-current="page"] { border-bottom-color: currentColor; font-weight: 600; }
.eyebrow { margin: 0 0 8px; color: #6b675f; font-size: 14px; letter-spacing: .02em; }
header { border-bottom: 2px solid #1d1d1b; padding-bottom: 20px; margin-bottom: 28px; }
h1 { font-size: 32px; line-height: 1.18; margin: 0 0 10px; letter-spacing: -.01em; }
h2 { font-size: 20px; line-height: 1.28; margin: 34px 0 10px; }
h3 { font-size: 16px; margin: 22px 0 8px; }
p, li, td, th { font-size: 15px; line-height: 1.58; }
.lede { font-size: 18px; color: #33322f; margin: 0; }
.documents { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 18px; }
.card { background: #fff; border: 1px solid #ddd8cd; padding: 18px 20px; }
.card h2 { margin: 0 0 8px; font-size: 19px; }
.card p { margin: 0 0 12px; }
.card .links { margin: 0; font-size: 14px; }
.brief h1 { font-size: 29px; margin-bottom: 14px; }
.brief h2 { border-bottom: 1px solid #dcd8d0; padding-bottom: 5px; }
.brief .table-title { margin: 24px 0 6px; font-size: 15px; }
.brief table { border-collapse: collapse; width: 100%; margin: 10px 0 4px; font-size: 14px; }
.brief th, .brief td { text-align: left; padding: 7px 9px; border-bottom: 1px solid #e4e0d8; }
.brief th { background: #efece6; font-weight: 600; }
.brief .num { text-align: right; font-variant-numeric: tabular-nums; }
.credit { color: #4e4b45; }
figure { margin: 18px 0 22px; }
figcaption { color: #6b675f; font-size: 13px; margin-top: 6px; line-height: 1.45; }
svg { max-width: 100%; height: auto; }
code { font-size: 13px; }
ul { padding-left: 22px; }
footer { margin-top: 48px; border-top: 1px solid #ddd8cd; padding-top: 14px; font-size: 13px; color: #6b675f; }
"""


@dataclass(frozen=True, slots=True)
class BriefFigureRow:
    """One topic of Figure 1, read from the committed camps table."""

    topic_id: int
    label_en: str
    label_ka: str
    s_pro: Decimal
    s_opp: Decimal
    ratio: Decimal

    def label(self, lang: str) -> str:
        """Return the topic label in ``lang``."""
        return self.label_en if lang == "en" else self.label_ka


def load_figure_rows(csv_path: Path) -> tuple[BriefFigureRow, ...]:
    """Read the six Figure 1 topics from ``camps.csv`` in the brief's order."""
    with csv_path.open(encoding="utf-8", newline="") as handle:
        by_id = {int(row["topic_id"]): row for row in csv.DictReader(handle)}
    missing = [topic_id for topic_id in FIGURE_TOPIC_IDS if topic_id not in by_id]
    if missing:
        raise ValueError(f"camps table is missing Figure 1 topic ids: {missing}")
    return tuple(
        BriefFigureRow(
            topic_id=topic_id,
            label_en=by_id[topic_id]["label_en"],
            label_ka=by_id[topic_id]["label_ka"],
            s_pro=Decimal(by_id[topic_id]["s_pro"]),
            s_opp=Decimal(by_id[topic_id]["s_opp"]),
            ratio=Decimal(by_id[topic_id]["ratio"]),
        )
        for topic_id in FIGURE_TOPIC_IDS
    )


def render_figure_svg(rows: Sequence[BriefFigureRow], lang: str) -> str:
    """Render Figure 1 as paired horizontal bars with direct text labels."""
    if lang not in ("en", "ka"):
        raise ValueError(f"unsupported language: {lang}")
    width, label_w, chart_w, row_h, top, bottom = 980, 460, 360, 44, 48, 14
    height = top + len(rows) * row_h + bottom
    title = (
        "Figure 1. Share of output, average per camp (November 2026)"
        if lang == "en"
        else "დიაგრამა 1. პუბლიკაციების წილი, ბანაკის საშუალო (2026 წლის ნოემბერი)"
    )
    maximum = max((max(row.s_pro, row.s_opp) for row in rows), default=Decimal(0))
    scale = maximum if maximum > 0 else Decimal(1)

    def length(share: Decimal) -> float:
        return float(share / scale) * chart_w

    pro_name = STRING_TABLE["camp.pro"][lang]
    opp_name = STRING_TABLE["camp.opp"][lang]
    parts = [
        _svg_open(width, height, title),
        _svg_text(0, 16, title, size=12),
        f'<rect x="0" y="29" width="12" height="10" fill="{PRO_COLOUR}"></rect>',
        _svg_text(18, 38, pro_name, size=11),
        f'<rect x="190" y="29" width="12" height="10" fill="{OPP_COLOUR}"></rect>',
        _svg_text(208, 38, opp_name, size=11),
    ]
    for index, row in enumerate(rows):
        y = top + index * row_h
        parts.append(_svg_text(0, y + 10, row.label(lang), size=10))
        pro_len = length(row.s_pro)
        parts.append(
            f'<rect x="{label_w}" y="{y}" width="{pro_len:.1f}" height="10" '
            f'fill="{PRO_COLOUR}"></rect>'
        )
        parts.append(
            _svg_text(
                label_w + pro_len + 4,
                y + 9,
                localise_number(lang, format_percent(row.s_pro)),
                size=9,
                colour=PRO_COLOUR,
            )
        )
        opp_y = y + 14
        opp_len = length(row.s_opp)
        parts.append(
            f'<rect x="{label_w}" y="{opp_y}" width="{opp_len:.1f}" height="10" '
            f'fill="{OPP_COLOUR}"></rect>'
        )
        parts.append(
            _svg_text(
                label_w + opp_len + 4,
                opp_y + 9,
                localise_number(lang, format_percent(row.s_opp)),
                size=9,
                colour=OPP_COLOUR,
            )
        )
    parts.append("</svg>")
    return "".join(parts)


_FIGURE_MARKERS = ("*Figure 1:", "*დიაგრამა 1:")
_TABLE_TITLE_PREFIXES = ("Table 1.", "ცხრილი 1.")


def _inline(value: str) -> str:
    """Render the brief's small inline markdown subset while keeping its wording intact."""
    escaped = html.escape(value, quote=False)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    return re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)


def _render_table(block: Sequence[str]) -> str:
    """Render the markdown pipe table as an HTML table, right-aligning its numeric columns."""
    header = [cell.strip() for cell in block[0].strip().strip("|").split("|")]
    alignment = [cell.strip() for cell in block[1].strip().strip("|").split("|")]
    numeric = {index for index, cell in enumerate(alignment) if cell.endswith(":")}
    parts = ["<table><thead><tr>"]
    for index, cell in enumerate(header):
        css = ' class="num"' if index in numeric else ""
        parts.append(f"<th{css}>{_inline(cell)}</th>")
    parts.append("</tr></thead><tbody>")
    for line in block[2:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        parts.append("<tr>")
        for index, cell in enumerate(cells):
            css = ' class="num"' if index in numeric else ""
            parts.append(f"<td{css}>{_inline(cell)}</td>")
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "".join(parts)


def _figure_caption(line: str) -> str:
    """Strip the surrounding italic markers from the brief's Figure 1 caption."""
    stripped = line.strip()
    if stripped.startswith("*") and stripped.endswith("*"):
        return stripped[1:-1]
    return stripped


def render_brief_body(
    markdown: str, lang: str, rows: Sequence[BriefFigureRow]
) -> str:
    """Render one expert brief markdown file into the body HTML without changing its wording."""
    lines = markdown.splitlines()
    parts: list[str] = []
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("|"):
            block: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                block.append(lines[index])
                index += 1
            parts.append(_render_table(block))
            continue
        if stripped.startswith(_FIGURE_MARKERS):
            caption = _inline(_figure_caption(stripped))
            parts.append(
                f"<figure>{render_figure_svg(rows, lang)}"
                f"<figcaption>{caption}</figcaption></figure>"
            )
            index += 1
            continue
        if stripped.startswith("# "):
            parts.append(f"<h1>{_inline(stripped[2:].strip())}</h1>")
            index += 1
            continue
        if stripped.startswith("- "):
            items: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("- "):
                items.append(f"<li>{_inline(lines[index].strip()[2:].strip())}</li>")
                index += 1
            parts.append("<ul>" + "".join(items) + "</ul>")
            continue
        if stripped.startswith("**") and stripped.endswith("**") and len(stripped) > 4:
            inner = stripped[2:-2]
            if inner.startswith(_TABLE_TITLE_PREFIXES):
                parts.append(f'<p class="table-title"><strong>{_inline(inner)}</strong></p>')
            else:
                parts.append(f"<h2>{_inline(inner)}</h2>")
            index += 1
            continue
        if (
            stripped.startswith("*")
            and stripped.endswith("*")
            and not stripped.startswith("**")
            and len(stripped) > 2
        ):
            parts.append(f'<p class="credit"><em>{_inline(stripped[1:-1])}</em></p>')
            index += 1
            continue
        parts.append(f"<p>{_inline(stripped)}</p>")
        index += 1
    return "\n".join(parts)


def _document(title: str, lang: str, body: str) -> str:
    """Wrap page content in the self-contained document shell."""
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>{SITE_STYLE}</style>\n</head>\n<body>\n<main>\n"
        f"{body}\n"
        f"<footer>{FOOTER_TEXT}</footer>\n"
        "</main>\n</body>\n</html>\n"
    )


def render_landing(lang: str) -> str:
    """Render the EN or KA landing page with a relative language switch and document links."""
    if lang == "en":
        switch = (
            '<nav class="lang" aria-label="Language">'
            '<a href="index.html" aria-current="page">English</a>'
            '<a href="index.ka.html" lang="ka">ქართული</a></nav>'
        )
        body = (
            f"{switch}\n"
            "<header>\n"
            '<p class="eyebrow">Atlas project · Ilia Chavchavadze Center</p>\n'
            "<h1>Georgian TV websites on the agenda — November 2026 pilot</h1>\n"
            '<p class="lede">A pilot monitoring of the websites of six Georgian TV channels in '
            "November 2026, based on 12,797 publications. The pilot report presents the measured "
            "agenda; the expert brief explains what it means for countering Russian-style "
            "disinformation.</p>\n"
            "</header>\n"
            '<section class="documents" aria-label="Pilot documents">\n'
            '<article class="card">\n'
            "<h2>Pilot agenda report</h2>\n"
            "<p>What Georgian TV channels' websites put on the agenda in November 2026.</p>\n"
            '<p class="links"><a href="report.en.html">Read the report (English)</a> · '
            '<a href="report.ka.html" lang="ka">ანგარიში ქართულად</a></p>\n'
            "</article>\n"
            '<article class="card">\n'
            "<h2>Expert brief</h2>\n"
            "<p>What the November 2026 pilot means for countering Russian-style disinformation.</p>\n"
            '<p class="links"><a href="expert-brief.en.html">Read the expert brief (English)</a> · '
            '<a href="expert-brief.ka.html" lang="ka">მიმოხილვა ქართულად</a></p>\n'
            "</article>\n"
            "</section>"
        )
        return _document("Georgian TV agenda — November 2026 pilot · Atlas project", lang, body)

    switch = (
        '<nav class="lang" aria-label="Language">'
        '<a href="index.html" lang="en">English</a>'
        '<a href="index.ka.html" aria-current="page">ქართული</a></nav>'
    )
    body = (
        f"{switch}\n"
        "<header>\n"
        '<p class="eyebrow">პროექტი Atlas · ილია ჭავჭავაძის ცენტრი</p>\n'
        "<h1>ქართული ტელეარხების ვებგვერდები დღის წესრიგში — 2026 წლის ნოემბრის პილოტი</h1>\n"
        '<p class="lede">ექვსი ქართული ტელეარხის ვებგვერდის საპილოტე მონიტორინგი 2026 წლის '
        "ნოემბერში, 12 797 პუბლიკაციის ბაზაზე. საპილოტე ანგარიში წარმოადგენს გაზომილ დღის "
        "წესრიგს; საექსპერტო მიმოხილვა განმარტავს, რას ნიშნავს ეს რუსული ტიპის დეზინფორმაციასთან "
        "ბრძოლისთვის.</p>\n"
        "</header>\n"
        '<section class="documents" aria-label="საპილოტე დოკუმენტები">\n'
        '<article class="card">\n'
        "<h2>საპილოტე დღის წესრიგის ანგარიში</h2>\n"
        "<p>რას აქვეყნებდნენ ქართული ტელეარხების ვებგვერდები 2026 წლის ნოემბერში.</p>\n"
        '<p class="links"><a href="report.ka.html">ანგარიში ქართულად</a> · '
        '<a href="report.en.html" lang="en">Read the report (English)</a></p>\n'
        "</article>\n"
        '<article class="card">\n'
        "<h2>საექსპერტო მიმოხილვა</h2>\n"
        "<p>რას ნიშნავს 2026 წლის ნოემბრის პილოტი რუსული ტიპის დეზინფორმაციასთან ბრძოლისთვის.</p>\n"
        '<p class="links"><a href="expert-brief.ka.html">მიმოხილვა ქართულად</a> · '
        '<a href="expert-brief.en.html" lang="en">Read the expert brief (English)</a></p>\n'
        "</article>\n"
        "</section>"
    )
    return _document("ქართული ტელეარხების დღის წესრიგი — 2026 წლის ნოემბრის პილოტი · პროექტი Atlas", lang, body)


def render_brief_page(
    markdown: str, lang: str, rows: Sequence[BriefFigureRow]
) -> str:
    """Render one expert brief as a self-contained HTML page."""
    if lang == "en":
        title = "Expert brief — Georgian TV websites, November 2026 pilot · Atlas project"
        nav = (
            '<nav class="lang" aria-label="Language">'
            '<a href="index.html">Home</a>'
            '<a href="expert-brief.en.html" aria-current="page">English</a>'
            '<a href="expert-brief.ka.html" lang="ka">ქართული</a></nav>'
        )
    elif lang == "ka":
        title = "საექსპერტო მიმოხილვა — ქართული ტელეარხების ვებგვერდები, 2026 წლის ნოემბრის პილოტი"
        nav = (
            '<nav class="lang" aria-label="Language">'
            '<a href="index.ka.html">მთავარი</a>'
            '<a href="expert-brief.en.html" lang="en">English</a>'
            '<a href="expert-brief.ka.html" aria-current="page">ქართული</a></nav>'
        )
    else:
        raise ValueError(f"unsupported language: {lang}")
    body = f'{nav}\n<article class="brief">\n{render_brief_body(markdown, lang, rows)}\n</article>'
    return _document(title, lang, body)


def build_pilot_site(report_dir: Path, site_dir: Path) -> tuple[Path, ...]:
    """Write the pilot landing pages, copied reports, and brief pages into ``site_dir``."""
    report_dir = Path(report_dir)
    site_dir = Path(site_dir)
    rows = load_figure_rows(report_dir / "tables" / "camps.csv")
    site_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for lang, name in (("en", "index.html"), ("ka", "index.ka.html")):
        target = site_dir / name
        target.write_text(render_landing(lang), encoding="utf-8", newline="\n")
        written.append(target)
    for name in ("report.en.html", "report.ka.html"):
        target = site_dir / name
        target.write_bytes((report_dir / name).read_bytes())
        written.append(target)
    for lang in ("en", "ka"):
        source = report_dir / f"expert-brief.{lang}.md"
        target = site_dir / f"expert-brief.{lang}.html"
        target.write_text(
            render_brief_page(source.read_text(encoding="utf-8"), lang, rows),
            encoding="utf-8",
            newline="\n",
        )
        written.append(target)
    return tuple(written)
