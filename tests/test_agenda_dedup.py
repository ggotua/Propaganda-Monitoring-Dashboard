"""Within-outlet duplicate tests (SPEC-022 §22.2, FR-A4.3).

The pilot fitted the same wire text republished under several ids as several independent observations, which
inflates whichever cluster matched them (D-056). A4 collapses them **per outlet** only: the same text under two
outlets is evidence about both and stays two documents.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from gtaf.application.agenda import run_agenda
from gtaf.domain.agenda import (
    TopicDocument,
    WebPublication,
    WebTopicAssignment,
    WebTopicSummary,
    collapse_within_outlet_duplicates,
)

MONDAY = date(2026, 11, 2)


def document(
    publication_id: str,
    *,
    source_id: str = "imedi",
    title: str | None = None,
    body: str = "body text",
) -> TopicDocument:
    """Return one publication as the model sees it."""
    return TopicDocument(
        publication_id=publication_id,
        source_id=source_id,
        title=title if title is not None else f"title {publication_id}",
        body=body,
        published_on=MONDAY,
    )


def test_the_same_text_in_one_outlet_is_one_document() -> None:
    """FR-A4.3: one group, one row in the fit, and a canonical id for every member."""
    documents = [
        document("a", title="ქირა გაიზარდა"),
        document("b", title="ქირა გაიზარდა"),
        document("c", title="სხვა ამბავი"),
    ]
    unique, canonical = collapse_within_outlet_duplicates(documents)
    assert [item.publication_id for item in unique] == ["a", "c"]
    assert canonical == {"a": "a", "b": "a", "c": "c"}


def test_the_same_text_under_two_outlets_stays_two_documents() -> None:
    """FR-A4.3: republication is evidence about both outlets; only the cross-outlet *rate* reports it."""
    documents = [
        document("a", source_id="imedi", title="ქირა გაიზარდა"),
        document("b", source_id="gpb", title="ქირა გაიზარდა"),
    ]
    unique, canonical = collapse_within_outlet_duplicates(documents)
    assert [item.publication_id for item in unique] == ["a", "b"]
    assert canonical == {"a": "a", "b": "b"}


def test_cleaning_runs_before_the_comparison() -> None:
    """FR-A4.3: two copies differing only by an outlet suffix or an entity are the same story."""
    documents = [
        document("a", title="ქირა გაიზარდა | Rustavi2", body="ბინის&nbsp;ფასი იზრდება"),
        document("b", title="ქირა გაიზარდა", body="ბინის ფასი იზრდება"),
    ]
    unique, canonical = collapse_within_outlet_duplicates(documents)
    assert len(unique) == 1
    assert canonical == {"a": "a", "b": "a"}


class FakeReader:
    """Stored-publication source."""

    def __init__(self, publications: list[WebPublication]) -> None:
        """Store the corpus."""
        self._publications = publications

    def list_window_publications(self, *, start: date, end: date) -> tuple[WebPublication, ...]:
        """Return the window's publications."""
        return tuple(self._publications)


class FakeBodies:
    """Body cache that answers with a fixed body per id."""

    def __init__(self, bodies: dict[str, str]) -> None:
        """Store the bodies."""
        self._bodies = bodies

    def read(self, publication_id: str) -> str | None:
        """Return the cached body."""
        return self._bodies.get(publication_id)


class FakeEngine:
    """Engine that puts every document it is given in topic 1."""

    method_version = "fake-model"
    embedding_window = 512

    def __init__(self) -> None:
        """Track what the fit and the assign step were given."""
        self.fit_calls: list[list[str]] = []
        self.assign_calls: list[list[str]] = []

    def fit(
        self, document_ids: list[str], texts: list[str]
    ) -> tuple[tuple[WebTopicAssignment, ...], tuple[WebTopicSummary, ...]]:
        """Assign every document to topic 1."""
        self.fit_calls.append(list(document_ids))
        return (
            tuple(WebTopicAssignment(publication_id=pid, topic_id=1) for pid in document_ids),
            (WebTopicSummary(topic_id=1, keywords=("k",), n_fit_sample=len(document_ids)),),
        )

    def assign(self, document_ids: list[str], texts: list[str]) -> tuple[WebTopicAssignment, ...]:
        """Assign every document to topic 1."""
        self.assign_calls.append(list(document_ids))
        return tuple(WebTopicAssignment(publication_id=pid, topic_id=1) for pid in document_ids)

    def representatives(
        self, assignments: Any, *, per_topic: int = 2
    ) -> dict[int, tuple[str, ...]]:
        """Return no representatives, as an engine without vectors would."""
        return {}


