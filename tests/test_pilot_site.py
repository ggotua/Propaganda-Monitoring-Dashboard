"""Pilot public-site tests for the figure data and the expert-brief tables.

The figure is generated from ``reports/pilot-2026-11/tables/camps.csv`` and the brief tables must
state the same values after rounding. These tests pin the six topic ids, the two camp shares, the
rounded percent labels, and the ratio wording in both languages.
"""

# ruff: noqa: RUF001 - the multiplication sign is the one the brief prints.

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from gtaf.presentation.pilot_site import FIGURE_TOPIC_IDS, load_figure_rows, render_figure_svg

from gtaf.domain.pilot_report import format_percent, format_ratio
from gtaf.presentation.pilot_report import OPP_COLOUR, PRO_COLOUR

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "pilot-2026-11"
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


def _expected_brief_table(lang: str) -> list[list[str]]:
    """Return the brief's table rows computed from ``camps.csv`` with one-decimal rounding."""
    camps = _camps()
    rows: list[list[str]] = []
    for topic_id in FIGURE_TOPIC_IDS:
        source = camps[topic_id]
        label = source["label_en"] if lang == "en" else source["label_ka"]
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
        rows.append([label, pro, opp, ratio_text])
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
    assert _brief_table(BRIEF_EN) == _expected_brief_table("en")
    assert _brief_table(BRIEF_KA) == _expected_brief_table("ka")
