"""Pilot public-site tests for the figure data and the expert-brief tables.

The figure is generated from ``reports/pilot-2026-11/tables/camps.csv`` and the brief tables must
state the same values after rounding. These tests pin the six topic ids, the two camp shares, the
rounded percent labels, and the ratio wording in both languages.
"""

# ruff: noqa: RUF001 - the multiplication sign is the one the brief prints.

from __future__ import annotations

import csv
import re
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from gtaf.domain.pilot_report import format_percent, format_ratio
from gtaf.presentation.pilot_report import OPP_COLOUR, PRO_COLOUR
from gtaf.presentation.pilot_site import (
    FIGURE_TOPIC_IDS,
    FOOTER_TEXT,
    build_pilot_site,
    load_figure_rows,
    render_figure_svg,
)

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "pilot-2026-11"
SITE = ROOT / "site"
CAMPS = REPORT_DIR / "tables" / "camps.csv"
BRIEF_EN = REPORT_DIR / "expert-brief.en.md"
BRIEF_KA = REPORT_DIR / "expert-brief.ka.md"


def _camps() -> dict[int, dict[str, str]]:
    """Return the committed camps table keyed by topic id."""
    with CAMPS.open(encoding="utf-8", newline="") as handle:
        return {int(row["topic_id"]): row for row in csv.DictReader(handle)}


