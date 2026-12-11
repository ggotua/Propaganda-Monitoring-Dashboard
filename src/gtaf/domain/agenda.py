"""Web agenda: thresholds, shares and the reportability arithmetic (SPEC-022).

Every figure the agenda prints is a ratio over a denominator that must travel with it (G-6, G-7), so the
arithmetic lives here as pure functions and the printer has nothing left to decide. Three rules carry the
stage:

* A cluster smaller than :data:`MIN_TOPIC_SIZE_WEB` is a coincidence, not a topic (FR-3, §5).
* A run below :data:`MIN_BODY_COVERAGE` still writes its assignments but is **not reportable** (FR-8);
  an outlier rate above :data:`MAX_OUTLIER_RATE` likewise (FR-9, G-2).
* An outlet-week's share uses **that outlet-week's** stored count, and the unclassified remainder is a
  row. Nothing is renormalised (FR-12, §9).

SPEC-014's prevalence floor is *not* re-declared here: :data:`gtaf.domain.framing.MIN_TOPIC_PUBLICATIONS`
is imported so the two stages can never disagree (FR-20).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from gtaf.domain.framing import MIN_TOPIC_PUBLICATIONS, week_start
from gtaf.domain.topics import OUTLIER_TOPIC_ID

MIN_TOPIC_SIZE_WEB = 25
"""Publications in a cluster before it is a topic rather than a coincidence (§5)."""

MIN_PUBLICATIONS = 200
"""Publications **with body text** the window must hold before a fit is attempted (FR-7)."""

MIN_BODY_COVERAGE = 0.75
"""Share of stored publications that must carry a body before the run is reportable (FR-8)."""

MAX_OUTLIER_RATE = 0.50
"""Share of modelled publications left unclassified above which shares are coverage only (FR-9, G-2)."""

TITLE_LEAD_CHARS = 1200
"""Characters of body text the ``title_lead`` strategy keeps (§5, measured in §4.3)."""

COHERENCE_SAMPLE_TOPICS = 20
"""Topics the G3 coherence sample must cover (FR-18)."""

HEADLINES_PER_TOPIC = 3
"""Example headlines printed per sampled topic (FR-18, §10)."""

LARGEST_TOPIC_HEADLINES = 10
"""Example headlines for the sample's first (largest) topic (SPEC-022 A1, G3).

Three headlines cannot distinguish a subject from a catch-all mixing several: the pilot's largest topic
held 4,263 of 10,333 assignments, so it is shown with ten headlines and its top terms.
"""

MIN_LABEL_VALIDATION_SAMPLE = 10
"""Topics a second vendor must re-label before an agreement figure may be recorded (§10)."""

MAX_LABEL_TERMS = 10
"""Top terms quoted to the labeller (FR-15, §10)."""

LABEL_PROMPT_VERSION = "webtopic-label-v1"
"""Prompt that produced the labels; a change invalidates the label cache (§5)."""

EMBED_STRATEGIES = ("title_lead", "chunk_mean", "title_only")
"""The three text strategies §4.3 compares. ``title_only`` is a control and never writes assignments."""

FIT_SAMPLES = ("pooled", "balanced")
"""The two fit samples §4.3 step 5 compares."""

UNCLASSIFIED_LABEL = "(unclassified)"
"""Label of the remainder row. A row, never a footnote (G-7)."""


@dataclass(frozen=True, slots=True)
class WebPublication:
    """One stored publication as the agenda reads it.

    Attributes:
        publication_id: Publication identity; the body cache key.
        source_id: Outlet.
        published_on: Local publication date, used for the weekly cells.
        title: Headline.
        body_chars: Length of the stored excerpt, the only length the database knows.
        body_hash: Content fingerprint, used for the cross-outlet duplication rate (FR-10).
    """

    publication_id: str
    source_id: str
    published_on: date
    title: str
    body_chars: int
    body_hash: str | None


@dataclass(frozen=True, slots=True)
class TopicDocument:
    """One publication as the model sees it: a title and the body text from the cache.

    Attributes:
        publication_id: Publication identity.
        source_id: Outlet, for the per-outlet metrics.
        title: Headline.
        body: Body text from the cache.
        published_on: Local publication date.
    """

    publication_id: str
    source_id: str
    title: str
    body: str
    published_on: date


@dataclass(frozen=True, slots=True)
class TopicText:
    """The text one strategy hands the embedding model.

    Attributes:
        text: What the model reads.
        truncated: True when the body was cut at the character cap, so the run can count it (E19).
    """

    text: str
    truncated: bool


@dataclass(frozen=True, slots=True)
class WebTopicAssignment:
    """One publication's topic from the fit.

    Attributes:
        publication_id: Publication assigned.
        topic_id: Topic identifier, or ``-1`` for an outlier.
        probability: Membership probability when the engine provides one.
    """

    publication_id: str
    topic_id: int
    probability: float | None = None


@dataclass(frozen=True, slots=True)
class WebTopicSummary:
    """One cluster as the engine reports it, before the size floor is applied.

    Attributes:
        topic_id: Topic identifier.
        keywords: Top terms, in rank order.
        n_fit_sample: Publications the engine put in the cluster *in the fit sample*. Under
            ``balanced`` this is not the topic's size in the window, which is why
            :class:`WebTopicRow` carries both numbers (SPEC-022 A1).
    """

    topic_id: int
    keywords: tuple[str, ...]
    n_fit_sample: int


@dataclass(frozen=True, slots=True)
class WebTopicRow:
    """One row of ``web_topics``, labels included.

    Attributes:
        topic_id: Topic identifier.
        label_ka: Georgian label, or None when the reply was unusable (FR-16).
        label_en: English label, or None.
        keywords: Top terms stored with the topic.
        n_publications: Publications assigned to the topic in the window (E10/E35): the topic's real
            size, counted from the assignments rather than from the fit sample.
        n_fit_sample: Publications the clustering actually saw for this topic, or None when the run did
            not record it.
        method_version: Method and version (D-009).
    """

    topic_id: int
    label_ka: str | None
    label_en: str | None
    keywords: tuple[str, ...]
    n_publications: int
    n_fit_sample: int | None
    method_version: str


@dataclass(frozen=True, slots=True)
class OutletCounts:
    """One outlet's row of ``web_topic_outlet_metrics`` (FR-6).

    Attributes:
        source_id: Outlet.
        n_stored: Publications stored in the window.
        n_with_body: Of those, how many had a cached body.
        n_modelled: How many entered the model.
        n_outliers: How many the model left unclassified.
    """

    source_id: str
    n_stored: int
    n_with_body: int
    n_modelled: int
    n_outliers: int

    @property
    def outlier_rate(self) -> float:
        """Return this outlet's outlier rate, or 0.0 when it modelled nothing."""
        return outlier_rate(self.n_modelled, self.n_outliers)

    @property
    def reaches_floor(self) -> bool:
        """Return True when this outlet's whole window could hold one prevalent topic.

        FR-20 asks whether an outlet-week can reach SPEC-014's floor *at all*; an outlet whose whole
        window sits below it is named rather than left to look like a modelling failure.
        """
        return self.n_with_body >= MIN_TOPIC_PUBLICATIONS


