"""Tests for the G3 coherence sample file (SPEC-022 §10, FR-18, FR-19)."""

from __future__ import annotations

from datetime import date

from gtaf.domain.agenda import (
    COHERENCE_HEADLINES_PER_TOPIC,
    COHERENCE_SAMPLE_TOPICS,
    RANDOM_HEADLINES_PER_TOPIC,
    REPRESENTATIVE_PER_TOPIC,
    SINGLE_OUTLET_SHARE,
    CoherenceEntry,
    CoherenceHeadline,
    HeadlineProvenance,
    OutletDominance,
    recorded_g3_verdict,
)
from gtaf.presentation.agenda_md import (
    NO_DOMINANCE,
    NO_LABEL,
    NO_OUTLET_MIX,
    render_coherence_markdown,
)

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
    headline_cap: int = COHERENCE_HEADLINES_PER_TOPIC,
    outlet_mix: tuple[tuple[str, int], ...] = (),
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
        outlet_mix=outlet_mix,
    )


def render(
    entries: tuple[CoherenceEntry, ...],
    *,
    n_topics: int = 5,
    verdict: str | None = None,
    dominance: tuple[OutletDominance, ...] | None = None,
    provenance: HeadlineProvenance | None = None,
    rebuilt: bool = False,
) -> str:
    """Render the sample with the fixed run header."""
    return render_coherence_markdown(
        entries,
        run_id="run-7",
        method_version="drift+body_title_lead/3",
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        n_topics=n_topics,
        generated_on=date(2026, 11, 2),
        verdict=verdict,
        dominance=dominance,
        provenance=provenance,
        rebuilt=rebuilt,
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
    assert "- [newest] 2026-11-01 · imedi · ქირა გაიზარდა" in text
    assert "- [newest] 2026-10-30 · rustavi2 · ბინების ფასები" in text
    assert f"up to {COHERENCE_HEADLINES_PER_TOPIC}" in text
    assert f"{REPRESENTATIVE_PER_TOPIC} representative" in text
    assert f"{RANDOM_HEADLINES_PER_TOPIC} random" in text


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


def test_sample_marks_each_headline_as_representative_or_random() -> None:
    """A4: a reader must be able to tell a typical document from a random one (FR-A4.6)."""
    headlines = (
        CoherenceHeadline(date(2026, 11, 1), "imedi", "h1", "representative"),
        CoherenceHeadline(date(2026, 10, 2), "gpb", "h2", "random"),
    )
    text = render((entry(headlines=headlines),))
    assert "- [representative] 2026-11-01 · imedi · h1" in text
    assert "- [random] 2026-10-02 · gpb · h2" in text


def test_sample_reports_the_outlet_mix_of_the_whole_topic() -> None:
    """A4: a topic one outlet dominates is visible without reading its headlines (FR-A4.6)."""
    text = render((entry(outlet_mix=(("imedi", 300), ("gpb", 112))),))
    assert "Outlet mix (412 assigned): imedi 300 (73%), gpb 112 (27%)" in text


def test_sample_says_when_the_outlet_mix_was_not_counted() -> None:
    """A4: a rebuild has no per-outlet counts and says so instead of printing zero (never guess)."""
    text = render((entry(),))
    assert NO_OUTLET_MIX in text


def test_a_recorded_verdict_is_printed_verbatim_instead_of_pending() -> None:
    """FR-19: the verdict is George's, quoted from decisions.md; the file never implies a pass."""
    text = render((entry(),), verdict="FAIL — recorded by George as D-056 (2026-12-11)")
    assert "G3 status: RECORDED" in text
    assert "D-056" in text
    assert "G3 status: PENDING" not in text


def test_the_pilot_runs_verdict_is_read_from_the_recorded_table() -> None:
    """FR-19 + D-059: George's pass is in the code, so regenerating the sample cannot revert it to pending."""
    verdict = recorded_g3_verdict("8585f1fb18ae44a5b64c442bdea3a0e7")
    assert verdict is not None
    assert verdict.startswith("PASS")
    assert "D-059" in verdict
    text = render((entry(),), verdict=verdict)
    assert "G3 status: RECORDED" in text
    assert "PASS" in text
    assert recorded_g3_verdict("00000000000000000000000000000000") is None, (
        "a later fit stays pending"
    )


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


def test_single_outlet_section_counts_every_topic_not_only_the_sample() -> None:
    """D-057: the count is over the run's topics, so a 20-topic sample cannot understate it."""
    dominance = (
        OutletDominance(topic_id=9, outlet="gpb", n_outlet=40, n_assigned=40),
        OutletDominance(topic_id=3, outlet="imedi", n_outlet=9, n_assigned=10),
        OutletDominance(topic_id=5, outlet="postv", n_outlet=4, n_assigned=10),
    )
    text = render((entry(),), dominance=dominance)
    assert f"**2 of 3 topic(s) carry at least {SINGLE_OUTLET_SHARE:.0%}" in text
    assert "not only the sampled topics" in text
    assert f"| 9 | {NO_LABEL} |" in text, (
        "a topic outside the sample prints as unlabelled, not guessed"
    )
    assert "gpb | 40 of 40 | 100%" in text
    assert "imedi | 9 of 10 | 90%" in text
    assert (
        "| 5 |" not in text.split("## One outlet's share per topic", 1)[1].split("## 1.", 1)[0]
    ), "a topic below the line is not listed"
    assert "D-058" in text, "the section names the defect it is a diagnostic for"


def test_single_outlet_section_uses_the_labels_the_sample_already_holds() -> None:
    """A listed topic the sample names is printed with its label instead of an id-only row."""
    dominance = (OutletDominance(topic_id=3, outlet="gpb", n_outlet=5, n_assigned=5),)
    text = render((entry(label="საბინაო კრიზისი"),), dominance=dominance)
    assert "| 3 | საბინაო კრიზისი | gpb | 5 of 5 | 100% |" in text


def test_single_outlet_section_says_when_no_topic_is_single_outlet() -> None:
    """Zero qualifying topics is stated as zero, never left as an empty table."""
    dominance = (OutletDominance(topic_id=3, outlet="imedi", n_outlet=4, n_assigned=10),)
    text = render((entry(),), dominance=dominance)
    assert "**0 of 1 topic(s)" in text
    assert f"_No topic carries {SINGLE_OUTLET_SHARE:.0%} or more from one outlet._" in text
    assert "| topic | label |" not in text


def test_single_outlet_section_says_when_it_was_not_counted() -> None:
    """A caller that passes no counts gets a stated omission, never a guessed 0 of 0."""
    text = render((entry(),))
    assert NO_DOMINANCE in text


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


def test_a_successful_write_leaves_no_temporary_file_behind(tmp_path) -> None:
    """The atomic write is invisible when it works: one file, no `.tmp` sibling."""
    from gtaf.cli import _write_coherence_sample

    out = tmp_path / "sample.md"
    assert _write_coherence_sample(
        out,
        (entry(),),
        run_id="run-7",
        method_version="m",
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        n_topics=5,
    )
    assert out.is_file()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["sample.md"]


def test_a_refused_write_keeps_the_previous_sample_and_logs_the_event(
    tmp_path, monkeypatch, caplog
) -> None:
    """A locked destination must not replace a good file with a partial one, and must not be silent."""
    import logging
    import os

    import gtaf.cli as cli

    out = tmp_path / "sample.md"
    out.write_text("an earlier, complete sample", encoding="utf-8")

    def refuse(source, destination):  # type: ignore[no-untyped-def]
        raise PermissionError(13, "locked by another process")

    monkeypatch.setattr(cli.os, "replace", refuse)
    logger = logging.getLogger("gtaf.test.coherence")
    with caplog.at_level(logging.WARNING, logger="gtaf.test.coherence"):
        written = cli._write_coherence_sample(
            out,
            (entry(),),
            run_id="run-7",
            method_version="m",
            window_start=WINDOW_START,
            window_end=WINDOW_END,
            n_topics=5,
            logger=logger,
        )

    assert written is False
    assert out.read_text(encoding="utf-8") == "an earlier, complete sample", (
        "the previous sample survives a refused write"
    )
    assert not (tmp_path / "sample.md.tmp").exists(), "the half-written file is cleaned up"
    assert os.replace is refuse, "the test's refusal is what failed, not the real replace"
    assert "agenda.coherence_write_failed" in caplog.text
    record = caplog.records[-1]
    assert record.fields["run"] == "run-7"
    assert record.fields["path"] == str(out)


# --- representative provenance (FR-A4.6, FR-A4.7) ------------------------------------------------


def test_sample_says_which_vectors_judged_the_representatives() -> None:
    """A rebuild with stored vectors must say which model and chunking judged the sample.

    A reader comparing two samples needs to know they were judged against the same text rule.
    """
    text = render(
        (entry(),),
        provenance=HeadlineProvenance(
            model_id="sentence-transformers/mpnet", chunker_version=5, n_judged=20, n_unjudged=0
        ),
        rebuilt=True,
    )
    assert "stored vectors" in text
    assert "sentence-transformers/mpnet" in text
    assert "chunker 5" in text
    assert "all 20 sampled topic(s)" in text
    assert "no topic falls back to newest-first" in text


def test_sample_says_how_many_topics_fell_back_to_newest() -> None:
    """FR-A4.7: the fallback is counted and named, never hidden among the judged topics."""
    text = render(
        (entry(),),
        provenance=HeadlineProvenance(
            model_id="sentence-transformers/mpnet", chunker_version=5, n_judged=18, n_unjudged=2
        ),
        rebuilt=True,
    )
    assert "18 of 20 sampled topic(s)" in text
    assert "2 topic(s) hold no stored vector and are marked **newest**" in text


def test_sample_never_claims_a_rebuild_has_no_vectors() -> None:
    """The old blanket claim is gone: a rebuild reads the run's vectors when they are stored."""
    text = render((entry(),), rebuilt=True)
    assert "A rebuilt sample has no vectors" not in text
    assert "no stored vector" in text, "a *newest* headline is still explained as the fallback"
    assert "Regenerated from the stored run" in text, "the header says it was rebuilt, not refitted"