class FakeRepo:
    """Repository that records the writes."""

    def __init__(self) -> None:
        """Start empty."""
        self.params: str = ""
        self.assignments: list[Any] = []
        self.topics: list[Any] = []
        self.status: str = ""

    def start_run(self, stage: str, params_json: str) -> str:
        """Record the run parameters."""
        self.params = params_json
        return "run-1"

    def freeze_boilerplate(self, payload: str) -> tuple[str, str]:
        """Accept the frozen phrase list and cite it by digest."""
        import hashlib

        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return f"data/boilerplate/{digest[:16]}.json", digest

    def finish_run(
        self, run_id: str, *, status: str, n_items: int, watermark: str | None, error: str | None
    ) -> None:
        """Record the run closing."""
        self.status = status

    def store_web_topics(self, rows: list[Any], *, run_id: str) -> int:
        """Record the topic rows."""
        self.topics.extend(rows)
        return len(rows)

    def replace_publication_topics(
        self, assignments: list[Any], *, method_version: str, labels: dict[int, str | None]
    ) -> int:
        """Record the assignments."""
        self.assignments.extend(assignments)
        return len(assignments)

    def store_web_topic_metrics(self, metrics: Any, *, run_id: str) -> None:
        """Accept the metrics row."""
        self.metrics = metrics

    def store_web_topic_outlet_metrics(self, rows: list[Any], *, run_id: str) -> int:
        """Accept the per-outlet rows."""
        return len(rows)

    def update_web_topic_labels(self, run_id: str, labels: dict[int, Any]) -> int:
        """Accept labels (none are produced without a labeller)."""
        return len(labels)

    def update_publication_topic_labels(self, method_version: str, labels: dict[int, Any]) -> int:
        """Accept assignment labels (none are produced without a labeller)."""
        return len(labels)

    def update_web_topic_label_validation(
        self, run_id: str, *, agreement: float | None, validator_model: str | None
    ) -> None:
        """Accept no validation (no second vendor is configured)."""


def _run(
    publications: list[WebPublication], *, engine: FakeEngine | None = None
) -> tuple[Any, FakeRepo, FakeEngine]:
    """Run one balanced fit over the fixture corpus."""
    repo = FakeRepo()
    engine = engine or FakeEngine()
    bodies = FakeBodies({item.publication_id: "body text" for item in publications})
    result = run_agenda(
        FakeReader(publications),
        bodies,
        engine,
        repo,
        start=MONDAY,
        end=MONDAY,
        fit_sample_kind="balanced",
        min_publications=1,
        min_topic_size=1,
    )
    return result, repo, engine


def test_a_duplicate_receives_its_canonical_documents_topic() -> None:
    """FR-A4.3: nothing leaves the model unclassified because it repeated another publication's text."""
    publications = [
        WebPublication("a", "imedi", MONDAY, "ქირა გაიზარდა", 10, None),
        WebPublication("b", "imedi", MONDAY, "ქირა გაიზარდა", 10, None),
        WebPublication("c", "gpb", MONDAY, "სხვა ამბავი", 10, None),
    ]
    result, repo, engine = _run(publications)
    assert {a.publication_id: a.topic_id for a in repo.assignments} == {"a": 1, "b": 1, "c": 1}
    assert result.n_modelled == 3, "every publication with a body is modelled"
    assert engine.fit_calls[0] == ["c", "a"], (
        "the fit saw one row per distinct text, ordered by outlet"
    )


def test_the_collapsed_count_is_reported_and_recorded() -> None:
    """FR-A4.3: the number is printed, and the run's parameters carry it for anyone re-reading the fit."""
    publications = [
        WebPublication("a", "imedi", MONDAY, "ქირა გაიზარდა", 10, None),
        WebPublication("b", "imedi", MONDAY, "ქირა გაიზარდა", 10, None),
        WebPublication("c", "gpb", MONDAY, "სხვა ამბავი", 10, None),
    ]
    result, repo, _ = _run(publications)
    assert result.n_duplicates_collapsed == 1
    params = json.loads(repo.params)
    assert params["n_within_outlet_duplicates"] == 1
    assert params["n_unique_documents"] == 2
    assert params["n_with_body"] == 3
    assert params["text_cleaning"] == "a5-v2"


def test_a_duplicate_of_an_outlier_is_an_outlier() -> None:
    """FR-A4.3: a duplicate carries its canonical document's *result*, outliers included."""

    class OutlierEngine(FakeEngine):
        def assign(
            self, document_ids: list[str], texts: list[str]
        ) -> tuple[WebTopicAssignment, ...]:
            """Leave the canonical document unclassified."""
            self.assign_calls.append(list(document_ids))
            return tuple(
                WebTopicAssignment(publication_id=pid, topic_id=-1) for pid in document_ids
            )

    publications = [
        WebPublication("a", "imedi", MONDAY, "ქირა გაიზარდა", 10, None),
        WebPublication("b", "imedi", MONDAY, "ქირა გაიზარდა", 10, None),
    ]
    result, repo, _ = _run(publications, engine=OutlierEngine())
    assert {a.publication_id: a.topic_id for a in repo.assignments} == {"a": -1, "b": -1}
    assert result.n_outliers == 2, "the duplicate is counted as unclassified, not quietly dropped"
