"""Web agenda tests (SPEC-022 §7, E1-E36).

Everything is synthetic: no model is loaded, no LLM is called, no network, and `data/gtaf.duckdb` is never
opened. The engine, the body cache and the repository are fakes, so a failing test names an arithmetic
mistake or a broken seam rather than a model's mood.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from gtaf.application.agenda import (
    BudgetExceededError,
    InsufficientPublicationsError,
    NotReportableError,
    agenda_shares,
    run_agenda,
)
from gtaf.domain.agenda import (
    COHERENCE_HEADLINES_PER_TOPIC,
    COHERENCE_SAMPLE_TOPICS,
    HEADLINES_PER_TOPIC,
    LARGEST_TOPIC_HEADLINES,
    MAX_LABEL_TERMS,
    MAX_OUTLIER_RATE,
    MIN_BODY_COVERAGE,
    MIN_LABEL_VALIDATION_SAMPLE,
    MIN_PUBLICATIONS,
    TITLE_LEAD_CHARS,
    UNCLASSIFIED_LABEL,
    AgendaRunInfo,
    OutletWeekCell,
    TopicDocument,
    WebPublication,
    WebTopicAssignment,
    WebTopicSummary,
    apply_size_floor,
    assignment_counts,
    balanced_cap,
    balanced_sample,
    body_coverage,
    build_topic_text,
    coherence_entries,
    duplicate_rate,
    fit_sample,
    inlier_total,
    is_reportable,
    is_topic,
    label_agreement,
    method_version,
    outlet_counts,
    outlet_week_cells,
    outlets_below_floor,
    outlier_rate,
    parse_topic_label,
    prevalence_cells,
    reportable_reason,
    representatives_from_vectors,
    topic_label_prompt,
    validate_fit_sample,
    validate_strategy,
    weekly_shares,
)
from gtaf.domain.framing import MIN_TOPIC_PUBLICATIONS, week_start

MONDAY = date(2026, 10, 5)


def publication(
    publication_id: str,
    *,
    source_id: str = "imedi",
    published_on: date = MONDAY,
    title: str = "title",
    body_chars: int = 100,
    body_hash: str | None = None,
) -> WebPublication:
    """Return one stored publication."""
    return WebPublication(
        publication_id=publication_id,
        source_id=source_id,
        published_on=published_on,
        title=title,
        body_chars=body_chars,
        body_hash=body_hash,
    )


def document(
    publication_id: str, *, source_id: str = "imedi", published_on: date = MONDAY
) -> TopicDocument:
    """Return one publication as the model sees it."""
    return TopicDocument(
        publication_id=publication_id,
        source_id=source_id,
        title=f"title {publication_id}",
        body="body text " * 10,
        published_on=published_on,
    )


class FakeReader:
    """Stand-in for the stored-publication reader."""

    def __init__(self, publications: list[WebPublication]) -> None:
        """Store the fixture corpus."""
        self._publications = publications

    def list_window_publications(self, *, start: date, end: date) -> tuple[WebPublication, ...]:
        """Return the publications inside the window, as the real reader does."""
        return tuple(stored for stored in self._publications if start <= stored.published_on <= end)


class FakeBodies:
    """Stand-in for the body cache."""

    def __init__(self, bodies: dict[str, str]) -> None:
        """Store the cached bodies."""
        self._bodies = bodies

    def read(self, publication_id: str) -> str | None:
        """Return the cached body, or None when it was never cached."""
        return self._bodies.get(publication_id)


class FakeEngine:
    """Engine that puts everything in one cluster, so the arithmetic is what is under test."""

    method_version = "fake-model"
    embedding_window = 512

    def __init__(
        self,
        *,
        outlier_ids: tuple[str, ...] = (),
        representative_ids: dict[int, tuple[str, ...]] | None = None,
    ) -> None:
        """Configure which publications come back unclassified and which are 'typical'."""
        self._outlier_ids = set(outlier_ids)
        self._representative_ids = representative_ids or {}
        self.fit_calls: list[list[str]] = []
        self.assign_calls: list[list[str]] = []

    def representatives(
        self, assignments: Any, *, per_topic: int = 2
    ) -> dict[int, tuple[str, ...]]:
        """Return the configured representative ids, as a fitted engine with vectors would."""
        return dict(self._representative_ids)

    def _assign(self, document_ids: list[str]) -> tuple[WebTopicAssignment, ...]:
        """Return one assignment per document: topic 1, or ``-1`` for a configured outlier."""
        return tuple(
            WebTopicAssignment(
                publication_id=document_id,
                topic_id=-1 if document_id in self._outlier_ids else 1,
            )
            for document_id in document_ids
        )

    def fit(
        self, document_ids: list[str], texts: list[str]
    ) -> tuple[tuple[WebTopicAssignment, ...], tuple[WebTopicSummary, ...]]:
        """Assign every document to topic 1 and report the cluster's size."""
        self.fit_calls.append(list(document_ids))
        assignments = self._assign(document_ids)
        summary = WebTopicSummary(
            topic_id=1,
            keywords=("k1", "k2"),
            n_fit_sample=sum(1 for a in assignments if a.topic_id >= 0),
        )
        return assignments, (summary,)

    def assign(self, document_ids: list[str], texts: list[str]) -> tuple[WebTopicAssignment, ...]:
        """Assign every document to topic 1, as a fitted model would."""
        self.assign_calls.append(list(document_ids))
        return self._assign(document_ids)


class FakeRepo:
    """Stand-in for the agenda repository, recording every write and the order it arrived in."""

    def __init__(self, *, info: AgendaRunInfo | None = None) -> None:
        """Configure the stored state the reader half answers with."""
        self.info = info
        self.runs: dict[str, AgendaRunInfo] = {}
        self.started: list[tuple[str, str]] = []
        self.finished: list[tuple[str, str, str | None]] = []
        self.topics: list[Any] = []
        self.assignments: list[Any] = []
        self.labels: dict[int, str | None] = {}
        self.topic_labels: dict[int, tuple[str | None, str | None]] = {}
        self.validation: tuple[str, float | None, str | None] | None = None
        self.metrics: Any = None
        self.outlet_rows: list[Any] = []
        self.events: list[str] = []
        self.boilerplate_payload: str = ""

    def start_run(self, stage: str, params_json: str) -> str:
        """Record the run opening."""
        self.started.append((stage, params_json))
        return "run-1"

    def freeze_boilerplate(self, payload: str) -> tuple[str, str]:
        """Accept the frozen phrase list and cite it by digest."""
        import hashlib

        self.boilerplate_payload = payload
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return f"data/boilerplate/{digest[:16]}.json", digest

    def finish_run(
        self, run_id: str, *, status: str, n_items: int, watermark: str | None, error: str | None
    ) -> None:
        """Record the run closing."""
        self.finished.append((run_id, status, error))

    def store_web_topics(self, rows: list[Any], *, run_id: str) -> int:
        """Record the topic rows."""
        self.events.append("topics")
        self.topics.extend(rows)
        return len(rows)

    def replace_publication_topics(
        self, assignments: list[Any], *, method_version: str, labels: dict[int, str | None]
    ) -> int:
        """Record the assignments."""
        self.events.append("assignments")
        self.assignments.extend(assignments)
        self.labels = dict(labels)
        return len(assignments)

    def store_web_topic_metrics(self, metrics: Any, *, run_id: str) -> None:
        """Record the run metrics."""
        self.events.append("metrics")
        self.metrics = metrics

    def store_web_topic_outlet_metrics(self, rows: list[Any], *, run_id: str) -> int:
        """Record the per-outlet rows."""
        self.events.append("outlets")
        self.outlet_rows.extend(rows)
        return len(rows)

    def update_web_topic_labels(
        self, run_id: str, labels: dict[int, tuple[str | None, str | None]]
    ) -> int:
        """Record the labels written after the fit was staged."""
        self.events.append("labels")
        self.topic_labels = dict(labels)
        self.labels = {topic_id: pair[0] for topic_id, pair in labels.items()}
        self.topics = [
            replace(row, label_ka=labels[row.topic_id][0], label_en=labels[row.topic_id][1])
            if row.topic_id in labels
            else row
            for row in self.topics
        ]
        return len(labels)

    def update_publication_topic_labels(
        self, method_version: str, labels: dict[int, str | None]
    ) -> int:
        """Record the assignment labels written after the fit was staged."""
        self.events.append("assignment_labels")
        return len(labels)

    def update_web_topic_label_validation(
        self, run_id: str, *, agreement: float | None, validator_model: str | None
    ) -> None:
        """Record the cross-vendor agreement."""
        self.events.append("validation")
        self.validation = (run_id, agreement, validator_model)

    def latest_agenda_run(self) -> AgendaRunInfo | None:
        """Return the stored run, when one was configured."""
        return self.info

    def agenda_run(self, run_id: str) -> AgendaRunInfo | None:
        """Return the named stored run, when the test configured one (D-061)."""
        return self.runs.get(run_id)

    def agenda_topic_labels(self, run_id: str) -> dict[int, str | None]:
        """Return a single label, so the printer has something to print."""
        return {1: "topic one"}

    def list_publication_topics(self) -> tuple[tuple[str, int], ...]:
        """Return the stored assignments."""
        return tuple(
            (assignment.publication_id, assignment.topic_id) for assignment in self.assignments
        )


