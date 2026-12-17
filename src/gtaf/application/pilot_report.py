"""Use case for the pilot agenda report (SPEC-025).

Order of questions, because the order is the requirement:

1. the run must exist and be read by id (FR-2);
2. its G3 verdict must start with ``PASS`` and the 20 named topics must each have a reviewed
   ``label_en`` (FR-1);
3. the assignments must still be the run's (FR-2a: per-topic counts against
   ``web_topics.n_publications`` and their total against ``n_modelled - n_outliers``);
4. findings files must exist unless ``--draft`` (FR-8);
5. the ``ka`` column of the string table must be complete (FR-11);
6. the FR-11a review record must exist and match, unless ``--draft``.

Every refusal raises :class:`PilotRefusedError` before anything is rendered or written, so a refused
run leaves the output folder untouched. All arithmetic comes from :mod:`gtaf.domain.pilot_report`;
nothing here formats prose.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from gtaf.application.pilot_strings import STRING_TABLE, missing_ka_keys
from gtaf.domain.agenda import (
    AgendaRunInfo,
    OutletCounts,
    StoredAgendaRun,
    StoredVectors,
    StoredWebTopic,
    TopicDocument,
    TopicLabelReview,
    recorded_g3_verdict,
    representatives_from_vectors,
)
from gtaf.domain.pilot_report import (
    NAMED_TOPIC_COUNT,
    NAMED_TOPIC_IDS,
    OPP_SOURCES,
    PILOT_OUTLETS,
    SOURCE_CAMP,
    AgendaRow,
    CampRow,
    build_agenda_row,
    camp_rows,
    daily_series,
    decimal_share,
    extract_numbers,
    highlighted,
    parse_number,
    sha256_normalised,
)
from gtaf.domain.web import WebSource

REVIEW_SKILLS: tuple[str, ...] = (
    "georgian-text-generation-skill",
    "georgian-postedit",
    "georgian-grammar",
)
"""The exact Georgian skill names the FR-11a record carries."""

MISLABELLED_LABELS = 2
"""Topics whose model label was wrong out of the 20 reviewed (D-062); cited in the limits."""

EXCLUDED_NOT_TV = "not_tv"
"""Exclusion code for a source that is not one of the six TV outlets (§3)."""

DEFAULT_OUT_DIR = "reports/pilot-2026-11"
"""Where the reproduce line points when the caller does not pass its own folder."""

_ONE_DECIMAL = Decimal("0.1")
_SIX_DECIMALS = Decimal("0.000001")


class PilotRefusedError(RuntimeError):
    """Raised when the report refuses to build (exit 2); the message names the reason."""


class PilotStore(Protocol):
    """The read-only repository slice the pilot report needs."""

    def agenda_run(self, run_id: str | None) -> AgendaRunInfo | None:
        """Return one named agenda run's stored figures, or None when it is not stored."""
        ...

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return one stored run's identity, window and topic count, or None."""
        ...

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return the run's topics with their assignment counts read from the window."""
        ...

    def web_topic_stored_counts(self, run_id: str) -> dict[int, int]:
        """Return ``topic_id -> web_topics.n_publications`` for the run."""
        ...

    def web_topic_outlet_counts(self, run_id: str) -> tuple[OutletCounts, ...]:
        """Return the run's per-outlet metrics rows (``web_topic_outlet_metrics``)."""
        ...

    def web_topic_label_reviews_latest(self, run_id: str) -> dict[int, TopicLabelReview]:
        """Return the newest review row per topic for the run."""
        ...

    def run_params(self, run_id: str) -> dict[str, object]:
        """Return the run's stored ``params_json`` as a mapping."""
        ...

    def pilot_topic_daily_counts(self, run_id: str) -> tuple[tuple[int, date, str, int], ...]:
        """Return ``(topic_id, date, source_id, n)`` for active, non-archive window assignments."""
        ...

    def pilot_topic_documents(self, run_id: str) -> dict[int, tuple[TopicDocument, ...]]:
        """Return ``topic_id -> assigned publications``, active and non-archive, window only."""
        ...

    def pilot_first_publication_dates(self, run_id: str) -> dict[str, date]:
        """Return ``source_id -> earliest active non-archive publication date in the window``."""
        ...

    def stored_topic_vectors(self, run_id: str) -> StoredVectors | None:
        """Return the vectors the run was fitted with, per topic, or None."""
        ...

    def list_web_sources(self, *, active_only: bool = True) -> tuple[WebSource, ...]:
        """Return the configured sources."""
        ...


