"""Framing use cases (SPEC-014): extract, cluster, label, validate.

The stage runs in the order the spec fixes, and each step refuses rather than guesses:

1. **Prevalence** (FR-1) — a topic with fewer than the prevalence floor of publications in an
   outlet-week is marked ``framing not run — below threshold`` and no call is made for it.
2. **Extraction** (FR-2) — one call per publication, four functions, absent ones ``None``. A reply that
   cannot be read is counted as unparsable and stores nothing.
3. **Clustering** (FR-3) — the extracted functions are clustered by the injected clusterer; a cluster
   below the size floor is stored as a count with a caveat and costs no label call.
4. **Validation** (FR-4/FR-5) — a *different vendor* re-labels a sample of at least the validation floor
   per frame; agreement below the agreement floor leaves the frame unpublished.

Every run records its clustering method version and prompt version, because an inductive cluster is only
comparable to another window if both are named (§8.1).
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Protocol

from gtaf.domain.framing import (
    BELOW_THRESHOLD,
    CLUSTER_PROMPT_VERSION,
    FRAMED,
    FUNCTIONS,
    MIN_FRAME_SIZE,
    MIN_VALIDATION_SAMPLE,
    PROMPT_VERSION,
    ClusterRecord,
    EntmanFunctions,
    FrameRow,
    FrameShare,
    TopicPublication,
    ValidationGate,
    budget_allows,
    build_choice_prompt,
    build_cluster_prompt,
    build_prompt,
    cluster_is_partial,
    estimate_run_cost,
    is_prevalent,
    parse_cluster_choice,
    parse_cluster_label,
    parse_functions,
    week_start,
)
from gtaf.domain.llm import PROVIDER_CHAINS, require_different_vendors
from gtaf.domain.topics import TopicAssignment, TopicSummary


class FramingError(RuntimeError):
    """Base class for framing failures that stop a run."""


class NoPublicationTopicsError(FramingError):
    """Raised when no publication carries a topic, so the prevalence rule cannot be evaluated.

    FR-1 needs an outlet-week *topic* assignment. Nothing in the pipeline writes one yet (the agenda
    stage is unwritten), so rather than infer a topic from titles this stage refuses.
    """


class FramingBudgetRefusedError(FramingError):
    """Raised before the first call when the run's estimate would overshoot the monthly cap (FR-6).

    Attributes:
        estimate_usd: Estimated cost of the refused run.
        remaining_usd: What was left of the budget.
        calls: Model calls the run would have made.
    """

    def __init__(self, *, estimate_usd: float, remaining_usd: float, calls: int) -> None:
        self.estimate_usd = estimate_usd
        self.remaining_usd = remaining_usd
        self.calls = calls
        super().__init__(
            f"refusing framing run: {calls} calls are estimated at ${estimate_usd:.4f}, but only "
            f"${remaining_usd:.4f} of the monthly budget remains (FR-6)"
        )


class ValidationSampleTooSmallError(FramingError):
    """Raised when a validation sample cannot reach the documented floor."""


class Gateway(Protocol):
    """Subset of the LLM gateway these use cases need."""

    def ask(self, prompt: str, *, prompt_version: str, provider: str) -> object:
        """Return a response with ``text`` and ``model``."""
        ...


class FramingReader(Protocol):
    """Publication source, with the topic an upstream stage assigned."""

    def list_topic_publications(self) -> tuple[TopicPublication, ...]:
        """Return every publication that carries a topic."""
        ...


class Clusterer(Protocol):
    """Clusterer over frame texts."""

    @property
    def method_version(self) -> str:
        """Method and version recorded on every cluster (D-009)."""
        ...

    def fit(
        self, ids: Sequence[str], texts: Sequence[str]
    ) -> tuple[tuple[TopicAssignment, ...], tuple[TopicSummary, ...]]:
        """Cluster ``texts``; return assignments and per-cluster summaries."""
        ...


class FramingStore(Protocol):
    """Persistence the framing run needs."""

    def start_run(self, stage: str, params_json: str) -> str:
        """Open a run row and return its id."""
        ...

    def finish_run(
        self, run_id: str, *, status: str, n_items: int, watermark: str | None, error: str | None
    ) -> None:
        """Finalise a run row."""
        ...

    def store_framing(self, rows: Sequence[FrameRow], *, run_id: str) -> int:
        """Write extracted frames."""
        ...

    def store_topic_status(
        self, rows: Sequence[tuple[int, date, str, int, str]], *, run_id: str
    ) -> int:
        """Write ``(topic_id, week, source_id, count, status)`` for every outlet-week cell."""
        ...

    def store_frame_clusters(self, rows: Sequence[ClusterRecord], *, run_id: str) -> int:
        """Write clusters."""
        ...

    def assign_frame_clusters(self, rows: Sequence[tuple[str, int]], *, run_id: str) -> int:
        """Write ``(publication_id, cluster_id)`` for every publication in a cluster."""
        ...


class FrameValidationStore(FramingStore, Protocol):
    """Persistence the validation pass needs, on top of the framing run."""

    def frame_clusters(self, run_id: str) -> tuple[ClusterRecord, ...]:
        """Return the clusters stored by a run."""
        ...

    def frame_cluster_members(self, run_id: str) -> tuple[tuple[int, str, str, str], ...]:
        """Return ``(cluster_id, publication_id, source_id, frame_text)`` for every member."""
        ...

    def store_frame_validation(
        self, rows: Sequence[tuple[str, int | None, bool]], *, run_id: str, validator_model: str
    ) -> int:
        """Write ``(publication_id, validator_cluster_id, agreed)`` verdicts."""
        ...

    def update_cluster_validation(self, rows: Sequence[ClusterRecord], *, run_id: str) -> int:
        """Write the validated state back onto the clusters."""
        ...


@dataclass(frozen=True, slots=True)
class FramingResult:
    """Outcome of one framing run.

    Attributes:
        run_id: The run row this data belongs to.
        publications_available: Publications that carried a topic.
        framed: Publications with a stored frame.
        unparsable: Replies that could not be read; nothing was stored for them.
        empty_frames: Replies that carried none of the four functions.
        skipped_below_threshold: Publications in a topic below the prevalence floor.
        skipped_undated: Publications with no publication date, which cannot be placed in a week.
        skipped: ``(reason, count)`` pairs for every deferral, so a short run explains itself.
        clusters: The clusters, labelled or not.
        denominator: Publications the frame shares are taken over — the framed ones.
        outlet_count: Outlets represented among the framed publications.
        start: First framed publication date, or None.
        end: Last framed publication date, or None.
        cost_usd: Spend for this run.
        method_version: Clustering method and version.
        prompt_version: Extraction prompt version.
    """

    run_id: str
    publications_available: int
    framed: int
    unparsable: int
    empty_frames: int
    skipped_below_threshold: int
    skipped_undated: int
    skipped: tuple[tuple[str, int], ...]
    clusters: tuple[ClusterRecord, ...]
    denominator: int
    outlet_count: int
    start: date | None
    end: date | None
    cost_usd: float
    method_version: str
    prompt_version: str

    @property
    def reportable_clusters(self) -> tuple[ClusterRecord, ...]:
        """Return the clusters large enough to be reported as frames."""
        return tuple(cluster for cluster in self.clusters if cluster.reportable)


@dataclass(frozen=True, slots=True)
class FrameValidationResult:
    """Outcome of one validation pass.

    Attributes:
        run_id: Framing run that was validated.
        validator_provider: Provider that checked the frames.
        validator_model: Model that answered.
        sample_size: Items the validator judged.
        agreement: Share of judged items where it agreed with the clustering.
        validated: Labels that cleared the gate.
        not_validated: Labels that did not, so they stay out of the figures.
        unparsable: Replies that could not be read.
        cost_usd: Spend for this pass.
    """

    run_id: str
    validator_provider: str
    validator_model: str
    sample_size: int
    agreement: float
    validated: tuple[str, ...]
    not_validated: tuple[str, ...]
    unparsable: int
    cost_usd: float


def _cost_of(response: object) -> float:
    """Return the cost a gateway response reports, defaulting to zero."""
    return float(getattr(response, "cost_usd", 0.0))


def run_framing(
    gateway: Gateway,
    reader: FramingReader,
    clusterer: Clusterer,
    store: FramingStore,
    *,
    provider: str,
    limit: int = 0,
    monthly_budget_usd: float,
    spent_usd: float,
) -> FramingResult:
    """Extract, cluster and label frames for the prevalent topic cells.

    Args:
        gateway: LLM gateway.
        reader: Publication source carrying topic assignments.
        clusterer: Clusterer over the extracted frame texts.
        store: Persistence for frames, clusters and status markers.
        provider: Provider key used for extraction and labelling.
        limit: Maximum publications to extract; 0 for all. Limited runs record what they deferred.
        monthly_budget_usd: Monthly cap, used for the pre-flight estimate.
        spent_usd: Already spent this month.

    Returns:
        What the run did, including why anything was skipped.

    Raises:
        NoPublicationTopicsError: No publication carries a topic, so the prevalence rule cannot run.
        FramingBudgetRefusedError: The run's estimate would overshoot the remaining budget (FR-6).

    Notes:
        The budget check runs before the run row is opened: a refused run must not leave behind
        something that looks like a real pass over the corpus.
    """
    rows = reader.list_topic_publications()
    if not rows:
        raise NoPublicationTopicsError(
            "publication_topics is empty: no publication carries a topic, so the outlet-week "
            "prevalence rule (FR-1) cannot be evaluated; populate publication_topics first"
        )
    spec = PROVIDER_CHAINS[provider][0]

    cells: dict[tuple[int, str, date], list[TopicPublication]] = defaultdict(list)
    undated = 0
    for row in rows:
        day = row.local_date
        if day is None:
            undated += 1
            continue
        cells[(row.topic_id, row.source_id, week_start(day))].append(row)

    statuses: list[tuple[int, date, str, int, str]] = []
    candidates: list[TopicPublication] = []
    below = 0
    for (topic_id, source_id, week), members in sorted(cells.items()):
        prevalent = is_prevalent(len(members))
        statuses.append(
            (topic_id, week, source_id, len(members), FRAMED if prevalent else BELOW_THRESHOLD)
        )
        if prevalent:
            candidates.extend(members)
        else:
            below += len(members)

    candidates.sort(key=lambda item: (item.published_at, item.publication_id))
    deferred = 0
    if limit > 0 and len(candidates) > limit:
        deferred = len(candidates) - limit
        candidates = candidates[:limit]

    template_chars = len(build_prompt(title="", excerpt=""))
    # One cluster-label call per ten publications is a pessimistic allowance: a run whose clusters are
    # larger than the size floor makes fewer calls, never more.
    calls = len(candidates) + len(candidates) // MIN_FRAME_SIZE if candidates else 0
    estimated = estimate_run_cost(
        calls,
        spec=spec,
        prompt_chars=sum(item.prompt_chars() for item in candidates) + template_chars * calls,
    )
    remaining = max(monthly_budget_usd - spent_usd, 0.0)
    if not budget_allows(estimated, budget=monthly_budget_usd, spent=spent_usd):
        raise FramingBudgetRefusedError(
            estimate_usd=estimated, remaining_usd=remaining, calls=calls
        )

    run_id = store.start_run(
        "framing",
        json.dumps(
            {
                "provider": provider,
                "limit": limit,
                "estimate_usd": round(estimated, 6),
                "candidates": len(candidates),
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )

    frames: list[FrameRow] = []
    extracted: dict[str, EntmanFunctions] = {}
    unparsable = 0
    empty = 0
    cost = 0.0
    for row in candidates:
        response = gateway.ask(
            build_prompt(title=row.title, excerpt=row.excerpt),
            prompt_version=PROMPT_VERSION,
            provider=provider,
        )
        cost += _cost_of(response)
        functions = parse_functions(str(getattr(response, "text", "")))
        if functions is None:
            unparsable += 1
            continue
        if not functions.present():
            empty += 1
            continue
        day = row.local_date
        if day is None:  # pragma: no cover - undated rows were filtered above
            continue
        frames.append(
            FrameRow(
                publication_id=row.publication_id,
                topic_id=row.topic_id,
                source_id=row.source_id,
                published_on=day,
                functions=functions,
                model=str(getattr(response, "model", "")),
                prompt_version=PROMPT_VERSION,
            )
        )
        extracted[row.publication_id] = functions
    if frames:
        store.store_framing(frames, run_id=run_id)

    clusters: list[ClusterRecord] = []
    assignments: tuple[TopicAssignment, ...] = ()
    if extracted:
        ids = [frame.publication_id for frame in frames]
        assignments, summaries = clusterer.fit(ids, [extracted[i].clustering_text() for i in ids])
        grouped: dict[int, list[str]] = defaultdict(list)
        for assignment in assignments:
            grouped[assignment.topic_id].append(assignment.segment_id)
        declared = {summary.topic_id: summary.n_segments for summary in summaries}
        sizes = {
            cluster_id: declared.get(cluster_id, len(member_ids))
            for cluster_id, member_ids in grouped.items()
            if cluster_id >= 0
        }
        for cluster_id in sorted(sizes):
            member_ids = grouped[cluster_id]
            label = None
            if sizes[cluster_id] >= MIN_FRAME_SIZE:
                response = gateway.ask(
                    build_cluster_prompt(
                        members=[extracted[item].clustering_text() for item in member_ids],
                        clusters=[(cid, size) for cid, size in sorted(sizes.items())],
                    ),
                    prompt_version=CLUSTER_PROMPT_VERSION,
                    provider=provider,
                )
                cost += _cost_of(response)
                label = parse_cluster_label(str(getattr(response, "text", "")))
            present = {name for item in member_ids for name in extracted[item].present()}
            clusters.append(
                ClusterRecord(
                    cluster_id=cluster_id,
                    size=sizes[cluster_id],
                    label_en=None if label is None else label.label_en,
                    label_ka=None if label is None else label.label_ka,
                    functions_present=tuple(name for name in FUNCTIONS if name in present),
                    partial=cluster_is_partial(
                        [len(extracted[item].present()) for item in member_ids]
                    ),
                    method_version=clusterer.method_version,
                    prompt_version=CLUSTER_PROMPT_VERSION,
                )
            )
    if clusters:
        store.store_frame_clusters(clusters, run_id=run_id)
    if assignments:
        store.assign_frame_clusters(
            [(assignment.segment_id, assignment.topic_id) for assignment in assignments],
            run_id=run_id,
        )
    store.store_topic_status(statuses, run_id=run_id)

    dates = sorted(frame.published_on for frame in frames)
    start = dates[0] if dates else None
    end = dates[-1] if dates else None
    skipped: list[tuple[str, int]] = []
    if below:
        skipped.append(("below threshold", below))
    if undated:
        skipped.append(("undated", undated))
    if deferred:
        skipped.append(("limit", deferred))

    store.finish_run(
        run_id,
        status="ok",
        n_items=len(frames),
        watermark=None if end is None else end.isoformat(),
        error=None,
    )
    return FramingResult(
        run_id=run_id,
        publications_available=len(rows),
        framed=len(frames),
        unparsable=unparsable,
        empty_frames=empty,
        skipped_below_threshold=below,
        skipped_undated=undated,
        skipped=tuple(skipped),
        clusters=tuple(clusters),
        denominator=len(frames),
        outlet_count=len({frame.source_id for frame in frames}),
        start=start,
        end=end,
        cost_usd=round(cost, 6),
        method_version=clusterer.method_version,
        prompt_version=PROMPT_VERSION,
    )


def validate_frames(
    gateway: Gateway,
    store: FrameValidationStore,
    *,
    run_id: str,
    primary_provider: str,
    validator_provider: str,
    sample: int = MIN_VALIDATION_SAMPLE,
) -> FrameValidationResult:
    """Re-label a sample of each frame with a different vendor (FR-4, FR-5).

    Args:
        gateway: LLM gateway.
        store: Persistence holding the run's clusters and members.
        run_id: Framing run to validate.
        primary_provider: Provider that produced the frames.
        validator_provider: Provider that checks them; must be a different vendor (D-010).
        sample: Items per frame the validator judges.

    Returns:
        The agreement achieved and which frames the gate let through.

    Raises:
        VendorConflictError: The validator shares a vendor with the primary (D-010).
        ValidationSampleTooSmallError: ``sample`` is below the floor, or a frame cannot fill it.
        FramingError: The run has no reportable frame to validate.

    Notes:
        The vendor check and the sample floor are both enforced *before* the first call: a validation
        pass that cannot support a claim must not spend money producing one.
    """
    primary_spec = PROVIDER_CHAINS[primary_provider][0]
    validator_spec = PROVIDER_CHAINS[validator_provider][0]
    require_different_vendors(primary_spec, validator_spec)
    if sample < MIN_VALIDATION_SAMPLE:
        raise ValidationSampleTooSmallError(
            f"a validation sample of {sample} is below the {MIN_VALIDATION_SAMPLE} floor; agreement "
            f"over fewer items cannot support a published share (FR-4)"
        )

    clusters = [cluster for cluster in store.frame_clusters(run_id) if cluster.reportable]
    if not clusters:
        raise FramingError(
            f"run {run_id!r} has no reportable frame: a cluster below {MIN_FRAME_SIZE} publications "
            f"or without a label cannot be validated (FR-3)"
        )

    members: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for cluster_id, publication_id, _source_id, text in store.frame_cluster_members(run_id):
        members[cluster_id].append((publication_id, text))
    options = [(cluster.cluster_id, cluster.label_en or "") for cluster in clusters]

    validation_run = store.start_run(
        "frame-validate",
        json.dumps(
            {
                "framing_run": run_id,
                "primary": primary_spec.model,
                "validator": validator_spec.model,
                "sample": sample,
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )

    verdicts: list[tuple[str, int | None, bool]] = []
    updated: list[ClusterRecord] = []
    validated_labels: list[str] = []
    rejected_labels: list[str] = []
    unparsable = 0
    cost = 0.0
    for cluster in clusters:
        label = cluster.label_en or f"cluster {cluster.cluster_id}"
        population = sorted(members.get(cluster.cluster_id, []))
        if len(population) < sample:
            raise ValidationSampleTooSmallError(
                f"frame {label!r} has {len(population)} members and cannot fill a sample of "
                f"{sample}; a short draw is refused, not shrunk silently (FR-4)"
            )
        agreed = 0
        judged = 0
        for publication_id, text in population[:sample]:
            response = gateway.ask(
                build_choice_prompt(options=options, text=text),
                prompt_version=CLUSTER_PROMPT_VERSION,
                provider=validator_provider,
            )
            cost += _cost_of(response)
            choice = parse_cluster_choice(str(getattr(response, "text", "")))
            if choice is None:
                unparsable += 1
                verdicts.append((publication_id, None, False))
                continue
            judged += 1
            same = choice == cluster.cluster_id
            agreed += 1 if same else 0
            verdicts.append((publication_id, choice, same))
        agreement = agreed / judged if judged else 0.0
        gate = ValidationGate(sample_size=judged, agreement=agreement, vendor=validator_spec.vendor)
        passed = gate.is_validated()
        updated.append(
            replace(
                cluster,
                validation_sample=judged,
                agreement=round(agreement, 4),
                validator_model=validator_spec.model,
                validated=passed,
            )
        )
        if passed:
            validated_labels.append(label)
        else:
            rejected_labels.append(label)

    store.store_frame_validation(verdicts, run_id=run_id, validator_model=validator_spec.model)
    store.update_cluster_validation(updated, run_id=run_id)
    store.finish_run(validation_run, status="ok", n_items=len(verdicts), watermark=None, error=None)
    judged_total = sum(1 for _, choice, _ in verdicts if choice is not None)
    agreed_total = sum(1 for _, _, same in verdicts if same)
    return FrameValidationResult(
        run_id=run_id,
        validator_provider=validator_provider,
        validator_model=validator_spec.model,
        sample_size=judged_total,
        agreement=round(agreed_total / judged_total, 4) if judged_total else 0.0,
        validated=tuple(validated_labels),
        not_validated=tuple(rejected_labels),
        unparsable=unparsable,
        cost_usd=round(cost, 6),
    )


def build_shares(
    records: Sequence[ClusterRecord],
    *,
    denominator: int,
    outlet_count: int,
    start: date,
    end: date,
    method_version: str,
    prompt_version: str,
) -> tuple[FrameShare, ...]:
    """Turn validated clusters into shares that carry their scope (FR-7).

    Args:
        records: Cluster records, validated or not.
        denominator: Publications the shares are taken over.
        outlet_count: Outlets represented in the scope.
        start: First date of the scope.
        end: Last date of the scope.
        method_version: Clustering method and version.
        prompt_version: Extraction prompt version.

    Returns:
        One share per frame that cleared the validation gate, largest first.

    Notes:
        An unvalidated frame yields nothing at all. Printing its share with a footnote would still be
        printing an unsupported number.
    """
    shares = [
        FrameShare(
            cluster_id=record.cluster_id,
            label_en=record.label_en or "",
            label_ka=record.label_ka,
            publications=record.size,
            denominator=denominator,
            outlet_count=outlet_count,
            start=start,
            end=end,
            method_version=method_version,
            prompt_version=prompt_version,
            agreement=record.agreement,
            partial=record.partial,
        )
        for record in records
        if record.reportable and record.validated
    ]
    return tuple(sorted(shares, key=lambda share: (-share.publications, share.label_en)))