class FakeLabeller:
    """Labeller whose price, budget and reply are fixed by the test.

    The reply format is the one §10 asks for (two ``KA:``/``EN:`` lines); a JSON blob would exercise
    nothing but the parser's refusal path.
    """

    def __init__(
        self,
        *,
        cost: float = 0.0,
        budget: float = 100.0,
        reply: str | None = "KA: თემა ერთი\nEN: topic one",
        model_name: str = "fake-labeller",
    ) -> None:
        """Set the per-call price, the remaining budget and the reply."""
        self.cost_per_call_usd = cost
        self.model_name = model_name
        self.reply = reply
        self._budget = budget
        self.asked: list[str] = []

    def remaining_budget_usd(self) -> float:
        """Return the remaining budget."""
        return self._budget

    def label(self, prompt: str) -> str | None:
        """Return the configured reply (None models a failed call)."""
        self.asked.append(prompt)
        return self.reply


def many_publications(count: int, *, source_id: str = "imedi") -> list[WebPublication]:
    """Return ``count`` distinct stored publications on one day.

    Each carries its own headline: a corpus of identical rows is one document under A4's duplicate collapsing
    (FR-A4.3), and a fixture that hides that would test the collapse instead of what the test is about.
    """
    return [
        publication(f"{source_id}-{i:03d}", source_id=source_id, title=f"{source_id} story {i:03d}")
        for i in range(count)
    ]


def bodies_for(publications: list[WebPublication], *, chars: int = 50) -> FakeBodies:
    """Return a body cache covering every publication."""
    return FakeBodies({stored.publication_id: "word " * chars for stored in publications})


# --- domain arithmetic -------------------------------------------------------------------------


def test_body_coverage_never_divides_by_zero() -> None:
    """An empty window has no coverage, not a NaN (E3)."""
    assert body_coverage(0, 0) == 0.0
    assert body_coverage(4, 3) == pytest.approx(0.75)


def test_reportability_boundaries_are_inclusive_on_the_permissive_side() -> None:
    """Exactly 0.75 coverage and exactly 0.50 outliers are reportable (§5, E5, E8)."""
    assert is_reportable(body_coverage_share=MIN_BODY_COVERAGE, outlier_share=MAX_OUTLIER_RATE)
    assert not is_reportable(body_coverage_share=0.7499, outlier_share=0.1)
    assert not is_reportable(body_coverage_share=1.0, outlier_share=0.5001)


def test_reportable_reason_names_every_failed_gate() -> None:
    """A refusal must say which gate failed, or the reader cannot fix it (FR-14)."""
    assert reportable_reason(body_coverage_share=1.0, outlier_share=0.0) is None
    both = reportable_reason(body_coverage_share=0.5, outlier_share=0.9)
    assert both is not None
    assert "body coverage" in both
    assert "outlier rate" in both


def test_title_lead_truncates_only_when_the_body_exceeds_the_cap() -> None:
    """The boundary is ``len(body) > cap``: an off-by-one would lower the reported truncation (E17)."""
    exact = build_topic_text("t", "x" * TITLE_LEAD_CHARS)
    over = build_topic_text("t", "x" * (TITLE_LEAD_CHARS + 1))
    assert exact.truncated is False
    assert over.truncated is True
    assert exactly_one_body_line(exact.text) == exactly_one_body_line(over.text)


def exactly_one_body_line(text: str) -> int:
    """Return the number of non-title lines, to show truncation cuts the body, not the title."""
    return len(text.split("\n\n"))


def test_title_only_keeps_the_headline_alone() -> None:
    """The control strategy hands the model the title and nothing else (§4.3 S3)."""
    rendered = build_topic_text("  headline  ", "body text", strategy="title_only")
    assert rendered.text == "headline"
    assert rendered.truncated is False


def test_unknown_strategy_is_rejected() -> None:
    """A strategy name that is not in §4.3 is a programming error, not a default."""
    with pytest.raises(ValueError):
        build_topic_text("t", "b", strategy="title_and_everything")
    with pytest.raises(ValueError):
        validate_strategy("nope")


def test_fit_sample_names_are_closed() -> None:
    """``FIT_SAMPLE`` is one of two values; a third cannot silently fall through to pooled."""
    assert validate_fit_sample("pooled") == "pooled"
    with pytest.raises(ValueError):
        validate_fit_sample("stratified")


def test_method_version_distinguishes_strategies() -> None:
    """Two strategies must not share a version string (D-009)."""
    left = method_version("fake-model", "title_lead")
    right = method_version("fake-model", "chunk_mean")
    assert left != right
    assert left.startswith("webtopic-")


def test_size_floor_demotes_rather_than_deletes() -> None:
    """A 14-publication cluster's members become outliers, so the outlier rate pays for them (E14-E16, A4)."""
    summaries = (
        WebTopicSummary(topic_id=1, keywords=("a",), n_fit_sample=15),
        WebTopicSummary(topic_id=2, keywords=("b",), n_fit_sample=14),
    )
    assignments = tuple(
        WebTopicAssignment(publication_id=f"a{i}", topic_id=1) for i in range(15)
    ) + tuple(WebTopicAssignment(publication_id=f"b{i}", topic_id=2) for i in range(14))
    kept, rewritten = apply_size_floor(summaries, assignments)
    assert [summary.topic_id for summary in kept] == [1]
    assert sum(1 for a in rewritten if a.publication_id.startswith("b") and a.topic_id == -1) == 14
    assert inlier_total(rewritten) == 15