@dataclass(frozen=True, slots=True)
class CoverageRow:
    """One source as the coverage section lists it (§3, §7 item 3).

    Attributes:
        source_id: Source identifier.
        name_en: English display name from ``sources.name_en``.
        leaning: Stored leaning.
        in_figures: True only for the six TV outlets.
        n_stored: Publications stored in the window.
        n_with_body: Of those, how many carry a body.
        n_modelled: How many entered the model (``N(o)`` for an outlet in figures).
        n_outliers: Publications the model left unclassified.
        exclusion: Exclusion code (``not_tv``) or None when the source is in figures.
    """

    source_id: str
    name_en: str
    leaning: str
    in_figures: bool
    n_stored: int
    n_with_body: int
    n_modelled: int
    n_outliers: int
    exclusion: str | None


@dataclass(frozen=True, slots=True)
class ExampleHeadline:
    """One representative headline of the FR-7 section.

    Attributes:
        topic_id: The topic the headline represents.
        source_id: Outlet that published it (always one of the six TV outlets).
        published_on: Local publication date.
        title: Headline as stored, in Georgian, never translated.
    """

    topic_id: int
    source_id: str
    published_on: date
    title: str


@dataclass(frozen=True, slots=True)
class LimitsFacts:
    """The stored values the FR-10 limits section states.

    Attributes:
        outlier_share: Outliers over modelled publications, six TV outlets.
        named_share: Publications in the 20 named topics over modelled publications, six TV outlets.
        named_topics: Count of named topics (20).
        total_topics: Topics the run stored (122 for the pilot).
        opp_outlets: Outlets in the opposition-leaning camp (2).
        formula_stored: Formula's collected publications.
        formula_with_text: Of those, how many carry a body.
        imedi_missing: Leading window dates Imedi has no publication for.
        postv_coverage: POSTV's body share.
        mislabelled: Topics the model mislabelled out of 20 (D-062).
    """

    outlier_share: Decimal
    named_share: Decimal
    named_topics: int
    total_topics: int
    opp_outlets: int
    formula_stored: int
    formula_with_text: int
    imedi_missing: tuple[date, ...]
    postv_coverage: Decimal
    mislabelled: int


