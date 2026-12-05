"""FR-14 measurement tests (SPEC-023).

The measurement is what George asked for in exchange for approving the extractor change, so the tests here
pin its two load-bearing properties: the sample is the same 25, and the two columns run on the same HTML.
"""

from __future__ import annotations

from pathlib import Path

from gtaf.application.body_eval import (
    SAMPLE_SIZE,
    comparison_table,
    measure,
    measure_all,
    pick_sample,
)
from gtaf.domain.web import EXTRACTOR_VERSION, extract_body

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "web" / "fr14"


def _pages(count: int, *, empties: int = 0, teaser_emptied: int = 0) -> dict[str, str]:
    """Return pages of three kinds: no prose at all, prose the old teaser rule threw away, and plain prose."""
    pages: dict[str, str] = {}
    for index in range(count):
        if index < empties:
            pages[f"page-{index}"] = ""
        elif index < empties + teaser_emptied:
            pages[f"page-{index}"] = "<p>TEASER lead</p>"
        else:
            pages[f"page-{index}"] = "<p>prose</p>"
    return pages


def _old_extractor(page: str) -> str:
    """The pre-change behaviour: no page at all, or a paragraph the teaser rule cut, both yield nothing."""
    return "" if (not page or "TEASER" in page) else "text"


def _new_extractor(page: str) -> str:
    """The post-change behaviour: a lead paragraph containing the marker is kept."""
    return "text" if page else ""


def test_fr14_sample_is_the_first_twenty_five_in_list_order() -> None:
    """FR-14.1: the sample is a prefix of `list_publication_urls` order, not a random draw."""
    rows = tuple((f"pub-{index}", f"https://example.ge/{index}") for index in range(40))

    sample = pick_sample(rows)

    assert len(sample) == SAMPLE_SIZE
    assert sample == rows[:SAMPLE_SIZE]
    assert pick_sample(rows[:3]) == rows[:3]


def test_fr14_same_sample_before_and_after() -> None:
    """E26: both columns report the same ids, so the difference can only come from the extractor."""
    samples = {
        "imedi": _pages(SAMPLE_SIZE, empties=6, teaser_emptied=1),
        "postv": _pages(SAMPLE_SIZE, empties=8),
    }

    before = measure_all(samples, _old_extractor)
    after = measure_all(samples, _new_extractor)

    assert [measurement.pages for measurement in before.values()] == [SAMPLE_SIZE, SAMPLE_SIZE]
    assert [measurement.pages for measurement in after.values()] == [SAMPLE_SIZE, SAMPLE_SIZE]
    assert before["imedi"].rate_text == "7/25"
    assert after["imedi"].rate_text == "6/25"
    assert before["postv"].rate_text == "8/25"
    assert after["postv"].rate_text == "8/25"


def test_fr14_rate_reported_as_measured() -> None:
    """E27: the change fixes one page of seven, and the report says exactly that — not "improved"."""
    before = {
        "imedi": measure("imedi", _pages(SAMPLE_SIZE, empties=6, teaser_emptied=1), _old_extractor)
    }
    after = {
        "imedi": measure("imedi", _pages(SAMPLE_SIZE, empties=6, teaser_emptied=1), _new_extractor)
    }

    table = comparison_table(
        before, after, before_version="1 (pre-change commit)", after_version="2"
    )

    assert "**7/25**" in table
    assert "**6/25**" in table
    assert "improved" not in table.lower()


def test_fr14_source_measured_with_no_pages_is_not_a_rate() -> None:
    """A source with no sample has no measurement; it is never rendered as 0 %."""
    measurement = measure("pustaka", {}, lambda page: "x")

    assert measurement.pages == 0
    assert measurement.rate_text == "0/0"
    assert measurement.no_body_rate == 0.0
    assert measurement.quartiles() == (0, 0, 0)


def test_fr14_quartiles_are_nearest_rank_on_the_sorted_lengths() -> None:
    """The length column is reproducible by sorting the same list, which is what FR-7 argues it is for."""
    measurement = measure(
        "rustavi2",
        {"a": "x" * 100, "b": "x" * 200, "c": "x" * 300, "d": "x" * 400},
        lambda page: page,
    )

    assert measurement.chars == (100, 200, 300, 400)
    assert measurement.quartiles() == (200, 300, 400)


def test_fr14_pages_the_change_fixed_still_yield_text() -> None:
    """The five saved pages produced no body before v2 (measured 2026-12-05); they must keep yielding one.

    Each fixture is a page from the pinned sample that the pre-change extractor read as empty and the current
    one reads as prose — the measured rows are recorded in ``docs/WEB-BODY-EXTRACT.md``.
    """
    pages = {
        path.name: path.read_text(encoding="utf-8") for path in sorted(FIXTURES.glob("*.html"))
    }

    assert len(pages) == 5
    measurement = measure("sample", pages, extract_body)

    assert measurement.no_body == 0
    assert min(measurement.chars) >= 300
    assert measurement.rate_text == "0/5"


def test_fr14_measurement_reads_the_same_version_the_cache_records() -> None:
    """The measured column names the version that will be written beside every cached body (FR-13.1)."""
    assert isinstance(EXTRACTOR_VERSION, int)
    assert EXTRACTOR_VERSION >= 2