def test_size_floor_counts_publications_not_fit_sample_members() -> None:
    """A cluster of 19 sampled documents that keeps 11 publications is below the floor (A4, §5).

    A `balanced` fit clusters a sample and then assigns the whole corpus, so a cluster can be large where it
    was found and small where it is reported. The floor is about the topic a reader sees: storing
    ``n_publications = 11`` beside a rule that says 11 is not a topic is the contradiction this covers.
    The pilot refit of 2026-11-01..30 produced four such topics (11, 12, 13 and 14 publications), which is
    how the fit-sample reading was caught.
    """
    summaries = (
        WebTopicSummary(topic_id=1, keywords=("a",), n_fit_sample=19),
        WebTopicSummary(topic_id=2, keywords=("b",), n_fit_sample=22),
    )
    assignments = tuple(
        WebTopicAssignment(publication_id=f"t1-{i}", topic_id=1) for i in range(11)
    ) + tuple(WebTopicAssignment(publication_id=f"t2-{i}", topic_id=2) for i in range(15))
    kept, rewritten = apply_size_floor(summaries, assignments)
    assert [summary.topic_id for summary in kept] == [2]
    assert sum(1 for a in rewritten if a.topic_id == -1) == 11
    assert inlier_total(rewritten) == 15


def test_is_topic_uses_the_floor_inclusively() -> None:
    """A cluster of exactly the floor is a topic (§5, A4 raised the floor's job, not its arithmetic)."""
    assert is_topic(15)
    assert not is_topic(14)


def test_balanced_cap_is_capped_at_two_thousand_per_outlet() -> None:
    """A4: the cap is min(2,000, largest outlet), so a small outlet still contributes everything (FR-A4.4)."""
    assert balanced_cap({"a": 100, "b": 10, "c": 7}) == 100
    assert balanced_cap({"a": 9_999, "b": 3_000}) == 2_000
    assert balanced_cap({"a": 5_000}) == 2_000
    assert balanced_cap({"a": 1, "b": 1}) == 1
    assert balanced_cap({}) == 0


def test_a_small_outlet_contributes_all_its_documents_to_a_balanced_fit() -> None:
    """A4: no outlet is thinned when it is below the ceiling, and none exceeds it (§22.2, FR-A4.4)."""
    documents = [
        *[document(f"big-{i}", source_id="big") for i in range(2_500)],
        *[document(f"small-{i}", source_id="small") for i in range(7)],
    ]
    sample = fit_sample(documents, fit_sample_kind="balanced")
    per_outlet: dict[str, int] = {}
    for document_i in sample:
        per_outlet[document_i.source_id] = per_outlet.get(document_i.source_id, 0) + 1
    assert per_outlet == {"big": 2_000, "small": 7}


def test_balanced_sample_takes_each_outlets_most_recent() -> None:
    """Taking each outlet's *first* N would flatter the sample (FR-11)."""
    documents = [
        document("a-old", source_id="a", published_on=date(2026, 10, 1)),
        document("a-new", source_id="a", published_on=date(2026, 10, 9)),
        document("b-new", source_id="b", published_on=date(2026, 10, 8)),
    ]
    sample = balanced_sample(documents, cap=1)
    assert [d.publication_id for d in sample] == ["a-new", "b-new"]
    assert balanced_sample(documents, cap=0) == ()


def test_pooled_fit_sample_keeps_every_document_in_a_fixed_order() -> None:
    """The pooled sample differs from balanced only in what the fit sees, never in ordering luck."""
    documents = [document("b", source_id="b"), document("a", source_id="a")]
    sample = fit_sample(documents, fit_sample_kind="pooled")
    assert [d.publication_id for d in sample] == ["a", "b"]


def test_weekly_shares_use_the_outlet_week_stored_count_and_keep_the_remainder() -> None:
    """Shares of an outlet-week add to 1, and the unclassified remainder is a row (E20-E22, E36)."""
    week = week_start(date(2026, 10, 8))
    cells = (
        OutletWeekCell(source_id="a", week=week, n_stored=10, topic_counts={1: 6, 2: 3}),
        OutletWeekCell(source_id="b", week=week, n_stored=0, topic_counts={}),
    )
    rows = weekly_shares(cells, {1: "one"})
    outlet_a = [row for row in rows if row.source_id == "a"]
    assert outlet_a[-1].label == UNCLASSIFIED_LABEL
    assert outlet_a[-1].unclassified == 1
    assert sum(row.share for row in outlet_a) == pytest.approx(1.0)
    assert outlet_a[1].label == "topic 2", "an unlabelled topic prints its id, never a guess"
    outlet_b = [row for row in rows if row.source_id == "b"]
    assert len(outlet_b) == 1 and outlet_b[0].denominator == 0


def test_outlet_week_cells_denominator_is_the_stored_count_not_the_modelled_one() -> None:
    """Dividing by the modelled count would inflate every share by the coverage gap (G-7)."""
    stored = [publication("p1"), publication("p2"), publication("p3")]
    cells = outlet_week_cells((WebTopicAssignment(publication_id="p1", topic_id=5),), stored)
    assert [(cell.source_id, cell.n_stored, dict(cell.topic_counts)) for cell in cells] == [
        ("imedi", 3, {5: 1})
    ]
    rows = weekly_shares(cells, {})
    assert rows[-1].label == UNCLASSIFIED_LABEL
    assert rows[-1].n == 2, "the two unmodelled publications stay in the denominator"
    assert sum(row.share for row in rows) == pytest.approx(1.0)


def test_outlet_counts_keep_stored_with_body_and_modelled_ordered() -> None:
    """Every outlet's row satisfies ``n_stored >= n_with_body >= n_modelled`` (E11-E13)."""
    stored = [publication("p1"), publication("p2"), publication("p3", source_id="tvpirveli")]
    documents = [document("p1"), document("p2")]
    assignments = (
        WebTopicAssignment(publication_id="p1", topic_id=1),
        WebTopicAssignment(publication_id="p2", topic_id=-1),
    )
    rows = outlet_counts(stored, documents, assignments)
    assert [row.source_id for row in rows] == ["imedi", "tvpirveli"]
    imedi = rows[0]
    assert (imedi.n_stored, imedi.n_with_body, imedi.n_modelled, imedi.n_outliers) == (2, 2, 2, 1)
    assert imedi.outlier_rate == pytest.approx(0.5)
    assert rows[1].n_modelled == 0 and rows[1].outlier_rate == 0.0


# --- domain figures: rates, prevalence ------------------------------------------------------


def test_outlier_rate_survives_a_repeating_decimal() -> None:
    """331 of 1205 = 27.469…%: a hand-worked figure, so a rounding bug cannot hide (§12 math gate)."""
    assert outlier_rate(1205, 331) == pytest.approx(0.2747, abs=1e-4)
    assert outlier_rate(1205, 331) == pytest.approx(331 / 1205)
    assert outlier_rate(0, 0) == 0.0
    assert outlier_rate(4, 1) == pytest.approx(0.25)


def test_duplication_is_counted_across_outlets_and_never_merged() -> None:
    """FR-10: a wire story under two outlets is a warning beside the figures, not a deletion."""
    stored = [
        publication("a1", source_id="imedi", body_hash="same"),
        publication("b1", source_id="tvpirveli", body_hash="same"),
        publication("a2", source_id="imedi", body_hash="unique"),
        publication("a3", source_id="imedi", body_hash=None),
    ]
    assert duplicate_rate(stored) == pytest.approx(0.5)
    assert duplicate_rate([]) == 0.0


