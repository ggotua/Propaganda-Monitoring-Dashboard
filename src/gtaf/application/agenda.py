"""Web agenda use case (SPEC-022).

One fit over every outlet together (FR-1), then the arithmetic: which publications carry a body, which
the model left unclassified, which clusters are big enough to be topics, and whether the run may be
reported at all.

The use case owns the *order* of those questions, because the order is the requirement:

1. Read the window's stored publications and the body cache. A publication with no cached body is left
   without a topic and counted, never labelled from its headline (FR-5, D-042).
2. Refuse rather than fit when fewer than :data:`MIN_PUBLICATIONS` publications carry a body (FR-7): no
   ``runs`` row is written, so a refused fit leaves no trace that could be read as a model.
3. Fit once, on the sample :data:`FIT_SAMPLE` selects, and assign **every** publication against that
   model (§4.3 step 5).
4. Demote clusters below :data:`MIN_TOPIC_SIZE_WEB` to outliers, so the outlier rate tells the truth
   about coincidence clusters instead of hiding them (FR-4, §5).
5. Write the assignments, the topics, the run metrics and the per-outlet metrics, then decide
   ``reportable`` (FR-8, FR-9).

Clustering is local (embeddings, UMAP, HDBSCAN); the only paid calls are the topic labels, which is why
the budget is checked **before** the run row exists (FR-15).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

from gtaf.domain.agenda import (
    BOILERPLATE_MAX_NGRAM,
    BOILERPLATE_MAX_OTHER_SHARE,
    BOILERPLATE_MIN_NGRAM,
    BOILERPLATE_MIN_OUTLET_DOCUMENTS,
    BOILERPLATE_MIN_OUTLET_SHARE,
    CLEANING_REPORT_EXAMPLES,
    COHERENCE_HEADLINES_PER_TOPIC,
    COHERENCE_SAMPLE_TOPICS,
    HEADLINES_PER_TOPIC,
    MAX_LABEL_TERMS,
    MIN_LABEL_VALIDATION_SAMPLE,
    MIN_PUBLICATIONS,
    MIN_TOPIC_SIZE_WEB,
    REPRESENTATIVE_PER_TOPIC,
    TEXT_CLEANING_VERSION,
    AgendaRunInfo,
    CleaningExample,
    CoherenceEntry,
    CoherenceHeadline,
    EmbeddingKey,
    HeadlineProvenance,
    OutletBoilerplate,
    OutletCounts,
    OutletDominance,
    RunMetrics,
    ShareRow,
    StoredAgendaRun,
    StoredEmbedding,
    StoredVectors,
    StoredWebTopic,
    TopicDocument,
    WebPublication,
    WebTopicAssignment,
    WebTopicRow,
    WebTopicSummary,
    apply_size_floor,
    assignment_counts,
    balanced_cap,
    body_coverage,
    build_topic_text,
    clean_web_text,
    coherence_entries,
    coherence_entries_from_rows,
    collapse_within_outlet_duplicates,
    detect_outlet_boilerplate,
    duplicate_rate,
    fit_sample,
    is_reportable,
    label_agreement,
    method_version,
    outlet_counts,
    outlet_dominance,
    outlet_dominance_from_mixes,
    outlet_week_cells,
    parse_topic_label,
    reportable_reason,
    representatives_from_vectors,
    sampled_headlines,
    strip_boilerplate_phrases,
    topic_label_prompt,
    validate_fit_sample,
    validate_strategy,
    weekly_shares,
)
from gtaf.domain.framing import week_start
from gtaf.domain.llm import QuotaExceededError

STAGE = "web_topics"
"""``runs.stage`` of an agenda run (FR-2)."""


class InsufficientPublicationsError(RuntimeError):
    """Raised when too few publications in the window carry a body to fit anything (FR-7, exit 2)."""


class BudgetExceededError(RuntimeError):
    """Raised when the label estimate would overshoot the remaining budget (FR-15, exit 2)."""


@dataclass(frozen=True, slots=True)
class LabelCost:
    """What labelling one run is expected to cost (FR-2, FR-15).

    Attributes:
        n_calls: Label calls the run will make, the validation sample included.
        cost_per_call_usd: Price of one call.
    """

    n_calls: int
    cost_per_call_usd: float

    @property
    def estimated_usd(self) -> float:
        """Return the estimated spend."""
        return self.n_calls * self.cost_per_call_usd


class AgendaReader(Protocol):
    """Source of the window's stored publications."""

    def list_window_publications(self, *, start: date, end: date) -> tuple[WebPublication, ...]:
        """Return every publication stored between two days, inclusive."""
        ...


class BodyReader(Protocol):
    """The slice of the body cache the agenda reads (§4.4)."""

    def read(self, publication_id: str) -> str | None:
        """Return a publication's cached body, or None when it was never cached."""
        ...


class WebTopicEngine(Protocol):
    """A clustering engine over publication texts (FR-1)."""

    @property
    def method_version(self) -> str:
        """Version string recorded on every assignment (D-009)."""
        ...

    @property
    def embedding_window(self) -> int:
        """The model's input window in tokens, read from the loaded model (§4.3 step 1)."""
        ...

    def fit(
        self, document_ids: Sequence[str], texts: Sequence[str]
    ) -> tuple[tuple[WebTopicAssignment, ...], tuple[WebTopicSummary, ...]]:
        """Cluster texts: one assignment per input (outliers as ``-1``) and one summary per topic."""
        ...

    def assign(
        self, document_ids: Sequence[str], texts: Sequence[str]
    ) -> tuple[WebTopicAssignment, ...]:
        """Assign documents against the model fitted by the last :meth:`fit`."""
        ...

    def representatives(
        self, assignments: Sequence[WebTopicAssignment], *, per_topic: int = 2
    ) -> dict[int, tuple[str, ...]]:
        """Return each topic's most typical documents, most typical first (FR-A4.6)."""
        ...


class EmbeddingCache(Protocol):
    """Store of publication vectors, so a re-run does not re-embed the corpus (SPEC-022 A3)."""

    def load_embeddings(self, keys: Sequence[EmbeddingKey]) -> dict[str, tuple[float, ...]]:
        """Return ``publication_id -> vector`` for the keys already stored."""
        ...

    def store_embeddings(self, rows: Sequence[StoredEmbedding]) -> int:
        """Write newly embedded vectors, returning how many rows were written."""
        ...