@dataclass(frozen=True, slots=True)
class OutletWeekCell:
    """One outlet-week of stored publications, the denominator of every share.

    Attributes:
        source_id: Outlet.
        week: Monday of the week.
        n_stored: Publications stored in that outlet-week.
        topic_counts: ``topic_id -> publications`` for the topics assigned there.
    """

    source_id: str
    week: date
    n_stored: int
    topic_counts: Mapping[int, int]


@dataclass(frozen=True, slots=True)
class ShareRow:
    """One printed line of ``agenda-shares``.

    Attributes:
        source_id: Outlet.
        week: Monday of the week.
        topic_id: Topic, or None for the unclassified remainder row.
        label: Topic label, or :data:`UNCLASSIFIED_LABEL`.
        n: Publications on this topic in this outlet-week.
        denominator: Publications stored in this outlet-week (never a period total).
        unclassified: Publications in this outlet-week that carry no topic.
    """

    source_id: str
    week: date
    topic_id: int | None
    label: str
    n: int
    denominator: int
    unclassified: int

    @property
    def share(self) -> float:
        """Return ``n / denominator``, or 0.0 for an empty week."""
        return 0.0 if self.denominator == 0 else self.n / self.denominator

    @property
    def unclassified_share(self) -> float:
        """Return the unclassified share of the same denominator."""
        return 0.0 if self.denominator == 0 else self.unclassified / self.denominator


@dataclass(frozen=True, slots=True)
class PrevalenceCell:
    """One ``(topic, outlet, week)`` cell of SPEC-014's prevalence rule (FR-20).

    Attributes:
        topic_id: Topic.
        source_id: Outlet.
        week: Monday of the week.
        n: Publications in that cell.
    """

    topic_id: int
    source_id: str
    week: date
    n: int

    @property
    def clears_floor(self) -> bool:
        """Return True when SPEC-014's floor is met in this cell."""
        return self.n >= MIN_TOPIC_PUBLICATIONS


@dataclass(frozen=True, slots=True)
class RunMetrics:
    """Everything ``web_topic_metrics`` stores and every figure the printer must show (FR-14).

    Attributes:
        window_start: First day of the report window.
        window_end: Last day, inclusive.
        n_stored: Publications stored in the window.
        n_with_body: Of those, how many had a cached body.
        n_modelled: Publications that entered the model.
        n_outliers: Publications the model left unclassified.
        outlier_rate: ``n_outliers / n_modelled``, or 0.0 when nothing was modelled.
        body_coverage: ``n_with_body / n_stored``, or 0.0 for an empty window.
        duplicate_rate: Publications whose fingerprint matches another outlet's (FR-10).
        embedding_window: The model's input window, read from the loaded model (§4.3 step 1).
        truncation_share: Share of modelled publications truncated by the strategy, or None.
        reportable: True when coverage and outlier rate both clear their gates (FR-8, FR-9).
        coherence_sample: Topics the G3 sample covers.
        label_agreement: Cross-vendor agreement, or None when the sample was too small (§10).
        label_validator_model: Model that validated the labels, when it ran.
    """

    window_start: date
    window_end: date
    n_stored: int
    n_with_body: int
    n_modelled: int
    n_outliers: int
    outlier_rate: float
    body_coverage: float
    duplicate_rate: float
    embedding_window: int
    truncation_share: float | None
    reportable: bool
    coherence_sample: int
    label_agreement: float | None
    label_validator_model: str | None