def test_a_hash_seen_twice_in_one_outlet_is_not_cross_outlet_duplication() -> None:
    """Repeating your own story is not another outlet's copy (FR-10)."""
    stored = [publication("a1", body_hash="same"), publication("a2", body_hash="same")]
    assert duplicate_rate(stored) == 0.0


@pytest.mark.parametrize(("n", "clears"), [(29, False), (30, True), (31, True)])
def test_prevalence_cell_is_compared_to_spec_014s_imported_floor(n: int, clears: bool) -> None:
    """E30-E32: the floor is imported, never re-declared here, and the comparison is inclusive."""
    documents = [document(f"p{i:02d}") for i in range(n)]
    assignments = tuple(
        WebTopicAssignment(publication_id=d.publication_id, topic_id=5) for d in documents
    )
    cells = prevalence_cells(assignments, documents)
    assert [(cell.topic_id, cell.source_id, cell.week, cell.n) for cell in cells] == [
        (5, "imedi", week_start(MONDAY), n)
    ]
    assert cells[0].clears_floor is clears
    assert MIN_TOPIC_PUBLICATIONS == 30, "SPEC-014's floor is what the comparison uses"


def test_prevalence_cells_skip_outliers_and_unknown_publications() -> None:
    """An outlier is not a (topic, outlet, week) count, and an unknown id cannot be placed."""
    documents = [document("p1"), document("p2")]
    assignments = (
        WebTopicAssignment(publication_id="p1", topic_id=-1),
        WebTopicAssignment(publication_id="p2", topic_id=3),
        WebTopicAssignment(publication_id="ghost", topic_id=3),
    )
    cells = prevalence_cells(assignments, documents)
    assert [(cell.topic_id, cell.n) for cell in cells] == [(3, 1)]


def test_outlets_below_the_floor_are_named_not_omitted() -> None:
    """§8: an outlet whose whole window is under 30 is a coverage fact, printed with its reason."""
    assert outlets_below_floor({"imedi": 1029, "gpb": 25, "formula": 30}) == ("gpb",)


def test_outlet_counts_reaches_floor_is_inclusive_at_thirty() -> None:
    """§8 reachability: 29 with-body publications cannot fill one week, 30 can."""
    stored = many_publications(MIN_TOPIC_PUBLICATIONS)
    documents = [document(item.publication_id) for item in stored]
    assert outlet_counts(stored, documents[:-1], [])[0].reaches_floor is False
    assert outlet_counts(stored, documents, [])[0].reaches_floor is True


# --- labels: prompt, parser, agreement, coherence sample ------------------------------------


def test_label_prompt_quotes_the_caps_it_promises() -> None:
    """The prompt itself must honour MAX_LABEL_TERMS and HEADLINES_PER_TOPIC (§10)."""
    prompt = topic_label_prompt(
        [f"k{i}" for i in range(MAX_LABEL_TERMS + 5)],
        [f"h{i}" for i in range(HEADLINES_PER_TOPIC + 2)],
    )
    assert f"k{MAX_LABEL_TERMS - 1}" in prompt
    assert f"k{MAX_LABEL_TERMS}:" not in prompt
    assert f"- h{HEADLINES_PER_TOPIC - 1}" in prompt
    assert f"- h{HEADLINES_PER_TOPIC}\n" not in prompt


def test_unparsable_label_stays_null() -> None:
    """E24: a reply that is not the fixed two-line format yields no label, not a keyword guess."""
    assert parse_topic_label(None) == (None, None)
    assert parse_topic_label("I cannot help with that.") == (None, None)
    assert parse_topic_label("") == (None, None)


def test_a_half_parsed_label_does_not_invent_the_other_half() -> None:
    """Only ``KA:`` came back, so English stays NULL rather than a translation guess (FR-16)."""
    assert parse_topic_label("ka: თემა\n\n") == ("თემა", None)
    assert parse_topic_label("EN: topic") == (None, "topic")
    assert parse_topic_label("KA: თემა\nEN: topic") == ("თემა", "topic")


def test_a_json_reply_is_read_as_a_label() -> None:
    """Gemini answers the two-line prompt with a JSON blob; that is a label, not an empty reply.

    Measured 2026-12-11: six of six Gemini replies were ``{"label_ka": …}``, so the two-line parser
    read every one as no label and the cross-vendor figure would have been a false 0 % (D-060).
    """
    assert parse_topic_label('{"label_ka": "თემა", "label_en": "topic"}') == ("თემა", "topic")
    assert parse_topic_label('```json\n{"label_ka": "თემა"}\n```') == ("თემა", None)
    assert parse_topic_label('Here you go:\n{"label_ka": "თემა", "label_en": "topic"}\n') == (
        "თემა",
        "topic",
    )


def test_the_two_line_reply_keeps_priority_over_json() -> None:
    """``KA:``/``EN:`` is the format the prompt asks for; a JSON blob beside it does not override it."""
    reply = 'KA: პირველი\nEN: first\n{"label_ka": "მეორე", "label_en": "second"}'
    assert parse_topic_label(reply) == ("პირველი", "first")


def test_a_json_reply_without_a_georgian_string_label_stays_null() -> None:
    """A number, a blank string or an English-only blob is not a label; nothing is invented."""
    assert parse_topic_label('{"label_en": "topic"}') == (None, None)
    assert parse_topic_label('{"label_ka": "   "}') == (None, None)
    assert parse_topic_label('{"label_ka": 5}') == (None, None)
    assert parse_topic_label('{"label_ka": ["a"]}') == (None, None)
    assert parse_topic_label('["label_ka"]') == (None, None)


def test_validation_sample_floor_is_ten_topics() -> None:
    """E26-E27: nine re-labelled topics record nothing; ten record an agreement."""
    primary = {topic: f"label{topic}" for topic in range(MIN_LABEL_VALIDATION_SAMPLE + 1)}
    validator = {topic: f"label{topic}" for topic in range(MIN_LABEL_VALIDATION_SAMPLE + 1)}
    nine = tuple(range(MIN_LABEL_VALIDATION_SAMPLE - 1))
    assert label_agreement(primary, validator, sampled=nine) is None
    ten = tuple(range(MIN_LABEL_VALIDATION_SAMPLE))
    assert label_agreement(primary, validator, sampled=ten) == pytest.approx(1.0)


def test_agreement_normalises_case_and_whitespace_and_counts_disagreement() -> None:
    """'Topic  One' and 'topic one' are the same label; a different one is a disagreement (§10)."""
    sampled = tuple(range(MIN_LABEL_VALIDATION_SAMPLE))
    primary = {topic: "Topic  One" for topic in sampled}
    validator = {topic: (" topic one " if topic % 2 else "something else") for topic in sampled}
    assert label_agreement(primary, validator, sampled=sampled) == pytest.approx(0.5)


def test_agreement_is_none_when_a_sampled_topic_lacks_a_validator_label() -> None:
    """A missing reply cannot be counted as agreement: the comparison set shrinks below ten."""
    sampled = tuple(range(MIN_LABEL_VALIDATION_SAMPLE))
    primary = {topic: "same" for topic in sampled}
    validator = {topic: "same" for topic in sampled[:-1]}
    assert label_agreement(primary, validator, sampled=sampled) is None


