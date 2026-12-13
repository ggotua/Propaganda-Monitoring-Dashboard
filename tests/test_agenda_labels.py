"""Labelling a stored agenda run without refitting it (SPEC-022 §10).

The pilot fit wrote ``label_ka`` NULL for all 122 topics because labels are produced *inside* a fit
and nothing could label the stored rows afterwards. These tests fix the contract of
:func:`gtaf.application.agenda.label_stored_topics`: it reads the run's own topics and headlines,
refuses before the first call when the price would overshoot the budget, stores NULL rather than a
guess, and records the second vendor's agreement only when it was actually measured.
"""

from __future__ import annotations

from datetime import date

import pytest

from gtaf.application.agenda import BudgetExceededError, label_stored_topics
from gtaf.domain.agenda import (
    MAX_LABEL_TERMS,
    MIN_LABEL_VALIDATION_SAMPLE,
    CoherenceHeadline,
    StoredAgendaRun,
    StoredWebTopic,
)
from gtaf.domain.llm import QuotaExceededError

RUN_ID = "run-pilot"
METHOD_VERSION = "web-v1"


def topic(
    topic_id: int,
    *,
    label: str | None = None,
    keywords: tuple[str, ...] = ("პოლიცია", "დაკავება"),
    n_assignments: int = 10,
) -> StoredWebTopic:
    """Return one stored topic row as the rebuild reads it."""
    return StoredWebTopic(
        topic_id=topic_id,
        label=label,
        keywords=keywords,
        n_assignments=n_assignments,
        n_fit_sample=None,
    )


def topics(count: int) -> list[StoredWebTopic]:
    """Return ``count`` unlabelled topics, largest first, each with its own size."""
    return [topic(topic_id, n_assignments=count - topic_id + 1) for topic_id in range(1, count + 1)]


def headline(title: str) -> CoherenceHeadline:
    """Return one stored headline for a topic."""
    return CoherenceHeadline(
        published_on=date(2026, 11, 20), source_id="imedi", title=title, kind="newest"
    )


class FakeLabelStore:
    """Stand-in for the repository slice :func:`label_stored_topics` writes through."""

    def __init__(
        self,
        stored: list[StoredWebTopic],
        *,
        headlines: dict[int, tuple[CoherenceHeadline, ...]] | None = None,
        info: StoredAgendaRun | None = None,
    ) -> None:
        """Configure the stored run, its topics and its headlines."""
        self.stored = stored
        self.headlines = headlines or {}
        self.info = info or StoredAgendaRun(
            run_id=RUN_ID,
            method_version=METHOD_VERSION,
            window_start=date(2026, 11, 1),
            window_end=date(2026, 11, 30),
            n_topics=len(stored),
        )
        self.written: dict[int, tuple[str | None, str | None]] = {}
        self.publication_labels: dict[int, str | None] = {}
        self.method_versions: list[str] = []
        self.validation: tuple[str, float | None, str | None] | None = None
        self.headline_limits: list[int] = []

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return the configured run, or None when the test asked for another one."""
        if run_id is not None and run_id != self.info.run_id:
            return None
        return self.info

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return the stored topics."""
        return tuple(self.stored)

    def stored_topic_headlines(
        self, run_id: str, *, limit_per_topic: int
    ) -> dict[int, tuple[CoherenceHeadline, ...]]:
        """Return the stored headlines, recording the cap that was asked for."""
        self.headline_limits.append(limit_per_topic)
        return self.headlines

    def update_web_topic_labels(
        self, run_id: str, labels: dict[int, tuple[str | None, str | None]]
    ) -> int:
        """Record the labels written to the run's topics."""
        self.written = dict(labels)
        return len(labels)

    def update_publication_topic_labels(
        self, method_version: str, labels: dict[int, str | None]
    ) -> int:
        """Record the labels written to the stored assignments."""
        self.method_versions.append(method_version)
        self.publication_labels = dict(labels)
        return len(labels)

    def update_web_topic_label_validation(
        self, run_id: str, *, agreement: float | None, validator_model: str | None
    ) -> None:
        """Record the cross-vendor agreement."""
        self.validation = (run_id, agreement, validator_model)


class FakeLabeller:
    """Labeller whose price, budget, reply and failure mode are fixed by the test."""

    def __init__(
        self,
        *,
        reply: str | None = "KA: პოლიციის დაკავებები\nEN: police detentions",
        cost: float = 0.0,
        budget: float = 100.0,
        model_name: str = "fake-labeller",
        raises: Exception | None = None,
    ) -> None:
        """Set the reply, the per-call price, the remaining budget and an optional failure."""
        self.reply = reply
        self.cost_per_call_usd = cost
        self.model_name = model_name
        self.raises = raises
        self.asked: list[str] = []
        self._budget = budget

    def remaining_budget_usd(self) -> float:
        """Return the remaining budget."""
        return self._budget

    def label(self, prompt: str) -> str | None:
        """Return the configured reply (None models a failed call)."""
        self.asked.append(prompt)
        if self.raises is not None:
            raise self.raises
        return self.reply


def test_it_labels_every_unlabelled_topic_of_the_stored_run() -> None:
    """A run stored without labels can be named afterwards, assignments included."""
    store = FakeLabelStore([topic(1), topic(2)])
    labeller = FakeLabeller()

    result = label_stored_topics(store, labeller)

    assert result.labelled == 2
    assert result.skipped == 0
    assert result.n_topics == 2
    assert store.written == {
        1: ("პოლიციის დაკავებები", "police detentions"),
        2: ("პოლიციის დაკავებები", "police detentions"),
    }
    assert store.publication_labels == {1: "პოლიციის დაკავებები", 2: "პოლიციის დაკავებები"}
    assert store.method_versions == [METHOD_VERSION]