@dataclass(frozen=True, slots=True)
class PilotReport:
    """Everything the two HTML reports, the four CSV tables and the manifest show.

    Attributes:
        run_id: The run read by id.
        method_version: Method and strategy recorded on the run.
        window_start: First day of the window.
        window_end: Last day, inclusive.
        generated_on: ``--generated-on`` date.
        git_commit: Commit the run was generated from.
        cleaning_rule: Text cleaning rule read from ``runs.params_json``.
        boilerplate_path: Frozen boilerplate list path read from ``runs.params_json``.
        boilerplate_sha256: Its stored sha256.
        outlet_names: ``(source_id, name_en)`` for the six TV outlets, in column order.
        labels_en: ``(topic_id, label_en)`` for the 20 named topics, in spec order.
        labels_ka: ``(topic_id, label_ka)`` for the 20 named topics, in spec order.
        coverage: Every source, sorted by id, in figures or excluded.
        n_by_outlet: ``(source_id, N(o))`` for the six TV outlets, in column order.
        total_n: ``Σₒ N(o)`` over the six outlets.
        named_n: Publications in the 20 named topics over the six outlets.
        other_n: Publications in the other topics over the six outlets.
        not_assigned_n: Modelled publications in no topic (outliers) over the six outlets.
        agenda_rows: The FR-4 rows, descending pooled share.
        camp_rows: The FR-5 rows, descending camp gap.
        top_positive: The highlighted positive gaps (up to five).
        top_negative: The highlighted negative gaps (most negative first, up to five).
        daily: ``(topic_id, series)`` per named topic, agenda order.
        examples: The FR-7 representative headlines.
        limits: The FR-10 stored values.
        findings_en: ``findings.en.md`` text, or None when missing under ``--draft``.
        findings_ka: ``findings.ka.md`` text, or None when missing under ``--draft``.
        draft: True when ``--draft`` was given.
        ka_banner: ``"not_reviewed"`` / ``"changed"`` under ``--draft``, else None.
        warnings: FR-9 numbers in the findings text absent from the tables.
        input_hashes: ``(file name, sha256 of raw text or None)`` for the three inputs.
        reproduce: The exact CLI line the annex prints.
    """

    run_id: str
    method_version: str
    window_start: date
    window_end: date
    generated_on: date
    git_commit: str
    cleaning_rule: str
    boilerplate_path: str
    boilerplate_sha256: str
    outlet_names: tuple[tuple[str, str], ...]
    labels_en: tuple[tuple[int, str], ...]
    labels_ka: tuple[tuple[int, str], ...]
    coverage: tuple[CoverageRow, ...]
    n_by_outlet: tuple[tuple[str, int], ...]
    total_n: int
    named_n: int
    other_n: int
    not_assigned_n: int
    agenda_rows: tuple[AgendaRow, ...]
    camp_rows: tuple[CampRow, ...]
    top_positive: tuple[CampRow, ...]
    top_negative: tuple[CampRow, ...]
    daily: tuple[tuple[int, tuple[tuple[date, int, int], ...]], ...]
    examples: tuple[ExampleHeadline, ...]
    limits: LimitsFacts
    findings_en: str | None
    findings_ka: str | None
    draft: bool
    ka_banner: str | None
    warnings: tuple[str, ...]
    input_hashes: tuple[tuple[str, str | None], ...]
    reproduce: str


# --- FR-11a review record -------------------------------------------------------------------


def _sha256_raw(text: str | None) -> str | None:
    """Return the sha256 of the raw UTF-8 text, or None when the file is missing."""
    if text is None:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_ka_review_record(
    *,
    strings_ka: Mapping[str, str],
    labels_ka: Mapping[int, str],
    findings_ka: str | None,
    reviewed_on: date,
) -> dict[str, object]:
    """Build the FR-11a record from the current texts.

    Args:
        strings_ka: ``key -> Georgian text`` of the string table.
        labels_ka: ``topic_id -> reviewed label_ka`` for the 20 named topics.
        findings_ka: Text of ``findings.ka.md``, or None when it is missing.
        reviewed_on: The date the review is recorded under.

    Returns:
        The record shape FR-11a states: ``strings``, ``labels_ka``, ``findings_ka_sha256``,
        ``reviewed_on`` and ``skills``.

    Raises:
        PilotRefusedError: When ``findings.ka.md`` is missing, a ``ka`` key is missing, or a named
            topic has no reviewed ``label_ka``. Nothing is recorded in that case.
    """
    if findings_ka is None:
        raise PilotRefusedError("findings.ka.md is missing; the review cannot be recorded")
    missing = missing_ka_keys(strings_ka)
    if missing:
        raise PilotRefusedError(f"missing ka string for key: {missing[0]}")
    for topic_id in NAMED_TOPIC_IDS:
        label = labels_ka.get(topic_id)
        if label is None or not str(label).strip():
            raise PilotRefusedError(f"topic {topic_id} has no reviewed label_ka")
    return {
        "strings": {key: sha256_normalised(str(strings_ka[key])) for key in STRING_TABLE},
        "labels_ka": {
            str(topic_id): sha256_normalised(str(labels_ka[topic_id]))
            for topic_id in NAMED_TOPIC_IDS
        },
        "findings_ka_sha256": sha256_normalised(findings_ka),
        "reviewed_on": reviewed_on.isoformat(),
        "skills": list(REVIEW_SKILLS),
    }