def test_coherence_sample_shows_two_representative_and_five_random_headlines() -> None:
    """A4: two typical documents and five random headlines per topic, plus the outlet mix (FR-A4.6)."""
    documents = [
        document(f"p{topic}-{i}", published_on=date(2026, 10, 1 + i))
        for topic, count in ((1, 4), (2, 9))
        for i in range(count)
    ]
    summaries = (
        WebTopicSummary(topic_id=1, keywords=("a",), n_fit_sample=2),
        WebTopicSummary(topic_id=2, keywords=("b",), n_fit_sample=5),
    )
    assignments = tuple(
        WebTopicAssignment(publication_id=d.publication_id, topic_id=int(d.publication_id[1]))
        for d in documents
    )
    entries = coherence_entries(
        summaries,
        assignments,
        documents,
        {1: "one", 2: None},
        representatives={2: ("p2-8", "p2-7")},
    )
    assert [entry.topic_id for entry in entries] == [2, 1], "largest topic first"
    assert entries[0].n_assignments == 9, "the window's assignments, counted from the corpus"
    assert entries[0].n_fit_sample == 5, "and the sampled size the engine reported, beside it"
    assert entries[1].label == "one"
    assert entries[0].label is None
    assert entries[0].headline_cap == COHERENCE_HEADLINES_PER_TOPIC == 7
    assert [headline.title for headline in entries[0].headlines[:2]] == [
        "title p2-8",
        "title p2-7",
    ], "the engine's representative documents come first"
    assert [headline.kind for headline in entries[0].headlines[:2]] == [
        "representative",
        "representative",
    ]
    assert len(entries[0].headlines) == 7, "two representative + five random, not nine"
    assert [headline.kind for headline in entries[0].headlines[2:]] == ["random"] * 5
    assert entries[0].outlet_mix == (("imedi", 9),), "the topic's whole membership, by outlet"
    assert len(entries[1].headlines) == 4, "a topic of four shows four"
    assert all(headline.kind == "random" for headline in entries[1].headlines)
    assert entries[1].headline_cap == COHERENCE_HEADLINES_PER_TOPIC
    sampled = entries[0].headlines[2]
    assert sampled.source_id == "imedi", "the sample must name the outlet (§10)"
    assert sampled.published_on.year == 2026, "and date the headline"
    assert len(coherence_entries(summaries, assignments, documents, {}, limit=1)) == 1
    assert COHERENCE_SAMPLE_TOPICS == 20


def test_coherence_sample_ranks_and_sizes_by_the_corpus_not_by_the_fit_sample() -> None:
    """A1: the G3 reader must see the window's topic, not the fraction of it the clustering saw.

    The two counts describe the same topic and can differ by an order of magnitude under `balanced`,
    which is exactly how a 4,263-publication topic was printed as 909.
    """
    documents = [document(f"big-{i}", published_on=date(2026, 10, 1 + i)) for i in range(9)] + [
        document(f"small-{i}", published_on=date(2026, 10, 1 + i)) for i in range(3)
    ]
    summaries = (
        WebTopicSummary(topic_id=1, keywords=("big",), n_fit_sample=2),
        WebTopicSummary(topic_id=2, keywords=("small",), n_fit_sample=3),
    )
    assignments = tuple(
        WebTopicAssignment(
            publication_id=d.publication_id, topic_id=1 if d.publication_id.startswith("big") else 2
        )
        for d in documents
    )
    entries = coherence_entries(summaries, assignments, documents, {})
    assert [entry.topic_id for entry in entries] == [1, 2], "ranked by the corpus, largest first"
    assert (entries[0].n_assignments, entries[0].n_fit_sample) == (9, 2)
    assert (entries[1].n_assignments, entries[1].n_fit_sample) == (3, 3)


def test_every_topic_is_capped_at_seven_headlines_after_a4() -> None:
    """A4 replaced A1's ten-headline rule for the largest topic: 2 + 5 for every topic (FR-A4.6)."""
    documents = [document(f"p{i}") for i in range(12)] + [document(f"q{i}") for i in range(5)]
    summaries = (
        WebTopicSummary(topic_id=1, keywords=("a",), n_fit_sample=12),
        WebTopicSummary(topic_id=2, keywords=("b",), n_fit_sample=5),
    )
    assignments = tuple(
        WebTopicAssignment(
            publication_id=d.publication_id, topic_id=1 if d.publication_id[0] == "p" else 2
        )
        for d in documents
    )
    entries = coherence_entries(
        summaries, assignments, documents, {}, representatives={1: ("p0", "p1")}
    )
    assert LARGEST_TOPIC_HEADLINES == 10, "A1's constant survives for a run rebuilt under A1's rule"
    assert entries[0].headline_cap == COHERENCE_HEADLINES_PER_TOPIC == 7
    assert len(entries[0].headlines) == COHERENCE_HEADLINES_PER_TOPIC, "seven, not twelve"
    assert [headline.kind for headline in entries[0].headlines[:2]] == ["representative"] * 2
    assert entries[1].headline_cap == COHERENCE_HEADLINES_PER_TOPIC
    assert len(entries[1].headlines) == 5, (
        "no representatives passed: five random, never an invented pair"
    )
    assert all(headline.kind == "random" for headline in entries[1].headlines)


def test_assignment_counts_exclude_outliers() -> None:
    """E10/E35: the corpus size of a topic is its assignments, and -1 is nobody's topic."""
    assignments = (
        WebTopicAssignment(publication_id="p1", topic_id=4),
        WebTopicAssignment(publication_id="p2", topic_id=4),
        WebTopicAssignment(publication_id="p3", topic_id=-1),
        WebTopicAssignment(publication_id="p4", topic_id=7),
    )
    assert assignment_counts(assignments) == {4: 2, 7: 1}
    assert sum(assignment_counts(assignments).values()) == inlier_total(assignments)


def test_coherence_sample_never_pads_a_short_run() -> None:
    """E28: fewer topics than the sample size means a shorter file, never an invented topic."""
    documents = [document("p1"), document("p2")]
    summaries = (WebTopicSummary(topic_id=1, keywords=("a",), n_fit_sample=2),)
    assignments = (
        WebTopicAssignment(publication_id="p1", topic_id=1),
        WebTopicAssignment(publication_id="p2", topic_id=-1),
    )
    entries = coherence_entries(summaries, assignments, documents, {})
    assert len(entries) == 1
    assert (entries[0].n_assignments, entries[0].n_fit_sample) == (1, 2)
    assert [h.title for h in entries[0].headlines] == ["title p1"], "no outlier headline"


# --- run_agenda --------------------------------------------------------------------------------


def test_fit_is_refused_below_the_publication_floor_and_writes_no_run() -> None:
    """A refused fit must not appear as a model: no run row, no topics, no assignments (FR-7)."""
    stored = many_publications(5)
    repo = FakeRepo()
    with pytest.raises(InsufficientPublicationsError):
        run_agenda(
            FakeReader(stored),
            bodies_for(stored),
            FakeEngine(),
            repo,
            start=MONDAY,
            end=MONDAY,
            min_publications=MIN_PUBLICATIONS,
        )
    assert repo.started == []
    assert repo.topics == [] and repo.assignments == []


def test_budget_is_refused_before_the_run_is_opened() -> None:
    """The ceiling is priced before the first call, so no run row records a spend that was refused."""
    stored = many_publications(6)
    repo = FakeRepo()
    labeller = FakeLabeller(cost=1.0, budget=0.5)
    with pytest.raises(BudgetExceededError):
        run_agenda(
            FakeReader(stored),
            bodies_for(stored),
            FakeEngine(),
            repo,
            start=MONDAY,
            end=MONDAY,
            labeller=labeller,
            min_publications=3,
        )
    assert repo.started == []
    assert labeller.asked == []