class TopicLabeller(Protocol):
    """The LLM gateway slice that labels topics (§10)."""

    @property
    def model_name(self) -> str:
        """Model id, recorded on the run."""
        ...

    @property
    def cost_per_call_usd(self) -> float:
        """Price of one call."""
        ...

    def remaining_budget_usd(self) -> float:
        """Return the remaining monthly budget."""
        ...

    def label(self, prompt: str) -> str | None:
        """Return the model's reply, or None when the call failed."""
        ...


class AgendaRepository(Protocol):
    """Persistence for an agenda run."""

    def start_run(self, stage: str, params_json: str) -> str:
        """Open a run row and return its id."""
        ...

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        n_items: int,
        watermark: str | None,
        error: str | None,
    ) -> None:
        """Finalise a run row."""
        ...

    def replace_publication_topics(
        self,
        assignments: Sequence[WebTopicAssignment],
        *,
        method_version: str,
        labels: Mapping[int, str | None],
    ) -> int:
        """Replace the current topic generation with one fit's assignments (FR-17, D-013)."""
        ...

    def store_web_topics(self, rows: Sequence[WebTopicRow], *, run_id: str) -> int:
        """Write one row per discovered topic."""
        ...

    def store_web_topic_metrics(self, metrics: RunMetrics, *, run_id: str) -> None:
        """Write the run's metrics row."""
        ...

    def store_web_topic_outlet_metrics(self, rows: Sequence[OutletCounts], *, run_id: str) -> int:
        """Write one row per outlet."""
        ...

    def update_web_topic_labels(
        self, run_id: str, labels: Mapping[int, tuple[str | None, str | None]]
    ) -> int:
        """Complete the staged topic rows with their labels (SPEC-022 A3)."""
        ...

    def update_publication_topic_labels(
        self, method_version: str, labels: Mapping[int, str | None]
    ) -> int:
        """Relabel the stored assignments once the labels exist (SPEC-022 A3)."""
        ...

    def update_web_topic_label_validation(
        self, run_id: str, *, agreement: float | None, validator_model: str | None
    ) -> None:
        """Record the cross-vendor agreement on the staged run row (SPEC-022 A3, FR-17)."""
        ...

    def latest_agenda_run(self) -> AgendaRunInfo | None:
        """Return the newest agenda run's stored figures, or None when there is none."""
        ...

    def agenda_run(self, run_id: str) -> AgendaRunInfo | None:
        """Return one named agenda run's stored figures, or None when that run is not stored.

        A report must be able to name the fit it reads: the newest run is not the run a past report
        was written from once a later fit is stored (D-061).
        """
        ...

    def agenda_topic_labels(self, run_id: str) -> Mapping[int, str | None]:
        """Return ``topic_id -> label_ka`` for one run, ``None`` where the label is missing."""
        ...

    def list_publication_topics(self) -> tuple[tuple[str, int], ...]:
        """Return ``(publication_id, topic_id)`` for the current assignment generation."""
        ...

    def freeze_boilerplate(self, payload: str) -> tuple[str, str]:
        """Store one run's frozen phrase list, returning ``(path, sha256)`` of the stored file.

        The list is what the run stripped, so it must survive the run exactly as measured: a later window that
        measures a different list must not rewrite this one (SPEC-022 §A5.5, D-058).
        """
        ...


@dataclass(frozen=True, slots=True)
class AgendaResult:
    """Outcome of an agenda run.

    Attributes:
        run_id: The ``runs`` row id.
        method_version: Method and strategy recorded on the topics (G-6).
        window_start: First day of the window.
        window_end: Last day, inclusive.
        n_stored: Publications stored in the window.
        n_with_body: Of those, how many had a cached body.
        n_modelled: Publications that entered the model.
        n_outliers: Publications the model left unclassified.
        n_topics: Topics that survived the size floor.
        n_missing_bodies: Publications with no cached body, left without a topic (FR-5).
        n_truncated: Publications the strategy cut at the character cap (§4.3, E19).
        n_duplicates_collapsed: Publications that shared another publication's outlet and text and were fitted as
            one document (FR-A4.3). They still carry their own topic: the count is a fitting saving, not a loss.
        body_coverage: ``n_with_body / n_stored``.
        outlier_rate: ``n_outliers / n_modelled``.
        duplicate_rate: Cross-outlet duplication rate (FR-10).
        reportable: The gate value stored on the run (FR-8, FR-9).
        not_reportable_reason: Why the run is not reportable, or None.
        fit_sample: ``pooled`` or ``balanced``.
        n_fit_sample: Publications the fit itself ran on.
        embedding_window: The model's input window in tokens.
        boilerplate_file: Path of the frozen phrase list the run stripped (§A5.5).
        boilerplate_sha256: Digest of that file, also recorded in the run's parameters.
        outlet_rows: Each outlet's row (FR-6).
        coherence: The G3 sample — the largest topics with their example headlines (FR-18).
        label_agreement: Cross-vendor agreement, or None when the sample was too small (§10).
        dominance: Each topic's largest outlet and its share, for the single-outlet count the G3 review reads
            beside the sample (D-057).
    """

    run_id: str
    method_version: str
    window_start: date
    window_end: date
    n_stored: int
    n_with_body: int
    n_modelled: int
    n_outliers: int
    n_topics: int
    n_missing_bodies: int
    n_truncated: int
    n_duplicates_collapsed: int
    body_coverage: float
    outlier_rate: float
    duplicate_rate: float
    reportable: bool
    not_reportable_reason: str | None
    fit_sample: str
    n_fit_sample: int
    embedding_window: int
    boilerplate_file: str
    boilerplate_sha256: str
    outlet_rows: tuple[OutletCounts, ...]
    coherence: tuple[CoherenceEntry, ...]
    label_agreement: float | None
    dominance: tuple[OutletDominance, ...] = ()
    """Each topic's largest outlet and its share (D-057), in the order
    :func:`gtaf.domain.agenda.outlet_dominance` returns them.
    """

    @property
    def coherence_sample(self) -> int:
        """Return how many topics the G3 sample covers (FR-18)."""
        return len(self.coherence)

    @property
    def truncation_share(self) -> float | None:
        """Return the share of modelled publications the strategy truncated (E19)."""
        return self.n_truncated / self.n_modelled if self.n_modelled else None


def _documents(
    publications: Sequence[WebPublication], bodies: BodyReader
) -> tuple[tuple[TopicDocument, ...], int]:
    """Return the publications that carry a body, and how many did not (FR-5)."""
    documents: list[TopicDocument] = []
    missing = 0
    for publication in publications:
        body = bodies.read(publication.publication_id)
        if not body:
            missing += 1
            continue
        documents.append(
            TopicDocument(
                publication_id=publication.publication_id,
                source_id=publication.source_id,
                title=publication.title,
                body=body,
                published_on=publication.published_on,
            )
        )
    return tuple(documents), missing