def ka_review_json(record: Mapping[str, object]) -> str:
    """Return the canonical text of a review record (UTF-8, two-space indent, trailing newline)."""
    return json.dumps(record, ensure_ascii=False, indent=2) + "\n"


def verify_ka_review(
    record_text: str | None,
    *,
    strings_ka: Mapping[str, str],
    labels_ka: Mapping[int, str],
    findings_ka: str | None,
) -> tuple[str | None, str | None]:
    """Compare the recorded FR-11a hashes with the current texts.

    Args:
        record_text: Raw ``ka_review.json`` text, or None when the file is missing.
        strings_ka: Current ``key -> ka`` column.
        labels_ka: Current reviewed ``topic_id -> label_ka`` for the 20 named topics.
        findings_ka: Current ``findings.ka.md`` text, or None when missing.

    Returns:
        ``(state, message)``: ``state`` is None when everything matches, ``"missing"`` when the
        record is absent, ``"changed"`` when a hash differs; ``message`` names the group and item
        for a mismatch.
    """
    if record_text is None or not record_text.strip():
        return "missing", None
    try:
        record = json.loads(record_text)
    except json.JSONDecodeError:
        return "changed", "ka_review.json is not valid JSON"
    if not isinstance(record, dict):
        return "changed", "ka_review.json is not a JSON object"
    recorded_strings = record.get("strings")
    strings_map: Mapping[str, object] = (
        recorded_strings if isinstance(recorded_strings, dict) else {}
    )
    for key in STRING_TABLE:
        if strings_map.get(key) != sha256_normalised(str(strings_ka.get(key, ""))):
            return "changed", f"ka_review.json: string key '{key}' changed since review"
    extra = sorted(key for key in strings_map if key not in STRING_TABLE)
    if extra:
        return (
            "changed",
            f"ka_review.json: string key '{extra[0]}' is no longer in the string table",
        )
    recorded_labels = record.get("labels_ka")
    labels_map: Mapping[str, object] = recorded_labels if isinstance(recorded_labels, dict) else {}
    named_keys = {str(topic_id) for topic_id in NAMED_TOPIC_IDS}
    for topic_id in NAMED_TOPIC_IDS:
        expected = sha256_normalised(str(labels_ka.get(topic_id, "")))
        if labels_map.get(str(topic_id)) != expected:
            return "changed", f"ka_review.json: topic {topic_id} changed since review"
    extra_labels = sorted(key for key in labels_map if key not in named_keys)
    if extra_labels:
        return (
            "changed",
            f"ka_review.json: topic {extra_labels[0]} is no longer a named topic",
        )
    if findings_ka is None:
        return "changed", "ka_review.json: findings.ka.md is missing"
    if record.get("findings_ka_sha256") != sha256_normalised(findings_ka):
        return "changed", "ka_review.json: findings.ka.md changed since review"
    return None, None


# --- gate, integrity and FR-9 helpers -------------------------------------------------------


def _gate(store: PilotStore, run_id: str) -> tuple[AgendaRunInfo, StoredAgendaRun]:
    """Check FR-2 and FR-1; return the run's metrics and identity."""
    info = store.agenda_run(run_id)
    if info is None:
        raise PilotRefusedError(
            f"run {run_id} is not a stored agenda run; refusing to write (FR-2)"
        )
    stored = store.stored_agenda_run(run_id)
    if stored is None:
        raise PilotRefusedError(
            f"run {run_id} is not a stored agenda run; refusing to write (FR-2)"
        )
    verdict = recorded_g3_verdict(run_id)
    if verdict is None or not verdict.startswith("PASS"):
        raise PilotRefusedError(
            f"run {run_id} has no recorded PASS G3 verdict (D-059); refusing to publish topic "
            "figures (FR-1)"
        )
    return info, stored


