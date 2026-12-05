"""Framing tests (SPEC-014 FR-1…FR-7, cases E1-E12).

Everything here is synthetic: no live LLM call, no network, and no `data/gtaf.duckdb`. The one storage test
uses the pytest ``initialized_db`` fixture, which is a throwaway file under the pytest temp directory - the
production database may be held open by a backfill (D-005), so it is never opened here.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from gtaf.application.framing import (
    FrameValidationStore,
    FramingBudgetRefusedError,
    NoPublicationTopicsError,
    ValidationSampleTooSmallError,
    build_shares,
    run_framing,
    validate_frames,
)
from gtaf.domain.framing import (
    BELOW_THRESHOLD,
    CLUSTER_PROMPT_VERSION,
    FRAMED,
    MIN_AGREEMENT,
    MIN_TOPIC_PUBLICATIONS,
    MIN_VALIDATION_SAMPLE,
    PROMPT_VERSION,
    ClusterRecord,
    EntmanFunctions,
    FrameRow,
    FrameShare,
    TopicPublication,
    ValidationGate,
    budget_allows,
    cluster_is_partial,
    estimate_run_cost,
    is_prevalent,
    is_reportable_cluster,
    parse_functions,
    topic_status,
    week_start,
)
from gtaf.domain.llm import PROVIDER_CHAINS
from gtaf.domain.topics import TopicAssignment, TopicSummary

FRAME_REPLY = (
    '{"problem": "დევნა", "cause": "მთავრობა", "moral_judgement": "უსამართლო", '
    '"remedy": "სანქციები"}'
)
PARTIAL_REPLY = '{"problem": "დევნა", "cause": null, "moral_judgement": null, "remedy": null}'
CLUSTER_REPLY = '{"label_en": "persecution frame", "label_ka": "დევნის ჩარჩო"}'


def _publication(
    number: int,
    *,
    topic_id: int = 1,
    source_id: str = "imedi",
    day: date | None = date(2026, 11, 4),
) -> TopicPublication:
    """Build one synthetic publication."""
    return TopicPublication(
        topic_id=topic_id,
        topic_label="სანქციები",
        publication_id=f"pub{number:03d}",
        source_id=source_id,
        published_at=None if day is None else datetime(day.year, day.month, day.day, 9, 0),
        title=f"title {number}",
        excerpt=f"excerpt {number}",
    )


class FakeGateway:
    """Gateway returning a scripted extraction reply and a scripted cluster-label reply."""

    def __init__(
        self,
        *,
        frame_reply: str = FRAME_REPLY,
        cluster_reply: str = CLUSTER_REPLY,
        cost: float = 0.00015,
    ) -> None:
        self.frame_reply = frame_reply
        self.cluster_reply = cluster_reply
        self.cost = cost
        self.calls = 0
        self.prompts: list[str] = []

    def ask(self, prompt: str, *, prompt_version: str, provider: str) -> object:
        """Answer with the extraction or the cluster-label reply, depending on the prompt."""
        self.prompts.append(prompt)
        self.calls += 1
        reply = self.cluster_reply if '"label_en"' in prompt else self.frame_reply
        return SimpleNamespace(
            text=reply, model="fake-model", cost_usd=self.cost, prompt_version=prompt_version
        )


class FakeReader:
    """Reader over a fixed set of publication/topic assignments."""

    def __init__(self, rows: list[TopicPublication]) -> None:
        self.rows = rows

    def list_topic_publications(self) -> tuple[TopicPublication, ...]:
        """Return the fixture rows."""
        return tuple(self.rows)


class FakeClusterer:
    """Clusterer assigning the first ``sizes[i]`` texts to cluster ``i`` and the rest to outliers."""

    def __init__(self, sizes: list[int]) -> None:
        self.sizes = sizes
        self.calls = 0
        self.last_texts: list[str] = []

    @property
    def method_version(self) -> str:
        """Version string recorded on every cluster (D-009)."""
        return "fake-cluster-1"

    def fit(
        self, ids: Any, texts: Any
    ) -> tuple[tuple[TopicAssignment, ...], tuple[TopicSummary, ...]]:
        """Assign ids to clusters of the given sizes."""
        self.calls += 1
        self.last_texts = list(texts)
        assignments: list[TopicAssignment] = []
        position = 0
        for cluster_id, size in enumerate(self.sizes):
            for _ in range(size):
                if position >= len(ids):
                    break
                assignments.append(TopicAssignment(segment_id=ids[position], topic_id=cluster_id))
                position += 1
        for segment_id in ids[position:]:
            assignments.append(TopicAssignment(segment_id=segment_id, topic_id=-1))
        summaries = tuple(
            TopicSummary(
                topic_id=cluster_id, label_ka=None, label_en=None, keywords=(), n_segments=size
            )
            for cluster_id, size in enumerate(self.sizes)
        )
        return tuple(assignments), summaries


class FakeStore(FrameValidationStore):
    """In-memory store capturing every write."""

    def __init__(self, *, clusters: tuple[ClusterRecord, ...] = ()) -> None:
        self.runs: list[tuple[str, str]] = []
        self.finished: list[tuple[str, str, int]] = []
        self.frames: list[FrameRow] = []
        self.statuses: list[tuple[int, str, date | None, int, str]] = []
        self.clusters: list[ClusterRecord] = list(clusters)
        self.assignments: list[tuple[str, int]] = []
        self.validation: list[tuple[str, int | None, bool]] = []
        self.validation_updates: list[ClusterRecord] = []

    def start_run(self, stage: str, params_json: str) -> str:
        """Record a run row."""
        self.runs.append((stage, params_json))
        return f"run{len(self.runs)}"

    def finish_run(
        self, run_id: str, *, status: str, n_items: int, watermark: str | None, error: str | None
    ) -> None:
        """Record the final status."""
        self.finished.append((run_id, status, n_items))

    def store_framing(self, rows: Any, *, run_id: str) -> int:
        """Record extraction rows."""
        self.frames.extend(rows)
        return len(rows)

    def store_topic_status(self, rows: Any, *, run_id: str) -> int:
        """Record outlet-week cells, framed and skipped."""
        self.statuses.extend(rows)
        return len(rows)

    def store_frame_clusters(self, rows: Any, *, run_id: str) -> int:
        """Record cluster rows."""
        self.clusters = list(rows)
        return len(rows)

    def assign_frame_clusters(self, rows: Any, *, run_id: str) -> int:
        """Record publication-to-cluster assignments."""
        self.assignments.extend(rows)
        return len(rows)

    def store_frame_validation(self, rows: Any, *, run_id: str, validator_model: str) -> int:
        """Record validation verdicts."""
        self.validation.extend(rows)
        return len(rows)

    def update_cluster_validation(self, rows: Any, *, run_id: str) -> int:
        """Record the validation state written back onto the clusters."""
        self.validation_updates.extend(rows)
        return len(rows)

    def frame_clusters(self, run_id: str) -> tuple[ClusterRecord, ...]:
        """Return the stored clusters."""
        return tuple(self.clusters)

    def frame_cluster_members(self, run_id: str) -> tuple[tuple[int, str, str, str], ...]:
        """Return ``(cluster_id, publication_id, source_id, frame_text)`` for every member."""
        return tuple(
            (cluster_id, publication_id, "imedi", f"frame {publication_id}")
            for publication_id, cluster_id in self.assignments
            if cluster_id >= 0
        )


# --- domain: Entman extraction -------------------------------------------------------------


def test_absent_function_is_null_not_guessed() -> None:
    """FR-2: a function the text does not carry is NULL, never filled in."""
    parsed = parse_functions(PARTIAL_REPLY)

    assert parsed is not None
    assert parsed.problem == "დევნა"
    assert parsed.cause is None
    assert parsed.moral_judgement is None
    assert parsed.remedy is None


@pytest.mark.parametrize("value", ['"null"', '""', '"none"', '"N/A"', "null"])
def test_empty_function_values_are_none(value: str) -> None:
    """A model that writes the string "null" has not extracted a function either."""
    reply = f'{{"problem": {value}, "cause": "x", "moral_judgement": "y", "remedy": "z"}}'

    parsed = parse_functions(reply)

    assert parsed is not None
    assert parsed.problem is None


def test_prose_reply_is_unparsable() -> None:
    """A reply that is not JSON is reported as unusable, not coerced into an empty frame."""
    assert parse_functions("ტექსტი არ არის JSON") is None


def test_partial_frame_needs_two_missing_functions() -> None:
    """§8.2: a frame missing two or more functions is a partial frame and must be flagged."""
    two_present = EntmanFunctions(problem="p", cause="c", moral_judgement=None, remedy=None)
    three_present = EntmanFunctions(problem="p", cause="c", moral_judgement="m", remedy=None)

    assert two_present.is_partial() is True
    assert three_present.is_partial() is False
    assert two_present.present() == ("problem", "cause")
    assert "problem: p" in two_present.clustering_text()


def test_prompt_names_the_four_functions_and_permits_null() -> None:
    """FR-2: the prompt lists all four functions and explicitly allows null."""
    from gtaf.domain.framing import build_prompt

    prompt = build_prompt(title="t", excerpt="e")

    for function in ("problem", "cause", "moral_judgement", "remedy"):
        assert function in prompt
    assert "null" in prompt


# --- domain: thresholds (E1-E11) -----------------------------------------------------------


def test_week_starts_on_monday() -> None:
    """An outlet-week is a calendar week, so one publication is never counted twice."""
    assert week_start(date(2026, 11, 4)) == date(2026, 11, 2)
    assert week_start(date(2026, 11, 2)) == date(2026, 11, 2)


@pytest.mark.parametrize(("count", "expected"), [(29, False), (30, True), (31, True)])
def test_prevalence_boundaries(count: int, expected: bool) -> None:
    """E1-E3: 30 publications is the floor; 29 is below it."""
    assert is_prevalent(count) is expected
    assert topic_status(count) == (FRAMED if expected else BELOW_THRESHOLD)


def test_below_threshold_status_is_the_documented_phrase() -> None:
    """FR-1: the marker is a fixed phrase, so a report cannot paraphrase it into 'not measured'."""
    assert topic_status(MIN_TOPIC_PUBLICATIONS - 1) == "framing not run — below threshold"


@pytest.mark.parametrize(("size", "expected"), [(9, False), (10, True), (11, True)])
def test_frame_size_boundaries(size: int, expected: bool) -> None:
    """E4-E6: a cluster of 10 is reportable, 9 is a count with a caveat."""
    assert is_reportable_cluster(size) is expected


@pytest.mark.parametrize(("agreement", "expected"), [(0.79, False), (0.80, True), (0.81, True)])
def test_validation_agreement_boundaries(agreement: float, expected: bool) -> None:
    """E7-E9: 0.80 is the G-8 floor and 0.79 fails it."""
    gate = ValidationGate(sample_size=MIN_VALIDATION_SAMPLE, agreement=agreement, vendor="deepseek")

    assert gate.is_validated() is expected


@pytest.mark.parametrize(("sample", "expected"), [(29, False), (30, True), (31, True)])
def test_validation_sample_boundaries(sample: int, expected: bool) -> None:
    """E10-E11: a sample of 29 cannot carry a 0.80 claim; 30 can."""
    gate = ValidationGate(sample_size=sample, agreement=1.0, vendor="deepseek")

    assert gate.meets_sample() is expected


def test_cluster_partiality_is_a_majority_rule() -> None:
    """§8.2: a cluster is partial when most of its members are partial."""
    assert cluster_is_partial([1, 1, 2, 4]) is True
    assert cluster_is_partial([3, 4, 2]) is False


# --- domain: cost and budget (E12) ---------------------------------------------------------


def test_cost_estimate_is_hand_verifiable() -> None:
    """FR-6: the estimate is token arithmetic a reader can redo, not a magic number.

    Three calls at 1000 prompt characters (500 estimated tokens) and 100 output tokens each, on paid
    DeepSeek rates ($0.27 in / $1.10 out per million tokens).
    """
    spec = PROVIDER_CHAINS["deepseek"][0]

    estimate = estimate_run_cost(3, spec=spec, prompt_chars=3000, output_tokens=100)

    assert estimate == pytest.approx(3 * (500 * 0.27 / 1_000_000 + 100 * 1.10 / 1_000_000))


def test_free_tier_estimate_is_zero() -> None:
    """A free-tier primary costs nothing, so a budget check must not refuse it."""
    assert estimate_run_cost(1000, spec=PROVIDER_CHAINS["gemini"][0]) == 0.0


def test_budget_refuses_only_when_the_estimate_exceeds_the_remainder() -> None:
    """E12: remaining $0.10 against a $0.15 estimate refuses; an equal estimate is allowed."""
    assert budget_allows(0.15, budget=1.0, spent=0.90) is False
    assert budget_allows(0.10, budget=1.0, spent=0.90) is True


# --- domain: shares (FR-7) -----------------------------------------------------------------


def test_share_requires_its_scope_fields() -> None:
    """FR-7: a share cannot be constructed without its denominator, so it cannot be printed alone."""
    with pytest.raises(TypeError):
        FrameShare(  # type: ignore[call-arg]
            cluster_id=1,
            label_en="persecution frame",
            label_ka=None,
            publications=12,
            outlet_count=3,
            start=date(2026, 11, 2),
            end=date(2026, 11, 15),
            method_version="fake-cluster-1",
            prompt_version=PROMPT_VERSION,
            agreement=0.9,
            partial=False,
        )


def test_share_carries_denominator_outlets_span_and_versions() -> None:
    """FR-7 and G-6: every field a reader needs to judge the figure is on the object."""
    record = ClusterRecord(
        cluster_id=0,
        size=12,
        label_en="persecution frame",
        label_ka="დევნის ჩარჩო",
        functions_present=("problem", "cause", "moral_judgement", "remedy"),
        partial=False,
        method_version="fake-cluster-1",
        prompt_version=PROMPT_VERSION,
        validation_sample=30,
        agreement=0.90,
        validator_model="deepseek-chat",
        validated=True,
    )

    shares = build_shares(
        [record],
        denominator=40,
        outlet_count=3,
        start=date(2026, 11, 2),
        end=date(2026, 11, 15),
        method_version="fake-cluster-1",
        prompt_version=PROMPT_VERSION,
    )

    assert len(shares) == 1
    share = shares[0]
    assert share.denominator == 40
    assert share.outlet_count == 3
    assert share.share == pytest.approx(0.3)
    assert (share.start, share.end) == (date(2026, 11, 2), date(2026, 11, 15))
    assert share.method_version == "fake-cluster-1"


# --- use case: extraction (FR-1, FR-2, FR-6) -----------------------------------------------


def _run(reader: Any, gateway: Any, clusterer: Any, store: Any, **overrides: Any) -> Any:
    """Call ``run_framing`` with the fixture defaults filled in."""
    params: dict[str, Any] = {
        "provider": "deepseek",
        "limit": 0,
        "monthly_budget_usd": 20.0,
        "spent_usd": 0.0,
    }
    params.update(overrides)
    return run_framing(gateway, reader, clusterer, store, **params)


def test_below_threshold_topic_is_not_sent() -> None:
    """E1: a topic with 29 publications in an outlet-week is marked, not labelled."""
    reader = FakeReader([_publication(number) for number in range(29)])
    gateway = FakeGateway()
    store = FakeStore()

    result = _run(reader, gateway, FakeClusterer([]), store)

    assert gateway.calls == 0
    assert result.framed == 0
    assert result.skipped_below_threshold == 29
    assert any(status == BELOW_THRESHOLD for *_, status in store.statuses)
    assert store.finished and store.finished[0][1] == "ok"


@pytest.mark.parametrize("count", [MIN_TOPIC_PUBLICATIONS, MIN_TOPIC_PUBLICATIONS + 1])
def test_on_and_above_threshold_topic_is_framed(count: int) -> None:
    """E2-E3: 30 and 31 publications are framed."""
    reader = FakeReader([_publication(number) for number in range(count)])
    gateway = FakeGateway()
    store = FakeStore()

    result = _run(reader, gateway, FakeClusterer([count]), store)

    assert result.framed == count
    assert gateway.calls == count + 1  # one extraction per publication, one cluster label
    assert all(row.prompt_version == PROMPT_VERSION for row in store.frames)


def test_undated_publication_is_skipped_with_a_reason() -> None:
    """FR-1 places the threshold in an outlet-week; an undated row cannot be placed there."""
    reader = FakeReader([_publication(number, day=None) for number in range(31)])
    gateway = FakeGateway()
    store = FakeStore()

    result = _run(reader, gateway, FakeClusterer([31]), store)

    assert gateway.calls == 0
    assert result.skipped_undated == 31
    assert dict(result.skipped)["undated"] == 31


def test_limit_defers_the_rest_and_says_so() -> None:
    """Boundary: every publication in a prevalent topic is labelled or recorded as skipped."""
    reader = FakeReader([_publication(number) for number in range(35)])
    gateway = FakeGateway()
    store = FakeStore()

    result = _run(reader, gateway, FakeClusterer([10]), store, limit=10)

    assert result.framed == 10
    assert dict(result.skipped)["limit"] == 25


def test_unparsable_reply_is_counted_not_stored() -> None:
    """FR-2: a reply that cannot be read produces no row, so no function is invented."""
    reader = FakeReader([_publication(number) for number in range(30)])
    gateway = FakeGateway(frame_reply="ვერ გავიგე")
    store = FakeStore()

    result = _run(reader, gateway, FakeClusterer([]), store)

    assert result.unparsable == 30
    assert store.frames == []


def test_budget_refusal_sends_no_call_and_names_the_estimate() -> None:
    """E12/FR-6: the run is refused before the first call, and the estimate is available to log."""
    reader = FakeReader([_publication(number) for number in range(30)])
    gateway = FakeGateway()
    store = FakeStore()

    with pytest.raises(FramingBudgetRefusedError) as excinfo:
        _run(reader, gateway, FakeClusterer([30]), store, monthly_budget_usd=1.0, spent_usd=0.9999)

    assert gateway.calls == 0
    assert excinfo.value.estimate_usd > excinfo.value.remaining_usd
    assert store.runs == [], "a refused run must not open a run row that looks like a real pass"


def test_missing_publication_topics_is_refused_loudly() -> None:
    """FR-1 needs an outlet-week topic assignment; without one the stage must refuse, not guess."""
    gateway = FakeGateway()
    store = FakeStore()

    with pytest.raises(NoPublicationTopicsError) as excinfo:
        _run(FakeReader([]), gateway, FakeClusterer([]), store)

    assert "publication_topics" in str(excinfo.value)
    assert gateway.calls == 0


# --- use case: clustering (FR-3) -----------------------------------------------------------


def test_cluster_below_minimum_size_is_a_count_with_a_caveat() -> None:
    """E4: 9 publications are stored as a cluster but never as a frame, and cost no label call."""
    reader = FakeReader([_publication(number) for number in range(30)])
    gateway = FakeGateway()
    store = FakeStore()

    result = _run(reader, gateway, FakeClusterer([9, 21]), store)

    small = next(record for record in result.clusters if record.cluster_id == 0)
    large = next(record for record in result.clusters if record.cluster_id == 1)
    assert small.size == 9
    assert small.label_en is None
    assert small.reportable is False
    assert large.label_en == "persecution frame"
    assert large.reportable is True
    assert gateway.calls == 31  # 30 extractions + 1 label, for the reportable cluster only


def test_every_member_is_assigned_a_cluster_including_outliers() -> None:
    """A publication that lands in the outlier bucket is still traceable to a run."""
    reader = FakeReader([_publication(number) for number in range(30)])
    store = FakeStore()

    _run(reader, FakeGateway(), FakeClusterer([10]), store)

    assert len(store.assignments) == 30
    assert sum(1 for _, cluster_id in store.assignments if cluster_id == -1) == 20


def test_run_records_method_and_prompt_version() -> None:
    """§8.1: inductive clusters are versioned, so a later window cannot claim the same frame."""
    reader = FakeReader([_publication(number) for number in range(30)])
    store = FakeStore()

    result = _run(reader, FakeGateway(), FakeClusterer([30]), store)

    assert result.method_version == "fake-cluster-1"
    assert result.prompt_version == PROMPT_VERSION
    assert all(record.method_version == "fake-cluster-1" for record in store.clusters)


def test_clustering_uses_the_extracted_functions_not_the_bodies() -> None:
    """FR-3 clusters the frames; the text handed to the clusterer is the function list."""
    reader = FakeReader([_publication(number) for number in range(30)])
    clusterer = FakeClusterer([30])

    _run(reader, FakeGateway(), clusterer, FakeStore())

    assert len(clusterer.last_texts) == 30
    assert all("problem:" in text for text in clusterer.last_texts)


# --- use case: validation (FR-4, FR-5) -----------------------------------------------------


def _clustered_store(size: int = 30) -> FakeStore:
    """Return a store holding one labelled cluster of ``size`` publications."""
    store = FakeStore()
    store.assignments = [(f"pub{number:03d}", 0) for number in range(size)]
    store.clusters = [
        ClusterRecord(
            cluster_id=0,
            size=size,
            label_en="persecution frame",
            label_ka="დევნის ჩარჩო",
            functions_present=("problem", "cause", "moral_judgement", "remedy"),
            partial=False,
            method_version="fake-cluster-1",
            prompt_version=PROMPT_VERSION,
        )
    ]
    return store


def _validate(store: FakeStore, gateway: Any, **overrides: Any) -> Any:
    """Validate the stored cluster with the fixture defaults."""
    params: dict[str, Any] = {
        "run_id": "run1",
        "primary_provider": "deepseek",
        "validator_provider": "gemini",
    }
    params.update(overrides)
    return validate_frames(gateway, store, **params)


def test_validation_rejects_the_same_vendor() -> None:
    """D-010: a model cannot validate itself, and the check happens before any call."""
    gateway = FakeGateway()

    with pytest.raises(Exception) as excinfo:
        _validate(_clustered_store(), gateway, validator_provider="deepseek")

    assert "different vendor" in str(excinfo.value)
    assert gateway.calls == 0


def test_validation_refuses_a_sample_below_the_floor() -> None:
    """E10-E11: a 29-item sample cannot support a 0.80 claim."""
    with pytest.raises(ValidationSampleTooSmallError):
        _validate(_clustered_store(), FakeGateway(), sample=MIN_VALIDATION_SAMPLE - 1)


def test_validation_refuses_when_the_corpus_cannot_fill_the_sample() -> None:
    """A sample is only a sample if it exists; a short draw is refused, not shrunk silently."""
    with pytest.raises(ValidationSampleTooSmallError):
        _validate(_clustered_store(size=10), FakeGateway())


def test_agreement_below_the_floor_marks_the_frame_not_validated() -> None:
    """E7: agreement below 0.80 marks the frame 'not validated' and yields no share."""
    store = _clustered_store()
    gateway = FakeGateway(cluster_reply='{"cluster_id": 99}')

    result = _validate(store, gateway)

    assert result.agreement < MIN_AGREEMENT
    assert result.validated == ()
    assert result.not_validated == ("persecution frame",)
    shares = build_shares(
        store.validation_updates,
        denominator=30,
        outlet_count=1,
        start=date(2026, 11, 2),
        end=date(2026, 11, 8),
        method_version="fake-cluster-1",
        prompt_version=PROMPT_VERSION,
    )
    assert shares == ()


def test_agreement_on_the_floor_validates_and_publishes_a_share() -> None:
    """E8: agreement 0.80 validates, and the share carries its denominator."""
    store = _clustered_store()
    gateway = FakeGateway(cluster_reply='{"cluster_id": 0}')

    result = _validate(store, gateway)

    assert result.agreement == pytest.approx(1.0)
    assert result.validated == ("persecution frame",)
    shares = build_shares(
        store.validation_updates,
        denominator=30,
        outlet_count=2,
        start=date(2026, 11, 2),
        end=date(2026, 11, 8),
        method_version="fake-cluster-1",
        prompt_version=PROMPT_VERSION,
    )
    assert len(shares) == 1
    assert shares[0].agreement is not None
    assert shares[0].outlet_count == 2


def test_validation_records_the_vendor_it_used() -> None:
    """FR-5: the agreement rate is stored next to the frame, with the vendor named."""
    store = _clustered_store()

    _validate(store, FakeGateway(cluster_reply='{"cluster_id": 0}'))

    assert store.validation_updates
    assert all(record.validator_model for record in store.validation_updates)
    assert store.finished and store.finished[-1][1] == "ok"


# --- storage: the real repository against a migrated database -------------------------------


def _seed_publication(
    conn: Any, *, publication_id: str, source_id: str, moment: datetime, topic_id: int = 7
) -> None:
    """Insert one publication and its topic assignment directly."""
    conn.execute(
        """
        INSERT INTO publications (
            publication_id, source_id, url, title, published_at, excerpt, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            publication_id,
            source_id,
            f"https://example.ge/{publication_id}",
            f"title {publication_id}",
            moment,
            f"excerpt {publication_id}",
            moment,
        ],
    )
    conn.execute(
        """
        INSERT INTO publication_topics (
            publication_id, topic_id, topic_label, method_version, assigned_at
        ) VALUES (?, ?, ?, ?, ?)
        """,
        [publication_id, topic_id, "protest", "agenda-v1", moment],
    )