def test_a_complete_run_stores_topics_assignments_and_metrics() -> None:
    """The happy path records every seam, with the method version carrying the strategy (D-009)."""
    stored = many_publications(6)
    repo = FakeRepo()
    engine = FakeEngine()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        engine,
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=6,
    )
    assert result.reportable is True
    assert result.body_coverage == pytest.approx(1.0)
    assert result.n_topics == 1
    assert result.method_version == "webtopic-fake-model-title_lead-1"
    assert [row.method_version for row in repo.topics] == [result.method_version]
    assert len(repo.assignments) == 6
    assert repo.metrics is not None and repo.metrics.reportable is True
    assert [(run_id, status) for run_id, status, _ in repo.finished] == [("run-1", "ok")]
    assert all(row.label_ka is None for row in repo.topics), "no labeller means NULL labels (FR-16)"


def test_a_fit_records_the_embedding_triple_so_a_rebuild_can_find_its_vectors() -> None:
    """A3/A4: the run names the model and windowing rule it embedded with — a rebuild reads nothing else."""
    stored = many_publications(6)
    repo = FakeRepo()
    run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=6,
        model_id="sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
        chunker_version=5,
    )
    params = json.loads(repo.started[-1][1])
    assert params["model_id"] == "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
    assert params["chunker_version"] == 5


def test_a_stored_run_exits_zero_when_its_sample_cannot_be_written(tmp_path, capsys) -> None:
    """A5.7: a completed fit must not look failed because the markdown write was refused.

    The pilot's own run hit this: the fit stored 122 topics and the doc write raised `PermissionError`,
    and the command exited 1. The run id must be printed before the write, so the evidence of success
    is on screen even when the writer fails.
    """
    from gtaf.cli import _finish_agenda

    stored = many_publications(6)
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=6,
    )
    out = tmp_path / "WEB-TOPIC-COHERENCE.md"
    out.mkdir()  # a directory where a file is expected: the replace step must fail

    code = _finish_agenda(result, out=out)

    captured = capsys.readouterr()
    assert code == 0, "a stored run is a success, whatever the writer did"
    assert f"run {result.run_id}" in captured.out, "the run id is printed before the write"
    assert "was not written" in captured.err
    assert result.n_topics == 1
    assert [(run_id, status) for run_id, status, _ in repo.finished] == [("run-1", "ok")]


def test_balanced_fit_runs_on_the_sample_and_assigns_the_whole_corpus() -> None:
    """Only the *fit* differs between samples; every publication is still assigned (§4.3 step 5)."""
    stored = many_publications(4, source_id="imedi") + many_publications(2, source_id="tvpirveli")
    repo = FakeRepo()
    engine = FakeEngine()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        engine,
        repo,
        start=MONDAY,
        end=MONDAY,
        fit_sample_kind="balanced",
        min_publications=3,
        min_topic_size=6,
    )
    assert result.fit_sample == "balanced"
    assert result.n_fit_sample == 6, "A4's cap is above these outlets, so every document is fitted"
    assert len(engine.fit_calls[0]) == 6
    assert len(engine.assign_calls[0]) == 6


def test_balanced_fit_stores_the_window_size_with_the_sample_size_beside_it() -> None:
    """E10/E35 under `balanced`: a topic's stored size is its assignments, not what was clustered.

    The pilot run stored the sample instead, so a topic holding 4,263 publications in the window was
    printed as 909. Both numbers are kept, because they answer different questions.
    """
    stored = many_publications(9, source_id="imedi") + many_publications(3, source_id="tvpirveli")
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        fit_sample_kind="balanced",
        min_publications=3,
        min_topic_size=1,
    )
    assert result.n_fit_sample == 12, "A4's cap is above both outlets, so every document is fitted"
    assert [row.n_publications for row in repo.topics] == [12], "every assignment in the window"
    assert [row.n_fit_sample for row in repo.topics] == [12], "and the sample the fit saw"
    assert sum(row.n_publications for row in repo.topics) == result.n_modelled - result.n_outliers


def test_an_assignment_to_a_topic_without_a_summary_is_demoted_not_stored() -> None:
    """A topic the engine never summarised cannot reach ``web_topics``; its members are outliers."""

    class StrayTopicEngine(FakeEngine):
        def assign(self, document_ids: list[str], texts: list[str]) -> Any:
            """Put the last publication in a topic the fit never reported."""
            self.assign_calls.append(list(document_ids))
            return tuple(
                WebTopicAssignment(
                    publication_id=document_id,
                    topic_id=99 if index == len(document_ids) - 1 else 1,
                )
                for index, document_id in enumerate(document_ids)
            )

    stored = many_publications(6)
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        StrayTopicEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        fit_sample_kind="balanced",
        min_publications=3,
        min_topic_size=1,
    )
    assert [row.topic_id for row in repo.topics] == [1], "topic 99 has no summary and no row"
    assert sum(row.n_publications for row in repo.topics) == result.n_modelled - result.n_outliers
    assert result.n_outliers == 1, "the stray member is counted as unclassified, not hidden (E35)"


def test_a_failed_label_call_leaves_the_fit_stored_and_the_run_failed() -> None:
    """A3: the expensive half of a fit survives a label failure — two pilot fits were lost to this."""
    stored = many_publications(6)
    repo = FakeRepo()

    class ExplodingLabeller(FakeLabeller):
        def label(self, prompt: str) -> str:
            """Fail the way an exhausted free tier fails."""
            self.asked.append(prompt)
            raise RuntimeError("quota exhausted")

    with pytest.raises(RuntimeError, match="quota exhausted"):
        run_agenda(
            FakeReader(stored),
            bodies_for(stored),
            FakeEngine(),
            repo,
            start=MONDAY,
            end=MONDAY,
            labeller=ExplodingLabeller(),
            min_publications=3,
            min_topic_size=1,
        )

    assert [row.label_ka for row in repo.topics] == [None], "the topic is stored unlabelled (FR-16)"
    assert len(repo.assignments) == 6, "every assignment is stored before the labels are asked for"
    assert repo.metrics is not None, "the run's own figures are stored too"
    assert repo.outlet_rows, "the per-outlet rows as well"
    assert [status for _, status, _ in repo.finished] == ["failed"]


def test_the_fit_is_staged_before_the_first_label_call() -> None:
    """A3: topics, assignments and metrics are durable before any provider call is made."""
    stored = many_publications(6)
    repo = FakeRepo()
    labeller = FakeLabeller()
    validator = FakeLabeller(model_name="fake-validator")
    run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        labeller=labeller,
        validator=validator,
        min_publications=3,
        min_topic_size=1,
    )

    assert repo.events == [
        "topics",
        "assignments",
        "metrics",
        "outlets",
        "labels",
        "assignment_labels",
        "validation",
    ], "everything derived from the clustering is written before the labels arrive"
    assert repo.topic_labels == {1: ("თემა ერთი", "topic one")}, "the stored labels are the run's"
    assert repo.labels == {1: "თემა ერთი"}, "and the assignment table carries them too"
    assert repo.validation is not None and repo.validation[2] == "fake-validator"
    assert repo.validation[1] is None, "one topic is below the ten-topic sample floor (E27)"