def _texts(documents: Sequence[TopicDocument], *, strategy: str) -> tuple[dict[str, str], int]:
    """Render every document's text for the given strategy; return texts and truncation count."""
    texts: dict[str, str] = {}
    truncated = 0
    for document in documents:
        rendered = build_topic_text(document.title, document.body, strategy=strategy)
        texts[document.publication_id] = rendered.text
        if rendered.truncated:
            truncated += 1
    return texts, truncated


def strip_outlet_boilerplate(
    texts: Mapping[str, str], documents: Sequence[TopicDocument]
) -> tuple[dict[str, str], tuple[OutletBoilerplate, ...], int]:
    """Remove each outlet's measured boilerplate before the model sees the text (SPEC-022 A5, FR-A5.3).

    Args:
        texts: Rendered text per publication, as :func:`_texts` returned it.
        documents: Every publication with a body, so each text knows its outlet.

    Returns:
        The stripped texts, the measurement per outlet, and how many texts changed. The last figure is what the
        run records: a rule that quietly matched nothing would otherwise look like a rule that worked.

    Notes:
        The phrases are measured on the *whole window*, then applied per outlet: GPB's section label is stripped
        from GPB's text, never from a phrase another outlet also uses — such a phrase never qualifies (FR-A5.1).
        Measurement happens before deduplication, so the duplicate rule (FR-A4.3) is unchanged by A5. An outlet
        below :data:`~gtaf.domain.agenda.BOILERPLATE_MIN_OUTLET_DOCUMENTS` comes back unmeasured with no phrases,
        so its texts pass through whole: the floor is what stops a one-document outlet from being stripped blank.
    """
    by_outlet: dict[str, list[str]] = {}
    outlet_of: dict[str, str] = {}
    for document in documents:
        by_outlet.setdefault(document.source_id, []).append(texts[document.publication_id])
        outlet_of[document.publication_id] = document.source_id
    boilerplate = detect_outlet_boilerplate(by_outlet)
    phrases_by_outlet = {
        row.source_id: [phrase.tokens for phrase in row.phrases] for row in boilerplate
    }
    stripped: dict[str, str] = {}
    changed = 0
    for publication_id, text in texts.items():
        phrases = phrases_by_outlet.get(outlet_of.get(publication_id, ""), [])
        without = strip_boilerplate_phrases(text, phrases)
        stripped[publication_id] = without
        if without != text:
            changed += 1
    return stripped, boilerplate, changed


def measure_outlet_boilerplate(
    publications: Sequence[WebPublication], bodies: BodyReader
) -> tuple[OutletBoilerplate, ...]:
    """Measure each outlet's boilerplate over the window's cleaned text (SPEC-022 A5, FR-A5.1).

    Args:
        publications: Stored publications in the window.
        bodies: Body cache, read-only.

    Returns:
        One row per outlet that has a publication with a body, with the phrases the window measured.

    Notes:
        The text measured is the cleaned title plus the whole cleaned body — the ``chunk_mean`` rendering, which is
        the fullest text a fit reads. A ``title_lead`` fit cuts the body at 1,200 characters first and measures on
        what it kept; the run records the phrases it actually stripped, so the two are never confused.
    """
    by_outlet: dict[str, list[str]] = {}
    for publication in publications:
        body = bodies.read(publication.publication_id)
        if not body:
            continue
        rendered = build_topic_text(publication.title, body, strategy="chunk_mean")
        by_outlet.setdefault(publication.source_id, []).append(rendered.text)
    return detect_outlet_boilerplate(by_outlet)


def _headlines_by_topic(
    assignments: Sequence[WebTopicAssignment],
    documents: Sequence[TopicDocument],
    *,
    limit: int = HEADLINES_PER_TOPIC,
) -> dict[int, list[str]]:
    """Return each topic's example headlines, in document order (§10)."""
    titles = {document.publication_id: document.title for document in documents}
    headlines: dict[int, list[str]] = {}
    for assignment in assignments:
        if assignment.topic_id < 0:
            continue
        bucket = headlines.setdefault(assignment.topic_id, [])
        title = titles.get(assignment.publication_id)
        if title is not None and len(bucket) < limit:
            bucket.append(title)
    return headlines


def _expand_assignments(
    assignments: Sequence[WebTopicAssignment],
    canonical: Mapping[str, str],
    documents: Sequence[TopicDocument],
) -> tuple[WebTopicAssignment, ...]:
    """Return one assignment per publication, duplicates inheriting their canonical document's topic (FR-A4.3).

    Args:
        assignments: What the engine produced for the documents it was given (one per canonical document).
        canonical: ``publication_id -> canonical_id`` for every publication in the window.
        documents: Every publication with a body, in the reader's order.

    Returns:
        One assignment per publication, so nothing leaves the model unclassified merely because it repeated
        another publication's text.

    Raises:
        RuntimeError: When the model returned nothing for a document's canonical row. That is a broken seam, not
            data: guessing a topic here would put a publication in a cluster it was never compared with.
    """
    by_id = {assignment.publication_id: assignment for assignment in assignments}
    expanded: list[WebTopicAssignment] = []
    for document in documents:
        source = by_id.get(canonical.get(document.publication_id, document.publication_id))
        if source is None:
            raise RuntimeError(
                f"the fit returned no assignment for {document.publication_id} "
                f"(canonical {canonical.get(document.publication_id, document.publication_id)!r})"
            )
        expanded.append(
            WebTopicAssignment(
                publication_id=document.publication_id,
                topic_id=source.topic_id,
                probability=source.probability
                if document.publication_id == source.publication_id
                else None,
            )
        )
    return tuple(expanded)


def label_ceiling_estimate(
    n_documents: int,
    *,
    cost_per_call_usd: float,
    validation_calls: int = MIN_LABEL_VALIDATION_SAMPLE,
) -> LabelCost:
    """Return the pre-flight label estimate checked before the run row exists (FR-15, E25).

    Args:
        n_documents: Publications the run will model.
        cost_per_call_usd: Price of one call.
        validation_calls: Second-vendor calls the run plans.

    Returns:
        The ceiling estimate.

    Notes:
        The number of topics is unknown until the fit has run, and FR-15 requires the refusal to happen
        *before* the run is opened. The estimate therefore uses the pathological ceiling of one label per
        modelled publication — the most calls any fit could make — so a run that passes the check cannot
        overshoot its budget afterwards.
    """
    return LabelCost(n_calls=n_documents + validation_calls, cost_per_call_usd=cost_per_call_usd)