def _reviewed_labels(store: PilotStore, run_id: str) -> tuple[dict[int, str], dict[int, str]]:
    """Check FR-1's label gate and return ``label_en`` and ``label_ka`` per named topic."""
    reviews = store.web_topic_label_reviews_latest(run_id)
    labels_en: dict[int, str] = {}
    labels_ka: dict[int, str] = {}
    for topic_id in NAMED_TOPIC_IDS:
        review = reviews.get(topic_id)
        if review is None:
            raise PilotRefusedError(f"topic {topic_id} has no review row; refusing to write (FR-1)")
        if not review.label_en or not review.label_en.strip():
            raise PilotRefusedError(
                f"topic {topic_id}'s newest review row has an empty label_en; refusing to write "
                "(FR-1)"
            )
        if not review.label_ka or not review.label_ka.strip():
            raise PilotRefusedError(
                f"topic {topic_id}'s newest review row has an empty label_ka; refusing to write "
                "(FR-1)"
            )
        labels_en[topic_id] = review.label_en
        labels_ka[topic_id] = review.label_ka
    return labels_en, labels_ka


def _check_integrity(
    store: PilotStore, info: AgendaRunInfo, run_id: str
) -> tuple[StoredWebTopic, ...]:
    """FR-2a: the stored assignments must still be the run's."""
    topics = store.stored_web_topics(run_id)
    assignments = {topic.topic_id: topic.n_assignments for topic in topics}
    stored_counts = store.web_topic_stored_counts(run_id)
    for topic_id in sorted(set(assignments) | set(stored_counts)):
        read = assignments.get(topic_id, 0)
        stored = stored_counts.get(topic_id, 0)
        if read != stored:
            raise PilotRefusedError(
                f"topic {topic_id}: assignments read {read} != web_topics.n_publications {stored}; "
                "the assignments are no longer this run's (FR-2a)"
            )
    total = sum(assignments.values())
    expected = info.n_modelled - info.n_outliers
    if total != expected:
        raise PilotRefusedError(
            f"total assignments {total} != the run's stored assigned total {expected} "
            "(n_modelled - n_outliers); the assignments are no longer this run's (FR-2a)"
        )
    return topics


def _representative_examples(store: PilotStore, run_id: str) -> tuple[ExampleHeadline, ...]:
    """FR-7: recompute two representative headlines per named topic, TV outlets only."""
    documents = store.pilot_topic_documents(run_id)
    vectors = store.stored_topic_vectors(run_id)
    examples: list[ExampleHeadline] = []
    for topic_id in NAMED_TOPIC_IDS:
        candidates = [
            document
            for document in documents.get(topic_id, ())
            if document.source_id in SOURCE_CAMP
        ]
        by_id: dict[str, TopicDocument] = {doc.publication_id: doc for doc in candidates}
        topic_vectors = vectors.by_topic.get(topic_id, {}) if vectors is not None else {}
        filtered = {
            publication_id: topic_vectors[publication_id]
            for publication_id in sorted(by_id)
            if publication_id in topic_vectors
        }
        if not filtered:
            continue
        chosen = representatives_from_vectors({topic_id: filtered}, per_topic=2).get(topic_id, ())
        for publication_id in chosen:
            document = by_id[publication_id]
            examples.append(
                ExampleHeadline(
                    topic_id=topic_id,
                    source_id=document.source_id,
                    published_on=document.published_on,
                    title=document.title,
                )
            )
    return tuple(examples)


