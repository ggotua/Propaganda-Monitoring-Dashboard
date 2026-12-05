"""Entman framing: the four functions, the prevalence and size thresholds, and the share arithmetic.

SPEC-014 defines framing as the four functions Entman (1993) names — problem definition, causal
interpretation, moral judgement, treatment recommendation — and fixes the thresholds a figure must clear
before it may be published. All of that lives here as pure data and pure functions so the checks are
testable without a database or a model.

The rules that matter, and why they are code rather than prose:

* A function the text does not carry is ``None``. A model that invents a remedy to look complete has
  produced a finding the text does not support, so parsing rejects empty placeholders rather than
  coercing them into content.
* A topic below :data:`MIN_TOPIC_PUBLICATIONS` in an outlet-week is **not** framed; it is marked with
  :data:`BELOW_THRESHOLD`. "Not measured" and "measured, nothing there" are different claims.
* A cluster below :data:`MIN_FRAME_SIZE` is a count with a caveat, not a frame.
* An agreement rate below :data:`MIN_AGREEMENT` over fewer than :data:`MIN_VALIDATION_SAMPLE` items
  cannot support a share, so :class:`ValidationGate` refuses it.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final

from gtaf.domain.llm import ModelSpec, estimate_cost

# --- thresholds (changing any of these is a policy change: ask first) -----------------------

MIN_TOPIC_PUBLICATIONS: Final = 30
"""Publications in one outlet-week before a topic is prevalent enough to frame (FR-1)."""

MIN_FRAME_SIZE: Final = 10
"""Publications in a cluster before the cluster may be reported as a frame (FR-3)."""

MIN_AGREEMENT: Final = 0.80
"""Cross-vendor agreement a frame must reach to be published as validated (FR-4, G-8)."""

MIN_VALIDATION_SAMPLE: Final = 30
"""Items a validation pass must cover; a smaller sample cannot carry an 0.80 claim (FR-4)."""

PARTIAL_FRAME_MAX_PRESENT: Final = 2
"""A frame carrying two functions or fewer is partial and must be flagged (§8.2)."""

FRAMED: Final = "framed"
BELOW_THRESHOLD: Final = "framing not run — below threshold"
"""The marker written for a topic that did not clear the prevalence floor (FR-1).