@dataclass(frozen=True, slots=True)
class AgendaRunInfo:
    """The stored metrics of the newest agenda run, as a reader sees them.

    Attributes:
        run_id: Run the figures belong to.
        method_version: Method and version recorded on the topics (G-6).
        window_start: First day of the window.
        window_end: Last day, inclusive.
        n_stored: Publications stored in the window.
        n_with_body: Of those, how many had a cached body.
        n_modelled: Publications that entered the model.
        n_outliers: Publications left unclassified.
        outlier_rate: ``n_outliers / n_modelled``.
        body_coverage: ``n_with_body / n_stored``.
        reportable: The stored gate value, read back rather than recomputed.
    """

    run_id: str
    method_version: str
    window_start: date
    window_end: date
    n_stored: int
    n_with_body: int
    n_modelled: int
    n_outliers: int
    outlier_rate: float
    body_coverage: float
    reportable: bool


def validate_strategy(strategy: str) -> str:
    """Return ``strategy`` when it names a §4.3 strategy.

    Args:
        strategy: Strategy name.

    Returns:
        The validated name.

    Raises:
        ValueError: When the name is not one of :data:`EMBED_STRATEGIES`.
    """
    if strategy not in EMBED_STRATEGIES:
        raise ValueError(f"unknown embed strategy {strategy!r}; expected one of {EMBED_STRATEGIES}")
    return strategy


def validate_fit_sample(fit_sample: str) -> str:
    """Return ``fit_sample`` when it names a §4.3 step 5 sample.

    Args:
        fit_sample: Sample name, ``pooled`` or ``balanced``.

    Returns:
        The validated name.

    Raises:
        ValueError: When the name is neither.
    """
    if fit_sample not in FIT_SAMPLES:
        raise ValueError(f"unknown fit sample {fit_sample!r}; expected one of {FIT_SAMPLES}")
    return fit_sample


def method_version(model: str, strategy: str) -> str:
    """Return the ``method_version`` a strategy implies (§5, D-009).

    Args:
        model: Embedding model id.
        strategy: Text strategy in play.

    Returns:
        ``webtopic-<model>-<strategy>-1``, so a re-run with another strategy never looks like the same
        method.
    """
    return f"webtopic-{model}-{validate_strategy(strategy)}-1"


def build_topic_text(
    title: str,
    body: str,
    *,
    strategy: str = "title_lead",
    title_lead_chars: int = TITLE_LEAD_CHARS,
) -> TopicText:
    """Render the text a strategy hands the model (E17-E19).

    Args:
        title: Headline.
        body: Body text from the cache; may be empty.
        strategy: One of :data:`EMBED_STRATEGIES`.
        title_lead_chars: Characters of body kept by ``title_lead``.

    Returns:
        The text, and whether the body was truncated.

    Raises:
        ValueError: When the strategy is unknown.

    Notes:
        A body of exactly ``title_lead_chars`` characters is **not** truncated: the boundary is
        ``len(body) > cap``, and the test pins that direction because an off-by-one here would quietly
        lower the truncation share the run reports.
    """
    validate_strategy(strategy)
    clean_title = " ".join(title.split())
    if strategy == "title_only":
        return TopicText(text=clean_title, truncated=False)
    clean_body = " ".join(body.split())
    if strategy == "chunk_mean":
        # The chunking itself happens in the engine, which owns the tokenizer; nothing is lost here.
        return TopicText(text=f"{clean_title}\n\n{clean_body}".strip(), truncated=False)
    kept = clean_body[:title_lead_chars]
    truncated = len(clean_body) > title_lead_chars
    text = f"{clean_title}\n\n{kept}".strip() if kept else clean_title
    return TopicText(text=text, truncated=truncated)


def body_coverage(n_stored: int, n_with_body: int) -> float:
    """Return the share of stored publications that carry a cached body (FR-8).

    Args:
        n_stored: Publications stored in the window.
        n_with_body: Of those, how many had a body.

    Returns:
        The share, or 0.0 when nothing is stored (never a division by zero).
    """
    if n_stored <= 0:
        return 0.0
    return n_with_body / n_stored


def body_coverage_text_bearing(
    bodies_with_prose: int, active_dated_in_window: int, structural_no_prose: int
) -> float:
    """Return coverage against the *text-bearing* population (SPEC-022 Amendment A1, FR-A1.5).

    Args:
        bodies_with_prose: Cached bodies that actually contain prose.
        active_dated_in_window: Active, dated publications in the window (the gate's denominator).
        structural_no_prose: Active publications that legitimately carry no prose (video / weather
            stub / teaser). These are subtracted so the companion figure describes the retrievable
            prose corpus, not the dead weight.

    Returns:
        ``bodies_with_prose / (active_dated_in_window - structural_no_prose)``, or 0.0 when the
        text-bearing denominator is not positive (never a division by zero).

    Notes:
        This is a **companion** to :func:`body_coverage`, never a replacement: the gate
        ``body_coverage >= MIN_BODY_COVERAGE`` stays on the full active denominator and is not
        weakened by this figure (§A1.4, FR-A1.5).
    """
    denominator = active_dated_in_window - structural_no_prose
    if denominator <= 0:
        return 0.0
    return bodies_with_prose / denominator


