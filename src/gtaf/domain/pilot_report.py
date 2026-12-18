"""Arithmetic and formatting for the pilot agenda report (SPEC-025).

Every figure in the report is a share over a denominator that travels with it (§3, §4). The functions
here are pure and stdlib-only, so the presentation layer only places values and the tests can pin the
worked example of §4 without going through a database.

The six TV outlets and their camps are fixed by D-048; the string table carries the Georgian display
names and the English display names come from ``sources.name_en``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

PRO_SOURCES: tuple[str, ...] = ("imedi", "rustavi2", "postv", "gpb")
"""The four outlets the project classifies as pro-government (D-048), in report column order."""

OPP_SOURCES: tuple[str, ...] = ("tvpirveli", "formula")
"""The two outlets the project classifies as opposition-leaning (D-048), in report column order."""

PILOT_OUTLETS: tuple[str, ...] = PRO_SOURCES + OPP_SOURCES
"""The six TV outlets that enter every figure (§3); no other source may."""

SOURCE_CAMP: Mapping[str, str] = {
    "imedi": "pro",
    "rustavi2": "pro",
    "postv": "pro",
    "gpb": "pro",
    "tvpirveli": "opp",
    "formula": "opp",
}
"""Camp of each outlet in figures (D-048)."""

NAMED_TOPIC_IDS: tuple[int, ...] = (
    0,
    2,
    5,
    1,
    3,
    9,
    4,
    15,
    10,
    6,
    8,
    7,
    17,
    12,
    25,
    20,
    11,
    16,
    14,
    35,
)
"""The 20 topics with a G3 verdict and a reviewed label (§3), as the spec lists them."""

NAMED_TOPIC_COUNT = len(NAMED_TOPIC_IDS)

HIGHLIGHT_COUNT = 5
"""How many positive and negative camp gaps FR-5 highlights."""

_ONE_DECIMAL = Decimal("0.1")
_SIX_DECIMALS = Decimal("0.000001")


def decimal_share(numerator: int, denominator: int) -> Decimal:
    """Return ``numerator / denominator`` as a Decimal, or 0 when the denominator is zero."""
    if denominator == 0:
        return Decimal(0)
    return Decimal(numerator) / Decimal(denominator)


def format_percent(share: Decimal) -> str:
    """Format a share as a percent with one decimal place, rounding half-up (§4 Display).

    Exactly zero shows as ``0.0 %``; a positive value that would round to ``0.0`` shows as ``<0.1 %``
    so a tiny but present share is never erased.
    """
    percent = (share * 100).quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP)
    if share == 0:
        return "0.0 %"
    if percent == 0:
        return "<0.1 %"
    return f"{percent} %"


def format_gap(gap: Decimal) -> str:
    """Format a camp gap in percentage points with one decimal place."""
    return f"{gap.quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP)} pp"


def format_ratio(ratio: Decimal) -> str:
    """Format a camp ratio with one decimal place."""
    return f"{ratio.quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP)}"


def csv_decimal(value: Decimal) -> str:
    """Format a decimal for the CSV tables: six places, half-up (FR-14)."""
    return f"{value.quantize(_SIX_DECIMALS, rounding=ROUND_HALF_UP):f}"


@dataclass(frozen=True, slots=True)
class AgendaRow:
    """One named topic of the FR-4 agenda table.

    Attributes:
        topic_id: Topic identifier.
        counts: ``(source_id, publications)`` for the six outlets, in :data:`PILOT_OUTLETS` order.
        denominator: ``Σₒ N(o)`` over the six outlets, the base of the pooled share P(t).
    """

    topic_id: int
    counts: tuple[tuple[str, int], ...]
    denominator: int

    @property
    def n(self) -> int:
        """Return the topic's publication count over the six outlets."""
        return sum(count for _source, count in self.counts)

    def count(self, source_id: str) -> int:
        """Return the topic's count at one outlet."""
        return next((count for source, count in self.counts if source == source_id), 0)

    def share(self, source_id: str, n_by_outlet: Mapping[str, int]) -> Decimal:
        """Return ``n(t,o) / N(o)`` for one outlet."""
        return decimal_share(self.count(source_id), n_by_outlet.get(source_id, 0))

    @property
    def pooled_share(self) -> Decimal:
        """Return P(t) = ``Σₒ n(t,o) / Σₒ N(o)`` over the six outlets."""
        return decimal_share(self.n, self.denominator)