def test_a_topic_that_already_carries_a_label_is_not_asked_again() -> None:
    """Re-running after a partial pass must not spend what is already stored."""
    store = FakeLabelStore([topic(1, label="ძველი სათაური"), topic(2)])
    labeller = FakeLabeller()

    result = label_stored_topics(store, labeller)

    assert len(labeller.asked) == 1
    assert result.labelled == 1
    assert set(store.written) == {2}


def test_relabel_asks_again_for_every_topic() -> None:
    """``--relabel`` is the only way to replace a stored label with a fresh one."""
    store = FakeLabelStore([topic(1, label="ძველი სათაური"), topic(2)])
    labeller = FakeLabeller()

    result = label_stored_topics(store, labeller, relabel=True)

    assert len(labeller.asked) == 2
    assert result.labelled == 2
    assert set(store.written) == {1, 2}


def test_a_reply_without_a_parseable_label_stores_nothing() -> None:
    """An unusable answer leaves the column NULL: a guess is not a label (FR-16)."""
    store = FakeLabelStore([topic(1), topic(2)])
    labeller = FakeLabeller(reply="I cannot name this cluster.")

    result = label_stored_topics(store, labeller)

    assert result.labelled == 0
    assert result.skipped == 2
    assert store.written == {}
    assert store.publication_labels == {}
    assert store.method_versions == []


def test_it_refuses_before_the_first_call_when_the_price_overshoots_the_budget() -> None:
    """FR-15 is checked before spending, so a refused pass leaves no partial labelling."""
    store = FakeLabelStore([topic(1), topic(2), topic(3)])
    labeller = FakeLabeller(cost=0.01, budget=0.001)

    with pytest.raises(BudgetExceededError):
        label_stored_topics(store, labeller)

    assert labeller.asked == []
    assert store.written == {}


def test_the_estimate_counts_the_validation_calls() -> None:
    """A second vendor costs too, so a pass that only fits without it is refused."""
    store = FakeLabelStore(topics(10))
    labeller = FakeLabeller(cost=0.01, budget=0.15)

    result = label_stored_topics(store, labeller)

    assert result.labelled == 10

    store = FakeLabelStore(topics(10))
    with pytest.raises(BudgetExceededError):
        label_stored_topics(store, labeller, validator=FakeLabeller(model_name="fake-validator"))


def test_the_prompt_quotes_the_stored_terms_and_headlines() -> None:
    """The prompt is the fit's own prompt, rebuilt from what the run stored (§10)."""
    keywords = tuple(f"term{i}" for i in range(1, MAX_LABEL_TERMS + 3))
    store = FakeLabelStore(
        [topic(1, keywords=keywords)],
        headlines={1: (headline("headline one"), headline("headline two"))},
    )
    labeller = FakeLabeller()

    label_stored_topics(store, labeller)

    prompt = labeller.asked[0]
    assert "term1" in prompt
    assert f"term{MAX_LABEL_TERMS}" in prompt
    assert f"term{MAX_LABEL_TERMS + 1}" not in prompt
    assert "headline one" in prompt
    assert "headline two" in prompt
    assert store.headline_limits == [3]


def test_validation_records_the_second_vendors_agreement() -> None:
    """Ten or more re-labelled topics make the agreement a figure, not a footnote (FR-17)."""
    store = FakeLabelStore(topics(MIN_LABEL_VALIDATION_SAMPLE + 2))
    validator = FakeLabeller(model_name="fake-validator")

    result = label_stored_topics(store, FakeLabeller(), validator=validator)

    assert result.n_validated == MIN_LABEL_VALIDATION_SAMPLE + 2
    assert result.agreement == 1.0
    assert store.validation == (RUN_ID, 1.0, "fake-validator")


def test_a_sample_below_ten_topics_is_recorded_as_not_measured() -> None:
    """Below the sample floor the figure stays None; the model that answered is still named."""
    store = FakeLabelStore(topics(3))
    validator = FakeLabeller(model_name="fake-validator")

    result = label_stored_topics(store, FakeLabeller(), validator=validator)

    assert result.n_validated == 3
    assert result.agreement is None
    assert store.validation == (RUN_ID, None, "fake-validator")


def test_a_quota_exhausted_validator_keeps_the_primary_labels() -> None:
    """Quota is not retried: the labels stand and the check is recorded as not measured."""
    store = FakeLabelStore(topics(MIN_LABEL_VALIDATION_SAMPLE + 2))
    validator = FakeLabeller(
        model_name="fake-validator", raises=QuotaExceededError("free tier exhausted")
    )

    result = label_stored_topics(store, FakeLabeller(), validator=validator)

    assert result.labelled == MIN_LABEL_VALIDATION_SAMPLE + 2
    assert result.n_validated == 0
    assert result.agreement is None
    assert store.validation is None


def test_an_unknown_run_is_a_lookup_error() -> None:
    """Naming a run that is not stored is an error, not an empty pass."""
    store = FakeLabelStore([topic(1)])

    with pytest.raises(LookupError):
        label_stored_topics(store, FakeLabeller(), run_id="run-missing")


def test_a_run_without_topics_is_a_lookup_error() -> None:
    """A run with no topic rows cannot be labelled, and saying so is the point."""
    store = FakeLabelStore([])

    with pytest.raises(LookupError):
        label_stored_topics(store, FakeLabeller())