A fixed phrase, not per-report wording: a reader must be able to tell "we did not look" from "we
looked and found nothing".
"""

PROMPT_VERSION: Final = "framing-entman-v1"
CLUSTER_PROMPT_VERSION: Final = "framing-label-v1"

FUNCTIONS: Final = ("problem", "cause", "moral_judgement", "remedy")

_NULLISH: Final = frozenset({"", "-", "n/a", "na", "none", "null", "nihil"})

# Conservative pre-call estimate: Georgian runs about one token per two characters (see
# ``gtaf.domain.llm.estimate_tokens``), and a frame reply is a short JSON object.
DEFAULT_PROMPT_CHARS: Final = 2000
DEFAULT_OUTPUT_TOKENS: Final = 200


def _clean(value: object) -> str | None:
    """Return a stripped string, or None when the model wrote a placeholder instead of content."""
    if value is None:
        return None
    text = str(value).strip().strip('"').strip()
    return None if text.lower() in _NULLISH else text


def _json_object(reply: str) -> dict[str, object] | None:
    """Return the first JSON object in a reply, or None when there is not one."""
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    if match is None:
        return None
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


@dataclass(frozen=True, slots=True)
class EntmanFunctions:
    """The four framing functions extracted from one publication.

    Attributes:
        problem: What the text presents as the problem.
        cause: What or who the text blames for it.
        moral_judgement: How the text evaluates the actors involved.
        remedy: The action the text proposes.
    """

    problem: str | None
    cause: str | None
    moral_judgement: str | None
    remedy: str | None

    def present(self) -> tuple[str, ...]:
        """Return the names of the functions the text actually carries."""
        return tuple(name for name in FUNCTIONS if getattr(self, name) is not None)

    def is_partial(self) -> bool:
        """Return True when two or more functions are absent (§8.2)."""
        return len(self.present()) <= PARTIAL_FRAME_MAX_PRESENT

    def clustering_text(self) -> str:
        """Return the text clustered by FR-3: the present functions in a fixed order."""
        parts = [
            f"{name}: {getattr(self, name)}"
            for name in FUNCTIONS
            if getattr(self, name) is not None
        ]
        return "; ".join(parts)


def parse_functions(reply: str) -> EntmanFunctions | None:
    """Parse a model reply into the four functions.

    Args:
        reply: Raw model output, expected to be a JSON object.

    Returns:
        The functions, or None when the reply is not a readable JSON object.

    Notes:
        Absent or placeholder values become ``None``. A reply that cannot be read is *not* treated as an
        empty frame: "the text carries no remedy" and "we could not read the answer" are the difference
        between a finding and a fabrication.
    """
    payload = _json_object(reply)
    if payload is None:
        return None
    return EntmanFunctions(
        problem=_clean(payload.get("problem")),
        cause=_clean(payload.get("cause")),
        moral_judgement=_clean(payload.get("moral_judgement")),
        remedy=_clean(payload.get("remedy")),
    )


def build_prompt(*, title: str, excerpt: str) -> str:
    """Build the extraction prompt for one publication.

    Args:
        title: Publication title.
        excerpt: Publication excerpt or body opening.

    Returns:
        The prompt, naming all four functions and permitting ``null``.
    """
    return (
        "შენ ხარ მედია ანალიტიკოსი. წაიკითხე ქვემოთ მოცემული პუბლიკაცია და ამოიღე ჩარჩოს (framing) "
        "ოთხი ფუნქცია. ტექსტში არსებული ფუნქცია ჩაწერე მოკლე ციტატით ან პერიფრაზით. "
        "თუ ფუნქცია ტექსტში არ არის, დაწერე null — არ გამოიგონო.\n\n"
        'პასუხი მხოლოდ JSON ობიექტი: {"problem": ..., "cause": ..., "moral_judgement": ..., '
        '"remedy": ...}\n\n'
        f"სათაური: {title}\nტექსტი: {excerpt}\n"
    )


def build_cluster_prompt(*, members: Sequence[str], clusters: Sequence[tuple[int, int]]) -> str:
    """Build the prompt asking a model to name one cluster.

    Args:
        members: Frame texts of the cluster's members.
        clusters: ``(cluster_id, size)`` for every cluster, so the model sees the alternatives.

    Returns:
        The prompt, asking for a Georgian and an English label.
    """
    options = "\n".join(
        f"cluster {cluster_id}: {size} publications" for cluster_id, size in clusters
    )
    body = "\n".join(f"- {text}" for text in members)
    return (
        "ქვემოთ მოცემულია ერთი კლასტერის წევრების ჩარჩოები (problem/cause/moral_judgement/remedy). "
        "დაასახელე კლასტერი მოკლედ, ქართულად და ინგლისურად. სახელი აღწეროს ჩარჩო, არა თემა.\n\n"
        f"{body}\n\nკლასტერების სია:\n{options}\n\n"
        'პასუხი მხოლოდ JSON ობიექტი: {"label_en": ..., "label_ka": ...}\n'
    )


@dataclass(frozen=True, slots=True)
class ClusterLabel:
    """A cluster's bilingual name.

    Attributes:
        label_en: English label, used in the figures.
        label_ka: Georgian label, used in the report.
    """

    label_en: str
    label_ka: str | None


def parse_cluster_label(reply: str) -> ClusterLabel | None:
    """Parse a cluster-label reply.

    Args:
        reply: Raw model output.

    Returns:
        The label, or None when the reply carries no usable English label.
    """
    payload = _json_object(reply)
    if payload is None:
        return None
    label_en = _clean(payload.get("label_en"))
    if label_en is None:
        return None
    return ClusterLabel(label_en=label_en, label_ka=_clean(payload.get("label_ka")))


def build_choice_prompt(*, options: Sequence[tuple[int, str]], text: str) -> str:
    """Build the prompt asking a different vendor which frame a publication belongs to (FR-4).

    Args:
        options: ``(cluster_id, label_en)`` for every frame the publication may belong to.
        text: The publication's extracted frame text.

    Returns:
        The prompt, offering the labelled frames as the only choices.

    Notes:
        The validator picks from the frames the primary model produced; it never names a new one. That
        keeps the check about agreement with a given clustering, which is what the agreement rate means.
    """
    listing = "\n".join(
        f'{{"cluster_id": {cluster_id}, "label_en": "{label}"}}' for cluster_id, label in options
    )
    return (
        "ქვემოთ მოცემულია ერთი პუბლიკაციის ჩარჩო. შეადარე ის ჩამოთვლილ ჩარჩოებს და აირჩიე ერთი. "
        "თუ არცერთი არ ერგება, დაწერე -1.\n\n"
        f"ჩარჩოები:\n{listing}\n\n"
        f"პუბლიკაციის ჩარჩო: {text}\n\n"
        'პასუხი მხოლოდ JSON ობიექტი: {"cluster_id": <id>, "label_en": <არჩეული ჩარჩო>}\n'
    )


def parse_cluster_choice(reply: str) -> int | None:
    """Parse a validation reply into the cluster id the validator chose.

    Args:
        reply: Raw model output.

    Returns:
        The chosen cluster id (``-1`` when it rejected every option), or None when the reply carries no
        usable id.
    """
    payload = _json_object(reply)
    if payload is None:
        return None
    value = payload.get("cluster_id")
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def week_start(day: date) -> date:
    """Return the Monday of the ISO week containing ``day``.

    Args:
        day: Any local date.

    Returns:
        The Monday of that week.

    Notes:
        The prevalence threshold is per outlet-week, so a fixed Monday anchor is what keeps one
        publication from counting in two windows.
    """
    return day - timedelta(days=day.weekday())


@dataclass(frozen=True, slots=True)
class TopicPublication:
    """One publication, with the topic an upstream stage assigned to it.

    Attributes:
        topic_id: Topic the publication was assigned to.
        topic_label: Human label of that topic.
        publication_id: Publication identity.
        source_id: Outlet.
        published_at: Publication instant, UTC-naive; None when the outlet did not date it.
        title: Title.
        excerpt: Excerpt or body opening.
    """

    topic_id: int
    topic_label: str
    publication_id: str
    source_id: str
    published_at: datetime | None
    title: str
    excerpt: str

    @property
    def local_date(self) -> date | None:
        """Return the Tbilisi publication date, or None when the publication is undated.

        Notes:
            Instants are stored UTC-naive and Tbilisi is a fixed UTC+4 (no ``zoneinfo``), so the local
            date is a constant shift — the same rule the rest of the pipeline uses.
        """
        if self.published_at is None:
            return None
        return (self.published_at + timedelta(hours=4)).date()

    def prompt_chars(self) -> int:
        """Return the characters this publication contributes to a prompt."""
        return len(self.title) + len(self.excerpt)


def is_prevalent(count: int, *, minimum: int = MIN_TOPIC_PUBLICATIONS) -> bool:
    """Return True when a topic is prevalent enough in an outlet-week to frame (FR-1)."""
    return count >= minimum


def topic_status(count: int) -> str:
    """Return the status marker for a topic cell: ``framed`` or the below-threshold phrase."""
    return FRAMED if is_prevalent(count) else BELOW_THRESHOLD


def is_reportable_cluster(size: int, *, minimum: int = MIN_FRAME_SIZE) -> bool:
    """Return True when a cluster is large enough to be reported as a frame (FR-3)."""
    return size >= minimum


def cluster_is_partial(present_counts: Sequence[int]) -> bool:
    """Return True when most members of a cluster are partial frames (§8.2).

    Args:
        present_counts: Number of functions present per member.

    Returns:
        True when strictly more than half the members carry
        :data:`PARTIAL_FRAME_MAX_PRESENT` functions or fewer.
    """
    if not present_counts:
        return False
    partial = sum(1 for count in present_counts if count <= PARTIAL_FRAME_MAX_PRESENT)
    return partial * 2 > len(present_counts)


@dataclass(frozen=True, slots=True)
class ValidationGate:
    """The evidence a frame must carry before its share may be published (FR-4, G-8).

    Attributes:
        sample_size: Items the validator judged.
        agreement: Share of items where the validator agreed.
        vendor: Vendor of the validator, recorded so the check cannot be self-validation (D-010).
    """

    sample_size: int
    agreement: float
    vendor: str

    def meets_sample(self) -> bool:
        """Return True when the sample is large enough to carry an agreement claim."""
        return self.sample_size >= MIN_VALIDATION_SAMPLE

    def is_validated(self) -> bool:
        """Return True when both the sample floor and the agreement floor are met."""
        return self.meets_sample() and self.agreement >= MIN_AGREEMENT

    def note(self) -> str:
        """Return the phrase to print beside the frame."""
        if not self.meets_sample():
            return (
                f"not validated — sample of {self.sample_size} is below the "
                f"{MIN_VALIDATION_SAMPLE} minimum"
            )
        if self.agreement < MIN_AGREEMENT:
            return (
                f"not validated — agreement {self.agreement:.2f} is below the "
                f"{MIN_AGREEMENT:.2f} floor"
            )
        return f"validated — agreement {self.agreement:.2f} over {self.sample_size} items"


def estimate_run_cost(
    calls: int,
    *,
    spec: ModelSpec,
    prompt_chars: int = DEFAULT_PROMPT_CHARS,
    output_tokens: int = DEFAULT_OUTPUT_TOKENS,
) -> float:
    """Estimate the cost of a run before it is sent (FR-6).

    Args:
        calls: Number of model calls the run will make.
        spec: Model whose prices apply.
        prompt_chars: Total prompt characters across those calls.
        output_tokens: Expected output tokens per call.

    Returns:
        Estimated cost in USD.

    Notes:
        Deliberately an over-estimate: Georgian is about one token per two characters
        (``gtaf.domain.llm.estimate_tokens``), and refusing a run slightly early is far cheaper than
        overshooting a monthly cap. The arithmetic is integer token counts times per-million rates, so
        a reader can redo it by hand.
    """
    if spec.free_tier or calls <= 0:
        return 0.0
    input_tokens = max(1, math.ceil(prompt_chars / 2))
    return estimate_cost(spec, input_tokens, calls * output_tokens)


def budget_allows(estimate_usd: float, *, budget: float, spent: float) -> bool:
    """Return True when ``estimate_usd`` still fits in the remaining budget (FR-6).

    Args:
        estimate_usd: Estimated cost of the run.
        budget: Monthly budget in USD.
        spent: Amount already spent this month.

    Returns:
        True when the estimate does not exceed what is left. An estimate equal to the remainder is
        allowed: refusing an affordable run is also a failure.
    """
    return estimate_usd <= round(max(budget - spent, 0.0), 10)


@dataclass(frozen=True, slots=True)
class FrameRow:
    """One stored frame extraction.

    Attributes:
        publication_id: Publication the frame was extracted from.
        topic_id: Topic the publication belongs to.
        source_id: Outlet.
        published_on: Tbilisi publication date.
        functions: The extracted functions.
        model: Model that answered.
        prompt_version: Prompt template that produced it, so a re-run stays comparable.
    """

    publication_id: str
    topic_id: int
    source_id: str
    published_on: date
    functions: EntmanFunctions
    model: str
    prompt_version: str


@dataclass(frozen=True, slots=True)
class ClusterRecord:
    """One inductive frame cluster.

    Attributes:
        cluster_id: Cluster index within the run.
        size: Number of member publications.
        label_en: English label; None when the cluster is below the size floor or unlabelled.
        label_ka: Georgian label.
        functions_present: Functions represented in the cluster.
        partial: True when most members are partial frames (§8.2).
        method_version: Clustering method and version (D-009).
        prompt_version: Label prompt version.
        validation_sample: Items the validator judged, once validated.
        agreement: Validator agreement, once validated.
        validator_model: Model that produced the verdict, once validated.
        validated: True only when the validation gate passed.
    """

    cluster_id: int
    size: int
    label_en: str | None
    label_ka: str | None
    functions_present: tuple[str, ...]
    partial: bool
    method_version: str
    prompt_version: str
    validation_sample: int | None = None
    agreement: float | None = None
    validator_model: str | None = None
    validated: bool = False

    @property
    def reportable(self) -> bool:
        """Return True when the cluster is large enough and labelled, so it may be reported."""
        return is_reportable_cluster(self.size) and self.label_en is not None


@dataclass(frozen=True, slots=True)
class FrameShare:
    """A frame's share of its denominator, with every field a reader needs to judge it (FR-7).

    The scope fields are required, not optional: a share without its denominator, outlet count, date
    span and method versions is a claim nobody can check, so it must be impossible to construct one.

    Attributes:
        cluster_id: Cluster the frame came from.
        label_en: English label.
        label_ka: Georgian label.
        publications: Member publications.
        denominator: Publications in the scope the share is taken over.
        outlet_count: Outlets represented in the scope.
        start: First date of the scope.
        end: Last date of the scope.
        method_version: Clustering method and version.
        prompt_version: Extraction prompt version.
        agreement: Cross-vendor agreement behind the frame.
        partial: True when the frame is a partial frame (§8.2).
    """

    cluster_id: int
    label_en: str
    label_ka: str | None
    publications: int
    denominator: int
    outlet_count: int
    start: date
    end: date
    method_version: str
    prompt_version: str
    agreement: float | None
    partial: bool

    def __post_init__(self) -> None:
        """Refuse a share whose denominator cannot carry it.

        Raises:
            ValueError: If the denominator is not positive, or the publications outnumber it.
        """
        if self.denominator <= 0:
            raise ValueError("a share needs a positive denominator (FR-7)")
        if self.publications > self.denominator:
            raise ValueError(
                f"{self.publications} publications cannot exceed a denominator of {self.denominator}"
            )

    @property
    def share(self) -> float:
        """Return the frame's share of the denominator."""
        return self.publications / self.denominator

    def describe(self) -> str:
        """Return a one-line description that carries its own scope (FR-7)."""
        flags = " (partial frame)" if self.partial else ""
        agreement = "" if self.agreement is None else f", agreement {self.agreement:.2f}"
        return (
            f"{self.label_en}: {self.publications}/{self.denominator} publications "
            f"({self.share:.1%}) across {self.outlet_count} outlets, "
            f"{self.start.isoformat()}…{self.end.isoformat()}, "
            f"method {self.method_version}, prompt {self.prompt_version}{agreement}{flags}"
        )
