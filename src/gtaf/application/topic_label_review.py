"""Record a person's verdicts on a stored run's topic labels (D-062 §4, D-064).

The review document is the input and the database is the record: the parser reads the document's own
``verdict:`` lines, so the row and the file cannot disagree. Nothing here asks a model anything — a
reviewed name is a person's words, copied.

What is refused, because guessing is worse than refusing (never guess a classification):

* a topic section with no ``verdict:`` line — nobody judged it, so it has no name to publish;
* a ``rename to:`` without both languages — the printer reads the Georgian name and the pilot report
  reads the English one, so a half verdict would publish one of them as a proposal;
* a topic the run does not store — the document and the run disagree about which fit was judged;
* a run that is not stored — a typo in an id is a config refusal, not a traceback.

A re-review is a new row on a new date, never an update (D-062 §4). Re-running the same document on
the same date therefore records nothing new, and the result says how much was already there.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from gtaf.domain.agenda import (
    LABEL_REVIEW_VERDICTS,
    StoredAgendaRun,
    StoredWebTopic,
    TopicLabelReview,
)

_TOPIC_HEADING = re.compile(r"^##\s+topic\s+(\d+)\b")
_VERDICT_LINE = re.compile(r"^-\s+verdict:\s*(?P<verdict>.+?)\s*$")
_PROPOSAL_KA = re.compile(r"^-\s+label_ka:\s*(?P<label>.+?)\s*$")
_PROPOSAL_EN = re.compile(r"^-\s+label_en:\s*(?P<label>.+?)\s*$")
_RENAME = re.compile(
    r'^rename to:\s*EN\s*"(?P<en>(?:[^"\\]|\\.)*)"\s*\|\s*KA\s*"(?P<ka>(?:[^"\\]|\\.)*)"\s*$'
)
_UNESCAPE = re.compile(r"\\(.)")


class ReviewDocumentError(ValueError):
    """Raised when the review document does not say something a verdict can be stored from."""


def _unescape(value: str) -> str:
    """Undo the document's escaping of a quoted name (``\\"`` is a quote inside the name)."""
    return _UNESCAPE.sub(r"\1", value)


def _verdict_from(
    topic_id: int, verdict: str | None, proposal_ka: str | None, proposal_en: str | None
) -> TopicLabelReview:
    """Turn one section's lines into a verdict, refusing anything the document did not settle."""
    if verdict is None:
        raise ReviewDocumentError(
            f"topic {topic_id} has no verdict line; a topic nobody judged has no name to publish "
            f"(FR-16, D-062 §4)"
        )
    if verdict == "ok":
        if not proposal_ka:
            raise ReviewDocumentError(
                f"topic {topic_id} is accepted but carries no label_ka line, so there is no proposal "
                f"to publish"
            )
        return TopicLabelReview(
            topic_id=topic_id,
            verdict="ok",
            label_ka=proposal_ka,
            label_en=proposal_en or None,
        )
    if not verdict.startswith("rename to:"):
        raise ReviewDocumentError(
            f"topic {topic_id} has verdict {verdict!r}, which is neither "
            f"{' nor '.join(repr(v) for v in LABEL_REVIEW_VERDICTS)} nor a 'rename to:' line"
        )
    match = _RENAME.match(verdict)
    if match is None:
        raise ReviewDocumentError(
            f"topic {topic_id} has a rename that does not carry both languages: expected "
            '`rename to: EN "..." | KA "..."`, found ' + repr(verdict)
        )
    label_ka = _unescape(match.group("ka")).strip()
    label_en = _unescape(match.group("en")).strip()
    if not label_ka or not label_en:
        raise ReviewDocumentError(
            f"topic {topic_id} has a rename without both languages; a half verdict would publish "
            f"one language as the proposal"
        )
    return TopicLabelReview(
        topic_id=topic_id, verdict="renamed", label_ka=label_ka, label_en=label_en
    )