def outlier_rate(n_modelled: int, n_outliers: int) -> float:
    """Return the share of modelled publications the fit left unclassified (FR-4, FR-9).

    Args:
        n_modelled: Publications that entered the model.
        n_outliers: Of those, how many came back ``-1``.

    Returns:
        The share, or 0.0 when nothing was modelled.
    """
    if n_modelled <= 0:
        return 0.0
    return n_outliers / n_modelled


def is_reportable(*, body_coverage_share: float, outlier_share: float) -> bool:
    """Return True when coverage and outlier rate both clear their floors (FR-8, FR-9).

    Args:
        body_coverage_share: ``n_with_body / n_stored``.
        outlier_share: ``n_outliers / n_modelled``.

    Returns:
        True when coverage is at least :data:`MIN_BODY_COVERAGE` **and** the outlier rate does not
        exceed :data:`MAX_OUTLIER_RATE`.

    Notes:
        Both boundaries are inclusive on the permissive side: exactly 0.750 coverage is reportable and
        exactly 0.500 outliers is reportable, because the spec gates on *below* and *exceeds* (E5, E8).
    """
    return body_coverage_share >= MIN_BODY_COVERAGE and outlier_share <= MAX_OUTLIER_RATE


def reportable_reason(*, body_coverage_share: float, outlier_share: float) -> str | None:
    """Return why a run is not reportable, or None when it is.

    Args:
        body_coverage_share: ``n_with_body / n_stored``.
        outlier_share: ``n_outliers / n_modelled``.

    Returns:
        A sentence naming every failed gate, so a reader is told which one to fix; None when both pass.
    """
    reasons: list[str] = []
    if body_coverage_share < MIN_BODY_COVERAGE:
        reasons.append(f"body coverage {body_coverage_share:.1%} is below {MIN_BODY_COVERAGE:.1%}")
    if outlier_share > MAX_OUTLIER_RATE:
        reasons.append(
            f"outlier rate {outlier_share:.1%} exceeds {MAX_OUTLIER_RATE:.1%}: this is coverage, "
            "not shares"
        )
    return "; ".join(reasons) if reasons else None


def is_topic(n_publications: int, *, minimum: int = MIN_TOPIC_SIZE_WEB) -> bool:
    """Return True when a cluster is large enough to be a topic (E14-E16)."""
    return n_publications >= minimum


def inlier_total(assignments: Sequence[WebTopicAssignment]) -> int:
    """Return how many assignments are not outliers (E35).

    Args:
        assignments: Every assignment the fit produced.

    Returns:
        The count of assignments with a topic id other than ``-1``.

    Notes:
        ``sum(web_topics.n_publications)`` must equal this number, which is how the test checks that an
        outlier never reaches ``publication_topics`` while still being counted.
    """
    return sum(1 for a in assignments if a.topic_id != OUTLIER_TOPIC_ID)


def assignment_counts(assignments: Sequence[WebTopicAssignment]) -> dict[int, int]:
    """Return ``topic_id -> publications assigned`` over the window, outliers excluded (E10/E35).

    Args:
        assignments: Every assignment the fit produced, outliers included.

    Returns:
        One entry per topic that carries at least one assignment.

    Notes:
        This is the only definition of a topic's size a reader may be shown (SPEC-022 A1). It counts
        the *window's* assignments, so a `balanced` fit — which clusters a sample and then assigns the
        whole corpus — reports the corpus, not the sample.
    """
    counts: dict[int, int] = {}
    for assignment in assignments:
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            continue
        counts[assignment.topic_id] = counts.get(assignment.topic_id, 0) + 1
    return counts


def duplicate_rate(publications: Sequence[WebPublication]) -> float:
    """Return the cross-outlet duplication rate (FR-10).

    Args:
        publications: Every stored publication in the window.

    Returns:
        The share of publications whose content fingerprint also appears under a **different** outlet,
        or 0.0 for an empty window.

    Notes:
        Republished wire copy is evidence about both outlets, so nothing is merged here: the rate is a
        warning beside the figures, not a filter on them.
    """
    if not publications:
        return 0.0
    outlets_by_hash: dict[str, set[str]] = {}
    for publication in publications:
        if publication.body_hash is None:
            continue
        outlets_by_hash.setdefault(publication.body_hash, set()).add(publication.source_id)
    shared = {digest for digest, outlets in outlets_by_hash.items() if len(outlets) > 1}
    return sum(1 for p in publications if p.body_hash in shared) / len(publications)


