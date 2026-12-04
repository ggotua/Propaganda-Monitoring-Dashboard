"""SPEC-022 §4.3 measurement tests: the strategy comparison arithmetic (E17-E19, E24-E26, E33).

The spike prints these numbers and a human reads them to fix `EMBED_STRATEGY`; the arithmetic is
therefore tested here without a model, a database or a spike run. A wrong interpolation or a truncation
share that silently reads 0 % would make the comparison itself misleading, which is exactly what §4.3
step 6 must not do.
"""

from __future__ import annotations

from datetime import date

import pytest

from gtaf.application.agenda_eval import (
    assignment_stability,
    length_profile,
    outlier_rate_per_outlet,
    quantile,
    strategy_outcome,
)
from gtaf.domain.agenda import WebPublication, WebTopicAssignment, WebTopicSummary


def publication(publication_id: str, *, source_id: str = "imedi") -> WebPublication:
    """Return one stored publication, only its outlet mattering here."""
    return WebPublication(
        publication_id=publication_id,
        source_id=source_id,
        published_on=date(2026, 10, 5),
        title="title",
        body_chars=100,
        body_hash=None,
    )


# --- quantile ----------------------------------------------------------------------------------


def test_quantile_interpolates_linearly_between_neighbours() -> None:
    """The documented rule is linear interpolation, so the median of four values sits between the two."""
    assert quantile([1, 2, 3, 4], 0.5) == pytest.approx(2.5)
    assert quantile([1, 2, 3, 4], 0.25) == pytest.approx(1.75)
    assert quantile([1, 2, 3, 4], 0.75) == pytest.approx(3.25)


def test_quantile_ignores_input_order_and_handles_one_value() -> None:
    """A profile must not depend on the order the database returned the rows in."""
    assert quantile([5, 1, 3], 0.5) == pytest.approx(3.0)
    assert quantile([7], 0.9) == pytest.approx(7.0)
    assert quantile([], 0.5) is None


def test_quantile_rejects_a_fraction_outside_the_unit_interval() -> None:
    """A caller asking for the 1.5 quantile has a bug; returning a number would hide it."""
    with pytest.raises(ValueError):
        quantile([1, 2], 1.5)
    with pytest.raises(ValueError):
        quantile([1, 2], -0.1)


# --- length_profile ----------------------------------------------------------------------------


def test_length_profile_describes_lengths_and_the_window_it_was_measured_against() -> None:
    """Step 1's table: median/Q1/Q3 body chars, median title chars, and the model's real window."""
    profile = length_profile(
        ["ab", "abcd", "abcdef", "abcdefgh"],
        ["t", "tt", "ttt", "tttt"],
        embedding_window=512,
        token_counts=[1, 2, 900, 4],
    )
    assert profile.n == 4
    assert profile.median_body_chars == pytest.approx(5.0)
    assert profile.q1_body_chars == pytest.approx(3.5)
    assert profile.q3_body_chars == pytest.approx(6.5)
    assert profile.median_title_chars == pytest.approx(2.5)
    assert profile.embedding_window == 512
    assert profile.n_over_window == 1


def test_truncation_share_is_none_when_nothing_was_tokenized() -> None:
    """An untokenized run must print ``n/a``; ``0 %`` would claim nothing truncates (E18)."""
    profile = length_profile(["ab"], ["t"], embedding_window=512)
    assert profile.n_with_token_count == 0
    assert profile.truncation_share is None


def test_truncation_counts_only_texts_strictly_over_the_window() -> None:
    """A text of exactly ``embedding_window`` tokens fits, so the boundary is ``>`` not ``>=``."""
    profile = length_profile(
        ["ab", "cd"], ["t", "t"], embedding_window=512, token_counts=[512, 513]
    )
    assert profile.n_over_window == 1
    assert profile.truncation_share == pytest.approx(0.5)


def test_length_profile_refuses_misaligned_lists_and_a_nonpositive_window() -> None:
    """A profile over two different corpora is worse than no profile."""
    with pytest.raises(ValueError):
        length_profile(["a", "b"], ["t"], embedding_window=512)
    with pytest.raises(ValueError):
        length_profile(["a", "b"], ["t", "t"], embedding_window=512, token_counts=[1])
    with pytest.raises(ValueError):
        length_profile(["a"], ["t"], embedding_window=0)


def test_length_profile_of_an_empty_window_prints_no_number() -> None:
    """Nothing stored is described by None, not by zeros that could be mistaken for measurements."""
    profile = length_profile([], [], embedding_window=512, token_counts=[])
    assert profile.n == 0
    assert profile.median_body_chars is None
    assert profile.truncation_share is None


