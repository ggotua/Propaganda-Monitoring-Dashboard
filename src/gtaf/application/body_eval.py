"""FR-14 extractor measurement (SPEC-023).

The extractor change of FR-7 is judged on one thing: the **no-body rate per source**, measured on the same
publications before and after, on HTML fetched once. Two rules make the comparison meaningful and are enforced
here rather than described in prose:

* the sample is pinned — the first ``SAMPLE_SIZE`` publications per source in ``list_publication_urls`` order,
  so "the same 25" is checkable rather than asserted;
* both columns run over **the same saved HTML**, so a page edited between the two measurements cannot be
  mistaken for an extractor effect.

Nothing in this module writes to the cache, the database or a report: it takes saved pages and an extractor
callable and returns counts. A rate that does not improve is reported as it stands.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

# Publications per source in the pinned sample (SPEC-023 FR-14.1).
SAMPLE_SIZE = 25


@dataclass(frozen=True, slots=True)
class SourceMeasurement:
    """One source's measurement under one extractor.

    Attributes:
        source_id: Source measured.
        pages: Pages measured — the sample size actually available.
        no_body: Pages from which the extractor produced no prose at all.
        chars: Body lengths, shortest first, so the quartiles need no second pass.
    """

    source_id: str
    pages: int
    no_body: int
    chars: tuple[int, ...]

    @property
    def rate_text(self) -> str:
        """Return the no-body rate as ``"7/25"``, the form the report quotes."""
        return f"{self.no_body}/{self.pages}"

    @property
    def no_body_rate(self) -> float:
        """Return the no-body rate as a fraction, or 0.0 when nothing was measured."""
        return self.no_body / self.pages if self.pages else 0.0

    def quartiles(self) -> tuple[int, int, int]:
        """Return the lower quartile, median and upper quartile of the body lengths.

        Returns:
            Three integers, or zeros when nothing was measured.

        Notes:
            Nearest-rank on the sorted lengths rather than an interpolated estimator: the numbers are quoted
            next to a yield figure, and a reader must be able to reproduce them by sorting the same list.
        """
        if not self.chars:
            return (0, 0, 0)
        count = len(self.chars)
        return (
            self.chars[count // 4],
            self.chars[count // 2],
            self.chars[(3 * count) // 4],
        )


def pick_sample(
    rows: Sequence[tuple[str, str]], *, size: int = SAMPLE_SIZE
) -> tuple[tuple[str, str], ...]:
    """Return the first ``size`` ``(publication_id, url)`` pairs, in the order given (FR-14.1).

    Args:
        rows: Publications in ``list_publication_urls`` order.
        size: Sample size; the default is the pinned 25.

    Returns:
        The pinned sample. Taking a prefix rather than a random draw is deliberate: a re-run measured on a
        different draw would produce a different number and the comparison would drift with it.
    """
    return tuple(rows[:size])


def measure(
    source_id: str, pages: Mapping[str, str], extract: Callable[[str], str]
) -> SourceMeasurement:
    """Measure one source's no-body rate and body lengths under one extractor (FR-14.3).

    Args:
        source_id: Source measured.
        pages: Saved article HTML, keyed by publication id.
        extract: The extractor to apply — ``extract_body``, or the pre-change module's own function.

    Returns:
        The counts for this source.
    """
    no_body = 0
    chars: list[int] = []
    for page in pages.values():
        text = extract(page)
        if text:
            chars.append(len(text))
        else:
            no_body += 1
    return SourceMeasurement(
        source_id=source_id, pages=len(pages), no_body=no_body, chars=tuple(sorted(chars))
    )


def measure_all(
    samples: Mapping[str, Mapping[str, str]], extract: Callable[[str], str]
) -> dict[str, SourceMeasurement]:
    """Measure every sampled source under one extractor.

    Args:
        samples: ``{source_id: {publication_id: html}}``.
        extract: The extractor to apply.

    Returns:
        One measurement per source, in the order given.
    """
    return {source_id: measure(source_id, pages, extract) for source_id, pages in samples.items()}


def comparison_table(
    before: Mapping[str, SourceMeasurement],
    after: Mapping[str, SourceMeasurement],
    *,
    before_version: str,
    after_version: str,
) -> str:
    """Render the before/after table as markdown rows (FR-14.3).

    Args:
        before: Measurements from the pre-change extractor.
        after: Measurements from the current extractor.
        before_version: Version label of the pre-change column, e.g. ``"1 (c14826e)"``.
        after_version: Version label of the current column.

    Returns:
        A markdown table with one row per source.

    Notes:
        The table states the two rates side by side and draws no conclusion: "6/25 instead of 7/25" is the
        whole claim, and calling that "improved" would be an argument rather than a measurement.
    """
    lines = [
        "| Source | before (v"
        + before_version
        + ") | after (v"
        + after_version
        + ") | "
        + "body chars after: q1 / median / q3 |",
        "|---|---|---|---|",
    ]
    for source_id, first in before.items():
        second = after.get(source_id)
        if second is None:
            lines.append(f"| {source_id} | {first.rate_text} | not measured | — |")
            continue
        lower, median, upper = second.quartiles()
        lines.append(
            f"| {source_id} | **{first.rate_text}** | **{second.rate_text}** | "
            f"{lower} / {median} / {upper} |"
        )
    return "\n".join(lines)