def balanced_cap(counts: Mapping[str, int]) -> int:
    """Return the equal per-outlet cap the ``balanced`` fit uses (§4.3 step 5, §5).

    Args:
        counts: ``source_id -> publications with a body``.

    Returns:
        ``max(1, floor(largest outlet count / number of outlets))``, or 0 when nothing is counted.

    Notes:
        The cap is derived from the counts measured at run time - never from a snapshot - and is
        recorded on the run so the fit is reproducible (FR-11).
    """
    if not counts:
        return 0
    return max(1, max(counts.values()) // len(counts))


def balanced_sample(documents: Sequence[TopicDocument], *, cap: int) -> tuple[TopicDocument, ...]:
    """Return each outlet's most recent ``cap`` publications (§4.3 step 5).

    Args:
        documents: Every publication with a body.
        cap: Maximum publications per outlet; 0 samples nothing.

    Returns:
        The sample, ordered by outlet then newest first, so the same input always yields the same
        sample (FR-11, E33).

    Notes:
        "Most recent" is the point of the sample: taking each outlet's *first* N rows is how a sample
        flatters itself.
    """
    if cap <= 0:
        return ()
    by_outlet: dict[str, list[TopicDocument]] = {}
    for document in documents:
        by_outlet.setdefault(document.source_id, []).append(document)
    sample: list[TopicDocument] = []
    for source_id in sorted(by_outlet):
        newest = sorted(
            by_outlet[source_id],
            key=lambda d: (d.published_on, d.publication_id),
            reverse=True,
        )
        sample.extend(newest[:cap])
    return tuple(sample)


def fit_sample(
    documents: Sequence[TopicDocument],
    *,
    fit_sample_kind: str,
    cap: int | None = None,
) -> tuple[TopicDocument, ...]:
    """Return the documents the fit runs on for a §4.3 step-5 sample (E24-E26).

    Args:
        documents: Every publication with a body.
        fit_sample_kind: ``pooled`` (every document) or ``balanced`` (per-outlet capped).
        cap: Per-outlet cap for ``balanced``; derived with :func:`balanced_cap` when omitted.

    Returns:
        The sample in a deterministic order.

    Raises:
        ValueError: When ``fit_sample_kind`` is unknown.

    Notes:
        Both samples ``assign`` the **whole** corpus; only the *fit* differs. That is what makes the
        comparison in §4.3 step 5 a comparison of fit samples rather than of corpora.
    """
    validate_fit_sample(fit_sample_kind)
    if fit_sample_kind == "pooled":
        return tuple(
            sorted(documents, key=lambda d: (d.source_id, d.published_on, d.publication_id))
        )
    counts: dict[str, int] = {}
    for document in documents:
        counts[document.source_id] = counts.get(document.source_id, 0) + 1
    effective = balanced_cap(counts) if cap is None else cap
    return balanced_sample(documents, cap=effective)


def weekly_shares(
    cells: Sequence[OutletWeekCell],
    labels: Mapping[int, str | None],
) -> tuple[ShareRow, ...]:
    """Return one row per topic per outlet-week plus the unclassified remainder (FR-12, E20-E22).

    Args:
        cells: One cell per outlet-week, with that week's stored count and topic counts.
        labels: ``topic_id -> label``; a topic with no label prints its id.

    Returns:
        Rows ordered by outlet, then week, then size descending, with the unclassified row last in its
        outlet-week.

    Notes:
        The remainder is ``n_stored - sum(topic counts)``: every stored publication is either assigned
        or unclassified, so the two shares add up to 1 (E36). Nothing is renormalised over the
        classified part, and an empty week still yields its unclassified row with denominator 0 (E21).
    """
    rows: list[ShareRow] = []
    for cell in sorted(cells, key=lambda c: (c.source_id, c.week)):
        classified = sum(cell.topic_counts.values())
        unclassified = max(cell.n_stored - classified, 0)
        for topic_id, n in sorted(cell.topic_counts.items(), key=lambda item: (-item[1], item[0])):
            rows.append(
                ShareRow(
                    source_id=cell.source_id,
                    week=cell.week,
                    topic_id=topic_id,
                    label=labels.get(topic_id) or f"topic {topic_id}",
                    n=n,
                    denominator=cell.n_stored,
                    unclassified=unclassified,
                )
            )
        rows.append(
            ShareRow(
                source_id=cell.source_id,
                week=cell.week,
                topic_id=None,
                label=UNCLASSIFIED_LABEL,
                n=unclassified,
                denominator=cell.n_stored,
                unclassified=unclassified,
            )
        )
    return tuple(rows)


def outlet_week_cells(
    assignments: Sequence[WebTopicAssignment],
    publications: Sequence[WebPublication],
) -> tuple[OutletWeekCell, ...]:
    """Return one cell per outlet-week, with the stored count as denominator (E20-E22).

    Args:
        assignments: Assignments the fit wrote for this window; outliers are not counted as topics.
        publications: Every **stored** publication in the window, body or not.

    Returns:
        Cells ordered by outlet then week.

    Notes:
        The denominator is the stored count, not the modelled count. Using the modelled count would
        inflate every share by exactly the body-coverage gap - the silent renormalisation G-7 forbids.
    """
    stored: dict[tuple[str, date], int] = {}
    for publication in publications:
        key = (publication.source_id, week_start(publication.published_on))
        stored[key] = stored.get(key, 0) + 1
    week_of = {p.publication_id: week_start(p.published_on) for p in publications}
    source_of = {p.publication_id: p.source_id for p in publications}
    counts: dict[tuple[str, date], dict[int, int]] = {}
    for assignment in assignments:
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            continue
        source_id = source_of.get(assignment.publication_id)
        week = week_of.get(assignment.publication_id)
        if source_id is None or week is None:
            continue
        bucket = counts.setdefault((source_id, week), {})
        bucket[assignment.topic_id] = bucket.get(assignment.topic_id, 0) + 1
    return tuple(
        OutletWeekCell(
            source_id=source_id,
            week=week,
            n_stored=n_stored,
            topic_counts=dict(counts.get((source_id, week), {})),
        )
        for (source_id, week), n_stored in sorted(stored.items())
    )


def prevalence_cells(
    assignments: Sequence[WebTopicAssignment],
    documents: Sequence[TopicDocument],
) -> tuple[PrevalenceCell, ...]:
    """Return every ``(topic, outlet, week)`` cell with its count (FR-20, E30-E32).

    Args:
        assignments: Assignments the fit wrote; outliers are skipped.
        documents: The publications those assignments refer to.

    Returns:
        Cells ordered by topic, outlet and week.

    Notes:
        This is the arithmetic SPEC-014's ``MIN_TOPIC_PUBLICATIONS`` needs, computed from the corpus at
        run time. The floor itself is imported, never re-declared here.
    """
    weeks = {d.publication_id: week_start(d.published_on) for d in documents}
    sources = {d.publication_id: d.source_id for d in documents}
    counts: dict[tuple[int, str, date], int] = {}
    for assignment in assignments:
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            continue
        week = weeks.get(assignment.publication_id)
        source_id = sources.get(assignment.publication_id)
        if week is None or source_id is None:
            continue
        key = (assignment.topic_id, source_id, week)
        counts[key] = counts.get(key, 0) + 1
    return tuple(
        PrevalenceCell(topic_id=topic, source_id=source, week=week, n=count)
        for (topic, source, week), count in sorted(counts.items())
    )


def outlets_below_floor(window_counts: Mapping[str, int]) -> tuple[str, ...]:
    """Return the outlets whose whole window sits below SPEC-014's floor (FR-20, §8).

    Args:
        window_counts: ``source_id -> publications with a body`` over the whole window.

    Returns:
        The outlet ids that cannot reach ``MIN_TOPIC_PUBLICATIONS`` in an outlet-week even if their
        entire window landed in one week, sorted.
    """
    return tuple(
        source_id
        for source_id, count in sorted(window_counts.items())
        if count < MIN_TOPIC_PUBLICATIONS
    )


def apply_size_floor(
    summaries: Sequence[WebTopicSummary],
    assignments: Sequence[WebTopicAssignment],
    *,
    minimum: int = MIN_TOPIC_SIZE_WEB,
) -> tuple[tuple[WebTopicSummary, ...], tuple[WebTopicAssignment, ...]]:
    """Drop clusters below the size floor and demote their members to outliers (§5, E14-E16).

    Args:
        summaries: Clusters as the engine reported them.
        assignments: The engine's assignments.
        minimum: Publications a cluster needs to survive.

    Returns:
        The surviving summaries, and assignments where a member of a dropped cluster is ``-1``.

    Notes:
        Demotion rather than deletion: a publication in a 3-item cluster is *unclassified*, and the
        run's outlier rate must say so. Silently dropping those assignments would flatter the outlier
        rate by exactly the size of the coincidence clusters.
    """
    kept = {s.topic_id for s in summaries if is_topic(s.n_fit_sample, minimum=minimum)}
    kept_summaries = tuple(s for s in summaries if s.topic_id in kept)
    demoted = tuple(
        WebTopicAssignment(
            publication_id=a.publication_id,
            topic_id=a.topic_id if a.topic_id in kept else OUTLIER_TOPIC_ID,
            probability=a.probability if a.topic_id in kept else None,
        )
        for a in assignments
    )
    return kept_summaries, demoted


def outlet_counts(
    publications: Sequence[WebPublication],
    documents: Sequence[TopicDocument],
    assignments: Sequence[WebTopicAssignment],
) -> tuple[OutletCounts, ...]:
    """Build each outlet's row of ``web_topic_outlet_metrics`` (FR-6, E11-E13).

    Args:
        publications: Every stored publication in the window.
        documents: The publications that had a body and entered the model.
        assignments: The fit's assignments.

    Returns:
        One row per outlet that stored something, ordered by outlet.

    Notes:
        ``n_stored >= n_with_body >= n_modelled`` by construction, which is what the CHECK constraint
        in migration 018 enforces and what E12 asserts.
    """
    stored: dict[str, int] = {}
    for publication in publications:
        stored[publication.source_id] = stored.get(publication.source_id, 0) + 1
    with_body: dict[str, int] = {}
    for document in documents:
        with_body[document.source_id] = with_body.get(document.source_id, 0) + 1
    modelled = {source_id: 0 for source_id in stored}
    outliers = {source_id: 0 for source_id in stored}
    source_of = {d.publication_id: d.source_id for d in documents}
    for assignment in assignments:
        source_id = source_of.get(assignment.publication_id)
        if source_id is None:
            continue
        modelled[source_id] = modelled.get(source_id, 0) + 1
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            outliers[source_id] = outliers.get(source_id, 0) + 1
    return tuple(
        OutletCounts(
            source_id=source_id,
            n_stored=n_stored,
            n_with_body=with_body.get(source_id, 0),
            n_modelled=modelled.get(source_id, 0),
            n_outliers=outliers.get(source_id, 0),
        )
        for source_id, n_stored in sorted(stored.items())
    )


@dataclass(frozen=True, slots=True)
class CoherenceHeadline:
    """One example headline in the G3 coherence sample (§10: outlet and date included).

    Attributes:
        published_on: Local publication date.
        source_id: Outlet that published it.
        title: The headline as stored.
    """

    published_on: date
    source_id: str
    title: str


@dataclass(frozen=True, slots=True)
class CoherenceEntry:
    """One topic of the G3 coherence sample (FR-18, SPEC-022 A1).

    Attributes:
        topic_id: Topic.
        label: Georgian label, when the labeller returned one.
        n_assignments: Publications assigned to the topic across the window (E10/E35) — the topic's
            size, and what ranks it.
        n_fit_sample: Publications the clustering saw for this topic, or None when unrecorded.
        keywords: Top terms quoted from the engine.
        headlines: Example headlines, newest first, each with its outlet and date.
        headline_cap: How many headlines this entry was allowed to show.
    """

    topic_id: int
    label: str | None
    n_assignments: int
    n_fit_sample: int | None
    keywords: tuple[str, ...]
    headlines: tuple[CoherenceHeadline, ...]
    headline_cap: int


@dataclass(frozen=True, slots=True)
class EmbeddingKey:
    """The identity of one cached publication vector (SPEC-022 A3).

    Attributes:
        publication_id: Publication the vector describes.
        model_id: Sentence-transformer model that produced it.
        strategy: §4.3 text strategy the text was rendered with.
        chunker_version: Version of the windowing rule, so changing the rule invalidates the vectors
            it no longer describes.
    """

    publication_id: str
    model_id: str
    strategy: str
    chunker_version: int


@dataclass(frozen=True, slots=True)
class StoredEmbedding:
    """One cache row: a key and the vector it maps to (SPEC-022 A3).

    Attributes:
        key: What the vector is a vector *of*.
        vector: The embedding, as floats in the model's own order.
    """

    key: EmbeddingKey
    vector: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class StoredAgendaRun:
    """One stored agenda run, as the coherence rebuild reads it (SPEC-022 A1).

    Attributes:
        run_id: The run.
        method_version: Method and strategy the fit recorded (G-6).
        window_start: First day of the fitted window.
        window_end: Last day, inclusive.
        n_topics: Topics the run stored.
    """

    run_id: str
    method_version: str
    window_start: date
    window_end: date
    n_topics: int


@dataclass(frozen=True, slots=True)
class StoredWebTopic:
    """A topic as a stored run records it, for rebuilding the sample without a refit (A1).

    Attributes:
        topic_id: Topic.
        label: Georgian label, or None.
        keywords: Top terms as stored.
        n_assignments: Assigned publications counted from the stored assignments, not from
            ``web_topics.n_publications``.
        n_fit_sample: Sampled size as stored, or None.
    """

    topic_id: int
    label: str | None
    keywords: tuple[str, ...]
    n_assignments: int
    n_fit_sample: int | None


def topic_label_prompt(keywords: Sequence[str], headlines: Sequence[str]) -> str:
    """Render the labelling prompt for one topic (§10).

    Args:
        keywords: Top terms from the engine.
        headlines: Example headlines from the topic.

    Returns:
        The prompt text.

    Notes:
        The reply format is fixed and the parser is strict: an unparseable reply stores ``NULL`` rather
        than a guess (FR-16, "never guess a classification").
    """
    term_list = ", ".join(keywords[:MAX_LABEL_TERMS])
    headline_list = "\n".join(f"- {h}" for h in headlines[:HEADLINES_PER_TOPIC])
    return (
        "You are labelling a cluster of Georgian-language news publications.\n"
        f"Top terms: {term_list}\n"
        f"Example headlines:\n{headline_list}\n\n"
        "Reply with exactly two lines and nothing else:\n"
        "KA: <short Georgian topic label, 2-6 words>\n"
        "EN: <English translation of the same label>"
    )


def parse_topic_label(reply: str | None) -> tuple[str | None, str | None]:
    """Parse a labeller reply into ``(Georgian, English)`` (§10, FR-16).

    Args:
        reply: The model's reply, or None when the call failed.

    Returns:
        The two labels; either is None when that line is missing or empty.

    Notes:
        Both lines are required for a usable label, so a reply carrying only ``KA:`` yields
        ``(label, None)`` rather than an English guess.
    """
    if not reply:
        return (None, None)
    ka: str | None = None
    en: str | None = None
    for line in reply.splitlines():
        stripped = line.strip()
        upper = stripped.upper()
        if upper.startswith("KA:"):
            ka = stripped[3:].strip() or None
        elif upper.startswith("EN:"):
            en = stripped[3:].strip() or None
    return (ka, en)


def _normalise_label(label: str | None) -> str:
    """Return a label stripped, case-folded and whitespace-collapsed for agreement comparison."""
    return " ".join((label or "").split()).casefold()


def label_agreement(
    primary: Mapping[int, str | None],
    validator: Mapping[int, str | None],
    *,
    sampled: Sequence[int] | None = None,
) -> float | None:
    """Return the cross-vendor label agreement, or None when the sample is too small (§10, E27).

    Args:
        primary: ``topic_id -> Georgian label`` from the primary labeller.
        validator: ``topic_id -> Georgian label`` from the second vendor.
        sampled: Topics that were re-labelled; defaults to every topic both labellers saw.

    Returns:
        The share of sampled topics where the two normalised labels agree, or None when fewer than
        :data:`MIN_LABEL_VALIDATION_SAMPLE` topics were compared.

    Notes:
        The figure is only meaningful once at least ten topics were re-labelled; below that the run
        records None and the printer says the agreement was not measured.
    """
    topics = list(sampled) if sampled is not None else sorted(set(primary) & set(validator))
    compared = [t for t in topics if t in primary and t in validator]
    if len(compared) < MIN_LABEL_VALIDATION_SAMPLE:
        return None
    agree = sum(
        1 for t in compared if _normalise_label(primary[t]) == _normalise_label(validator[t])
    )
    return agree / len(compared)


def _headline_cap(rank: int) -> int:
    """Return how many headlines the topic at ``rank`` (0 = largest) may show (A1)."""
    return LARGEST_TOPIC_HEADLINES if rank == 0 else HEADLINES_PER_TOPIC


def coherence_entries_from_rows(
    topics: Sequence[StoredWebTopic],
    headlines: Mapping[int, Sequence[CoherenceHeadline]],
    *,
    limit: int = COHERENCE_SAMPLE_TOPICS,
) -> tuple[CoherenceEntry, ...]:
    """Return the largest topics with example headlines, from rows a caller already has (A1).

    Args:
        topics: One row per topic, ``n_assignments`` counted from the window's assignments.
        headlines: ``topic_id -> headlines``, newest first.
        limit: Topics to cover; fewer are returned when the run has fewer topics (E28).

    Returns:
        Entries, largest topic first by ``n_assignments``, the first with
        :data:`LARGEST_TOPIC_HEADLINES` headlines and the rest with :data:`HEADLINES_PER_TOPIC`.

    Notes:
        This is the single place the sample is assembled, so a rebuilt sample and a fresh fit cannot
        disagree about ordering, sizing or headline caps.
    """
    entries: list[CoherenceEntry] = []
    ordered = sorted(topics, key=lambda t: (-t.n_assignments, t.topic_id))[:limit]
    for rank, topic in enumerate(ordered):
        cap = _headline_cap(rank)
        entries.append(
            CoherenceEntry(
                topic_id=topic.topic_id,
                label=topic.label,
                n_assignments=topic.n_assignments,
                n_fit_sample=topic.n_fit_sample,
                keywords=topic.keywords,
                headlines=tuple(headlines.get(topic.topic_id, ()))[:cap],
                headline_cap=cap,
            )
        )
    return tuple(entries)


def coherence_entries(
    summaries: Sequence[WebTopicSummary],
    assignments: Sequence[WebTopicAssignment],
    documents: Sequence[TopicDocument],
    labels: Mapping[int, str | None],
    *,
    limit: int = COHERENCE_SAMPLE_TOPICS,
) -> tuple[CoherenceEntry, ...]:
    """Return the largest topics with example headlines for the G3 sample (FR-18, A1).

    Args:
        summaries: The topics that survived the size floor.
        assignments: The fit's assignments over the whole window.
        documents: The publications assigned.
        labels: ``topic_id -> Georgian label``.
        limit: Topics to cover; fewer are returned when the run has fewer topics (E28).

    Returns:
        Entries, largest topic first, each with its window size and its fit-sample size.

    Notes:
        The size is counted from ``assignments`` (E10/E35), never taken from the engine's summary: the
        summary describes the fit sample, which under `balanced` is a fraction of the window.

        A run with fewer topics than ``limit`` still produces a sample and reports the shortfall; the
        file is never padded with invented topics.
    """
    counts = assignment_counts(assignments)
    by_id = {d.publication_id: d for d in documents}
    headlines: dict[int, list[CoherenceHeadline]] = {}
    for assignment in assignments:
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            continue
        document = by_id.get(assignment.publication_id)
        if document is None:
            continue
        headlines.setdefault(assignment.topic_id, []).append(
            CoherenceHeadline(
                published_on=document.published_on,
                source_id=document.source_id,
                title=document.title,
            )
        )
    for found in headlines.values():
        found.sort(key=lambda h: (h.published_on, h.source_id, h.title), reverse=True)
    rows = tuple(
        StoredWebTopic(
            topic_id=summary.topic_id,
            label=labels.get(summary.topic_id),
            keywords=summary.keywords,
            n_assignments=counts.get(summary.topic_id, 0),
            n_fit_sample=summary.n_fit_sample,
        )
        for summary in summaries
    )
    return coherence_entries_from_rows(rows, headlines, limit=limit)