# --- strategy_outcome --------------------------------------------------------------------------


def test_strategy_outcome_derives_the_outlier_rate_from_the_assignments() -> None:
    """The rate is counted, not reported: a summary claiming 0 outliers cannot override assignments."""
    assignments = (
        WebTopicAssignment(publication_id="a", topic_id=1),
        WebTopicAssignment(publication_id="b", topic_id=1),
        WebTopicAssignment(publication_id="c", topic_id=-1),
        WebTopicAssignment(publication_id="d", topic_id=-1),
    )
    summaries = (
        WebTopicSummary(topic_id=1, keywords=("k",), n_publications=2),
        WebTopicSummary(topic_id=-1, keywords=(), n_publications=2),
    )
    outcome = strategy_outcome("title_lead", assignments, summaries, wall_seconds=12.5)
    assert outcome.strategy == "title_lead"
    assert outcome.n_modelled == 4
    assert outcome.n_outliers == 2
    assert outcome.outlier_rate == pytest.approx(0.5)
    assert outcome.wall_seconds == pytest.approx(12.5)


def test_strategy_outcome_excludes_the_outlier_bucket_from_the_topic_figures() -> None:
    """Counting ``-1`` as a topic would make every strategy look better than it is (E14)."""
    assignments = (WebTopicAssignment(publication_id="a", topic_id=1),)
    summaries = (
        WebTopicSummary(topic_id=1, keywords=("k",), n_publications=30),
        WebTopicSummary(topic_id=2, keywords=("k",), n_publications=40),
        WebTopicSummary(topic_id=-1, keywords=(), n_publications=999),
    )
    outcome = strategy_outcome("chunk_mean", assignments, summaries, wall_seconds=1.0)
    assert outcome.n_topics == 2
    assert outcome.median_topic_size == pytest.approx(35.0)


def test_strategy_outcome_of_an_empty_fit_reports_no_rate() -> None:
    """Nothing modelled is None, not 0 %: a fit that produced no assignment measured nothing."""
    outcome = strategy_outcome("title_only", (), (), wall_seconds=0.0)
    assert outcome.outlier_rate is None
    assert outcome.n_topics == 0
    assert outcome.median_topic_size is None


# --- assignment_stability ----------------------------------------------------------------------


def test_stability_divides_by_the_publications_both_fits_saw() -> None:
    """One a fit never saw cannot be stable, and counting it as unstable punishes its sample (E33)."""
    left = (
        WebTopicAssignment(publication_id="a", topic_id=1),
        WebTopicAssignment(publication_id="b", topic_id=1),
    )
    right = (
        WebTopicAssignment(publication_id="a", topic_id=1),
        WebTopicAssignment(publication_id="c", topic_id=2),
    )
    assert assignment_stability(left, right) == pytest.approx(1.0)


def test_stability_treats_a_move_into_the_outlier_bucket_as_a_change() -> None:
    """Demotion is a different answer, so it cannot be counted as agreement (§4.3 step 3)."""
    left = (WebTopicAssignment(publication_id="a", topic_id=1),)
    right = (WebTopicAssignment(publication_id="a", topic_id=-1),)
    assert assignment_stability(left, right) == pytest.approx(0.0)


def test_stability_of_two_disjoint_fits_is_not_measured() -> None:
    """No publication in common means no stability figure, not a perfect one."""
    left = (WebTopicAssignment(publication_id="a", topic_id=1),)
    right = (WebTopicAssignment(publication_id="b", topic_id=1),)
    assert assignment_stability(left, right) is None


# --- outlier_rate_per_outlet -------------------------------------------------------------------


def test_outlier_rate_per_outlet_divides_by_that_outlets_modelled_count() -> None:
    """A pooled figure is the largest outlet's number wearing a cohort label; this is per outlet."""
    assignments = (
        WebTopicAssignment(publication_id="a1", topic_id=1),
        WebTopicAssignment(publication_id="a2", topic_id=-1),
        WebTopicAssignment(publication_id="b1", topic_id=-1),
    )
    publications = [
        publication("a1", source_id="a"),
        publication("a2", source_id="a"),
        publication("b1", source_id="b"),
    ]
    rates = outlier_rate_per_outlet(assignments, publications)
    assert sorted(rates) == ["a", "b"]
    assert rates["a"] == pytest.approx(0.5)
    assert rates["b"] == pytest.approx(1.0)


def test_an_outlet_with_nothing_modelled_maps_to_none() -> None:
    """``None`` keeps "no publications" and "nothing was an outlier" apart (§4.3 step 5)."""
    rates = outlier_rate_per_outlet((), [publication("c1", source_id="c")])
    assert rates == {"c": None}
