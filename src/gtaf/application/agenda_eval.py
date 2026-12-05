"""SPEC-022 §4.3: the strategy measurement, as arithmetic.

The measurement answers one question — *what text does the model see, and does the choice change the
topics?* — and it is settled by numbers before `EMBED_STRATEGY` or `FIT_SAMPLE` is fixed. The numbers
themselves are computed here, with no model and no database, so the same code grades every spike run and
the result is not an artefact of how a script printed it.

Nothing here decides anything. A winner is a judgement recorded in `docs/WEB-TOPIC-EVAL.md` and a
`decisions.md` entry (§4.3 step 6); these functions only make the comparison legible and hard to fudge.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from gtaf.domain.agenda import WebPublication, WebTopicAssignment, WebTopicSummary
from gtaf.domain.topics import OUTLIER_TOPIC_ID


def quantile(values: Sequence[float], fraction: float) -> float | None:
    """Return the ``fraction`` quantile of ``values`` by linear interpolation.

    Args:
        values: Observations, in any order.
        fraction: Position in ``[0, 1]``.

    Returns:
        The interpolated quantile, or None when there is nothing to describe.

    Notes:
        Written out rather than imported so the document's median and quartiles are reproducible on a
        machine without NumPy, and so the interpolation rule is visible in review.
    """
    if not values:
        return None
    if not 0.0 <= fraction <= 1.0:
        raise ValueError(f"fraction must be in [0, 1], got {fraction}")
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = fraction * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return float(ordered[low]) * (1.0 - weight) + float(ordered[high]) * weight


@dataclass(frozen=True, slots=True)
class LengthProfile:
    """§4.3 step 1's description of the input.

    Attributes:
        n: Publications described.
        median_body_chars: Median body length in characters.
        q1_body_chars: First quartile of body length.
        q3_body_chars: Third quartile of body length.
        median_title_chars: Median headline length.
        embedding_window: The window in tokens read from the loaded encoder.
        n_over_window: Publications whose token count exceeds the window.
        n_with_token_count: Publications actually tokenized; the truncation share's denominator.
    """

    n: int
    median_body_chars: float | None
    q1_body_chars: float | None
    q3_body_chars: float | None
    median_title_chars: float | None
    embedding_window: int
    n_over_window: int
    n_with_token_count: int

    @property
    def truncation_share(self) -> float | None:
        """Return the fraction of publications exceeding the model window (§4.3 step 1).

        Returns:
            The share, or None when nothing was tokenized — a share over zero documents would print as
            ``0 %`` and read as "nothing truncates", which is a claim the measurement has not made.
        """
        if self.n_with_token_count == 0:
            return None
        return self.n_over_window / self.n_with_token_count


def length_profile(
    bodies: Sequence[str],
    titles: Sequence[str],
    *,
    embedding_window: int,
    token_counts: Sequence[int] | None = None,
) -> LengthProfile:
    """Describe the input the model would see (§4.3 step 1).

    Args:
        bodies: Body text per publication, from the cache.
        titles: Headlines, parallel to ``bodies``.
        embedding_window: Token window read from the loaded encoder (never quoted from memory).
        token_counts: Tokens per publication from the model's own tokenizer, parallel to ``bodies``.
            None when tokenization was not run, which leaves the truncation share undefined, not zero.

    Returns:
        The profile.

    Raises:
        ValueError: When the lists are not parallel in length, or the window is not positive. A profile
            over misaligned lists describes two different corpora.
    """
    if len(titles) != len(bodies):
        raise ValueError(f"{len(titles)} titles against {len(bodies)} bodies")
    if token_counts is not None and len(token_counts) != len(bodies):
        raise ValueError(f"{len(token_counts)} token counts against {len(bodies)} bodies")
    if embedding_window <= 0:
        raise ValueError(f"embedding window must be positive, got {embedding_window}")

    body_lengths = [float(len(body)) for body in bodies]
    title_lengths = [float(len(title)) for title in titles]
    over = sum(1 for count in token_counts or () if count > embedding_window)
    return LengthProfile(
        n=len(bodies),
        median_body_chars=quantile(body_lengths, 0.5),
        q1_body_chars=quantile(body_lengths, 0.25),
        q3_body_chars=quantile(body_lengths, 0.75),
        median_title_chars=quantile(title_lengths, 0.5),
        embedding_window=embedding_window,
        n_over_window=over,
        n_with_token_count=len(token_counts or ()),
    )


@dataclass(frozen=True, slots=True)
class StrategyOutcome:
    """One strategy's fit, as §4.3 step 2 records it.

    Attributes:
        strategy: ``title_lead``, ``chunk_mean`` or ``title_only``.
        n_modelled: Publications the engine assigned.
        n_outliers: Assignments carrying ``-1``.
        n_topics: Topics above the size floor.
        median_topic_size: Median publications per topic.
        wall_seconds: Fit time.
    """

    strategy: str
    n_modelled: int
    n_outliers: int
    n_topics: int
    median_topic_size: float | None
    wall_seconds: float

    @property
    def outlier_rate(self) -> float | None:
        """Return ``n_outliers / n_modelled``, or None when nothing was modelled."""
        if self.n_modelled == 0:
            return None
        return self.n_outliers / self.n_modelled


def strategy_outcome(
    strategy: str,
    assignments: Sequence[WebTopicAssignment],
    summaries: Sequence[WebTopicSummary],
    *,
    wall_seconds: float,
) -> StrategyOutcome:
    """Summarise one strategy's fit (§4.3 step 2).

    Args:
        strategy: Which strategy produced the fit.
        assignments: One assignment per modelled publication, outliers included.
        summaries: One summary per topic; the outlier bucket is excluded.
        wall_seconds: Fit time.

    Returns:
        The outcome, with the outlier rate derived from the assignments rather than reported separately.
    """
    topics = [summary for summary in summaries if summary.topic_id != OUTLIER_TOPIC_ID]
    return StrategyOutcome(
        strategy=strategy,
        n_modelled=len(assignments),
        n_outliers=sum(1 for a in assignments if a.topic_id == OUTLIER_TOPIC_ID),
        n_topics=len(topics),
        median_topic_size=quantile([float(topic.n_publications) for topic in topics], 0.5),
        wall_seconds=wall_seconds,
    )


def assignment_stability(
    left: Sequence[WebTopicAssignment], right: Sequence[WebTopicAssignment]
) -> float | None:
    """Return the share of publications whose topic id is identical in two fits (§4.3 step 3).

    Args:
        left: First fit's assignments.
        right: Second fit's assignments.

    Returns:
        The share over the publications present in **both** fits, or None when they share none.

    Notes:
        Only publications measured twice enter the denominator: one a fit never saw cannot be stable, and
        counting it as unstable would punish a strategy for its sample, not its model. An outlier counts
        as its own assignment — moving from a topic into the outlier bucket is a change.
    """
    left_topics = {assignment.publication_id: assignment.topic_id for assignment in left}
    right_topics = {assignment.publication_id: assignment.topic_id for assignment in right}
    shared = left_topics.keys() & right_topics.keys()
    if not shared:
        return None
    identical = sum(1 for key in shared if left_topics[key] == right_topics[key])
    return identical / len(shared)


def outlier_rate_per_outlet(
    assignments: Sequence[WebTopicAssignment],
    publications: Sequence[WebPublication],
) -> dict[str, float | None]:
    """Return each outlet's outlier rate (§4.3 step 5).

    Args:
        assignments: Assignments from one fit.
        publications: Publications the fit could see, for the outlet of each.

    Returns:
        ``source_id -> outlier share``, ordered by outlet. An outlet with nothing modelled maps to None
        rather than 0.0: "no publications" and "nothing was an outlier" are different findings.

    Notes:
        The denominator is modelled publications **per outlet**. A pooled figure over the whole corpus is
        the largest outlet's number wearing a cohort label (§1).
    """
    outlet_of = {publication.publication_id: publication.source_id for publication in publications}
    modelled: dict[str, int] = {publication.source_id: 0 for publication in publications}
    outliers: dict[str, int] = {}
    for assignment in assignments:
        source_id = outlet_of.get(assignment.publication_id)
        if source_id is None:
            continue
        modelled[source_id] = modelled.get(source_id, 0) + 1
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            outliers[source_id] = outliers.get(source_id, 0) + 1
    return {
        source_id: (
            outliers.get(source_id, 0) / modelled[source_id] if modelled[source_id] else None
        )
        for source_id in sorted(modelled)
    }