def test_a_publication_without_a_body_is_counted_and_left_without_a_topic() -> None:
    """No title stands in for a missing body; the coverage gate tells the reader (§4.4, FR-5)."""
    stored = many_publications(4)
    bodies = FakeBodies({"imedi-000": "text", "imedi-001": "text"})
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies,
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=2,
        min_topic_size=2,
    )
    assert result.n_missing_bodies == 2
    assert result.body_coverage == pytest.approx(0.5)
    assert result.reportable is False
    assert result.not_reportable_reason is not None
    assert {assignment.publication_id for assignment in repo.assignments} == {
        "imedi-000",
        "imedi-001",
    }


def test_an_engine_failure_marks_the_run_failed_and_propagates() -> None:
    """A crashed fit is recorded as failed, not left open, and the exception is not swallowed."""

    class BrokenEngine(FakeEngine):
        def fit(self, document_ids: list[str], texts: list[str]) -> Any:
            raise RuntimeError("model exploded")

    stored = many_publications(4)
    repo = FakeRepo()
    with pytest.raises(RuntimeError, match="model exploded"):
        run_agenda(
            FakeReader(stored),
            bodies_for(stored),
            BrokenEngine(),
            repo,
            start=MONDAY,
            end=MONDAY,
            min_publications=3,
        )
    assert repo.finished and repo.finished[0][1] == "failed"
    assert repo.topics == []


@pytest.mark.parametrize("n", [MIN_PUBLICATIONS, MIN_PUBLICATIONS + 1])
def test_fit_proceeds_on_and_above_the_publication_floor(n: int) -> None:
    """E2-E3: 200 with-body publications are enough and 201 too; the floor is inclusive (FR-7)."""
    stored = many_publications(n)
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored), bodies_for(stored), FakeEngine(), repo, start=MONDAY, end=MONDAY
    )
    assert result.n_with_body == n
    assert result.n_missing_bodies == 0
    assert [status for _, status, _ in repo.finished] == ["ok"]


@pytest.mark.parametrize(
    ("n_stored", "n_with_body", "reportable"),
    [(1000, 749, False), (1000, 750, True), (1000, 751, True)],
)
def test_body_coverage_of_exactly_three_quarters_is_reportable(
    n_stored: int, n_with_body: int, reportable: bool
) -> None:
    """E4-E6: the gate is *below* 75 %, so 0.750 passes and 0.749 does not (FR-8)."""
    stored = many_publications(n_stored)
    bodies = FakeBodies({f"imedi-{i:03d}": "text" for i in range(n_with_body)})
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored), bodies, FakeEngine(), repo, start=MONDAY, end=MONDAY, min_topic_size=1
    )
    assert result.body_coverage == pytest.approx(n_with_body / n_stored)
    assert result.reportable is reportable
    assert (result.not_reportable_reason is None) is reportable
    assert repo.metrics is not None and repo.metrics.reportable is reportable


def test_outliers_are_counted_but_never_join_a_topic_size() -> None:
    """E10/E35: sum(n_publications) is the inlier total, and the outliers stay in the metrics."""
    stored = many_publications(6)
    engine = FakeEngine(outlier_ids=("imedi-000", "imedi-001"))
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        engine,
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=1,
    )
    assert [row.n_publications for row in repo.topics] == [4]
    assert sum(row.n_publications for row in repo.topics) == result.n_modelled - result.n_outliers
    assert result.n_outliers == 2 and result.outlier_rate == pytest.approx(2 / 6)
    assert repo.metrics is not None and repo.metrics.n_outliers == 2
    assert result.reportable is True, "33 % outliers is inside the 50 % ceiling (E7)"


def test_outlier_rate_above_half_marks_the_run_unreportable() -> None:
    """E9: 4 of 6 outliers is 66.7 %, above the ceiling, and the reason says it is coverage."""
    stored = many_publications(6)
    engine = FakeEngine(outlier_ids=("imedi-000", "imedi-001", "imedi-002", "imedi-003"))
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        engine,
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=1,
    )
    assert result.outlier_rate == pytest.approx(4 / 6)
    assert result.reportable is False
    assert result.not_reportable_reason is not None
    assert "outlier rate" in result.not_reportable_reason
    assert "not shares" in result.not_reportable_reason


def test_long_body_is_truncated_at_the_char_cap_and_counted() -> None:
    """E17-E19: only the over-cap body truncates, and the share is stored (§4.3)."""
    stored = many_publications(3)
    bodies = FakeBodies(
        {
            "imedi-000": "x" * TITLE_LEAD_CHARS,
            "imedi-001": "x" * (TITLE_LEAD_CHARS + 1),
            "imedi-002": "x" * 10,
        }
    )
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies,
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=1,
    )
    assert result.n_truncated == 1
    assert repo.metrics is not None
    assert repo.metrics.truncation_share == pytest.approx(1 / 3)


def test_one_model_covers_every_outlet() -> None:
    """E34: six outlets give exactly one fit call and one assignment map (FR-1)."""
    outlets = ("imedi", "tvpirveli", "formula", "rustavi2", "postv", "gpb")
    stored = [item for outlet in outlets for item in many_publications(3, source_id=outlet)]
    repo = FakeRepo()
    engine = FakeEngine()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        engine,
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=18,
    )
    assert len(engine.fit_calls) == 1
    assert len(engine.fit_calls[0]) == 18
    assert len(repo.assignments) == 18
    assert {row.source_id for row in result.outlet_rows} == set(outlets)


def test_same_inputs_produce_identical_assignments() -> None:
    """E33: a second fit over the same corpus agrees on the topic count and every assignment."""
    stored = many_publications(8) + many_publications(4, source_id="tvpirveli")
    results = []
    per_outlet = []
    for _ in range(2):
        repo = FakeRepo()
        results.append(
            run_agenda(
                FakeReader(list(stored)),
                bodies_for(stored),
                FakeEngine(outlier_ids=("imedi-003",)),
                repo,
                start=MONDAY,
                end=MONDAY,
                fit_sample_kind="balanced",
                min_publications=3,
                min_topic_size=1,
            )
        )
        per_outlet.append({a.publication_id: a.topic_id for a in repo.assignments})
    assert results[0].n_topics == results[1].n_topics
    assert results[0].method_version == results[1].method_version
    assert per_outlet[0] == per_outlet[1]
    assert per_outlet[0]["imedi-003"] == -1


def test_labels_are_parsed_from_the_two_line_reply() -> None:
    """FR-15/FR-16: the parsed label reaches both the topic row and the assignment label map."""
    stored = many_publications(3)
    repo = FakeRepo()
    labeller = FakeLabeller()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        labeller=labeller,
        min_publications=3,
        min_topic_size=1,
    )
    assert [(row.label_ka, row.label_en) for row in repo.topics] == [("თემა ერთი", "topic one")]
    assert repo.labels == {1: "თემა ერთი"}
    assert len(labeller.asked) == 1
    assert result.label_agreement is None, "one topic is below the ten-topic sample floor (E26)"


def test_an_unparsable_reply_stores_null_labels_at_run_level() -> None:
    """E24: no label is invented from the keywords, so the topic row keeps NULL labels (FR-16)."""
    stored = many_publications(3)
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        labeller=FakeLabeller(reply="I cannot help with that."),
        min_publications=3,
        min_topic_size=1,
    )
    assert repo.topics and repo.topics[0].label_ka is None and repo.topics[0].label_en is None
    assert repo.labels == {1: None}
    assert repo.topics[0].keywords == ("k1", "k2"), "the cluster stays usable (FR-16)"
    assert result.n_topics == 1