def _table_numbers(
    *,
    agenda_rows: Sequence[AgendaRow],
    camp_rows_: Sequence[CampRow],
    n_by_outlet: Mapping[str, int],
    total_n: int,
    named_n: int,
    other_n: int,
    not_assigned_n: int,
    total_topics: int,
    limits: LimitsFacts,
    daily: Sequence[tuple[int, Sequence[tuple[date, int, int]]]],
    coverage: Sequence[CoverageRow],
) -> frozenset[tuple[Decimal, bool]]:
    """Return every number the generated tables show, keyed by ``(value, is_percent)`` (FR-9)."""
    numbers: set[tuple[Decimal, bool]] = set()

    def add_count(value: int) -> None:
        numbers.add((Decimal(value), False))

    def add_percent(share: Decimal) -> None:
        numbers.add(((share * 100).quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP), True))

    def add_share(share: Decimal) -> None:
        add_percent(share)
        numbers.add((share.quantize(_SIX_DECIMALS, rounding=ROUND_HALF_UP), False))

    for value in (total_n, named_n, other_n, not_assigned_n, total_topics, NAMED_TOPIC_COUNT):
        add_count(value)
    for value in n_by_outlet.values():
        add_count(value)
    for index, agenda in enumerate(agenda_rows, start=1):
        add_count(index)
        add_count(agenda.n)
        add_share(agenda.pooled_share)
        for source, count in agenda.counts:
            add_count(count)
            add_share(agenda.share(source, n_by_outlet))
    for camp in camp_rows_:
        for _source, share in camp.outlet_shares:
            add_share(share)
        add_percent(camp.s_pro)
        add_percent(camp.s_opp)
        numbers.add((camp.gap.quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP), False))
        if camp.ratio is not None:
            numbers.add((camp.ratio.quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP), False))
    for _topic_id, series in daily:
        for _day, pro, opp in series:
            add_count(pro)
            add_count(opp)
    for covered in coverage:
        for value in (
            covered.n_stored,
            covered.n_with_body,
            covered.n_modelled,
            covered.n_outliers,
        ):
            add_count(value)
        if covered.n_stored:
            add_percent(decimal_share(covered.n_with_body, covered.n_stored))
    add_percent(limits.outlier_share)
    add_percent(limits.named_share)
    add_percent(limits.postv_coverage)
    for value in (
        limits.formula_stored,
        limits.formula_with_text,
        limits.opp_outlets,
        limits.mislabelled,
    ):
        add_count(value)
    return frozenset(numbers)


def _warnings(
    findings_texts: Sequence[str | None], numbers: frozenset[tuple[Decimal, bool]]
) -> tuple[str, ...]:
    """Return the FR-9 warnings: findings numbers absent from the tables, in reading order."""
    missing: list[str] = []
    for text in findings_texts:
        if not text:
            continue
        for token in extract_numbers(text):
            value, is_percent = parse_number(token)
            if (value, is_percent) in numbers:
                continue
            if token not in missing:
                missing.append(token)
    return tuple(missing)


def _missing_leading_days(
    first: date | None, window_start: date, window_end: date
) -> tuple[date, ...]:
    """Return the leading window days an outlet has no publication for."""
    days: list[date] = []
    if first is None:
        day = window_start
        while day <= window_end:
            days.append(day)
            day += timedelta(days=1)
        return tuple(days)
    if first <= window_start:
        return ()
    last_missing = min(first - timedelta(days=1), window_end)
    day = window_start
    while day <= last_missing:
        days.append(day)
        day += timedelta(days=1)
    return tuple(days)


def _stored_param(params: Mapping[str, object], name: str, run_id: str) -> str:
    """Return a string parameter from ``runs.params_json`` or refuse."""
    value = params.get(name)
    if not isinstance(value, str) or not value.strip():
        raise PilotRefusedError(f"run {run_id} params_json carries no {name}; cannot build (FR-15)")
    return value