def parse_review_document(text: str) -> tuple[TopicLabelReview, ...]:
    """Read the verdicts a review document states, in document order.

    Args:
        text: The markdown document's text, as ``docs/WEB-TOPIC-LABELS-REVIEW.md`` is written.

    Returns:
        One :class:`TopicLabelReview` per ``## topic <id>`` section, in the order the sections appear.

    Raises:
        ReviewDocumentError: When a section has no verdict, a rename does not carry both languages,
            or a topic is reviewed more than once. Nothing is returned partially.

    Notes:
        Only the lines this reader needs are interpreted — ``## topic <id>``, ``- label_ka:``,
        ``- label_en:`` and ``- verdict:``. The proposal lines stay in the document as DeepSeek wrote
        them (D-062 §1); an ``ok`` verdict copies them rather than re-typing a name.
    """
    reviews: list[TopicLabelReview] = []
    seen: set[int] = set()
    section: dict[str, str] = {}

    def flush() -> None:
        if not section:
            return
        topic_id = int(section["topic"])
        if topic_id in seen:
            raise ReviewDocumentError(
                f"topic {topic_id} is reviewed more than once; one document states one verdict per "
                f"topic"
            )
        seen.add(topic_id)
        reviews.append(
            _verdict_from(topic_id, section.get("verdict"), section.get("ka"), section.get("en"))
        )
        section.clear()

    for raw in text.splitlines():
        line = raw.strip()
        heading = _TOPIC_HEADING.match(line)
        if heading is not None:
            flush()
            section["topic"] = heading.group(1)
            continue
        if not section:
            continue
        for pattern, key in (
            (_PROPOSAL_KA, "ka"),
            (_PROPOSAL_EN, "en"),
            (_VERDICT_LINE, "verdict"),
        ):
            match = pattern.match(line)
            if match is not None:
                section[key] = match.group(1)
                break
    flush()

    if not reviews:
        raise ReviewDocumentError(
            "the document carries no verdict lines; there is nothing to record (D-062 §4)"
        )
    return tuple(reviews)


class TopicLabelReviewStore(Protocol):
    """The persistence a review pass reads and writes through (D-062 §4)."""

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return the named run (or the newest), or None when no agenda run is stored."""
        ...

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return the run's topics, so a verdict about a missing topic is caught before the write."""
        ...

    def insert_web_topic_label_reviews(
        self,
        run_id: str,
        reviews: Sequence[TopicLabelReview],
        *,
        reviewed_on: date,
        reviewer: str,
        source: str,
    ) -> int:
        """Insert the verdicts not yet recorded for that date and return how many were new."""
        ...


@dataclass(frozen=True, slots=True)
class ReviewRecordResult:
    """Outcome of recording a review document (D-062 §4).

    Attributes:
        run_id: The run the verdicts judge.
        recorded: Rows written in this pass.
        already_recorded: Verdicts for that date that were already stored, so a re-run is visible as
            a re-run rather than as silence.
    """

    run_id: str
    recorded: int
    already_recorded: int


def record_label_reviews(
    store: TopicLabelReviewStore,
    *,
    run_id: str | None,
    document: str,
    reviewer: str,
    reviewed_on: date,
    source: str,
) -> ReviewRecordResult:
    """Store one review document's verdicts against the run it judges (D-062 §4).

    Args:
        store: The stored run, its topics and the review table.
        run_id: The run the verdicts judge, or None for the newest stored run.
        document: The review document's text.
        reviewer: Who recorded the verdicts.
        reviewed_on: The date the verdicts carry; a re-review is a new date, never an update.
        source: The document's path, stored with every row so a reader can check it against the file.

    Returns:
        How many rows were written and how many were already recorded for that date.

    Raises:
        ReviewDocumentError: The document is not readable as a set of verdicts.
        LookupError: The run is not stored, or stores no topics.
        ValueError: The document judges a topic the run does not store.

    Notes:
        The whole document is parsed and checked against the run *before* the first row is written: a
        document that is wrong about one topic writes nothing.
    """
    reviews = parse_review_document(document)
    info = store.stored_agenda_run(run_id)
    if info is None:
        raise LookupError(
            f"run {run_id} is not a stored agenda run"
            if run_id
            else "no agenda run is stored; run `gtaf agenda` first"
        )
    topics = store.stored_web_topics(info.run_id)
    if not topics:
        raise LookupError(f"run {info.run_id} stores no topics to review")
    stored = {topic.topic_id for topic in topics}
    missing = [review.topic_id for review in reviews if review.topic_id not in stored]
    if missing:
        numbers = ", ".join(str(topic_id) for topic_id in missing)
        raise ValueError(
            f"run {info.run_id} stores no topic {numbers}; the document and the run disagree about "
            f"which fit was judged, so nothing was written"
        )

    recorded = store.insert_web_topic_label_reviews(
        info.run_id, reviews, reviewed_on=reviewed_on, reviewer=reviewer, source=source
    )
    return ReviewRecordResult(
        run_id=info.run_id,
        recorded=recorded,
        already_recorded=len(reviews) - recorded,
    )