def _brief_table(path: Path) -> list[list[str]]:
    """Return the data rows of the markdown table in an expert brief."""
    rows: list[list[str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if all(set(cell) <= {"-", ":"} for cell in cells):
            continue
        rows.append(cells)
    assert rows, f"no markdown table found in {path}"
    return rows[1:]


def _expected_brief_numbers(lang: str) -> list[list[str]]:
    """Return the brief's table numbers computed from ``camps.csv`` with one-decimal rounding."""
    camps = _camps()
    rows: list[list[str]] = []
    for topic_id in FIGURE_TOPIC_IDS:
        source = camps[topic_id]
        pro = format_percent(Decimal(source["s_pro"]))
        opp = format_percent(Decimal(source["s_opp"]))
        ratio = Decimal(source["ratio"])
        if ratio < 1:
            suffix = "opposition" if lang == "en" else "ოპოზიციური"
            ratio_text = f"×{format_ratio(Decimal(1) / ratio)} {suffix}"
        else:
            ratio_text = f"×{format_ratio(ratio)}"
        if lang == "ka":
            pro = pro.replace(".", ",")
            opp = opp.replace(".", ",")
            ratio_text = ratio_text.replace(".", ",")
        rows.append([pro, opp, ratio_text])
    return rows


def test_figure_rows_use_requested_topic_ids_and_csv_values() -> None:
    """Figure rows stay in brief order and carry the exact CSV values and labels."""
    assert FIGURE_TOPIC_IDS == (11, 4, 5, 25, 16, 1)
    rows = load_figure_rows(CAMPS)
    assert [row.topic_id for row in rows] == list(FIGURE_TOPIC_IDS)
    camps = _camps()
    for row in rows:
        source = camps[row.topic_id]
        assert row.label_en == source["label_en"]
        assert row.label_ka == source["label_ka"]
        assert row.s_pro == Decimal(source["s_pro"])
        assert row.s_opp == Decimal(source["s_opp"])
        assert row.ratio == Decimal(source["ratio"])


def test_figure_svg_pairs_bars_with_direct_rounded_labels_in_both_languages() -> None:
    """The SVG has paired camp bars, the fixed colours, and localised direct labels."""
    expected_en = {
        11: ("1.0 %", "0.1 %"),
        4: ("1.9 %", "0.2 %"),
        5: ("3.8 %", "0.5 %"),
        25: ("1.1 %", "0.2 %"),
        16: ("1.1 %", "0.3 %"),
        1: ("1.7 %", "4.6 %"),
    }
    expected_ka = {
        topic_id: (pro.replace(".", ","), opp.replace(".", ","))
        for topic_id, (pro, opp) in expected_en.items()
    }
    rows = load_figure_rows(CAMPS)
    svg_en = render_figure_svg(rows, "en")
    svg_ka = render_figure_svg(rows, "ka")
    assert PRO_COLOUR in svg_en and OPP_COLOUR in svg_en
    assert PRO_COLOUR in svg_ka and OPP_COLOUR in svg_ka
    assert svg_en.count("<rect") >= 2 * len(rows)
    assert "http" not in svg_en and "http" not in svg_ka
    for row in rows:
        pro_en, opp_en = expected_en[row.topic_id]
        pro_ka, opp_ka = expected_ka[row.topic_id]
        assert row.label_en in svg_en
        assert row.label_ka in svg_ka
        assert pro_en in svg_en and opp_en in svg_en
        assert pro_ka in svg_ka and opp_ka in svg_ka
    assert "1.0 %" not in svg_ka
    assert "1,0 %" in svg_ka


def test_brief_tables_equal_camps_csv_after_rounding() -> None:
    """Every number in the EN and KA brief tables matches the CSV rounded to one decimal."""
    expected_en = _expected_brief_numbers("en")
    expected_ka = _expected_brief_numbers("ka")
    assert [row[1:] for row in _brief_table(BRIEF_EN)] == expected_en
    assert [row[1:] for row in _brief_table(BRIEF_KA)] == expected_ka


class _VisibleText(HTMLParser):
    """Collect visible text from a page while skipping style and inline-SVG content."""

    _SKIP_TAGS = ("style", "script", "svg")
    _BLOCK_TAGS = (
        "p",
        "h1",
        "h2",
        "h3",
        "li",
        "tr",
        "td",
        "th",
        "figcaption",
        "table",
        "ul",
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP_TAGS:
            self.skip += 1
        elif self.skip == 0 and tag in self._BLOCK_TAGS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP_TAGS and self.skip:
            self.skip -= 1
        elif self.skip == 0 and tag in self._BLOCK_TAGS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self.skip == 0:
            self.parts.append(data)


def _normalise(value: str) -> str:
    """Collapse whitespace for wording comparisons."""
    return " ".join(value.split())


def _markdown_visible_text(path: Path) -> str:
    """Return the brief's markdown wording as plain text, dropping markdown syntax only."""
    lines: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if all(set(cell) <= {"-", ":"} for cell in cells):
                continue
            lines.extend(cells)
            continue
        if stripped.startswith(("# ", "- ")):
            stripped = stripped[2:]
        elif stripped.startswith("**") and stripped.endswith("**"):
            stripped = stripped[2:-2]
        elif stripped.startswith("*") and stripped.endswith("*"):
            stripped = stripped[1:-1]
        stripped = re.sub(r"\*\*([^*]+)\*\*", r"\1", stripped)
        stripped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", stripped)
        lines.append(stripped.replace("`", ""))
    return _normalise(" ".join(lines))


def _article_visible_text(html_text: str) -> str:
    """Return visible text inside the brief's article element."""
    match = re.search(r'<article class="brief">(.*?)</article>', html_text, re.DOTALL)
    assert match, "brief article not found"
    parser = _VisibleText()
    parser.feed(match.group(1))
    parser.close()
    return _normalise("".join(parser.parts))


def _html_table_rows(html_text: str) -> list[list[str]]:
    """Return the table rows of a rendered page as plain text cells."""
    match = re.search(r"<table>.*?</table>", html_text, re.DOTALL)
    assert match, "table not found"
    rows = re.findall(r"<tr>(.*?)</tr>", match.group(0), re.DOTALL)
    return [
        [
            _normalise(re.sub(r"<[^>]+>", "", cell))
            for cell in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.DOTALL)
        ]
        for row in rows
    ]


def _markdown_table_all(path: Path) -> list[list[str]]:
    """Return all markdown table rows including the header."""
    rows: list[list[str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if all(set(cell) <= {"-", ":"} for cell in cells):
            continue
        rows.append(cells)
    return rows


def test_landing_pages_switch_language_and_link_all_documents() -> None:
    """Both landing pages link the reports and briefs offline and carry the footer."""
    required = {
        "index.html",
        "index.ka.html",
        "report.en.html",
        "report.ka.html",
        "expert-brief.en.html",
        "expert-brief.ka.html",
    }
    for name, lang in (("index.html", "en"), ("index.ka.html", "ka")):
        text = (SITE / name).read_text(encoding="utf-8")
        assert f'<html lang="{lang}">' in text
        assert FOOTER_TEXT in text
        hrefs = set(re.findall(r"""href=["']([^"']+)["']""", text))
        assert required <= hrefs


def test_all_site_pages_are_self_contained_and_links_resolve_offline() -> None:
    """Every page is UTF-8, script-free, external-URL-free, and uses only working relative links."""
    for path in sorted(SITE.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        assert '<meta charset="utf-8">' in text, path
        assert "<script" not in text.lower(), path
        assert not re.search(r"https?://", text), path
        assert not re.search(r"""\b(?:src|href)=["']//""", text), path
        assert not re.search(r"<link\b", text, re.IGNORECASE), path
        assert FOOTER_TEXT in text or "პროექტი Atlas — ილია ჭავჭავაძის ცენტრი" in text, path
        for href in re.findall(r"""href=["']([^"']+)["']""", text):
            if href.startswith("#"):
                continue
            target = (path.parent / href.split("#", 1)[0]).resolve()
            assert target.is_file(), f"{path}: broken link {href}"


def test_reports_and_title_font_stack_match_the_source_report() -> None:
    """The report copies stay byte-identical and every new page names the report font stack."""
    font_stack = "'Noto Sans Georgian', 'Sylfaen', 'DejaVu Sans', sans-serif"
    for name in ("report.en.html", "report.ka.html"):
        assert (SITE / name).read_bytes() == (REPORT_DIR / name).read_bytes()
        assert font_stack in (SITE / name).read_text(encoding="utf-8")
    for name in ("index.html", "index.ka.html", "expert-brief.en.html", "expert-brief.ka.html"):
        assert font_stack in (SITE / name).read_text(encoding="utf-8")


def test_expert_brief_pages_keep_their_wording_tables_and_figure() -> None:
    """Rendered briefs preserve the markdown wording and tables, adding exactly one figure."""
    captions = {
        "en": (
            "Figure 1: the same six topics as paired bars, generated from "
            "<code>tables/camps.csv</code>."
        ),
        "ka": (
            "დიაგრამა 1: იგივე ექვსი თემა წყვილ-სვეტებად, აგებულია "
            "<code>tables/camps.csv</code>-ის მიხედვით."
        ),
    }
    for lang, caption in captions.items():
        page = (SITE / f"expert-brief.{lang}.html").read_text(encoding="utf-8")
        source = REPORT_DIR / f"expert-brief.{lang}.md"
        assert page.count("<svg") == 1
        assert caption in page
        assert _article_visible_text(page) == _markdown_visible_text(source)
        assert _html_table_rows(page) == _markdown_table_all(source)
        assert FOOTER_TEXT in page


def test_archive_keeps_the_earlier_prototype_with_its_note() -> None:
    """The old prototype is preserved under archive/ with the required one-line note."""
    archived = (SITE / "archive" / "index.html").read_text(encoding="utf-8")
    assert "earlier prototype" in archived
    assert "Who gets criticised" in archived
    assert FOOTER_TEXT in archived


def test_build_pilot_site_reproduces_committed_files(tmp_path: Path) -> None:
    """The committed site pages are exactly what the generator writes today."""
    written = build_pilot_site(REPORT_DIR, tmp_path)
    assert {path.name for path in written} == {
        "index.html",
        "index.ka.html",
        "report.en.html",
        "report.ka.html",
        "expert-brief.en.html",
        "expert-brief.ka.html",
    }
    for path in written:
        assert path.read_bytes() == (SITE / path.name).read_bytes(), path.name