def build_pilot_report(
    store: PilotStore,
    *,
    run_id: str,
    generated_on: date,
    git_commit: str,
    findings_en: str | None,
    findings_ka: str | None,
    ka_review_text: str | None,
    draft: bool,
    strings_ka: Mapping[str, str],
    string_keys: Sequence[str],
    out_dir: str = DEFAULT_OUT_DIR,
) -> PilotReport:
    """Assemble the pilot report or refuse before anything is rendered (SPEC-025 §5).

    Args:
        store: Read-only repository slice.
        run_id: The run to read by id (never as the newest).
        generated_on: ``--generated-on`` date; no wall-clock time enters the output.
        git_commit: Commit the outputs are attributed to.
        findings_en: Text of ``<out>/findings.en.md``, or None when absent.
        findings_ka: Text of ``<out>/findings.ka.md``, or None when absent.
        ka_review_text: Raw text of ``<out>/ka_review.json``, or None when absent.
        draft: True when ``--draft`` was given.
        strings_ka: The ``ka`` column of the string table.
        string_keys: Every key the string table must carry.
        out_dir: Output folder printed in the reproduce line.

    Returns:
        The assembled report, ready for rendering.

    Raises:
        PilotRefusedError: On any FR-1, FR-2, FR-2a, FR-8, FR-11 or FR-11a refusal.
    """
    info, stored = _gate(store, run_id)
    labels_en, labels_ka = _reviewed_labels(store, run_id)
    _check_integrity(store, info, run_id)

    if not draft:
        absent = [
            name
            for name, text in (("findings.en.md", findings_en), ("findings.ka.md", findings_ka))
            if text is None
        ]
        if absent:
            raise PilotRefusedError(
                f"{' and '.join(absent)} missing from the output folder; refusing to write without "
                "--draft (FR-8)"
            )

    missing_keys = tuple(key for key in string_keys if not str(strings_ka.get(key, "")).strip())
    if missing_keys:
        raise PilotRefusedError(f"missing ka string for key: {missing_keys[0]} (FR-11)")

    review_state, review_message = verify_ka_review(
        ka_review_text,
        strings_ka=strings_ka,
        labels_ka=labels_ka,
        findings_ka=findings_ka,
    )
    if not draft:
        if review_state == "missing":
            raise PilotRefusedError(
                "ka_review.json is missing; record it with `gtaf report-pilot-ka-review` only when "
                "George says the Georgian review is done (FR-11a)"
            )
        if review_state == "changed":
            raise PilotRefusedError(f"{review_message} (FR-11a)")
    ka_banner = (
        {"missing": "not_reviewed", "changed": "changed"}.get(review_state or "") if draft else None
    )

    source_rows = store.list_web_sources(active_only=False)
    sources_by_id: dict[str, WebSource] = {source.source_id: source for source in source_rows}
    outlet_metrics: dict[str, OutletCounts] = {
        row.source_id: row for row in store.web_topic_outlet_counts(run_id)
    }
    n_by_outlet: dict[str, int] = {
        source: (outlet_metrics[source].n_modelled if source in outlet_metrics else 0)
        for source in PILOT_OUTLETS
    }
    outlet_names = tuple(
        (source, sources_by_id[source].name_en if source in sources_by_id else source)
        for source in PILOT_OUTLETS
    )

    topic_tv_counts: dict[int, dict[str, int]] = {}
    daily_outlet: dict[int, dict[date, dict[str, int]]] = {}
    for topic_id, day, source_id, count in store.pilot_topic_daily_counts(run_id):
        if source_id not in SOURCE_CAMP:
            continue
        topic_counts = topic_tv_counts.setdefault(topic_id, {})
        topic_counts[source_id] = topic_counts.get(source_id, 0) + int(count)
        day_counts = daily_outlet.setdefault(topic_id, {}).setdefault(day, {})
        day_counts[source_id] = day_counts.get(source_id, 0) + int(count)

    named_counts = {topic_id: topic_tv_counts.get(topic_id, {}) for topic_id in NAMED_TOPIC_IDS}
    agenda_rows = [
        build_agenda_row(topic_id, named_counts[topic_id], n_by_outlet)
        for topic_id in NAMED_TOPIC_IDS
    ]
    agenda_rows.sort(key=lambda row: (-row.pooled_share, row.topic_id))
    camps = camp_rows(named_counts, n_by_outlet)
    top_positive, top_negative = highlighted(camps)
    daily = tuple(
        (
            row.topic_id,
            daily_series(daily_outlet.get(row.topic_id, {}), info.window_start, info.window_end),
        )
        for row in agenda_rows
    )
    examples = _representative_examples(store, run_id)

    total_n = sum(n_by_outlet.values())
    total_outliers = sum(
        outlet_metrics[source].n_outliers if source in outlet_metrics else 0
        for source in PILOT_OUTLETS
    )
    named_n = sum(sum(counts.values()) for counts in named_counts.values())
    tv_assigned = sum(sum(counts.values()) for counts in topic_tv_counts.values())
    other_n = tv_assigned - named_n
    not_assigned_n = total_n - tv_assigned
    formula = outlet_metrics.get("formula")
    postv = outlet_metrics.get("postv")
    limits = LimitsFacts(
        outlier_share=decimal_share(total_outliers, total_n),
        named_share=decimal_share(named_n, total_n),
        named_topics=NAMED_TOPIC_COUNT,
        total_topics=stored.n_topics,
        opp_outlets=len(OPP_SOURCES),
        formula_stored=formula.n_stored if formula else 0,
        formula_with_text=formula.n_with_body if formula else 0,
        imedi_missing=_missing_leading_days(
            store.pilot_first_publication_dates(run_id).get("imedi"),
            info.window_start,
            info.window_end,
        ),
        postv_coverage=decimal_share(
            postv.n_with_body if postv else 0, postv.n_stored if postv else 0
        ),
        mislabelled=MISLABELLED_LABELS,
    )

    coverage_rows: list[CoverageRow] = []
    for source in sorted(source_rows, key=lambda item: item.source_id):
        metric = outlet_metrics.get(source.source_id)
        coverage_rows.append(
            CoverageRow(
                source_id=source.source_id,
                name_en=source.name_en,
                leaning=source.leaning,
                in_figures=source.source_id in SOURCE_CAMP,
                n_stored=metric.n_stored if metric else 0,
                n_with_body=metric.n_with_body if metric else 0,
                n_modelled=metric.n_modelled if metric else 0,
                n_outliers=metric.n_outliers if metric else 0,
                exclusion=None if source.source_id in SOURCE_CAMP else EXCLUDED_NOT_TV,
            )
        )
    coverage = tuple(coverage_rows)

    params = store.run_params(run_id)
    cleaning_rule = _stored_param(params, "text_cleaning", run_id)
    boilerplate_path = _stored_param(params, "boilerplate_file", run_id)
    boilerplate_sha256 = _stored_param(params, "boilerplate_sha256", run_id)

    numbers = _table_numbers(
        agenda_rows=agenda_rows,
        camp_rows_=camps,
        n_by_outlet=n_by_outlet,
        total_n=total_n,
        named_n=named_n,
        other_n=other_n,
        not_assigned_n=not_assigned_n,
        total_topics=stored.n_topics,
        limits=limits,
        daily=daily,
        coverage=coverage,
    )
    warnings = _warnings((findings_en, findings_ka), numbers)

    reproduce = (
        f"gtaf report-pilot --run {run_id} --out {out_dir} "
        f"--generated-on {generated_on.isoformat()}" + (" --draft" if draft else "")
    )
    return PilotReport(
        run_id=run_id,
        method_version=info.method_version,
        window_start=info.window_start,
        window_end=info.window_end,
        generated_on=generated_on,
        git_commit=git_commit,
        cleaning_rule=cleaning_rule,
        boilerplate_path=boilerplate_path,
        boilerplate_sha256=boilerplate_sha256,
        outlet_names=outlet_names,
        labels_en=tuple((topic_id, labels_en[topic_id]) for topic_id in NAMED_TOPIC_IDS),
        labels_ka=tuple((topic_id, labels_ka[topic_id]) for topic_id in NAMED_TOPIC_IDS),
        coverage=coverage,
        n_by_outlet=tuple((source, n_by_outlet[source]) for source in PILOT_OUTLETS),
        total_n=total_n,
        named_n=named_n,
        other_n=other_n,
        not_assigned_n=not_assigned_n,
        agenda_rows=tuple(agenda_rows),
        camp_rows=camps,
        top_positive=top_positive,
        top_negative=top_negative,
        daily=daily,
        examples=examples,
        limits=limits,
        findings_en=findings_en,
        findings_ka=findings_ka,
        draft=draft,
        ka_banner=ka_banner,
        warnings=warnings,
        input_hashes=(
            ("findings.en.md", _sha256_raw(findings_en)),
            ("findings.ka.md", _sha256_raw(findings_ka)),
            ("ka_review.json", _sha256_raw(ka_review_text)),
        ),
        reproduce=reproduce,
    )
