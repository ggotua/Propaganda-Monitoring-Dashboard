"""Tests for the G3 coherence sample file (SPEC-022 §10, FR-18, FR-19)."""

from __future__ import annotations

from datetime import date

from gtaf.domain.agenda import (
    COHERENCE_SAMPLE_TOPICS,
    HEADLINES_PER_TOPIC,
    LARGEST_TOPIC_HEADLINES,
    CoherenceEntry,
    CoherenceHeadline,
)
from gtaf.presentation.agenda_md import NO_LABEL, render_coherence_markdown

WINDOW_START = date(2026, 10, 26)
WINDOW_END = date(2026, 11, 1)


def entry(
    topic_id: int = 3,
    *,
    label: str | None = "საბინაო კრიზისი",
    n_assignments: int = 412,
    n_fit_sample: int | None = 97,
    keywords: tuple[str, ...] = ("ბინა", "ქირა"),
    headlines: tuple[CoherenceHeadline, ...] = (),
    headline_cap: int = HEADLINES_PER_TOPIC,
) -> CoherenceEntry:
    """Return one sample entry as the application hands it to the renderer."""
    return CoherenceEntry(
        topic_id=topic_id,
        label=label,
        n_assignments=n_assignments,
        n_fit_sample=n_fit_sample,
        keywords=keywords,
        headlines=headlines,
        headline_cap=headline_cap,
    )


def render(entries: tuple[CoherenceEntry, ...], *, n_topics: int = 5) -> str:
    """Render the sample with the fixed run header."""
    return render_coherence_markdown(
        entries,
        run_id="run-7",
        method_version="drift+body_title_lead/3",
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        n_topics=n_topics,
        generated_on=date(2026, 11, 2),
    )


def test_sample_names_the_run_and_keeps_g3_pending() -> None:
    """FR-18-FR-19: the file is traceable to its run and never reads as an approval."""
    text = render((entry(),))
    assert "run-7" in text
    assert "drift+body_title_lead/3" in text, "the method must be quoted (G-6)"
    assert "2026-10-26 … 2026-11-01" in text
    assert "G3 status: PENDING" in text
    assert "PENDING" in text.split("## G3 status:", 1)[1], "the verdict is George's to record"
    assert "FR-19" in text, "a reader must be told topic figures stay out of reports"


def test_sample_shows_label_terms_and_headline_with_outlet_and_date() -> None:
    """§10 + A1: each topic carries its label, its terms, both sizes and dated attributed headlines."""
    headlines = (
        CoherenceHeadline(date(2026, 11, 1), "imedi", "ქირა გაიზარდა"),
        CoherenceHeadline(date(2026, 10, 30), "rustavi2", "ბინების ფასები"),
    )
    text = render((entry(headlines=headlines),))
    assert "## 1. საბინაო კრიზისი" in text, "largest topic first, numbered"
    assert "Topic id: 3" in text
    assert "Publications: 412 assigned in the window · 97 in the fit sample" in text
    assert "Top terms: ბინა, ქირა" in text
    assert "- 2026-11-01 · imedi · ქირა გაიზარდა" in text
    assert "- 2026-10-30 · rustavi2 · ბინების ფასები" in text
    assert f"up to {HEADLINES_PER_TOPIC}" in text


def test_sample_says_the_two_counts_measure_different_things() -> None:
    """A1: a reader must not take the fit-sample count for the topic's size in the window."""
    text = render((entry(),))
    assert "assigned in the window" in text
    assert "the clustering itself saw" in text, "the header explains the second count"
    assert "4,263" not in text


def test_sample_marks_an_unrecorded_sample_size_rather_than_printing_zero() -> None:
    """A1: a run that never recorded the sampled size says so; zero would be a claim (never guess)."""
    text = render((entry(n_fit_sample=None),))
    assert "fit sample not recorded" in text
    assert "0 in the fit sample" not in text


def test_sample_gives_the_largest_topic_a_larger_headline_block() -> None:
    """A1: ten headlines for the largest topic, so a mixed catch-all can be judged (G3)."""
    headlines = tuple(CoherenceHeadline(date(2026, 11, 1), "imedi", f"h{i}") for i in range(10))
    text = render((entry(headlines=headlines, headline_cap=LARGEST_TOPIC_HEADLINES),))
    assert f"up to {LARGEST_TOPIC_HEADLINES}" in text
    assert LARGEST_TOPIC_HEADLINES == 10


def test_sample_says_when_a_label_is_missing_rather_than_inventing_one() -> None:
    """FR-16: a NULL label is printed as missing; the keywords stand instead of a guess."""
    text = render((entry(label=None),))
    assert NO_LABEL in text
    assert "Top terms: ბინა, ქირა" in text


def test_sample_states_a_shortfall_instead_of_padding() -> None:
    """E28: fewer topics than the sample size is reported, never filled with an invented topic."""
    text = render((entry(),), n_topics=1)
    assert f"{COHERENCE_SAMPLE_TOPICS}-topic sample" in text
    assert "Topics discovered: 1" in text
    assert text.count("## 1.") == 1


def test_sample_with_no_topics_says_there_is_nothing_to_check() -> None:
    """A run whose topics all fell below the floor produces an empty sample, not a fabricated one."""
    text = render((), n_topics=0)
    assert "_No topic survived the size floor, so there is nothing to check._" in text


def test_writer_creates_the_file_and_reports_g3_pending(tmp_path, capsys) -> None:
    """FR-18: the command writes the sample where it says it did, and never claims a verdict."""
    from gtaf.cli import _write_coherence_sample

    out = tmp_path / "docs" / "WEB-TOPIC-COHERENCE.md"
    _write_coherence_sample(
        out,
        (entry(),),
        run_id="run-7",
        method_version="drift+body_title_lead/3",
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        n_topics=5,
    )
    written = out.read_text(encoding="utf-8")
    assert written == render_coherence_markdown(
        (entry(),),
        run_id="run-7",
        method_version="drift+body_title_lead/3",
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        n_topics=5,
        generated_on=date.today(),
    ), "the file is exactly the rendered sample, dated the day it was written"
    printed = capsys.readouterr().out
    assert "coherence sample: 1 topic(s)" in printed
    assert "G3" in printed and "pending" in printed