def test_a_failed_label_call_stores_null_rather_than_a_keyword_guess() -> None:
    """FR-16: a failed call (``None`` reply) is the same case as an unparsable one."""
    stored = many_publications(3)
    repo = FakeRepo()
    run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        labeller=FakeLabeller(reply=None),
        min_publications=3,
        min_topic_size=1,
    )
    assert repo.topics[0].label_ka is None


def test_validation_records_the_second_vendor_it_used() -> None:
    """FR-17: the validator's model is stored beside the agreement, even when it is None."""
    stored = many_publications(3)
    repo = FakeRepo()
    validator = FakeLabeller(model_name="other-vendor", reply="KA: სხვა\nEN: other")
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        labeller=FakeLabeller(),
        validator=validator,
        min_publications=3,
        min_topic_size=1,
    )
    assert repo.validation is not None, "the validator's model is recorded, after the fit is staged"
    assert repo.validation[2] == "other-vendor"
    assert repo.validation[1] is None, "one topic is below the ten-topic floor"
    assert repo.metrics is not None and repo.metrics.label_agreement is None
    assert result.label_agreement is None
    assert len(validator.asked) == 1


def test_coherence_sample_is_reported_for_the_g3_check() -> None:
    """FR-18: the run reports how many topics the G3 sample covers."""
    stored = many_publications(4)
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(stored),
        bodies_for(stored),
        FakeEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=3,
        min_topic_size=1,
    )
    assert result.coherence_sample == 1
    assert repo.metrics is not None and repo.metrics.coherence_sample == 1


# --- agenda_shares -----------------------------------------------------------------------------


def run_info(*, reportable: bool, n_stored: int = 10, n_with_body: int = 10) -> AgendaRunInfo:
    """Return the stored run the shares command reads its gate from."""
    return AgendaRunInfo(
        run_id="run-1",
        method_version="webtopic-fake-model-title_lead-1",
        window_start=MONDAY,
        window_end=date(2026, 10, 31),
        n_stored=n_stored,
        n_with_body=n_with_body,
        n_modelled=n_with_body,
        n_outliers=0,
        outlier_rate=0.0,
        body_coverage=n_with_body / n_stored,
        reportable=reportable,
    )


def test_shares_refuse_when_no_run_is_stored() -> None:
    """There is nothing to print before a fit has run."""
    with pytest.raises(LookupError):
        agenda_shares(FakeReader([]), FakeRepo(info=None), week=MONDAY)


def test_shares_refuse_a_week_outside_the_stored_window() -> None:
    """The stored fit does not cover every week; guessing for one it never saw is a false figure."""
    repo = FakeRepo(info=run_info(reportable=True))
    with pytest.raises(LookupError):
        agenda_shares(FakeReader([]), repo, week=date(2026, 12, 7))


def test_shares_refuse_a_non_reportable_run() -> None:
    """E9/FR-13: a run that failed its own gates describes coverage, not shares."""
    repo = FakeRepo(info=run_info(reportable=False, n_stored=10, n_with_body=4))
    with pytest.raises(NotReportableError, match="coverage, not shares"):
        agenda_shares(FakeReader([publication("p1")]), repo, week=MONDAY)


def test_a_week_where_every_publication_is_an_outlier_prints_the_remainder() -> None:
    """E22: 0 % topics and 100 % unclassified, with no division by zero and no renormalisation."""
    repo = FakeRepo(info=run_info(reportable=True))
    stored = [publication("p1"), publication("p2")]
    repo.assignments = [
        WebTopicAssignment(publication_id="p1", topic_id=-1),
        WebTopicAssignment(publication_id="p2", topic_id=-1),
    ]
    result = agenda_shares(FakeReader(stored), repo, week=MONDAY)
    assert [row.label for row in result.rows] == [UNCLASSIFIED_LABEL]
    assert result.rows[0].share == pytest.approx(1.0)
    assert result.rows[0].denominator == 2


def test_shares_print_from_the_stored_gate_and_keep_the_remainder() -> None:
    """The gate is read off the run, never recomputed client-side (FR-13)."""
    repo = FakeRepo(info=run_info(reportable=True))
    stored = [publication("p1"), publication("p2"), publication("p3")]
    repo.assignments = [
        WebTopicAssignment(publication_id="p1", topic_id=1),
        WebTopicAssignment(publication_id="p2", topic_id=1),
    ]
    result = agenda_shares(FakeReader(stored), repo, week=date(2026, 10, 7))
    assert result.week == MONDAY
    assert result.reportable is True
    assert result.unlabelled_topics == ()
    assert [row.label for row in result.rows] == ["topic one", UNCLASSIFIED_LABEL]
    assert result.rows[-1].unclassified == 1


def test_shares_read_the_named_run_when_it_is_not_the_newest() -> None:
    """The pilot report reads its own fit, not whatever run finished last (D-061).

    The newest stored run here is not reportable, so reading it would refuse the week; the named run
    is reportable and covers it. Selecting by id is what makes the pilot figure reproducible.
    """
    repo = FakeRepo(info=replace(run_info(reportable=False), run_id="run-newest"))
    repo.runs["run-pilot"] = replace(run_info(reportable=True), run_id="run-pilot")
    repo.assignments = [WebTopicAssignment(publication_id="p1", topic_id=1)]

    result = agenda_shares(FakeReader([publication("p1")]), repo, week=MONDAY, run_id="run-pilot")

    assert result.run_id == "run-pilot"
    assert result.reportable is True
    assert result.rows[0].label == "topic one"
    assert result.rows[0].n == 1


def test_shares_refuse_a_run_id_that_is_not_stored() -> None:
    """An id that names no run is a config error, never a silent fall back to the newest fit."""
    repo = FakeRepo(info=run_info(reportable=True))
    with pytest.raises(LookupError, match="run-missing"):
        agenda_shares(FakeReader([]), repo, week=MONDAY, run_id="run-missing")


def test_the_named_runs_window_is_the_one_checked() -> None:
    """The week must lie inside the *named* run's window, not the newest run's (FR-12)."""
    repo = FakeRepo(info=run_info(reportable=True))
    repo.runs["run-old"] = replace(
        run_info(reportable=True),
        run_id="run-old",
        window_start=date(2026, 9, 1),
        window_end=date(2026, 9, 30),
    )
    with pytest.raises(LookupError, match="run-old"):
        agenda_shares(FakeReader([]), repo, week=MONDAY, run_id="run-old")


def test_representatives_are_the_documents_nearest_the_topics_centre() -> None:
    """A4: the typical members are the ones closest to the centroid, not the newest (§A4.6).

    With a=(1,0), b≈(0.99,0.11) and c=(0,1) the unit mean points between a and b, and b — closest to
    that direction — comes first even though a is the extreme.
    """
    members = {1: {"a": (1.0, 0.0), "b": (0.9, 0.1), "c": (0.0, 1.0)}}
    assert representatives_from_vectors(members, per_topic=2) == {1: ("b", "a")}


def test_representatives_break_a_tie_by_publication_id() -> None:
    """FR-11: two runs of one corpus must pick the same two documents, so ties are ordered by id."""
    members = {7: {"z": (1.0, 0.0), "y": (1.0, 0.0), "x": (1.0, 0.0)}}
    assert representatives_from_vectors(members, per_topic=2) == {7: ("x", "y")}


def test_a_zero_vector_adds_no_direction_to_the_centroid() -> None:
    """A vector of zero length has no direction; it must not divide by zero or pull the centre."""
    members = {1: {"zero": (0.0, 0.0), "a": (1.0, 0.0)}}
    assert representatives_from_vectors(members, per_topic=1) == {1: ("a",)}