def _labels_for(
    topics: Sequence[WebTopicSummary],
    headlines: Mapping[int, list[str]],
    labeller: TopicLabeller | None,
) -> dict[int, tuple[str | None, str | None]]:
    """Label each surviving topic, storing ``(None, None)`` when there is no labeller (FR-16)."""
    labels: dict[int, tuple[str | None, str | None]] = {}
    for summary in topics:
        if labeller is None:
            labels[summary.topic_id] = (None, None)
            continue
        prompt = topic_label_prompt(
            summary.keywords[:MAX_LABEL_TERMS], headlines.get(summary.topic_id, [])
        )
        labels[summary.topic_id] = parse_topic_label(labeller.label(prompt))
    return labels


def cleaning_examples(
    publications: Sequence[WebPublication],
    bodies: BodyReader,
    *,
    limit: int = CLEANING_REPORT_EXAMPLES,
) -> tuple[CleaningExample, ...]:
    """Return up to ``limit`` publications whose text the A4 cleaner changed (FR-A4.1).

    Args:
        publications: Stored publications, in the reader's order.
        bodies: Body cache; a publication without a body is skipped, not guessed at (FR-5).
        limit: How many examples to return.

    Returns:
        The examples, each with the stored title and body, the cleaned pair and what was removed.

    Notes:
        Only a publication that actually changed is shown: a report of twenty pairs where nineteen are identical
        would say the cleaner does nothing, and it would hide the one case that matters. The comparison is made on
        the whole document, so a change past the part the file quotes still counts; the quoting itself is the
        renderer's job (:data:`CLEANING_REPORT_CHARS`).
    """
    examples: list[CleaningExample] = []
    for publication in publications:
        if len(examples) >= limit:
            break
        body = bodies.read(publication.publication_id)
        if not body:
            continue
        title_clean = clean_web_text(publication.title)
        body_clean = clean_web_text(body)
        cleaned_title = title_clean.text or " ".join(publication.title.split())
        if cleaned_title == publication.title and body_clean.text == body:
            continue
        examples.append(
            CleaningExample(
                publication_id=publication.publication_id,
                source_id=publication.source_id,
                published_on=publication.published_on,
                before_title=publication.title,
                after_title=cleaned_title,
                before_body=body,
                after_body=body_clean.text,
                removed=title_clean.removed + body_clean.removed,
            )
        )
    return tuple(examples)