def build_agenda_row(
    topic_id: int,
    counts: Mapping[str, int],
    n_by_outlet: Mapping[str, int],
    *,
    outlets: Sequence[str] = PILOT_OUTLETS,
) -> AgendaRow:
    """Build one FR-4 agenda row over the six outlets.

    Args:
        topic_id: The topic.
        counts: ``source_id -> n(t,o)``; missing outlets count zero.
        n_by_outlet: ``source_id -> N(o)``.
        outlets: The outlets in figures, in column order.

    Returns:
        The row, with the pooled denominator summed over ``outlets``.
    """
    ordered = tuple((source, int(counts.get(source, 0))) for source in outlets)
    denominator = sum(int(n_by_outlet.get(source, 0)) for source in outlets)
    return AgendaRow(topic_id=topic_id, counts=ordered, denominator=denominator)


@dataclass(frozen=True, slots=True)
class CampRow:
    """One topic of the FR-5 camp table.

    Attributes:
        topic_id: Topic identifier.
        outlet_shares: ``(source_id, s(t,o))`` for the outlets in figures, in column order.
        s_pro: S(t,pro), the unweighted mean of the pro-government outlets' shares.
        s_opp: S(t,opp), the unweighted mean of the opposition-leaning outlets' shares.
        gap: G(t) in percentage points, ``100 * (S(t,pro) - S(t,opp))``.
        ratio: R(t) = S(t,pro) / S(t,opp), or None when S(t,opp) is zero.
        only: ``"pro"`` or ``"opp"`` when one camp's share is zero and the other is not; else None.
        split: True when one opposition-leaning outlet sits above S(t,pro) and the other below it.
    """

    topic_id: int
    outlet_shares: tuple[tuple[str, Decimal], ...]
    s_pro: Decimal
    s_opp: Decimal
    gap: Decimal
    ratio: Decimal | None
    only: str | None
    split: bool

    def share(self, source_id: str) -> Decimal:
        """Return ``s(t,o)`` for one outlet, or 0 when it is not in the row."""
        return next(
            (share for source, share in self.outlet_shares if source == source_id), Decimal(0)
        )


def build_camp_row(
    topic_id: int,
    counts: Mapping[str, int],
    n_by_outlet: Mapping[str, int],
    *,
    camps: Mapping[str, str] = SOURCE_CAMP,
    outlets: Sequence[str] | None = None,
) -> CampRow:
    """Build one FR-5 camp row from counts and outlet denominators.

    Args:
        topic_id: The topic.
        counts: ``source_id -> n(t,o)``.
        n_by_outlet: ``source_id -> N(o)``.
        camps: ``source_id -> "pro" | "opp"``; defaults to the six TV outlets' camps.
        outlets: Outlets in column order; defaults to the order of ``camps``.

    Returns:
        The row. The caller decides whether a both-zero topic prints (``camp_rows`` omits it).
    """
    source_ids = tuple(outlets) if outlets is not None else tuple(camps)
    outlet_shares = tuple(
        (source, decimal_share(int(counts.get(source, 0)), int(n_by_outlet.get(source, 0))))
        for source in source_ids
    )
    pro = [share for source, share in outlet_shares if camps.get(source) == "pro"]
    opp = [share for source, share in outlet_shares if camps.get(source) == "opp"]
    s_pro = sum(pro, Decimal(0)) / Decimal(len(pro)) if pro else Decimal(0)
    s_opp = sum(opp, Decimal(0)) / Decimal(len(opp)) if opp else Decimal(0)
    gap = Decimal(100) * (s_pro - s_opp)
    if s_opp == 0 and s_pro > 0:
        only: str | None = "pro"
    elif s_pro == 0 and s_opp > 0:
        only = "opp"
    else:
        only = None
    ratio = (s_pro / s_opp) if s_opp != 0 and s_pro != 0 else None
    split = len(opp) == 2 and (
        (opp[0] > s_pro and opp[1] < s_pro) or (opp[1] > s_pro and opp[0] < s_pro)
    )
    return CampRow(
        topic_id=topic_id,
        outlet_shares=outlet_shares,
        s_pro=s_pro,
        s_opp=s_opp,
        gap=gap,
        ratio=ratio,
        only=only,
        split=split,
    )


