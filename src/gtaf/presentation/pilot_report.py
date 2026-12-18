"""Self-contained bilingual HTML, CSV tables and manifest for the pilot report (SPEC-025).

Both languages come from one string table (FR-11) and the same renderer, so their structure and
figures cannot differ. Charts are inline SVG written directly with the standard library only
(FR-12): no external URL, no dependency, no metadata date, no random identifiers (FR-16). Text stays
in ``<text>`` elements, never paths, with a Georgian-capable font stack.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from collections.abc import Sequence
from decimal import Decimal
from typing import TYPE_CHECKING

from gtaf.application.pilot_strings import STRING_TABLE
from gtaf.domain.pilot_report import (
    NAMED_TOPIC_COUNT,
    PILOT_OUTLETS,
    SOURCE_CAMP,
    CampRow,
    csv_decimal,
    decimal_share,
    format_gap,
    format_percent,
    format_ratio,
)

if TYPE_CHECKING:
    from gtaf.application.pilot_report import ExampleHeadline, PilotReport

PRO_COLOUR = "#2b6cb0"
"""Fixed colour-blind-safe tone for the pro-government camp (FR-13)."""

OPP_COLOUR = "#c05621"
"""Fixed colour-blind-safe tone for the opposition-leaning camp (FR-13)."""

FONT_STACK = "'Noto Sans Georgian', 'Sylfaen', 'DejaVu Sans', sans-serif"

STYLE = """
:root { color-scheme: light; }
body { margin: 0; background: #f7f6f3; color: #1d1d1b; font-family: Georgia, 'Times New Roman', serif; }
main { max-width: 1020px; margin: 0 auto; padding: 40px 28px 80px; }
h1 { font-size: 30px; margin: 0 0 10px; }
h2 { font-size: 20px; margin: 38px 0 12px; border-bottom: 1px solid #dcd8d0; padding-bottom: 6px; }
h3 { font-size: 16px; margin: 22px 0 8px; }
p, li, td, th { line-height: 1.55; font-size: 15px; }
.banner { background: #fff3d6; border-left: 4px solid #c98a00; padding: 12px 16px; margin: 14px 0; font-size: 14px; }
table { border-collapse: collapse; width: 100%; margin: 10px 0 4px; font-size: 14px; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #e4e0d8; }
th { background: #efece6; font-weight: 600; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.findings-text { white-space: pre-wrap; background: #fff; border: 1px solid #e4e0d8; padding: 14px 16px; font-size: 15px; }
.note { color: #6b675f; font-size: 14px; }
.q { font-style: italic; }
figure { margin: 16px 0; }
figcaption { color: #6b675f; font-size: 13px; margin-top: 6px; }
svg { max-width: 100%; height: auto; }
footer { margin-top: 48px; color: #6b675f; font-size: 13px; border-top: 1px solid #dcd8d0; padding-top: 14px; }
"""


def _esc(value: object) -> str:
    """Escape a value for HTML text and attributes."""
    return html.escape(str(value), quote=True)


def _text(lang: str, key: str, **values: object) -> str:
    """Return the plain (unescaped) string for ``key`` in ``lang`` with placeholders filled."""
    template = STRING_TABLE[key][lang]
    return template.format(**values) if values else template


def _html(lang: str, key: str, **values: object) -> str:
    """Return the escaped HTML text for ``key`` in ``lang`` with placeholders filled."""
    escaped = {name: _esc(value) for name, value in values.items()}
    template = STRING_TABLE[key][lang]
    return template.format(**escaped) if escaped else _esc(template)


def _label(lang: str, report: PilotReport, topic_id: int) -> str:
    """Return the reviewed label of a topic in ``lang``."""
    table = dict(report.labels_en if lang == "en" else report.labels_ka)
    return table[topic_id]


def _outlet_name(lang: str, report: PilotReport, source_id: str) -> str:
    """Return an outlet's display name: ``name_en`` for EN, the string table for KA (§3)."""
    if lang == "ka":
        return STRING_TABLE[f"outlet.{source_id}"]["ka"]
    return dict(report.outlet_names)[source_id]


def localise_number(lang: str, value: str) -> str:
    """Return a display number with the KA decimal comma and the EN decimal point (D-067)."""
    return value.replace(".", ",") if lang == "ka" else value


def _csv(rows: Sequence[Sequence[str]]) -> str:
    """Return CSV text with LF line endings (UTF-8, header first)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(rows)
    return buffer.getvalue()


def _agenda_csv(report: PilotReport) -> str:
    """Return ``tables/agenda.csv``: the FR-4 rows plus the two totals rows."""
    header = ["rank", "topic_id", "label_en", "label_ka", "n", "pooled_share"]
    header += [f"share_{source}" for source in PILOT_OUTLETS]
    rows: list[list[str]] = [header]
    n_by_outlet = dict(report.n_by_outlet)
    labels_en = dict(report.labels_en)
    labels_ka = dict(report.labels_ka)
    for index, row in enumerate(report.agenda_rows, start=1):
        rows.append(
            [
                str(index),
                str(row.topic_id),
                labels_en[row.topic_id],
                labels_ka[row.topic_id],
                str(row.n),
                csv_decimal(row.pooled_share),
                *[csv_decimal(row.share(source, n_by_outlet)) for source in PILOT_OUTLETS],
            ]
        )
    other_label = _text("en", "totals.other", n=report.limits.total_topics - NAMED_TOPIC_COUNT)
    rows.append(
        [
            "",
            "",
            other_label,
            other_label,
            str(report.other_n),
            csv_decimal(decimal_share(report.other_n, report.total_n)),
            *[""] * len(PILOT_OUTLETS),
        ]
    )
    not_assigned_label = _text("en", "totals.not_assigned")
    rows.append(
        [
            "",
            "",
            not_assigned_label,
            not_assigned_label,
            str(report.not_assigned_n),
            csv_decimal(decimal_share(report.not_assigned_n, report.total_n)),
            *[""] * len(PILOT_OUTLETS),
        ]
    )
    return _csv(rows)


def _camps_csv(report: PilotReport) -> str:
    """Return ``tables/camps.csv``: the FR-5 rows."""
    header = ["topic_id", "label_en", "label_ka"]
    header += [f"share_{source}" for source in PILOT_OUTLETS]
    header += ["s_pro", "s_opp", "gap_pp", "ratio", "only", "split"]
    labels_en = dict(report.labels_en)
    labels_ka = dict(report.labels_ka)
    rows: list[list[str]] = [header]
    for row in report.camp_rows:
        rows.append(
            [
                str(row.topic_id),
                labels_en[row.topic_id],
                labels_ka[row.topic_id],
                *[csv_decimal(row.share(source)) for source in PILOT_OUTLETS],
                csv_decimal(row.s_pro),
                csv_decimal(row.s_opp),
                csv_decimal(row.gap),
                csv_decimal(row.ratio) if row.ratio is not None else "",
                row.only or "",
                "yes" if row.split else "no",
            ]
        )
    return _csv(rows)


def _daily_csv(report: PilotReport) -> str:
    """Return ``tables/daily.csv``: daily counts per named topic and camp."""
    rows: list[list[str]] = [["topic_id", "date", "pro_count", "opp_count"]]
    for topic_id, series in report.daily:
        for day, pro, opp in series:
            rows.append([str(topic_id), day.isoformat(), str(pro), str(opp)])
    return _csv(rows)


def _coverage_csv(report: PilotReport) -> str:
    """Return ``tables/coverage.csv``: every source, in figures or excluded (§3)."""
    header = [
        "source_id",
        "name_en",
        "leaning",
        "in_figures",
        "n_stored",
        "n_with_body",
        "n_modelled",
        "n_outliers",
        "body_coverage",
        "exclusion",
    ]
    rows: list[list[str]] = [header]
    for row in report.coverage:
        rows.append(
            [
                row.source_id,
                row.name_en,
                row.leaning,
                "yes" if row.in_figures else "no",
                str(row.n_stored),
                str(row.n_with_body),
                str(row.n_modelled),
                str(row.n_outliers),
                csv_decimal(decimal_share(row.n_with_body, row.n_stored)),
                STRING_TABLE["exclusion.not_tv"]["en"] if row.exclusion else "",
            ]
        )
    return _csv(rows)


# --- inline SVG charts (FR-12, FR-13, FR-16) ------------------------------------------------


def _svg_open(width: int, height: int, title: str) -> str:
    """Return the opening ``<svg>`` tag; no xmlns URL, because the file must load no external URL."""
    return (
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
        f'aria-label="{_esc(title)}" font-family="{FONT_STACK}">'
    )


def _svg_text(x: float, y: float, value: object, *, size: int = 11, colour: str = "#1d1d1b") -> str:
    """Return one SVG text element."""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{colour}">'
        f"{html.escape(str(value), quote=False)}</text>"
    )


def _short(value: str, limit: int = 38) -> str:
    """Return ``value`` capped at ``limit`` characters for a small chart label."""
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _svg_agenda_bar_chart(report: PilotReport, lang: str) -> str:
    """Return the FR-4 horizontal bar chart of P(t) for the 20 named topics."""
    rows = report.agenda_rows
    width, label_w, chart_w, row_h, top = 780, 300, 420, 22, 26
    height = top + len(rows) * row_h + 16
    title = _text(lang, "h_agenda")
    maximum = max((row.pooled_share for row in rows), default=decimal_share(0, 1))
    scale = maximum if maximum > 0 else Decimal(1)
    parts = [_svg_open(width, height, title), _svg_text(0, 16, title, size=12)]
    for index, row in enumerate(rows):
        y = top + index * row_h
        parts.append(_svg_text(0, y + 12, _short(_label(lang, report, row.topic_id)), size=11))
        length = float(row.pooled_share / scale) * chart_w
        if length > 0:
            parts.append(
                f'<rect x="{label_w}" y="{y + 2}" width="{length:.1f}" height="12" '
                'fill="#4a5568"></rect>'
            )
        parts.append(
            _svg_text(
                label_w + length + 4,
                y + 12,
                localise_number(lang, format_percent(row.pooled_share)),
                size=10,
            )
        )
    parts.append("</svg>")
    return "".join(parts)


def _svg_camp_dot_plot(report: PilotReport, lang: str) -> str:
    """Return the FR-5 per-outlet dot plot with camp means marked and direct text labels."""
    rows = report.camp_rows
    width, label_w, chart_w, row_h, top = 780, 300, 420, 24, 42
    height = top + len(rows) * row_h + 20
    title = _text(lang, "h_camps")
    maximum = max(
        [share for row in rows for _source, share in row.outlet_shares]
        + [row.s_pro for row in rows]
        + [row.s_opp for row in rows]
        + [decimal_share(0, 1)]
    )
    scale = maximum if maximum > 0 else Decimal(1)

    def x_of(share: Decimal) -> float:
        return label_w + float(share / scale) * chart_w

    parts = [
        _svg_open(width, height, title),
        _svg_text(0, 14, title, size=12),
        f'<circle cx="{label_w - 120}" cy="28" r="4" fill="{PRO_COLOUR}"></circle>',
        _svg_text(label_w - 112, 32, _text(lang, "camp.pro"), size=11),
        f'<circle cx="{label_w - 20}" cy="28" r="4" fill="{OPP_COLOUR}"></circle>',
        _svg_text(label_w - 12, 32, _text(lang, "camp.opp"), size=11),
    ]
    for index, row in enumerate(rows):
        y = top + index * row_h
        parts.append(_svg_text(0, y + 12, _short(_label(lang, report, row.topic_id)), size=11))
        parts.append(
            f'<line x1="{label_w}" y1="{y + 10}" x2="{label_w + chart_w}" y2="{y + 10}" '
            'stroke="#dcd8d0" stroke-width="1"></line>'
        )
        for source, share in row.outlet_shares:
            colour = PRO_COLOUR if SOURCE_CAMP[source] == "pro" else OPP_COLOUR
            parts.append(
                f'<circle cx="{x_of(share):.1f}" cy="{y + 10}" r="3" fill="{colour}"></circle>'
            )
        for share, colour in ((row.s_pro, PRO_COLOUR), (row.s_opp, OPP_COLOUR)):
            x = x_of(share)
            parts.append(
                f'<line x1="{x:.1f}" y1="{y + 1}" x2="{x:.1f}" y2="{y + 19}" '
                f'stroke="{colour}" stroke-width="2"></line>'
            )
            parts.append(
                _svg_text(
                    x + 2,
                    y - 1,
                    localise_number(lang, format_percent(share)),
                    size=8,
                    colour=colour,
                )
            )
    parts.append("</svg>")
    return "".join(parts)


def _timeline_points(
    values: Sequence[int],
    *,
    px: float,
    step: float,
    baseline_y: float,
    height: float,
    maximum: int,
) -> str:
    """Return the polyline points for one camp's daily counts in a timeline panel."""
    return " ".join(
        f"{px + 6 + i * step:.1f},{baseline_y - (value / maximum) * height:.1f}"
        for i, value in enumerate(values)
    )


def _svg_timeline(report: PilotReport, lang: str) -> str:
    """Return the FR-6 small multiples: one panel per named topic, shared x-axis, two lines."""
    panels = report.daily
    columns, panel_w, panel_h, gap_x, gap_y, left, top = 4, 190, 100, 10, 14, 8, 40
    total_rows = max(1, (len(panels) + columns - 1) // columns)
    width = left * 2 + columns * panel_w + (columns - 1) * gap_x
    height = top + total_rows * (panel_h + gap_y) + 28
    title = _text(lang, "h_timeline")
    parts = [
        _svg_open(width, height, title),
        _svg_text(0, 14, title, size=12),
        f'<line x1="0" y1="26" x2="18" y2="26" stroke="{PRO_COLOUR}" stroke-width="2"></line>',
        _svg_text(22, 30, _text(lang, "camp.pro"), size=11),
        f'<line x1="150" y1="26" x2="168" y2="26" stroke="{OPP_COLOUR}" stroke-width="2"></line>',
        _svg_text(172, 30, _text(lang, "camp.opp"), size=11),
    ]
    plot_w, plot_h = panel_w - 12, panel_h - 28
    for index, (topic_id, series) in enumerate(panels):
        col, row_index = index % columns, index // columns
        px = left + col * (panel_w + gap_x)
        py = top + row_index * (panel_h + gap_y)
        parts.append(_svg_text(px, py + 10, _short(_label(lang, report, topic_id), 32), size=9))
        maximum = max([pro for _d, pro, _o in series] + [opp for _d, _p, opp in series] + [1])
        step = plot_w / max(1, len(series) - 1)
        baseline_y = py + 16 + plot_h
        parts.append(
            f'<line x1="{px + 6}" y1="{baseline_y:.1f}" x2="{px + 6 + plot_w}" '
            f'y2="{baseline_y:.1f}" stroke="#dcd8d0" stroke-width="1"></line>'
        )
        pro_values = [pro for _d, pro, _o in series]
        opp_values = [opp for _d, _p, opp in series]
        for values, colour in ((pro_values, PRO_COLOUR), (opp_values, OPP_COLOUR)):
            if not values:
                continue
            points = _timeline_points(
                values,
                px=px,
                step=step,
                baseline_y=baseline_y,
                height=plot_h,
                maximum=maximum,
            )
            parts.append(
                f'<polyline points="{points}" fill="none" stroke="{colour}" '
                'stroke-width="1.5"></polyline>'
            )
            peak = max(range(len(values)), key=lambda i: (values[i], -i))
            parts.append(
                _svg_text(
                    px + 6 + peak * step,
                    baseline_y - (values[peak] / maximum) * plot_h - 2,
                    values[peak],
                    size=8,
                    colour=colour,
                )
            )
    bottom = top + total_rows * (panel_h + gap_y) + 8
    parts.append(
        _svg_text(
            left,
            bottom,
            f"{report.window_start.isoformat()} — {report.window_end.isoformat()}",
            size=10,
        )
    )
    return "".join(parts) + "</svg>"


# --- HTML pages (FR-7, FR-8, FR-10, FR-11, FR-12, FR-17, FR-18) -----------------------------


def _banners(report: PilotReport, lang: str) -> list[str]:
    """Return the draft banner(s) that belong on this language's page (FR-8, FR-11a)."""
    banners: list[str] = []
    if report.draft:
        banners.append(f'<div class="banner">{_html(lang, "draft.banner")}</div>')
    if lang == "ka" and report.ka_banner:
        key = (
            "ka_banner.not_reviewed" if report.ka_banner == "not_reviewed" else "ka_banner.changed"
        )
        banners.append(f'<div class="banner">{_html(lang, key)}</div>')
    return banners


def _coverage_section(report: PilotReport, lang: str) -> list[str]:
    """Return §7 item 3: the six outlets in figures, then the excluded sources."""
    by_source = {row.source_id: row for row in report.coverage}
    ordered = [by_source[source] for source in PILOT_OUTLETS if source in by_source]
    excluded = [
        row for row in report.coverage if not row.in_figures and row.source_id not in SOURCE_CAMP
    ]
    parts = [
        f"<h2>3. {_html(lang, 'h_monitored')}</h2>",
        "<table><tr>"
        + "".join(
            f"<th>{_html(lang, key)}</th>"
            for key in (
                "col.outlet",
                "col.camp",
                "col.collected",
                "col.with_text",
                "col.modelled",
                "col.with_text_share",
                "col.exclusion",
            )
        )
        + "</tr>",
    ]
    for row in ordered:
        share = localise_number(lang, format_percent(decimal_share(row.n_with_body, row.n_stored)))
        camp = (
            _text(lang, "camp.pro")
            if SOURCE_CAMP[row.source_id] == "pro"
            else _text(lang, "camp.opp")
        )
        parts.append(
            f"<tr><td>{_esc(_outlet_name(lang, report, row.source_id))}</td><td>{_esc(camp)}</td>"
            f"<td class='num'>{row.n_stored}</td><td class='num'>{row.n_with_body}</td>"
            f"<td class='num'>{row.n_modelled}</td><td class='num'>{_esc(share)}</td>"
            "<td></td></tr>"
        )
    for row in excluded:
        share = localise_number(lang, format_percent(decimal_share(row.n_with_body, row.n_stored)))
        parts.append(
            f"<tr><td>{_esc(row.name_en)}</td><td>{_esc(row.leaning)}</td>"
            f"<td class='num'>{row.n_stored}</td><td class='num'>{row.n_with_body}</td>"
            f"<td class='num'>{row.n_modelled}</td><td class='num'>{_esc(share)}</td>"
            f"<td>{_html(lang, 'exclusion.not_tv')}</td></tr>"
        )
    parts.append("</table>")
    if excluded:
        names = ", ".join(row.name_en for row in sorted(excluded, key=lambda item: item.source_id))
        parts.append(f"<p class='note'>{_html(lang, 'monitored.excluded', sources=names)}</p>")
    return parts


def _agenda_section(report: PilotReport, lang: str) -> list[str]:
    """Return §7 item 4: the FR-4 table, its totals rows and the pooled-share bar chart."""
    parts = [
        f"<h2>4. {_html(lang, 'h_agenda')}</h2>",
        "<table><tr>"
        f"<th class='num'>{_html(lang, 'col.rank')}</th>"
        f"<th>{_html(lang, 'col.topic')}</th>"
        f"<th class='num'>{_html(lang, 'col.pooled')}</th>"
        f"<th class='num'>{_html(lang, 'col.n')}</th>"
        + "".join(
            f"<th class='num'>{_esc(_outlet_name(lang, report, source))}</th>"
            for source in PILOT_OUTLETS
        )
        + "</tr>",
    ]
    n_by_outlet = dict(report.n_by_outlet)
    for index, row in enumerate(report.agenda_rows, start=1):
        cells = "".join(
            f"<td class='num'>{_esc(localise_number(lang, format_percent(row.share(source, n_by_outlet))))}</td>"
            for source in PILOT_OUTLETS
        )
        parts.append(
            f"<tr><td class='num'>{index}</td><td>{_esc(_label(lang, report, row.topic_id))}</td>"
            f"<td class='num'>{_esc(localise_number(lang, format_percent(row.pooled_share)))}</td>"
            f"<td class='num'>{row.n}</td>{cells}</tr>"
        )
    other_label = _html(lang, "totals.other", n=report.limits.total_topics - NAMED_TOPIC_COUNT)
    other_share = localise_number(
        lang, format_percent(decimal_share(report.other_n, report.total_n))
    )
    parts.append(
        f"<tr><td></td><td>{other_label}</td>"
        f"<td class='num'>{_esc(other_share)}</td>"
        f"<td class='num'>{report.other_n}</td>"
        + "".join("<td></td>" for _ in PILOT_OUTLETS)
        + "</tr>"
    )
    not_assigned_share = localise_number(
        lang, format_percent(decimal_share(report.not_assigned_n, report.total_n))
    )
    parts.append(
        f"<tr><td></td><td>{_html(lang, 'totals.not_assigned')}</td>"
        f"<td class='num'>{_esc(not_assigned_share)}</td>"
        f"<td class='num'>{report.not_assigned_n}</td>"
        + "".join("<td></td>" for _ in PILOT_OUTLETS)
        + "</tr>"
    )
    parts.append("</table>")
    parts.append(f"<p class='note'>{_html(lang, 'agenda.note')}</p>")
    parts.append(f"<figure>{_svg_agenda_bar_chart(report, lang)}</figure>")
    return parts


def _camp_ratio_text(lang: str, row: CampRow) -> str:
    """Return the ratio cell text: the 'only' phrase when one camp is zero, else R(t)."""
    if row.only == "pro":
        return _text(lang, "camp.only_pro")
    if row.only == "opp":
        return _text(lang, "camp.only_opp")
    if row.ratio is not None:
        return localise_number(lang, format_ratio(row.ratio))
    return ""


def _camp_line(lang: str, report: PilotReport, row: CampRow) -> str:
    """Return one highlighted camp gap as a list item with its direct values."""
    label = _label(lang, report, row.topic_id)
    ratio_text = _camp_ratio_text(lang, row)
    split_text = _text(lang, "split.yes" if row.split else "split.no")
    suffix = f", {_esc(ratio_text)}" if ratio_text else ""
    return (
        f"<li>{_esc(label)}: {_esc(localise_number(lang, format_gap(row.gap)))} "
        f"(S(t,pro) {_esc(localise_number(lang, format_percent(row.s_pro)))}, "
        f"S(t,opp) {_esc(localise_number(lang, format_percent(row.s_opp)))}"
        f"{suffix}; {_esc(split_text)})</li>"
    )


def _camps_section(report: PilotReport, lang: str) -> list[str]:
    """Return §7 item 5: highlighted lists and the full FR-5 table with per-outlet values."""
    parts = [f"<h2>5. {_html(lang, 'h_camps')}</h2>", f"<h3>{_html(lang, 'camps.positive')}</h3>"]
    if report.top_positive:
        parts.append(
            "<ul>" + "".join(_camp_line(lang, report, row) for row in report.top_positive) + "</ul>"
        )
    else:
        parts.append(f"<p class='note'>{_html(lang, 'highlights.empty')}</p>")
    parts.append(f"<h3>{_html(lang, 'camps.negative')}</h3>")
    if report.top_negative:
        parts.append(
            "<ul>" + "".join(_camp_line(lang, report, row) for row in report.top_negative) + "</ul>"
        )
    else:
        parts.append(f"<p class='note'>{_html(lang, 'highlights.empty')}</p>")
    parts.append(
        "<table><tr>"
        f"<th>{_html(lang, 'col.topic')}</th>"
        + "".join(
            f"<th class='num'>{_esc(_outlet_name(lang, report, source))}</th>"
            for source in PILOT_OUTLETS
        )
        + f"<th class='num'>{_html(lang, 'col.pro_share')}</th>"
        f"<th class='num'>{_html(lang, 'col.opp_share')}</th>"
        f"<th class='num'>{_html(lang, 'col.gap')}</th>"
        f"<th class='num'>{_html(lang, 'col.ratio')}</th>"
        f"<th>{_html(lang, 'col.split')}</th></tr>"
    )
    for row in report.camp_rows:
        parts.append(
            f"<tr><td>{_esc(_label(lang, report, row.topic_id))}</td>"
            + "".join(
                f"<td class='num'>{_esc(localise_number(lang, format_percent(row.share(source))))}</td>"
                for source in PILOT_OUTLETS
            )
            + f"<td class='num'>{_esc(localise_number(lang, format_percent(row.s_pro)))}</td>"
            f"<td class='num'>{_esc(localise_number(lang, format_percent(row.s_opp)))}</td>"
            f"<td class='num'>{_esc(localise_number(lang, format_gap(row.gap)))}</td>"
            f"<td class='num'>{_esc(_camp_ratio_text(lang, row))}</td>"
            f"<td>{_html(lang, 'split.yes' if row.split else 'split.no')}</td></tr>"
        )
    parts.append("</table>")
    parts.append(f"<p class='note'>{_html(lang, 'camps.note')}</p>")
    parts.append(f"<figure>{_svg_camp_dot_plot(report, lang)}</figure>")
    return parts


def _timeline_section(report: PilotReport, lang: str) -> list[str]:
    """Return §7 item 6: the FR-6 small multiples and their caption."""
    caption = _html(
        lang,
        "timeline.caption",
        window_start=report.window_start.isoformat(),
        window_end=report.window_end.isoformat(),
    )
    return [
        f"<h2>6. {_html(lang, 'h_timeline')}</h2>",
        f"<figure>{_svg_timeline(report, lang)}<figcaption>{caption}</figcaption></figure>",
    ]


def _examples_section(report: PilotReport, lang: str) -> list[str]:
    """Return §7 item 7: two representative headlines per named topic, original Georgian text."""
    by_topic: dict[int, list[ExampleHeadline]] = {}
    for example in report.examples:
        by_topic.setdefault(example.topic_id, []).append(example)
    parts = [
        f"<h2>7. {_html(lang, 'h_examples')}</h2>",
        f"<p class='note'>{_html(lang, 'examples.note')}</p>",
    ]
    for row in report.agenda_rows:
        items = by_topic.get(row.topic_id, [])
        parts.append(f"<h3>{_esc(_label(lang, report, row.topic_id))}</h3>")
        parts.append(f"<p class='note'><em>{_html(lang, 'examples.original')}</em></p>")
        if not items:
            continue
        parts.append("<ul>")
        for example in items:
            where = _text(
                lang,
                "examples.item",
                outlet=_outlet_name(lang, report, example.source_id),
                date=example.published_on.isoformat(),
            )
            parts.append(f"<li><span class='q'>{_esc(example.title)}</span> — {_esc(where)}</li>")
        parts.append("</ul>")
    return parts


def _limits_section(report: PilotReport, lang: str) -> list[str]:
    """Return §7 item 8: the fixed limits section generated from stored values (FR-10)."""
    limits = report.limits
    bullets = [
        _html(lang, "limits.websites"),
        _html(
            lang,
            "limits.outlier",
            share=localise_number(lang, format_percent(limits.outlier_share)),
        ),
        _html(
            lang,
            "limits.named",
            share=localise_number(lang, format_percent(limits.named_share)),
            n=limits.named_topics,
        ),
        _html(
            lang,
            "limits.verified",
            n=limits.named_topics,
            total=limits.total_topics,
        ),
        _html(lang, "limits.leanings"),
        _html(
            lang,
            "limits.opp_formula",
            n=limits.opp_outlets,
            stored=limits.formula_stored,
            with_text=limits.formula_with_text,
        ),
    ]
    if limits.imedi_missing:
        bullets.append(
            _html(
                lang,
                "limits.imedi_gap",
                first=limits.imedi_missing[0].isoformat(),
                last=limits.imedi_missing[-1].isoformat(),
            )
        )
    bullets.extend(
        [
            _html(
                lang,
                "limits.postv_body",
                share=localise_number(lang, format_percent(limits.postv_coverage)),
            ),
            _html(
                lang,
                "limits.labels",
                k=limits.mislabelled,
                n=limits.named_topics,
            ),
            _html(lang, "limits.georgian"),
            _html(lang, "limits.counts"),
        ]
    )
    return [
        f"<h2>8. {_html(lang, 'h_limits')}</h2>",
        "<ul>" + "".join(f"<li>{bullet}</li>" for bullet in bullets) + "</ul>",
    ]


def _annex_section(report: PilotReport, lang: str) -> list[str]:
    """Return §7 item 9: the method annex with stored provenance and the reproduce line."""
    items = [
        _html(lang, "annex.run", run_id=report.run_id),
        _html(lang, "annex.method", method_version=report.method_version),
        _html(
            lang,
            "annex.cleaning",
            rule=report.cleaning_rule,
            path=report.boilerplate_path,
            sha=report.boilerplate_sha256,
        ),
        _html(lang, "annex.decisions"),
        _html(lang, "annex.reproduce", command=report.reproduce),
    ]
    return [
        f"<h2>9. {_html(lang, 'h_annex')}</h2>",
        f"<p>{_html(lang, 'annex.pipeline')}</p>",
        "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>",
    ]


def _render_html(report: PilotReport, lang: str) -> str:
    """Render ``report.en.html`` or ``report.ka.html`` (identical structure, same string keys)."""
    findings = report.findings_en if lang == "en" else report.findings_ka
    parts: list[str] = [
        "<!doctype html>",
        f'<html lang="{lang}"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_html(lang, 'title')}</title><style>{STYLE}</style></head><body><main>",
        *_banners(report, lang),
        f"<h1>{_html(lang, 'title')}</h1>",
        "<p>"
        + _html(
            lang,
            "scope",
            window_start=report.window_start.isoformat(),
            window_end=report.window_end.isoformat(),
            pro_full=_text(lang, "camp.pro.full"),
            opp_full=_text(lang, "camp.opp.full"),
        )
        + "</p>",
        f"<h2>2. {_html(lang, 'h_findings')}</h2>",
        '<section class="findings">',
    ]
    if findings is not None:
        parts.append(f'<div class="findings-text">{_esc(findings)}</div>')
    parts.append("</section>")
    parts.extend(_coverage_section(report, lang))
    parts.extend(_agenda_section(report, lang))
    parts.extend(_camps_section(report, lang))
    parts.extend(_timeline_section(report, lang))
    parts.extend(_examples_section(report, lang))
    parts.extend(_limits_section(report, lang))
    parts.extend(_annex_section(report, lang))
    footer = _html(
        lang,
        "footer.template",
        run8=report.run_id[:8],
        start=report.window_start.isoformat(),
        end=report.window_end.isoformat(),
        date=report.generated_on.isoformat(),
        sha7=report.git_commit[:7],
    )
    parts.append(f"<footer>{footer}</footer></main></body></html>")
    return "\n".join(parts) + "\n"


def _manifest(report: PilotReport, output_hashes: Sequence[tuple[str, str]]) -> str:
    """Return ``manifest.json`` (FR-15): provenance, outlets, hashes and FR-9 warnings."""
    outlet_names = dict(report.outlet_names)
    payload: dict[str, object] = {
        "run_id": report.run_id,
        "method_version": report.method_version,
        "window_start": report.window_start.isoformat(),
        "window_end": report.window_end.isoformat(),
        "generated_on": report.generated_on.isoformat(),
        "git_commit": report.git_commit,
        "cleaning_rule": report.cleaning_rule,
        "boilerplate": {
            "path": report.boilerplate_path,
            "sha256": report.boilerplate_sha256,
        },
        "outlets": [
            {
                "source_id": source,
                "name_en": outlet_names[source],
                "camp": SOURCE_CAMP[source],
                "n_modelled": n_modelled,
            }
            for source, n_modelled in report.n_by_outlet
        ],
        "n_by_outlet": {source: n_modelled for source, n_modelled in report.n_by_outlet},
        "outputs": {name: digest for name, digest in output_hashes},
        "inputs": {name: digest for name, digest in report.input_hashes},
        "traceability_warnings": list(report.warnings),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def render_pilot_outputs(report: PilotReport) -> tuple[tuple[str, str], ...]:
    """Render every output file in the order the CLI writes them.

    Args:
        report: The assembled report.

    Returns:
        ``(relative path, UTF-8 text)`` pairs: the two HTML files, the four CSV tables and the
        manifest (which hashes the six others and never itself).
    """
    rendered = [
        ("report.en.html", _render_html(report, "en")),
        ("report.ka.html", _render_html(report, "ka")),
        ("tables/agenda.csv", _agenda_csv(report)),
        ("tables/camps.csv", _camps_csv(report)),
        ("tables/daily.csv", _daily_csv(report)),
        ("tables/coverage.csv", _coverage_csv(report)),
    ]
    hashes = [(name, hashlib.sha256(text.encode("utf-8")).hexdigest()) for name, text in rendered]
    rendered.append(("manifest.json", _manifest(report, hashes)))
    return tuple(rendered)