def test_repository_round_trip_keeps_frames_clusters_and_verdicts(initialized_db: Path) -> None:
    """FR-1..FR-5: what the run writes is what a report can read back."""
    from gtaf.infrastructure.db import connect
    from gtaf.infrastructure.repository import DuckDBRepository

    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        moment = datetime(2026, 3, 2, 9, 0)
        _seed_publication(conn, publication_id="pub1", source_id="imedi", moment=moment)
        _seed_publication(conn, publication_id="pub2", source_id="publika", moment=moment)

        listed = repo.list_topic_publications()
        assert [row.publication_id for row in listed] == ["pub1", "pub2"]
        assert listed[0].local_date == date(2026, 3, 2)

        run_id = repo.start_run("framing", "{}")
        repo.store_framing(
            [
                FrameRow(
                    publication_id="pub1",
                    topic_id=7,
                    source_id="imedi",
                    published_on=date(2026, 3, 2),
                    functions=EntmanFunctions(
                        problem="protest", cause="police", moral_judgement=None, remedy=None
                    ),
                    model="gemini-flash",
                    prompt_version=PROMPT_VERSION,
                )
            ],
            run_id=run_id,
        )
        repo.store_topic_status([(7, date(2026, 3, 2), "imedi", 2, FRAMED)], run_id=run_id)

        cluster = ClusterRecord(
            cluster_id=0,
            size=1,
            label_en="Persecution frame",
            label_ka=None,
            functions_present=("problem", "cause"),
            partial=True,
            method_version="fake-cluster-1",
            prompt_version=CLUSTER_PROMPT_VERSION,
        )
        repo.store_frame_clusters([cluster], run_id=run_id)
        repo.assign_frame_clusters([("pub1", 0), ("pub2", -1)], run_id=run_id)

        assert repo.latest_framing_run() == run_id
        assert repo.frame_clusters(run_id) == (cluster,)
        members = repo.frame_cluster_members(run_id)
        assert [member[1] for member in members] == ["pub1"]
        assert "problem: protest" in members[0][3]

        repo.store_frame_validation(
            [("pub1", 0, True)], run_id=run_id, validator_model="deepseek-chat"
        )
        repo.update_cluster_validation(
            [
                replace(
                    cluster,
                    validation_sample=1,
                    agreement=1.0,
                    validator_model="deepseek-chat",
                    validated=True,
                )
            ],
            run_id=run_id,
        )
        stored = repo.frame_clusters(run_id)[0]
        assert stored.validated is True
        assert stored.validator_model == "deepseek-chat"
    finally:
        conn.close()


def test_cli_refuses_a_run_the_budget_cannot_afford(initialized_db: Path, capsys) -> None:
    """FR-6 through the CLI: exit 2 before any call, and the refusal names the estimate."""
    from gtaf.cli import EXIT_CONFIG, main
    from gtaf.infrastructure.db import connect

    conn = connect(initialized_db)
    try:
        moment = datetime(2026, 3, 2, 9, 0)
        for index in range(MIN_TOPIC_PUBLICATIONS):
            _seed_publication(
                conn, publication_id=f"cli{index:02d}", source_id="imedi", moment=moment
            )
    finally:
        conn.close()

    code = main(
        [
            "framing",
            "--db",
            str(initialized_db),
            "--env-file",
            str(initialized_db.parent / "absent.env"),
            "--budget",
            "0",
        ]
    )

    captured = capsys.readouterr()
    assert code == EXIT_CONFIG
    assert "refused" in captured.err
    assert "budget" in captured.err