def boilerplate_payload(
    boilerplate: Sequence[OutletBoilerplate], *, window_start: date, window_end: date
) -> str:
    """Render one window's phrase list as the JSON frozen with its run (SPEC-022 §A5.5, FR-A5.2).

    Args:
        boilerplate: The measurement the fit is about to strip.
        window_start: First day of the window.
        window_end: Last day, inclusive.

    Returns:
        Deterministic JSON — outlets in ``source_id`` order, sorted keys, no floats rounded — so the same window
        measured twice produces the same bytes and therefore the same sha256.

    Notes:
        The payload carries the thresholds it was measured under, not just the phrases: a list read a year from now
        must say which rule selected it, or the only honest answer to \"why is this phrase gone\" is a guess. The
        hash of these bytes is what ``runs.params_json`` records, so the file a run cites can be checked against
        the run that cites it.
    """
    payload = {
        "text_cleaning": TEXT_CLEANING_VERSION,
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "thresholds": {
            "min_outlet_share": BOILERPLATE_MIN_OUTLET_SHARE,
            "max_other_share": BOILERPLATE_MAX_OTHER_SHARE,
            "min_outlet_documents": BOILERPLATE_MIN_OUTLET_DOCUMENTS,
            "min_ngram": BOILERPLATE_MIN_NGRAM,
            "max_ngram": BOILERPLATE_MAX_NGRAM,
        },
        "outlets": [
            {
                "source_id": row.source_id,
                "n_documents": row.n_documents,
                "measured": row.measured,
                "phrases": [
                    {
                        "tokens": list(phrase.tokens),
                        "n_documents": phrase.n_documents,
                        "n_outlet_documents": phrase.n_outlet_documents,
                        "share": phrase.share,
                        "other_max_documents": phrase.other_max_documents,
                        "other_max_share": phrase.other_max_share,
                    }
                    for phrase in row.phrases
                ],
            }
            for row in sorted(boilerplate, key=lambda item: item.source_id)
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def run_agenda(
    reader: AgendaReader,
    bodies: BodyReader,
    engine: WebTopicEngine,
    repo: AgendaRepository,
    *,
    start: date,
    end: date,
    strategy: str = "title_lead",
    fit_sample_kind: str = "pooled",
    labeller: TopicLabeller | None = None,
    validator: TopicLabeller | None = None,
    min_publications: int = MIN_PUBLICATIONS,
    min_topic_size: int = MIN_TOPIC_SIZE_WEB,
    model_id: str | None = None,
    chunker_version: int | None = None,
) -> AgendaResult:
    """Fit one topic model over the window's web publications and store the agenda (FR-1…FR-10).

    Args:
        reader: Stored-publication source for the window.
        bodies: Body cache.
        engine: Clustering engine.
        repo: Persistence.
        start: First day of the window.
        end: Last day, inclusive.
        strategy: §4.3 text strategy (``title_lead``, ``chunk_mean``, ``title_only``).
        fit_sample_kind: ``pooled`` or ``balanced`` (§4.3 step 5).
        labeller: Optional labeller for ka/en topic names; absent labels are stored ``NULL`` (FR-16).
        validator: Optional second vendor for the cross-vendor agreement (FR-17).
        min_publications: Publications **with body** required before fitting (FR-7).
        min_topic_size: Cluster size below which a cluster is an outlier (§5).
        model_id: The embedding model the engine loaded, recorded so a rebuild can find the vectors the run
            computed (A3, FR-A4.6). None when the caller does not know it.
        chunker_version: The windowing rule those vectors were computed under, recorded for the same reason.

    Returns:
        A summary of the run.

    Raises:
        ValueError: When the strategy or the fit sample is unknown.
        InsufficientPublicationsError: When fewer than ``min_publications`` carry a body (FR-7). No run
            row is written, so a refused fit is not visible as a model.
        BudgetExceededError: When the label ceiling estimate exceeds the remaining budget (FR-15). No
            run row is written either.

    Notes:
        Publications without a cached body are counted and left without a topic; no title-derived text
        stands in for them (FR-5). The whole corpus is assigned even when the fit ran on a sample, so the
        only thing that changes between ``pooled`` and ``balanced`` is the fit itself (§4.3 step 5).
    """
    validate_strategy(strategy)
    validate_fit_sample(fit_sample_kind)

    publications = reader.list_window_publications(start=start, end=end)
    documents, n_missing = _documents(publications, bodies)
    n_stored = len(publications)
    if len(documents) < min_publications:
        raise InsufficientPublicationsError(
            f"only {len(documents)} publications with body text in {start}..{end}; a fit needs at least "
            f"{min_publications} ({n_missing} of {n_stored} stored publications have no cached body). "
            f"Collect and back-fill bodies first (gtaf ingest-web --bodies)."
        )

    if labeller is not None:
        estimate = label_ceiling_estimate(
            len(documents), cost_per_call_usd=labeller.cost_per_call_usd
        )
        remaining = labeller.remaining_budget_usd()
        if estimate.estimated_usd > remaining:
            raise BudgetExceededError(
                f"labelling this run would cost at most USD {estimate.estimated_usd:.4f} "
                f"({estimate.n_calls} calls at USD {estimate.cost_per_call_usd:.5f}); remaining budget is "
                f"USD {remaining:.4f}. Refused before opening a run (FR-15)."
            )

    version = method_version(engine.method_version, strategy)
    # One document per distinct text per outlet (A4, FR-A4.3): the fit sees the corpus, not its repetitions, while
    # every publication still receives a topic through `canonical`.
    unique, canonical = collapse_within_outlet_duplicates(documents)
    n_duplicates_collapsed = len(documents) - len(unique)
    unique_by_outlet: dict[str, int] = {}
    for document in unique:
        unique_by_outlet[document.source_id] = unique_by_outlet.get(document.source_id, 0) + 1
    balanced = balanced_cap(unique_by_outlet) if fit_sample_kind == "balanced" else None

    texts, n_truncated = _texts(documents, strategy=strategy)
    texts, boilerplate, boilerplate_changed = strip_outlet_boilerplate(texts, documents)
    # The list this run strips is frozen before the run opens, so the file exists for every run row that cites it
    # (§A5.5, D-058): a phrase list measured by a later window must never be read as this run's.
    boilerplate_file, boilerplate_sha256 = repo.freeze_boilerplate(
        boilerplate_payload(boilerplate, window_start=start, window_end=end)
    )

    params = json.dumps(
        {
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "strategy": strategy,
            "fit_sample": fit_sample_kind,
            "balanced_cap": balanced,
            "method_version": version,
            "text_cleaning": TEXT_CLEANING_VERSION,
            "boilerplate_file": boilerplate_file,
            "boilerplate_sha256": boilerplate_sha256,
            "boilerplate_phrases": {
                row.source_id: len(row.phrases) for row in boilerplate if row.phrases
            },
            "boilerplate_texts_changed": boilerplate_changed,
            "n_stored": n_stored,
            "n_with_body": len(documents),
            "n_unique_documents": len(unique),
            "n_within_outlet_duplicates": n_duplicates_collapsed,
            "min_publications": min_publications,
            "min_topic_size": min_topic_size,
            "model_id": model_id,
            "chunker_version": chunker_version,
        },
        sort_keys=True,
    )
    run_id = repo.start_run(STAGE, params)

    try:
        sample = fit_sample(unique, fit_sample_kind=fit_sample_kind, cap=balanced)
        fitted, summaries = engine.fit(
            [document.publication_id for document in sample],
            [texts[document.publication_id] for document in sample],
        )
        if fit_sample_kind == "pooled":
            modelled = fitted
        else:
            modelled = engine.assign(
                [document.publication_id for document in unique],
                [texts[document.publication_id] for document in unique],
            )
        assignments = _expand_assignments(modelled, canonical, documents)
        topics, assignments = apply_size_floor(summaries, assignments, minimum=min_topic_size)
        counts = assignment_counts(assignments)

        n_modelled = len(assignments)
        n_outliers = sum(1 for a in assignments if a.topic_id < 0)
        coverage = body_coverage(n_stored, len(documents))
        outlier_share = n_outliers / n_modelled if n_modelled else 0.0
        reportable = is_reportable(body_coverage_share=coverage, outlier_share=outlier_share)
        reason = reportable_reason(body_coverage_share=coverage, outlier_share=outlier_share)
        outlet_rows = outlet_counts(publications, documents, assignments)
        # The single-outlet count the G3 review reads (D-057): counted from the same assignments the sample is
        # built from, so the file and the console line cannot disagree.
        dominance = outlet_dominance(assignments, documents)

        # Staged write (A3): everything the clustering produced is durable *before* the first provider
        # call. Two pilot fits were lost at the label call; a failed label must cost the labels only.
        repo.store_web_topics(
            [
                WebTopicRow(
                    topic_id=summary.topic_id,
                    label_ka=None,
                    label_en=None,
                    keywords=summary.keywords,
                    n_publications=counts.get(summary.topic_id, 0),
                    n_fit_sample=summary.n_fit_sample,
                    method_version=version,
                )
                for summary in topics
            ],
            run_id=run_id,
        )
        repo.replace_publication_topics(assignments, method_version=version, labels={})
        # The sample's size is decided by the topics, not by the labels, so it is known before the
        # provider is asked: nothing in this row changes when the labels arrive (A3).
        sample_size = min(len(topics), COHERENCE_SAMPLE_TOPICS)
        metrics = RunMetrics(
            window_start=start,
            window_end=end,
            n_stored=n_stored,
            n_with_body=len(documents),
            n_modelled=n_modelled,
            n_outliers=n_outliers,
            outlier_rate=outlier_share,
            body_coverage=coverage,
            duplicate_rate=duplicate_rate(publications),
            embedding_window=engine.embedding_window,
            truncation_share=(n_truncated / n_modelled) if n_modelled else None,
            reportable=reportable,
            coherence_sample=sample_size,
            label_agreement=None,
            label_validator_model=None,
        )
        repo.store_web_topic_metrics(metrics, run_id=run_id)
        repo.store_web_topic_outlet_metrics(outlet_rows, run_id=run_id)

        # Labels last: they are the only part that can fail for a reason outside this machine.
        headlines = _headlines_by_topic(assignments, documents)
        labels = _labels_for(topics, headlines, labeller)
        primary_labels = {topic_id: labels[topic_id][0] for topic_id in labels}
        if labels:
            repo.update_web_topic_labels(run_id, labels)
            repo.update_publication_topic_labels(version, primary_labels)

        validator_labels: dict[int, str | None] = {}
        validator_model: str | None = None
        sampled_topics: tuple[int, ...] = ()
        if labeller is not None and validator is not None and topics:
            sampled_topics = tuple(
                topic_id
                for topic_id, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[
                    :MIN_LABEL_VALIDATION_SAMPLE
                ]
            )
            by_id = {summary.topic_id: summary for summary in topics}
            for topic_id in sampled_topics:
                summary = by_id[topic_id]
                reply = validator.label(
                    topic_label_prompt(
                        summary.keywords[:MAX_LABEL_TERMS], headlines.get(topic_id, [])
                    )
                )
                validator_labels[topic_id] = parse_topic_label(reply)[0]
            validator_model = validator.model_name

        agreement = (
            label_agreement(primary_labels, validator_labels, sampled=sampled_topics)
            if sampled_topics
            else None
        )
        if sampled_topics:
            repo.update_web_topic_label_validation(
                run_id, agreement=agreement, validator_model=validator_model
            )
        entries = coherence_entries(
            topics,
            assignments,
            documents,
            primary_labels,
            limit=COHERENCE_SAMPLE_TOPICS,
            representatives=engine.representatives(assignments, per_topic=REPRESENTATIVE_PER_TOPIC),
        )
    except Exception as exc:
        repo.finish_run(
            run_id,
            status="failed",
            n_items=0,
            watermark=None,
            error=f"{type(exc).__name__}: {exc}"[:500],
        )
        raise

    repo.finish_run(run_id, status="ok", n_items=n_modelled, watermark=end.isoformat(), error=None)
    return AgendaResult(
        run_id=run_id,
        method_version=version,
        window_start=start,
        window_end=end,
        n_stored=n_stored,
        n_with_body=len(documents),
        n_modelled=n_modelled,
        n_outliers=n_outliers,
        n_topics=len(topics),
        n_missing_bodies=n_missing,
        n_truncated=n_truncated,
        n_duplicates_collapsed=n_duplicates_collapsed,
        body_coverage=coverage,
        outlier_rate=outlier_share,
        duplicate_rate=metrics.duplicate_rate,
        reportable=reportable,
        not_reportable_reason=reason,
        fit_sample=fit_sample_kind,
        n_fit_sample=len(sample),
        embedding_window=engine.embedding_window,
        boilerplate_file=boilerplate_file,
        boilerplate_sha256=boilerplate_sha256,
        outlet_rows=outlet_rows,
        coherence=entries,
        label_agreement=agreement,
        dominance=dominance,
    )


class NotReportableError(RuntimeError):
    """Raised when a run's own gates say its shares may not be printed (FR-8, FR-13)."""


@dataclass(frozen=True, slots=True)
class SharesResult:
    """Outcome of ``agenda-shares``: one week's per-outlet shares (FR-12…FR-14).

    Attributes:
        run_id: The agenda run the assignments belong to.
        method_version: Method the printed numbers carry (G-6).
        week: Monday of the week the command was asked about.
        reportable: The gate value read off the run, never recomputed here.
        rows: One row per topic per outlet-week plus the unclassified remainder.
        unlabelled_topics: Topics that would print as ``topic <id>`` because no label survived.
    """

    run_id: str
    method_version: str
    week: date
    reportable: bool
    rows: tuple[ShareRow, ...]
    unlabelled_topics: tuple[int, ...]


def agenda_shares(
    reader: AgendaReader,
    repo: AgendaRepository,
    *,
    week: date,
    run_id: str | None = None,
) -> SharesResult:
    """Compute one week's per-outlet topic shares from a stored agenda (FR-12…FR-14).

    Args:
        reader: Stored-publication source.
        repo: Persistence, for the run, its labels and the current assignments.
        week: Any day of the week to print; the Monday is derived from it.
        run_id: The run to read, or None for the newest stored run. A report names the fit it reads,
            so a later fit cannot silently change a figure that was already written (D-061).

    Returns:
        The week's share rows for every outlet that stored a publication in it.

    Raises:
        NotReportableError: When the run stored ``reportable = false`` (FR-13). A run whose body
            coverage or outlier rate failed its own gates describes coverage, not shares, and printing
            the percentages anyway is exactly what §3 forbids.
        LookupError: When no agenda run is stored, or the named run is not.

    Notes:
        The denominator is the outlet-week stored count, not the period total and not the modelled count
        (G-7): the unclassified remainder appears as its own row so the shares of an outlet-week
        add up to 1 and the body-coverage gap stays visible instead of being divided away.
    """
    if run_id is None:
        info = repo.latest_agenda_run()
        if info is None:
            raise LookupError("no agenda run is stored; run `gtaf agenda` first")
    else:
        info = repo.agenda_run(run_id)
        if info is None:
            raise LookupError(f"run {run_id} is not a stored agenda run")
    if week < info.window_start or week > info.window_end:
        raise LookupError(
            f"{week} is outside run {info.run_id}'s window {info.window_start}..{info.window_end}; "
            f"agenda-shares reads a stored fit, and that fit does not cover this week"
        )
    if not info.reportable:
        raise NotReportableError(
            f"run {info.run_id} is not reportable (body coverage {info.body_coverage:.2f}, outlier "
            f"rate {info.outlier_rate:.2f}); it describes coverage, not shares. Refusing to print "
            f"percentages from it (FR-13)."
        )

    monday = week_start(week)
    publications = reader.list_window_publications(start=monday, end=monday + timedelta(days=6))
    stored_ids = {publication.publication_id for publication in publications}
    assignments = tuple(
        WebTopicAssignment(publication_id=publication_id, topic_id=topic_id)
        for publication_id, topic_id in repo.list_publication_topics()
        if publication_id in stored_ids
    )
    labels = repo.agenda_topic_labels(info.run_id)
    rows = weekly_shares(outlet_week_cells(assignments, publications), labels)
    printed = {row.topic_id for row in rows if row.topic_id is not None}
    return SharesResult(
        run_id=info.run_id,
        method_version=info.method_version,
        week=monday,
        reportable=info.reportable,
        rows=rows,
        unlabelled_topics=tuple(
            sorted(topic_id for topic_id in printed if not labels.get(topic_id))
        ),
    )


class CoherenceStore(Protocol):
    """The read-only slice of the repository the sample rebuild needs (A1)."""

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return the named run (or the newest), or None when no agenda run is stored."""
        ...

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return the run's topics, each with its window size and its fit-sample size."""
        ...

    def stored_topic_headlines(
        self, run_id: str, *, limit_per_topic: int
    ) -> dict[int, tuple[CoherenceHeadline, ...]]:
        """Return ``topic_id -> headlines``, newest first, at most ``limit_per_topic`` each."""
        ...

    def stored_topic_outlets(self, run_id: str) -> dict[int, dict[str, int]]:
        """Return ``topic_id -> {source_id: publications}`` from the run's stored assignments (D-057)."""
        ...

    def stored_topic_members(self, run_id: str) -> dict[int, tuple[TopicDocument, ...]]:
        """Return ``topic_id -> its assigned publications``, so the sample can be drawn from them (A4)."""
        ...

    def stored_topic_vectors(self, run_id: str) -> StoredVectors | None:
        """Return the vectors the run was fitted with, per topic, or None when unattributable (A3)."""
        ...


@dataclass(frozen=True, slots=True)
class StoredCoherence:
    """A coherence sample rebuilt from a stored run, with no refit (SPEC-022 A1).

    Attributes:
        run_id: The run the sample describes.
        method_version: Method and strategy recorded on that run (G-6).
        window_start: First day of the fitted window.
        window_end: Last day, inclusive.
        n_topics: Topics the run stored, so a short sample is visible as a shortfall.
        entries: The sample, largest topic first.
        dominance: Each topic's largest outlet and its share, counted from the stored assignments (D-057) —
            the single-outlet count the G3 review reads, available without a refit.
        provenance: The model and chunking rule whose stored vectors judged the representatives, with how many
            sampled topics fell back to *newest*; None when no stored vector could be attributed to the run
            (FR-A4.6, FR-A4.7).
    """

    run_id: str
    method_version: str
    window_start: date
    window_end: date
    n_topics: int
    entries: tuple[CoherenceEntry, ...]
    dominance: tuple[OutletDominance, ...] = ()
    provenance: HeadlineProvenance | None = None


def coherence_from_store(
    store: CoherenceStore,
    *,
    run_id: str | None = None,
    limit: int = COHERENCE_SAMPLE_TOPICS,
) -> StoredCoherence:
    """Rebuild the G3 coherence sample from a stored run without fitting anything (SPEC-022 A1).

    Args:
        store: Read-only access to the run, its topics and its assignments.
        run_id: The run to rebuild; None reads the newest stored agenda run.
        limit: Topics to cover (FR-18's twenty).

    Returns:
        The sample, with both sizes per topic and the same headline caps a fresh fit would give.

    Raises:
        LookupError: When no agenda run is stored, or the named one does not exist.

    Notes:
        Exists because a fit costs hours and its labels cost a provider call: correcting how a figure
        is presented must not require re-running the model (the pilot fit took 114 minutes). The
        sizes come from the stored assignments, so a run whose ``n_publications`` was written from
        the fit sample still prints the window's real counts. The outlet mix and the single-outlet count
        (D-057) are counted from the same stored assignments, so a rebuilt sample reports them exactly as
        the fit that produced the run would have — the count is presentation, not a new fit (A1).

        The headlines are drawn by :func:`gtaf.domain.agenda.sampled_headlines`, the same function a fit
        uses, and judged with the vectors the run stored (A3): two representative documents nearest each
        topic's centre, then five random ones. Only a topic whose publications carry no stored vector falls
        back to newest-first headlines, and :attr:`StoredCoherence.provenance` counts those so the file can
        say how many (FR-A4.6, FR-A4.7).
    """
    info = store.stored_agenda_run(run_id)
    if info is None:
        raise LookupError(
            f"run {run_id} is not a stored agenda run"
            if run_id
            else "no agenda run is stored; run `gtaf agenda` first"
        )
    topics = store.stored_web_topics(info.run_id)
    members = store.stored_topic_members(info.run_id)
    vectors = store.stored_topic_vectors(info.run_id)
    by_topic: Mapping[int, Mapping[str, Sequence[float]]] = (
        vectors.by_topic if vectors is not None else {}
    )
    sampled = [
        row.topic_id for row in sorted(topics, key=lambda t: (-t.n_assignments, t.topic_id))[:limit]
    ]
    judged = {topic_id: members[topic_id] for topic_id in sampled if by_topic.get(topic_id)}
    unjudged = [topic_id for topic_id in sampled if topic_id not in judged]
    headlines = sampled_headlines(
        judged,
        representatives=representatives_from_vectors(
            {topic_id: by_topic[topic_id] for topic_id in judged},
            per_topic=REPRESENTATIVE_PER_TOPIC,
        ),
    )
    if unjudged:
        newest = store.stored_topic_headlines(
            info.run_id, limit_per_topic=COHERENCE_HEADLINES_PER_TOPIC
        )
        headlines.update({topic_id: newest.get(topic_id, ()) for topic_id in unjudged})
    outlet_mixes = store.stored_topic_outlets(info.run_id)
    return StoredCoherence(
        run_id=info.run_id,
        method_version=info.method_version,
        window_start=info.window_start,
        window_end=info.window_end,
        n_topics=info.n_topics,
        entries=coherence_entries_from_rows(
            topics,
            headlines,
            outlet_mix={
                topic_id: tuple(sorted(counts.items(), key=lambda item: (-item[1], item[0])))
                for topic_id, counts in outlet_mixes.items()
            },
            limit=limit,
        ),
        dominance=outlet_dominance_from_mixes(outlet_mixes),
        provenance=(
            HeadlineProvenance(
                model_id=vectors.model_id,
                chunker_version=vectors.chunker_version,
                n_judged=len(judged),
                n_unjudged=len(unjudged),
            )
            if vectors is not None
            else None
        ),
    )


class StoredLabelStore(Protocol):
    """The persistence relabelling a stored run needs (SPEC-022 §10)."""

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return the named run (or the newest), or None when no agenda run is stored."""
        ...

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return the run's topics with their stored keywords and sizes."""
        ...

    def stored_topic_headlines(
        self, run_id: str, *, limit_per_topic: int
    ) -> dict[int, tuple[CoherenceHeadline, ...]]:
        """Return ``topic_id -> headlines``, newest first, at most ``limit_per_topic`` each."""
        ...

    def update_web_topic_labels(
        self, run_id: str, labels: Mapping[int, tuple[str | None, str | None]]
    ) -> int:
        """Write the labels onto the run's topics."""
        ...

    def update_publication_topic_labels(
        self, method_version: str, labels: Mapping[int, str | None]
    ) -> int:
        """Write the labels the stored assignments carry."""
        ...

    def update_web_topic_label_validation(
        self, run_id: str, *, agreement: float | None, validator_model: str | None
    ) -> None:
        """Record the cross-vendor agreement on the run (FR-17)."""
        ...


@dataclass(frozen=True, slots=True)
class StoredLabelResult:
    """Outcome of labelling a stored run without refitting it (SPEC-022 §10).

    Attributes:
        run_id: The run that was labelled.
        labelled: Topics that received a label in this pass.
        skipped: Topics that were asked about but whose reply was unusable; they stay NULL (FR-16).
        n_topics: Topics the run stores, so the unlabelled remainder is visible without arithmetic.
        agreement: Cross-vendor agreement over the re-labelled sample, or None when not measured.
        validator_model: Model that answered the validation calls, or None when no vendor was asked.
        n_validated: Topics the second vendor actually re-labelled.
    """

    run_id: str
    labelled: int
    skipped: int
    n_topics: int
    agreement: float | None = None
    validator_model: str | None = None
    n_validated: int = 0


def _label_prompt_for(
    topic: StoredWebTopic, headlines: Mapping[int, tuple[CoherenceHeadline, ...]]
) -> str:
    """Render the fit's own labelling prompt from a stored topic and its stored headlines (§10)."""
    return topic_label_prompt(
        topic.keywords[:MAX_LABEL_TERMS],
        [headline.title for headline in headlines.get(topic.topic_id, ())],
    )


def label_stored_topics(
    store: StoredLabelStore,
    labeller: TopicLabeller,
    *,
    validator: TopicLabeller | None = None,
    run_id: str | None = None,
    relabel: bool = False,
    validation_topics: int = COHERENCE_SAMPLE_TOPICS,
) -> StoredLabelResult:
    """Name a stored run's topics through the gateway, without fitting anything (SPEC-022 §10).

    Args:
        store: The stored run, its topics and its assignments.
        labeller: Primary labeller (the fit's :class:`TopicLabeller` slice).
        validator: Second-vendor labeller for the cross-vendor check (FR-17), or None.
        run_id: The run to label; None labels the newest stored agenda run.
        relabel: Ask again for topics that already carry a label; by default a stored label is kept.
        validation_topics: Largest topics the second vendor re-labels (FR-18's twenty).

    Returns:
        What was labelled, what was skipped, and the agreement when it could be measured.

    Raises:
        LookupError: When the named run is not stored, or stores no topics.
        BudgetExceededError: When the worst-case price of this pass exceeds the remaining budget
            (FR-15). Raised before the first call, so a refusal spends nothing.

    Notes:
        The pilot fit wrote ``label_ka`` NULL for all 122 topics: labels are produced inside a fit and
        nothing could label the stored rows afterwards. This is that missing step, and it is a
        labelling pass, not a method change — it rewrites two columns of an existing run and never
        touches its assignments, vectors or metrics (A1).

        The prompt is the fit's own (:func:`gtaf.domain.agenda.topic_label_prompt`) fed from the stored
        top terms and the run's own newest headlines, so a label produced here answers the same question
        the fit would have asked. An unusable reply stores nothing: the column stays NULL rather than
        carrying a guess (FR-16).

        A second vendor that runs out of quota stops the check instead of failing the pass — the primary
        labels are already stored and the agreement is reported as not measured, not as zero (FR-17).
    """
    info = store.stored_agenda_run(run_id)
    if info is None:
        raise LookupError(
            f"run {run_id} is not a stored agenda run"
            if run_id
            else "no agenda run is stored; run `gtaf agenda` first"
        )
    topics = store.stored_web_topics(info.run_id)
    if not topics:
        raise LookupError(f"run {info.run_id} stores no topics to label")

    pending = [topic for topic in topics if relabel or not topic.label]
    planned = len(pending) + (min(validation_topics, len(topics)) if validator is not None else 0)
    estimate_usd = planned * labeller.cost_per_call_usd
    remaining = labeller.remaining_budget_usd()
    if estimate_usd > remaining:
        raise BudgetExceededError(
            f"labelling {len(pending)} topic(s) of run {info.run_id} would cost at most "
            f"USD {estimate_usd:.4f} ({planned} calls at USD {labeller.cost_per_call_usd:.5f}); "
            f"remaining budget is USD {remaining:.4f}. Refused before the first call (FR-15)."
        )

    headlines = (
        store.stored_topic_headlines(info.run_id, limit_per_topic=HEADLINES_PER_TOPIC)
        if pending
        else {}
    )
    labels: dict[int, tuple[str | None, str | None]] = {}
    skipped = 0
    for topic in pending:
        label_ka, label_en = parse_topic_label(labeller.label(_label_prompt_for(topic, headlines)))
        if label_ka is None:
            skipped += 1
            continue
        labels[topic.topic_id] = (label_ka, label_en)
    if labels:
        store.update_web_topic_labels(info.run_id, labels)
        store.update_publication_topic_labels(
            info.method_version, {topic_id: pair[0] for topic_id, pair in labels.items()}
        )

    primary: dict[int, str | None] = {
        topic.topic_id: topic.label for topic in topics if topic.label
    }
    primary.update({topic_id: pair[0] for topic_id, pair in labels.items()})

    agreement: float | None = None
    validator_model: str | None = None
    validated: list[int] = []
    if validator is not None and primary:
        by_id = {topic.topic_id: topic for topic in topics}
        sampled = [
            topic.topic_id
            for topic in sorted(topics, key=lambda t: (-t.n_assignments, t.topic_id))
            if topic.topic_id in primary
        ][:validation_topics]
        validator_labels: dict[int, str | None] = {}
        validator_model = validator.model_name
        for topic_id in sampled:
            try:
                reply = validator.label(_label_prompt_for(by_id[topic_id], headlines))
            except QuotaExceededError:
                break
            validator_labels[topic_id] = parse_topic_label(reply)[0]
            validated.append(topic_id)
        if validated:
            agreement = label_agreement(primary, validator_labels, sampled=tuple(validated))
            store.update_web_topic_label_validation(
                info.run_id, agreement=agreement, validator_model=validator_model
            )

    return StoredLabelResult(
        run_id=info.run_id,
        labelled=len(labels),
        skipped=skipped,
        n_topics=len(topics),
        agreement=agreement,
        validator_model=validator_model,
        n_validated=len(validated),
    )