def camp_rows(
    counts_by_topic: Mapping[int, Mapping[str, int]],
    n_by_outlet: Mapping[str, int],
    *,
    camps: Mapping[str, str] = SOURCE_CAMP,
) -> tuple[CampRow, ...]:
    """Return the FR-5 camp rows: both-zero topics omitted, sorted by G descending."""
    rows: list[CampRow] = []
    for topic_id in sorted(counts_by_topic):
        row = build_camp_row(topic_id, counts_by_topic[topic_id], n_by_outlet, camps=camps)
        if row.s_pro == 0 and row.s_opp == 0:
            continue
        rows.append(row)
    rows.sort(key=lambda row: (-row.gap, row.topic_id))
    return tuple(rows)


def highlighted(
    rows: Sequence[CampRow], *, limit: int = HIGHLIGHT_COUNT
) -> tuple[tuple[CampRow, ...], tuple[CampRow, ...]]:
    """Return the five largest positive and the five largest negative camp gaps (FR-5)."""
    positive = [row for row in rows if row.gap > 0][:limit]
    negative = sorted((row for row in rows if row.gap < 0), key=lambda row: (row.gap, row.topic_id))
    return tuple(positive), tuple(negative[:limit])


def window_days(window_start: date, window_end: date) -> tuple[date, ...]:
    """Return every day of the window, inclusive, in ascending order."""
    days: list[date] = []
    day = window_start
    while day <= window_end:
        days.append(day)
        day += timedelta(days=1)
    return tuple(days)


def daily_series(
    counts_by_day_outlet: Mapping[date, Mapping[str, int]],
    window_start: date,
    window_end: date,
    *,
    camps: Mapping[str, str] = SOURCE_CAMP,
) -> tuple[tuple[date, int, int], ...]:
    """Return one small-multiple series: ``(day, pro_count, opp_count)`` for every day of the window.

    Days with no publication are present with zeros, so every panel shares the same x-axis (FR-6).
    Only outlets named in ``camps`` are counted; any other source is ignored.
    """
    series: list[tuple[date, int, int]] = []
    for day in window_days(window_start, window_end):
        outlet_counts = counts_by_day_outlet.get(day, {})
        pro = sum(
            int(count) for source, count in outlet_counts.items() if camps.get(source) == "pro"
        )
        opp = sum(
            int(count) for source, count in outlet_counts.items() if camps.get(source) == "opp"
        )
        series.append((day, pro, opp))
    return tuple(series)


def normalise_line_endings(text: str) -> str:
    """Return ``text`` with CRLF and CR line endings normalised to LF (FR-11a)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sha256_normalised(text: str) -> str:
    """Return the sha256 of ``text`` as UTF-8 after line-ending normalisation (FR-11a)."""
    return hashlib.sha256(normalise_line_endings(text).encode("utf-8")).hexdigest()


_NUMBER_PATTERN = re.compile(r"\d[\d,]*(?:\.\d+)?\s*%?")


def extract_numbers(text: str) -> tuple[str, ...]:
    """Return the number tokens of a findings text, in order (FR-9).

    A token keeps its percent sign where one follows it (``41 %``), so a warning quotes the text a
    reader would check rather than a bare digit.
    """
    return tuple(match.group(0).strip() for match in _NUMBER_PATTERN.finditer(text))


def parse_number(token: str) -> tuple[Decimal, bool]:
    """Return ``(value, is_percent)`` for a token :func:`extract_numbers` produced.

    Georgian findings write decimals with a comma (``3,8 %``), while the generated tables use a
    point (``3.8 %``). A comma is read as a decimal separator unless it is a thousands separator:
    repeated commas, or a single comma followed by exactly three digits (``4,497``), are removed.
    """
    text = token.strip()
    is_percent = "%" in text
    digits = text.replace("%", "").replace(" ", "")
    if "," in digits:
        if "." in digits:
            if digits.rfind(",") > digits.rfind("."):
                digits = digits.replace(".", "").replace(",", ".")
            else:
                digits = digits.replace(",", "")
        elif digits.count(",") > 1 or len(digits.rsplit(",", 1)[1]) == 3:
            digits = digits.replace(",", "")
        else:
            digits = digits.replace(",", ".")
    return Decimal(digits), is_percent
