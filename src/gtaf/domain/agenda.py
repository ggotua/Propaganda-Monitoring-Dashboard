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

import html
import json
import math
import random
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from gtaf.domain.framing import MIN_TOPIC_PUBLICATIONS, week_start
from gtaf.domain.topics import OUTLIER_TOPIC_ID

MIN_TOPIC_SIZE_WEB = 15
"""Publications in a cluster before it is a topic rather than a coincidence (§5, A4)."""

MIN_PUBLICATIONS = 200
"""Publications **with body text** the window must hold before a fit is attempted (FR-7)."""

FIT_BALANCED_CAP_MAX = 2000
"""Most publications one outlet contributes to a ``balanced`` fit (SPEC-022 A4, FR-A4.4).

The pilot's derived cap (`largest outlet ÷ outlets`) was 692 and the fit saw 2,318 of 12,829 publications; the
clustering then shaped 10,333 assignments from a fifth of their vocabulary and produced a catch-all holding 41 %
of the corpus (D-056). An outlet below the ceiling contributes all of its window, which is what "balanced" was
always meant to mean at this corpus size.
"""

TEXT_CLEANING_VERSION = "a5-v3"
"""Version of the text rule in :func:`clean_web_text` and :func:`detect_outlet_boilerplate` (SPEC-022 A4/A5).

`method_version` keeps §5's format, so the text rule — not the model, the strategy or the clustering — is what
changed; this string and the cache's ``chunker_version`` are how a reader tells an A5 fit from the one it replaced.
A4 (`a4-v1`) removed the outlet's own furniture by name; A5 (`a5-v1`) also removed the phrases the *window* measures
as one outlet's furniture, which is the only way a label no one wrote down can be caught. `a5-v2` is George's review
of that list (§A5.5): a date stamp is removed by its own pattern rather than as a measured single token, so imedi's
`ნოემბერი 2026,` goes in every window instead of only where the 20 % floor happens to catch it. `a5-v3` adds the
second stamp shape George approved — GPB's `10:51, 01.11.2026` — as its own pattern for the same reason: it is
furniture by shape, and a window that measured it as tokens would only catch the dates the window contained.
"""

BOILERPLATE_MIN_OUTLET_SHARE = 0.20
"""Share of one outlet's documents a phrase must appear in to count as its boilerplate (SPEC-022 A5, FR-A5.1).

One document in five is the floor because a section label or a promo strip recurs on most articles of a day; a
phrase carried by fewer documents is a subject that outlet happens to cover, and stripping it would delete news.
"""

BOILERPLATE_MAX_OTHER_SHARE = 0.01
"""Share of *every other* outlet's documents in which the phrase may appear (SPEC-022 A5, FR-A5.1).

One per cent, not zero: a two-word phrase can survive a single syndicated republication in another outlet and still
describe the first outlet's furniture. A phrase two outlets use on their pages is vocabulary they share, and the
topic model needs it.
"""

BOILERPLATE_MAX_NGRAM = 4
"""Longest phrase considered, in tokens (SPEC-022 A5, FR-A5.1).

Four tokens covers `მთავარი პოლიტიკა` and `1tv სიახლეები`; a longer match is a sentence, and stripping sentences
would rewrite the article instead of removing furniture from it.
"""

BOILERPLATE_MIN_NGRAM = 2
"""Shortest phrase considered, in tokens — and shortest phrase ever stripped (SPEC-022 §A5.5, FR-A5.1).

George's review of the A5 pilot list refused single-token phrases: `2026,` and `ხუთშაბათი` clear both thresholds
in an outlet that stamps every article, but a single token is equally often a subject, so an automatic rule cannot
tell furniture from news at that length. A date stamp is furniture and is removed by :data:`DATE_STAMP_PATTERN`
instead, which works in every window whether or not the phrase happens to repeat. The detector therefore never
proposes a one-token phrase, and nothing one-token ever reaches :func:`strip_boilerplate_phrases` from a run.
"""

BOILERPLATE_MIN_OUTLET_DOCUMENTS = 50
"""Documents an outlet must contribute before any of its phrases are measured (SPEC-022 A5, FR-A5.1).

A share needs a denominator. With one document in the window every word of it is 100 % of that outlet and 0 % of
the others, so the rule would strip the outlet's whole body — the window measured in run `4b591d54…` had exactly
that case (`publika`, one document, 1,660 "phrases"). Fifty documents put the 20 % floor at ten documents and the
1 % ceiling at a meaningful count, so the lengths stay what A5 approved and the denominator is what changes. An
outlet below the floor is reported as not measured and its texts are not stripped: keeping its furniture costs
little when it holds one document, deleting its news costs the corpus a publication.
"""

CLEANING_REPORT_EXAMPLES = 20
"""Before/after pairs the cleaning report must show (SPEC-022 A4, §22.3)."""

CLEANING_REPORT_CHARS = 400
"""Characters of title and body the cleaning report quotes per example, so one article cannot fill the file."""

MIN_BODY_COVERAGE = 0.75
"""Share of stored publications that must carry a body before the run is reportable (FR-8)."""

MAX_OUTLIER_RATE = 0.50
"""Share of modelled publications left unclassified above which shares are coverage only (FR-9, G-2)."""

TITLE_LEAD_CHARS = 1200
"""Characters of body text the ``title_lead`` strategy keeps (§5, measured in §4.3)."""

COHERENCE_SAMPLE_TOPICS = 20
"""Topics the G3 coherence sample must cover (FR-18)."""

SINGLE_OUTLET_SHARE = 0.90
"""Share of a topic's assignments one outlet must hold for the topic to count as single-outlet (D-057).

This is a *diagnostic*, not a gate: a topic held by one outlet is a candidate for the cleaning defect D-058
diagnosed (an outlet's furniture clustering with itself), and equally often a subject only that outlet covered. The
figure is reported beside the G3 sample so the next review reads the same arithmetic; it decides nothing.
"""

HEADLINES_PER_TOPIC = 3
"""Example headlines quoted to the labeller (FR-15, §10)."""

REPRESENTATIVE_PER_TOPIC = 2
"""Headlines per sampled topic that are its most typical documents (SPEC-022 A4, FR-A4.6).

Newest-first headlines are the *least* typical members of a recurring template, which is how a condolence notice
looked like a subject and a catch-all looked varied (D-056).
"""

RANDOM_HEADLINES_PER_TOPIC = 5
"""Further headlines per sampled topic, drawn at random over its whole membership (A4, FR-A4.6)."""

COHERENCE_HEADLINES_PER_TOPIC = REPRESENTATIVE_PER_TOPIC + RANDOM_HEADLINES_PER_TOPIC
"""Headlines printed per sampled topic: two representative documents plus five random ones (A4)."""

COHERENCE_SEED = 42
"""Seed of the G3 sample's random draw, so two runs of one corpus produce one sample (FR-11).

A sample a reader cannot reproduce is a sample that cannot be argued with.
"""

LARGEST_TOPIC_HEADLINES = 10
"""Example headlines for the sample's first (largest) topic, before A4 replaced it (kept for A1's rebuild).

A4 (FR-A4.6) gives every topic two representative documents plus five random headlines instead, so this constant is
no longer printed; it stays because a run rebuilt under A1's rule still reads its cap from here.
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


OUTLET_TITLE_MARKERS = (
    "tv პირველი",
    "ტვ პირველი",
    "rustavi",
    "imedi",
    "gpb",
    "postv",
    "formula",
    "netgazeti",
    "publika",
    "1tv",
)
"""Names whose appearance in a trailing title segment marks that segment as the outlet, not the story (A4).

Matching is by substring on the case-folded segment, so `| Rustavi2`, `| TV პირველი - სიახლეები` and `| 1TV` are all
recognised. The list is a constant rather than a configuration because it is a property of the text the outlets
publish, not of a run.
"""

TITLE_SUFFIX_SEPARATORS = (" | ", " - ", " — ", " – ")  # noqa: RUF001 - these are the dashes the titles carry
"""Separators a trailing outlet segment can follow (§22.2, FR-A4.1).

Ruff reads the en dash as an ambiguous character; it is the character the outlets publish, so it stays.
"""

CHANNEL_TAG_PREFIXES = ("#", "1tv")
"""Token prefixes that make a token a channel tag rather than a word (§22.2, FR-A4.1)."""

MAX_ENTITY_PASSES = 3
"""How many times HTML entities are decoded, so a double-encoded `&amp;nbsp;` still becomes a space (A4)."""

GEORGIAN_MONTHS = (
    "იანვარი",
    "თებერვალი",
    "მარტი",
    "აპრილი",
    "მაისი",
    "ივნისი",
    "ივლისი",
    "აგვისტო",
    "სექტემბერი",
    "ოქტომბერი",
    "ნოემბერი",
    "დეკემბერი",
)
"""Nominative month names, the form the publication stamps use (SPEC-022 §A5.5).

`ნოემბერი 2026,` is how imedi dates an article: nominative month, then the year. The genitive `ნოემბრის` and the
`2026 წლის` construction belong to prose and are deliberately not matched — those are dates a story is about.
"""

DATE_STAMP_PATTERN = re.compile(
    r"(?<!\w)(?:უკან\s+)?\d{1,2}\s+(?:"
    + "|".join(GEORGIAN_MONTHS)
    + r")\s+\d{4}\s*,?\s*\d{1,2}:\d{2}(?!\w)",
    re.IGNORECASE,
)
"""One publication's byline stamp: `უკან 11 დეკემბერი 2026, 23:09` (SPEC-022 §A5.5, FR-A4.1).

Measured on the stored bodies before this rule was written: 4,546 of them carried exactly this shape at the top,
all 4,546 behind the navigation word `უკან`, and all 4,546 followed by the article's first word. The time is part of
the pattern on purpose — a bare `4 დეკემბერი 2026` inside a sentence is a date the story is about, while a date
followed by a clock time at the top of the page is furniture. `უკან` is optional and only consumed when a stamp
follows it, so the word itself is never deleted from prose.
"""

NUMERIC_DATE_STAMP_PATTERN = re.compile(
    r"(?<!\d)\d{1,2}:\d{2}\s*,\s*\d{1,2}\.\d{1,2}\.\d{4}(?!\d)",
)
"""GPB's byline stamp: `10:51, 01.11.2026` (SPEC-022 §A5.5, `a5-v3`, George's approval).

The same reasoning as :data:`DATE_STAMP_PATTERN`, for the outlet that writes its byline numerically: the clock time
is what anchors it, so a dotted date the story is about (`01.11.2026`) is left alone, and so is a bare time. Both
edges are guarded on digits, so a stamp glued to a longer figure (`110:51`, `…20265`) is not half-deleted.
"""

DATE_STAMP_PATTERNS = (DATE_STAMP_PATTERN, NUMERIC_DATE_STAMP_PATTERN)
"""Every byline stamp shape the cleaner removes, in no significant order — the earliest match wins."""


@dataclass(frozen=True, slots=True)
class CleanedText:
    """One text after the A4 cleaning, with what was taken out of it.

    Attributes:
        text: The cleaned text. Whitespace is collapsed; the string may be empty (the caller decides whether
            that is acceptable, and a title never is).
        removed: The substrings the cleaner dropped — outlet suffixes and channel tags — in the order they were
            removed. Quoted by the before/after report so a removal is auditable instead of invisible.
    """

    text: str
    removed: tuple[str, ...] = ()


def _strip_entities(text: str) -> str:
    """Decode HTML entities, repeating so a double-encoded entity does not survive (FR-A4.1)."""
    for _ in range(MAX_ENTITY_PASSES):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return text


def _strip_spacing_characters(text: str) -> str:
    """Replace non-breaking and zero-width characters with a plain space (FR-A4.1).

    `&nbsp;` decodes to U+00A0, which `str.split()` already treats as whitespace, but the zero-width characters are
    invisible inside a token and would make `მეცნიერება\u200b` a second, unrelated word for c-TF-IDF.
    """
    for character in ("\u00a0", "\u200b", "\u200c", "\u200d", "\ufeff"):
        text = text.replace(character, " ")
    return text


def _strip_outlet_suffix(text: str) -> tuple[str, tuple[str, ...]]:
    """Cut trailing outlet segments — `… | Rustavi2` — off a text (FR-A4.1).

    Args:
        text: Whitespace-collapsed text.

    Returns:
        The text with its outlet suffixes removed, and the segments removed.

    Notes:
        Only a segment that names an outlet (:data:`OUTLET_TITLE_MARKERS`) is cut, and the cut never empties the
        string: a title that is nothing but its outlet keeps the outlet rather than becoming an untitled publication
        with a confident-looking empty title.
    """
    removed: list[str] = []
    while True:
        cut = None
        for separator in TITLE_SUFFIX_SEPARATORS:
            index = text.rfind(separator)
            if index <= 0:
                continue
            tail = text[index + len(separator) :].strip()
            if not tail or not any(marker in tail.casefold() for marker in OUTLET_TITLE_MARKERS):
                continue
            if cut is None or index > cut[0]:
                cut = (index, tail)
        if cut is None:
            break
        head = text[: cut[0]].rstrip()
        if not head:
            break
        removed.append(cut[1])
        text = head
    return text, tuple(removed)


def _strip_channel_tags(text: str) -> tuple[str, tuple[str, ...]]:
    """Drop hashtag and channel-tag tokens from a text (FR-A4.1).

    Args:
        text: Whitespace-collapsed text.

    Returns:
        The text without those tokens, and the tokens removed.

    Notes:
        A token is a channel tag when its case-folded form starts with `#` or with `1tv` — the two shapes the pilot's
        term lists carried (`#1TVSPORT`, `1tvმეცნიერება`). Nothing is dropped from the middle of a word, so
        `პირველი` survives a `1tv` rule.
    """
    kept: list[str] = []
    removed: list[str] = []
    for token in text.split():
        folded = token.casefold()
        if folded.startswith(CHANNEL_TAG_PREFIXES):
            removed.append(token)
            continue
        kept.append(token)
    return " ".join(kept), tuple(removed)


def _strip_date_stamps(text: str) -> tuple[str, tuple[str, ...]]:
    """Remove byline date stamps — `უკან 11 დეკემბერი 2026, 23:09` — from a text (SPEC-022 §A5.5).

    Args:
        text: Whitespace-collapsed text.

    Returns:
        The text without its date stamps, and the stamps removed in the order they were cut.

    Notes:
        A stamp is furniture on every article of the outlet that prints it, so it is removed by its shape rather than
        by a measured token list: the list would only catch the month a window happens to cover, while the pattern
        catches every month of every window. Every shape in :data:`DATE_STAMP_PATTERNS` is tried and the **earliest**
        match is cut first, so a page carrying two kinds of stamp loses them in reading order and the recorded list
        stays a transcript of the text. Only the shapes are cut — a date the story is about carries no clock time and
        stays.
    """
    removed: list[str] = []
    while True:
        found = [match for pattern in DATE_STAMP_PATTERNS if (match := pattern.search(text))]
        if not found:
            break
        match = min(found, key=lambda candidate: candidate.start())
        removed.append(match.group(0))
        text = f"{text[: match.start()]} {text[match.end() :]}".strip()
        text = " ".join(text.split())
    return text, tuple(removed)


def clean_web_text(text: str) -> CleanedText:
    """Clean one title or body before it reaches the model (SPEC-022 A4, FR-A4.1).

    Args:
        text: Raw title or body text as stored.

    Returns:
        The cleaned text and the substrings removed.

    Notes:
        The order matters: entities are decoded first, because `&nbsp;` hides the separator a suffix rule looks for;
        then zero-width characters are spaced; then outlet suffixes are cut (they come at the end, and cutting them
        first would leave a tag dangling after them); then channel tags are dropped; then whitespace is collapsed —
        which the earlier steps may have created. Date stamps are cut before the suffix rule, so a stamp written
        after a title suffix is still found.

        The function is idempotent: cleaning already-clean text returns it unchanged. That is asserted by a test
        because the engine embeds the cleaned text and c-TF-IDF counts its terms, and a cleaner that changed its
        answer on a second pass would make the two disagree.
    """
    working = _strip_spacing_characters(_strip_entities(text))
    collapsed = " ".join(working.split())
    without_dates, stamps = _strip_date_stamps(collapsed)
    without_suffix, suffixes = _strip_outlet_suffix(without_dates)
    without_tags, tags = _strip_channel_tags(without_suffix)
    return CleanedText(text=" ".join(without_tags.split()), removed=stamps + suffixes + tags)


@dataclass(frozen=True, slots=True)
class BoilerplatePhrase:
    """One phrase the window measured as an outlet's furniture (SPEC-022 A5, FR-A5.1).

    Attributes:
        tokens: The phrase, case-folded, as the window spells it.
        n_documents: Documents of its outlet that carry it.
        n_outlet_documents: Documents the outlet contributed to the window.
        other_max_documents: Highest count among the other outlets.
        other_max_share: That count divided by that outlet's document count, the figure the ceiling was checked
            against — the report prints it so a reader can see how far below one per cent the phrase sits.
    """

    tokens: tuple[str, ...]
    n_documents: int
    n_outlet_documents: int
    other_max_documents: int
    other_max_share: float

    @property
    def share(self) -> float:
        """Return the share of its own outlet's documents that carry the phrase."""
        return self.n_documents / self.n_outlet_documents if self.n_outlet_documents else 0.0


@dataclass(frozen=True, slots=True)
class OutletBoilerplate:
    """One outlet's measured furniture (SPEC-022 A5, FR-A5.1).

    Attributes:
        source_id: Outlet the phrases belong to.
        n_documents: Documents that outlet contributed to the window.
        phrases: Phrases that cleared both thresholds, longest first.
        measured: Whether the outlet had :data:`BOILERPLATE_MIN_OUTLET_DOCUMENTS` documents, so its shares could be
            read at all. False means the outlet is listed for the review file with no phrases and nothing stripped —
            "not measured" and "measured, found nothing" are different facts and a reader must not confuse them.
    """

    source_id: str
    n_documents: int
    phrases: tuple[BoilerplatePhrase, ...]
    measured: bool = True


def _phrase_tokens(text: str) -> tuple[str, ...]:
    """Return a text's tokens, case-folded: the bag of words both the embedder and c-TF-IDF see."""
    return tuple(token.casefold() for token in text.split())


def _token_document_counts(documents: Sequence[tuple[str, ...]]) -> Counter[str]:
    """Return how many documents carry each token (document frequency, not term frequency)."""
    counts: Counter[str] = Counter()
    for tokens in documents:
        counts.update(set(tokens))
    return counts


def detect_outlet_boilerplate(
    texts_by_outlet: Mapping[str, Sequence[str]],
) -> tuple[OutletBoilerplate, ...]:
    """Find the phrases one outlet uses and no other does, from the window itself (SPEC-022 A5, FR-A5.1).

    Args:
        texts_by_outlet: Each outlet's documents — the *cleaned* texts a fit would read, one string per
            publication with a body.

    Returns:
        One row per outlet, with the phrases of :data:`BOILERPLATE_MIN_NGRAM`-:data:`BOILERPLATE_MAX_NGRAM` tokens
        that appear in at least :data:`BOILERPLATE_MIN_OUTLET_SHARE` of its documents and at most
        :data:`BOILERPLATE_MAX_OTHER_SHARE` of every other outlet's, longest first. An outlet with fewer than
        :data:`BOILERPLATE_MIN_OUTLET_DOCUMENTS` documents is listed with ``measured=False`` and no phrases.

    Notes:
        The rule is exact, not sampled: a phrase qualifies only when the window's own document counts say so.
        Candidates are pruned without changing the answer — an n-gram cannot appear in more documents than any
        of its tokens, so a phrase with a token below the outlet floor cannot clear it, and a phrase with a
        token below the other-outlet ceiling cannot exceed it. That keeps a 12,769-document window from
        enumerating every 4-gram it contains.

        A phrase of one token is never a candidate: it is refused by §A5.5, because at that length a rule cannot
        tell furniture (`2026,`) from a subject (`ხუთშაბათი`). Date stamps are removed by
        :data:`DATE_STAMP_PATTERN` before this function ever sees the text.

        An outlet below the document floor is not measured *and* is not a comparator: its own share has no
        denominator worth reading, and counting it as "another outlet" would let a single document veto phrases
        the rest of the corpus supports.

        Phrases are case-folded, because `GPB` and `gpb` are the same furniture. Nothing is guessed from a
        phrase's shape: an outlet with no repeated phrase reports none, and a phrase two outlets share is
        vocabulary they have in common, so it stays.
    """
    tokenised = {
        outlet: [_phrase_tokens(text) for text in texts]
        for outlet, texts in texts_by_outlet.items()
    }
    if not any(tokenised.values()):
        return ()
    n_documents = {outlet: len(documents) for outlet, documents in tokenised.items()}
    measurable = {
        outlet: documents
        for outlet, documents in tokenised.items()
        if len(documents) >= BOILERPLATE_MIN_OUTLET_DOCUMENTS
    }
    token_counts = {
        outlet: _token_document_counts(documents) for outlet, documents in measurable.items()
    }
    frequent = {
        outlet: {
            token
            for token, count in token_counts[outlet].items()
            if count * 5 >= n_documents[outlet]
        }
        for outlet in measurable
    }

    # Candidate n-grams, counted exactly within their own outlet: a phrase can only clear the outlet floor when
    # every one of its tokens does, so the inner loop walks tokens the outlet already repeats.
    candidates: dict[str, Counter[tuple[str, ...]]] = {}
    for outlet, documents in measurable.items():
        allowed = frequent[outlet]
        grams: Counter[tuple[str, ...]] = Counter()
        for tokens in documents:
            seen: set[tuple[str, ...]] = set()
            for length in range(BOILERPLATE_MIN_NGRAM, BOILERPLATE_MAX_NGRAM + 1):
                for start in range(len(tokens) - length + 1):
                    gram = tokens[start : start + length]
                    if all(token in allowed for token in gram):
                        seen.add(gram)
            grams.update(seen)
        candidates[outlet] = Counter(
            {gram: count for gram, count in grams.items() if count * 5 >= len(documents)}
        )

    # The only candidates whose cross-outlet share is not already decided by their rarest token.
    needed: dict[str, set[tuple[str, ...]]] = {}
    for other in measurable:
        other_token_counts = token_counts[other]
        other_n = n_documents[other]
        wanted: set[tuple[str, ...]] = set()
        for outlet, grams in candidates.items():
            if outlet == other:
                continue
            for gram in grams:
                rarest = min(other_token_counts.get(token, 0) for token in gram)
                if rarest * 100 <= other_n:
                    continue
                wanted.add(gram)
        needed[other] = wanted

    other_counts: dict[str, Counter[tuple[str, ...]]] = {}
    for other, wanted in needed.items():
        lengths = sorted({len(gram) for gram in wanted})
        other_counter: Counter[tuple[str, ...]] = Counter()
        for other_tokens in tokenised[other]:
            found: set[tuple[str, ...]] = set()
            for length in lengths:
                for start in range(len(other_tokens) - length + 1):
                    gram = other_tokens[start : start + length]
                    if gram in wanted:
                        found.add(gram)
            other_counter.update(found)
        other_counts[other] = other_counter

    rows: list[OutletBoilerplate] = []
    for outlet in tokenised:
        n = n_documents[outlet]
        if outlet not in measurable:
            rows.append(
                OutletBoilerplate(source_id=outlet, n_documents=n, phrases=(), measured=False)
            )
            continue
        phrases: list[BoilerplatePhrase] = []
        for gram, count in candidates[outlet].items():
            other_max_documents = 0
            other_max_share = 0.0
            for other in measurable:
                if other == outlet:
                    continue
                other_count = other_counts[other].get(gram, 0)
                if other_count * 100 > n_documents[other]:
                    break
                share = other_count / n_documents[other]
                if share > other_max_share:
                    other_max_documents = other_count
                    other_max_share = share
            else:
                phrases.append(
                    BoilerplatePhrase(
                        tokens=gram,
                        n_documents=count,
                        n_outlet_documents=n,
                        other_max_documents=other_max_documents,
                        other_max_share=other_max_share,
                    )
                )
        phrases.sort(key=lambda phrase: (-len(phrase.tokens), -phrase.n_documents, phrase.tokens))
        rows.append(OutletBoilerplate(source_id=outlet, n_documents=n, phrases=tuple(phrases)))
    return tuple(rows)


def strip_boilerplate_phrases(text: str, phrases: Sequence[Sequence[str]]) -> str:
    """Remove an outlet's boilerplate phrases from a text (SPEC-022 A5, FR-A5.3).

    Args:
        text: One document's cleaned text.
        phrases: The phrases measured for that document's outlet, in any order; each a sequence of tokens.

    Returns:
        The text without the phrases. When nothing matched, the text is returned **unchanged** — the figure a run
        records as "texts changed" must count removed phrases, not whitespace.

    Notes:
        Matching is on whole tokens, case-folded, longest phrase first, and non-overlapping: `მთავარი პოლიტიკა`
        is removed even where `მთავარი` alone also qualifies. A text that is *nothing but* boilerplate keeps its
        original words — an empty document would be a claim about the publication that this stage cannot make.
    """
    if not phrases:
        return text
    ordered = sorted({tuple(phrase) for phrase in phrases}, key=len, reverse=True)
    tokens = text.split()
    folded = [token.casefold() for token in tokens]
    kept: list[str] = []
    index = 0
    removed = False
    while index < len(tokens):
        matched = 0
        for phrase in ordered:
            end = index + len(phrase)
            if tuple(folded[index:end]) == phrase:
                matched = len(phrase)
                break
        if matched:
            index += matched
            removed = True
            continue
        kept.append(tokens[index])
        index += 1
    if not removed:
        return text
    stripped = " ".join(kept)
    return stripped or text


def build_topic_text(
    title: str,
    body: str,
    *,
    strategy: str = "title_lead",
    title_lead_chars: int = TITLE_LEAD_CHARS,
) -> TopicText:
    """Render the text a strategy hands the model (E17-E19), cleaned first (A4, FR-A4.1).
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
    cleaned_title = clean_web_text(title)
    # A title is never allowed to become empty: an empty headline would read as an untitled publication, which is a
    # claim this stage cannot make (§22.2, FR-A4.1).
    clean_title = cleaned_title.text or " ".join(title.split())
    if strategy == "title_only":
        return TopicText(text=clean_title, truncated=False)
    clean_body = clean_web_text(body).text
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


def normalise_document_text(title: str, body: str) -> str:
    """Return the text two publications must share to be the same document (SPEC-022 A4, FR-A4.3).

    Args:
        title: Headline as stored.
        body: Body text from the cache.

    Returns:
        The cleaned title and body, case-folded, whitespace-collapsed and joined, so the same story republished
        under a different id compares equal and two different stories never do.

    Notes:
        Cleaning happens first: two copies of one wire story that differ only in a `| Rustavi2` suffix or an `&nbsp;`
        are the same document, and normalising the raw text would miss exactly those.
    """
    cleaned_title = clean_web_text(title).text
    cleaned_body = clean_web_text(body).text
    return " ".join(f"{cleaned_title} {cleaned_body}".casefold().split())


def collapse_within_outlet_duplicates(
    documents: Sequence[TopicDocument],
) -> tuple[tuple[TopicDocument, ...], Mapping[str, str]]:
    """Return one document per distinct text per outlet, and the canonical id of every input (FR-A4.3).

    Args:
        documents: Every publication with a body, in the reader's order.

    Returns:
        The documents the fit may see — the first publication of each ``(outlet, normalised text)`` group, in input
        order — and ``publication_id -> canonical_id`` for **every** input, duplicates included.

    Notes:
        The group key includes the outlet: the same wire copy under two outlets is not one document, because
        republication is evidence about both (FR-10 keeps counting it). Collapsing is a fit-time device; the
        assignments it produces are expanded back to every publication, so no publication loses its topic and the
        outlier rate keeps its denominator.
    """
    canonical: dict[str, str] = {}
    kept: list[TopicDocument] = []
    seen: dict[tuple[str, str], str] = {}
    for document in documents:
        key = (document.source_id, normalise_document_text(document.title, document.body))
        first = seen.get(key)
        if first is None:
            seen[key] = document.publication_id
            kept.append(document)
            canonical[document.publication_id] = document.publication_id
        else:
            canonical[document.publication_id] = first
    return tuple(kept), canonical


def balanced_cap(counts: Mapping[str, int]) -> int:
    """Return the equal per-outlet cap the ``balanced`` fit uses (§4.3 step 5, §5, A4).

    Args:
        counts: ``source_id -> distinct documents with a body``.

    Returns:
        ``min(FIT_BALANCED_CAP_MAX, largest outlet count)``, or 0 when nothing is counted.

    Notes:
        An outlet smaller than the largest contributes all of its documents, because the cap is applied per outlet
        and never raises one: "balanced" means no outlet can dominate the fit by volume alone. The cap is recorded on
        the run so the fit is reproducible (FR-11).
    """
    if not counts:
        return 0
    return min(FIT_BALANCED_CAP_MAX, max(counts.values()))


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
        The count is taken from ``assignments`` (``assignment_counts``), never from ``n_fit_sample``: a
        ``balanced`` fit clusters a sample and then assigns the whole corpus, so a cluster can be large where it
        was found and small where it is reported. The topic a reader sees is the corpus's, and storing
        ``n_publications = 11`` beside ``is_topic(11) is False`` made the pilot refit contradict itself in four
        rows.

        Demotion rather than deletion: a publication in a 3-item cluster is *unclassified*, and the
        run's outlier rate must say so. Silently dropping those assignments would flatter the outlier
        rate by exactly the size of the coincidence clusters.
    """
    counts = assignment_counts(assignments)
    kept = {s.topic_id for s in summaries if is_topic(counts.get(s.topic_id, 0), minimum=minimum)}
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
class OutletDominance:
    """One topic's outlet mix reduced to its largest outlet (SPEC-022 §10, D-057).

    Attributes:
        topic_id: Topic.
        outlet: Outlet holding the most of the topic's assignments.
        n_outlet: Publications that outlet contributed to the topic.
        n_assigned: Publications assigned to the topic across the window.
    """

    topic_id: int
    outlet: str
    n_outlet: int
    n_assigned: int

    @property
    def share(self) -> float:
        """Return the largest outlet's share of the topic, or 0.0 for an empty topic."""
        return self.n_outlet / self.n_assigned if self.n_assigned else 0.0

    @property
    def single_outlet(self) -> bool:
        """Return True when one outlet holds at least :data:`SINGLE_OUTLET_SHARE` of the topic."""
        return self.n_assigned > 0 and self.share >= SINGLE_OUTLET_SHARE


def outlet_dominance(
    assignments: Sequence[WebTopicAssignment],
    documents: Sequence[TopicDocument],
) -> tuple[OutletDominance, ...]:
    """Return each topic's largest outlet and its share, largest share first (D-057).

    Args:
        assignments: The run's assignments over the window (outliers included; they are skipped).
        documents: The assigned publications, the only source of an outlet.

    Returns:
        One row per topic with at least one assignment, ordered by share descending, then size, then topic id.

    Notes:
        The count is over the *window*, not the fit sample, so a `balanced` fit's sample cannot make a topic look
        narrower than it is. A publication the caller has no document for is skipped rather than attributed to a
        guessed outlet. The rows are a diagnostic for the G3 review (D-057), never a filter: no topic is dropped or
        relabelled because one outlet holds it, and the caller reads
        :attr:`OutletDominance.single_outlet` to count the ones that are single-outlet.
    """
    source_of = {document.publication_id: document.source_id for document in documents}
    mixes: dict[int, dict[str, int]] = {}
    for assignment in assignments:
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            continue
        source_id = source_of.get(assignment.publication_id)
        if source_id is None:
            continue
        counts = mixes.setdefault(assignment.topic_id, {})
        counts[source_id] = counts.get(source_id, 0) + 1
    return outlet_dominance_from_mixes(mixes)


def outlet_dominance_from_mixes(
    mixes: Mapping[int, Mapping[str, int]],
) -> tuple[OutletDominance, ...]:
    """Return each topic's largest outlet from per-topic outlet counts (D-057, SPEC-022 A1).

    Args:
        mixes: ``topic_id -> {source_id: publications}``, as a fit builds them or a rebuild reads them
            from the stored assignments.

    Returns:
        One row per topic with at least one counted publication, ordered by share descending, then size,
        then topic id — the same rows :func:`outlet_dominance` returns.

    Notes:
        Split from :func:`outlet_dominance` so a rebuild can count what the stored run already wrote: the
        G3 sample's single-outlet count must not require re-fitting the model (A1). A topic whose mix is
        empty is dropped rather than reported as a 0 % row — nothing was assigned, so nothing dominates.
    """
    rows: list[OutletDominance] = []
    for topic_id, counts in mixes.items():
        counted = {outlet: n for outlet, n in counts.items() if n > 0}
        if not counted:
            continue
        outlet, n_outlet = min(counted.items(), key=lambda item: (-item[1], item[0]))
        rows.append(
            OutletDominance(
                topic_id=topic_id,
                outlet=outlet,
                n_outlet=n_outlet,
                n_assigned=sum(counted.values()),
            )
        )
    rows.sort(key=lambda row: (-row.share, -row.n_assigned, row.topic_id))
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class CoherenceHeadline:
    """One example headline in the G3 coherence sample (§10: outlet and date included).

    Attributes:
        published_on: Local publication date.
        source_id: Outlet that published it.
        title: The headline as published (cleaned of its outlet suffix, A4).
        kind: Why this headline is in the sample: ``representative`` (a typical member, A4), ``random`` (drawn
            from the topic's whole membership, A4) or ``newest`` (the fallback when a topic's vectors are not
            stored, so the sample cannot judge it — FR-A4.7). A reader must be able to tell a typical
            document from a recent one.
    """

    published_on: date
    source_id: str
    title: str
    kind: str = "newest"


@dataclass(frozen=True, slots=True)
class CoherenceEntry:
    """One topic of the G3 coherence sample (FR-18, SPEC-022 A1/A4).

    Attributes:
        topic_id: Topic.
        label: Georgian label, when the labeller returned one.
        n_assignments: Publications assigned to the topic across the window (E10/E35) — the topic's
            size, and what ranks it.
        n_fit_sample: Publications the clustering saw for this topic, or None when unrecorded.
        keywords: Top terms quoted from the engine.
        headlines: The sample: representative documents first, then random ones (A4).
        headline_cap: How many headlines this entry was allowed to show.
        outlet_mix: ``(source_id, publications)`` for the topic's whole membership, largest first, so a topic an
            outlet dominates is visible without reading its headlines (§22.2, FR-A4.6). Empty for a rebuild that
            cannot count it.
    """

    topic_id: int
    label: str | None
    n_assignments: int
    n_fit_sample: int | None
    keywords: tuple[str, ...]
    headlines: tuple[CoherenceHeadline, ...]
    headline_cap: int
    outlet_mix: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class HeadlineProvenance:
    """Which vectors judged a rebuilt sample's representative documents (FR-A4.6, FR-A4.7).

    Attributes:
        model_id: The model whose stored vectors were read.
        chunker_version: The windowing rule those vectors were computed under (SPEC-022 A3).
        n_judged: Sampled topics whose representatives came from the stored vectors.
        n_unjudged: Sampled topics that held no stored vector and show *newest* headlines instead.
    """

    model_id: str
    chunker_version: int
    n_judged: int
    n_unjudged: int


@dataclass(frozen=True, slots=True)
class StoredVectors:
    """One generation of stored vectors, read back so a rebuild can judge without a refit (SPEC-022 A3).

    Attributes:
        model_id: The model that produced them.
        chunker_version: The windowing rule they were computed under.
        by_topic: ``topic_id -> {publication_id: vector}`` for the run's assigned publications.
    """

    model_id: str
    chunker_version: int
    by_topic: Mapping[int, Mapping[str, Sequence[float]]]


@dataclass(frozen=True, slots=True)
class CleaningExample:
    """One publication whose text the A4 cleaner changed (SPEC-022 A4, FR-A4.1).

    Attributes:
        publication_id: The publication.
        source_id: Its outlet.
        published_on: Its local publication date.
        before_title: The stored headline.
        after_title: The headline the model reads.
        before_body: The stored body, whole: the change flags must describe the document, not the part of it the
            report happens to quote.
        after_body: The body the model reads, whole, for the same reason. The renderer caps what it prints.
        removed: The substrings the cleaner dropped, in order.
    """

    publication_id: str
    source_id: str
    published_on: date
    before_title: str
    after_title: str
    before_body: str
    after_body: str
    removed: tuple[str, ...]

    @property
    def title_changed(self) -> bool:
        """Return True when cleaning changed the headline."""
        return self.before_title != self.after_title

    @property
    def body_changed(self) -> bool:
        """Return True when cleaning changed the body."""
        return self.before_body != self.after_body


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


LABEL_REVIEW_VERDICTS: tuple[str, ...] = ("ok", "renamed")
"""The verdicts a label review may record (D-062 §4).

``ok`` publishes the document's own proposal; ``renamed`` publishes the pair the person wrote. The
tuple is the database CHECK's list and the parser's vocabulary, so the two cannot drift.
"""


@dataclass(frozen=True, slots=True)
class TopicLabelReview:
    """One person's verdict on one stored topic's label (D-062 §4, D-064).

    Attributes:
        topic_id: The topic judged.
        verdict: One of :data:`LABEL_REVIEW_VERDICTS`.
        label_ka: The Georgian name to publish — the proposal for ``ok``, the person's words for
            ``renamed``.
        label_en: The English name to publish, or None when the proposal carried none.

    Notes:
        A reviewed name is *copied* from the review document, never re-typed and never asked of a
        model: the document is the record, so the row and the file cannot disagree (D-062 §4).
    """

    topic_id: int
    verdict: str
    label_ka: str
    label_en: str | None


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

        The fixed two-line format is what the prompt asks for and keeps priority. A reply that carries
        neither line is read as JSON when it holds a ``label_ka`` string, because a vendor that answers
        the same prompt with ``{"label_ka": …}`` has still named the topic: measured 2026-12-11, every
        Gemini reply was JSON, so a line-only parser read them all as empty and would have reported a
        cross-vendor agreement of 0 % from a parsing failure rather than a disagreement (D-060). A
        non-string or blank ``label_ka`` is not coerced or repaired — it stays NULL.
    """
    if not reply:
        return (None, None)
    ka, en = _parse_labelled_lines(reply)
    if ka is None and en is None:
        return _parse_label_json(reply)
    return (ka, en)


def _parse_labelled_lines(reply: str) -> tuple[str | None, str | None]:
    """Read the ``KA:`` / ``EN:`` lines the prompt fixes, returning whatever is present."""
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


def _parse_label_json(reply: str) -> tuple[str | None, str | None]:
    """Read ``{"label_ka": …, "label_en": …}`` from a reply, or ``(None, None)`` when unusable.

    The JSON may be wrapped in a markdown fence or surrounded by prose; the outermost braces bound it.
    Only string fields count: a number or a list is not a label, and nothing is invented from it.
    """
    start = reply.find("{")
    end = reply.rfind("}")
    if start == -1 or end <= start:
        return (None, None)
    try:
        data = json.loads(reply[start : end + 1])
    except json.JSONDecodeError:
        return (None, None)
    if not isinstance(data, dict):
        return (None, None)
    raw_ka = data.get("label_ka")
    raw_en = data.get("label_en")
    ka = raw_ka.strip() if isinstance(raw_ka, str) else ""
    en = raw_en.strip() if isinstance(raw_en, str) else ""
    if not ka:
        return (None, None)
    return (ka, en or None)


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


def _clean_headline(title: str) -> str:
    """Return a headline as the sample prints it: cleaned of its outlet suffix and tags (A4)."""
    return clean_web_text(title).text or " ".join(title.split())


def _outlet_mix(members: Sequence[TopicDocument]) -> tuple[tuple[str, int], ...]:
    """Return ``(outlet, publications)`` for a topic's whole membership, largest first (FR-A4.6)."""
    counts: dict[str, int] = {}
    for document in members:
        counts[document.source_id] = counts.get(document.source_id, 0) + 1
    return tuple(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def _unit_vector(vector: Sequence[float]) -> list[float]:
    """Return ``vector`` scaled to length one; a zero vector stays zero and adds no direction (A4)."""
    values = [float(value) for value in vector]
    norm = math.sqrt(sum(value * value for value in values))
    if norm == 0.0:
        return values
    return [value / norm for value in values]


def representatives_from_vectors(
    members: Mapping[int, Mapping[str, Sequence[float]]],
    *,
    per_topic: int = REPRESENTATIVE_PER_TOPIC,
) -> dict[int, tuple[str, ...]]:
    """Return each topic's members nearest its own centre, most similar first (FR-A4.6).

    Args:
        members: ``topic_id -> {publication_id: vector}``. A document whose vector the run never stored is
            absent and so cannot be judged.
        per_topic: How many documents to return per topic.

    Returns:
        ``topic_id -> publication ids``, closest to the topic's centroid first, ties broken by id.

    Notes:
        This is the one definition of *typical*: the clustering engine delegates to it and a rebuild calls it
        with the run's stored vectors, so a refit and a rebuild cannot print different representatives for one
        corpus (FR-11). The centroid is the mean of the topic's unit vectors and the similarity is their cosine
        against it — the documents that sit where the cluster actually is, not the newest ones.
    """
    chosen: dict[int, tuple[str, ...]] = {}
    for topic_id, vectors in members.items():
        if not vectors:
            continue
        ids = sorted(vectors)
        units = [_unit_vector(vectors[publication_id]) for publication_id in ids]
        centroid = [0.0] * len(units[0])
        for unit in units:
            for index, value in enumerate(unit):
                centroid[index] += value
        mean = [value / len(units) for value in centroid]
        centroid_norm = math.sqrt(sum(value * value for value in mean)) or 1.0
        direction = [value / centroid_norm for value in mean]
        similarity = [
            sum(unit_value * centre for unit_value, centre in zip(unit, direction, strict=True))
            for unit in units
        ]
        order = sorted(range(len(ids)), key=lambda index: (-similarity[index], ids[index]))
        chosen[topic_id] = tuple(ids[index] for index in order[:per_topic])
    return chosen


def sampled_headlines(
    members: Mapping[int, Sequence[TopicDocument]],
    *,
    representatives: Mapping[int, Sequence[str]] | None = None,
) -> dict[int, tuple[CoherenceHeadline, ...]]:
    """Return each topic's two representative documents and five random headlines (FR-A4.6).

    Args:
        members: ``topic_id -> its publications``; order does not matter, the draw orders them newest first.
        representatives: ``topic_id -> publication ids``, most typical first, as
            :func:`representatives_from_vectors` (or the engine, which delegates to it) judged them. A topic
            absent here has no vectors to judge with.

    Returns:
        ``topic_id -> headlines``, representative documents first, then the random five.

    Notes:
        A fresh fit and a rebuild from a stored run both come through here, so the sample a reader compares
        with an earlier one is assembled by one function in both cases. The random five keep A4's seeded,
        outlet-stratified draw (:func:`_sample_headlines`), so the rebuild is reproducible.
    """
    sampled: dict[int, tuple[CoherenceHeadline, ...]] = {}
    for topic_id, found in members.items():
        ordered = sorted(
            found, key=lambda d: (d.published_on, d.source_id, d.publication_id), reverse=True
        )
        sampled[topic_id] = _sample_headlines(
            ordered,
            representative_ids=(representatives or {}).get(topic_id, ()),
            topic_id=topic_id,
        )
    return sampled


def _sample_headlines(
    members: Sequence[TopicDocument],
    *,
    representative_ids: Sequence[str],
    topic_id: int,
) -> tuple[CoherenceHeadline, ...]:
    """Return two representative documents and five random headlines for one topic (FR-A4.6).

    Args:
        members: The topic's publications, in a deterministic order.
        representative_ids: Ids the engine judged most typical, most typical first; empty for a rebuild.
        topic_id: The topic, which seeds the random draw with :data:`COHERENCE_SEED`.

    Returns:
        Representative headlines first, then random ones, seven in all (fewer when the topic is smaller).

    Notes:
        Representatives are the engine's answer — it is the only component that holds the vectors. The random
        five are drawn from the whole membership with a seeded generator and *stratified by outlet*: no outlet
        contributes a second headline before every other outlet of the topic has contributed one, so the sample
        cannot be five imedi stories in a row. A title seen twice in one topic is shown once: a repeated headline
        reads as a bigger cluster than it is.
    """
    ordered: list[TopicDocument] = []
    seen_titles: set[str] = set()
    for document in members:
        key = " ".join(_clean_headline(document.title).casefold().split())
        if key in seen_titles:
            continue
        seen_titles.add(key)
        ordered.append(document)

    by_id = {document.publication_id: document for document in ordered}
    chosen: list[TopicDocument] = []
    for publication_id in representative_ids:
        picked = by_id.get(publication_id)
        if picked is None or picked in chosen:
            continue
        chosen.append(picked)
        if len(chosen) == REPRESENTATIVE_PER_TOPIC:
            break

    generator = random.Random(COHERENCE_SEED + topic_id)
    pool = [document for document in ordered if document not in chosen]
    shuffled = generator.sample(pool, k=len(pool)) if pool else []
    random_picks: list[TopicDocument] = []
    used_outlets: set[str] = set()
    for document in shuffled:
        if len(random_picks) == RANDOM_HEADLINES_PER_TOPIC:
            break
        if document.source_id in used_outlets:
            continue
        used_outlets.add(document.source_id)
        random_picks.append(document)
    for document in shuffled:
        if len(random_picks) == RANDOM_HEADLINES_PER_TOPIC:
            break
        if document not in random_picks:
            random_picks.append(document)

    headlines = [
        CoherenceHeadline(
            published_on=document.published_on,
            source_id=document.source_id,
            title=_clean_headline(document.title),
            kind="representative",
        )
        for document in chosen
    ] + [
        CoherenceHeadline(
            published_on=document.published_on,
            source_id=document.source_id,
            title=_clean_headline(document.title),
            kind="random",
        )
        for document in random_picks
    ]
    return tuple(headlines)


def coherence_entries_from_rows(
    topics: Sequence[StoredWebTopic],
    headlines: Mapping[int, Sequence[CoherenceHeadline]],
    *,
    outlet_mix: Mapping[int, Sequence[tuple[str, int]]] | None = None,
    limit: int = COHERENCE_SAMPLE_TOPICS,
) -> tuple[CoherenceEntry, ...]:
    """Return the largest topics with example headlines, from rows a caller already has (A1, A4).

    Args:
        topics: One row per topic, ``n_assignments`` counted from the window's assignments.
        headlines: ``topic_id -> headlines``, already ordered and capped by the caller.
        outlet_mix: ``topic_id -> (outlet, publications)``, when the caller could count it (FR-A4.6).
        limit: Topics to cover; fewer are returned when the run has fewer topics (E28).

    Returns:
        Entries, largest topic first by ``n_assignments``, each with up to
        :data:`COHERENCE_HEADLINES_PER_TOPIC` headlines.

    Notes:
        This is the single place the sample is assembled, so a rebuilt sample and a fresh fit cannot
        disagree about ordering or sizing. A rebuild judges representativeness from the vectors the run
        stored (:func:`representatives_from_vectors`); only a topic whose vectors are absent falls back to
        newest-first headlines, and the caller marks each headline's :attr:`CoherenceHeadline.kind` so the
        printer can say so (FR-A4.7).
    """
    entries: list[CoherenceEntry] = []
    ordered = sorted(topics, key=lambda t: (-t.n_assignments, t.topic_id))[:limit]
    for topic in ordered:
        entries.append(
            CoherenceEntry(
                topic_id=topic.topic_id,
                label=topic.label,
                n_assignments=topic.n_assignments,
                n_fit_sample=topic.n_fit_sample,
                keywords=topic.keywords,
                headlines=tuple(headlines.get(topic.topic_id, ()))[:COHERENCE_HEADLINES_PER_TOPIC],
                headline_cap=COHERENCE_HEADLINES_PER_TOPIC,
                outlet_mix=tuple((outlet_mix or {}).get(topic.topic_id, ())),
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
    representatives: Mapping[int, Sequence[str]] | None = None,
) -> tuple[CoherenceEntry, ...]:
    """Return the largest topics with example headlines for the G3 sample (FR-18, A1, A4).

    Args:
        summaries: The topics that survived the size floor.
        assignments: The fit's assignments over the whole window.
        documents: The publications assigned.
        labels: ``topic_id -> Georgian label``.
        limit: Topics to cover; fewer are returned when the run has fewer topics (E28).
        representatives: ``topic_id -> publication ids``, most typical first, as the engine judged them (FR-A4.6);
            None when the caller has no vectors, in which case every headline is marked random.

    Returns:
        Entries, largest topic first, each with its window size, its fit-sample size, its outlet mix, two
        representative documents and five random headlines.

    Notes:
        The size is counted from ``assignments`` (E10/E35), never taken from the engine's summary: the
        summary describes the fit sample, which under `balanced` is a fraction of the window.

        A run with fewer topics than ``limit`` still produces a sample and reports the shortfall; the
        file is never padded with invented topics.
    """
    counts = assignment_counts(assignments)
    by_id = {d.publication_id: d for d in documents}
    members: dict[int, list[TopicDocument]] = {}
    for assignment in assignments:
        if assignment.topic_id == OUTLIER_TOPIC_ID:
            continue
        document = by_id.get(assignment.publication_id)
        if document is None:
            continue
        members.setdefault(assignment.topic_id, []).append(document)
    headlines = sampled_headlines(members, representatives=representatives)
    mixes = {topic_id: _outlet_mix(found) for topic_id, found in members.items()}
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
    return coherence_entries_from_rows(rows, headlines, outlet_mix=mixes, limit=limit)


G3_VERDICTS_BY_RUN_PREFIX: Mapping[str, str] = {
    "9997e97f": "FAIL — recorded by George as D-056 (2026-12-11); no topic figure from this run is published",
    "8585f1fb": (
        "PASS — recorded by George as D-059 (2026-12-12): 20 of 20 sampled topics *coherent subject*, none "
        "*template/mixed*; 0 of 122 topics carry 90 % or more from one outlet. Its four recorded limits: "
        "(1) only the 20 largest topics were judged — 4,102 of 8,500 assignments (48.3 %), the other 102 "
        "topics unread; (2) the outlier share is 33.7 %; (3) no label existed when the verdict was "
        "recorded (`label_ka` was NULL for all 122 topics — D-062 has since reviewed the twenty G3 "
        "topics' names); (4) the sample was rebuilt, not re-fitted, from the stored run. The exclusion "
        "list is empty, and the merge candidates handed to the hierarchy step are in "
        "`docs/steering/decisions.md`"
    ),
}
"""G3 verdicts George has recorded, keyed by a prefix of the run id they judge (FR-18, FR-19).

This is a *quote* of `docs/steering/decisions.md`, not a decision: the renderer prints it so a rebuilt sample cannot
silently fall back to "pending" for a run whose verdict is already recorded, and a new run — absent from the map —
is pending by construction, because only George records a verdict. A reference that lost its decision is caught by
`tests/test_agenda_md.py`, which checks every key names a run whose verdict is dated.
"""


def recorded_g3_verdict(run_id: str) -> str | None:
    """Return the recorded G3 verdict for ``run_id``, or None while George has not judged it (FR-19).

    Args:
        run_id: The run the sample describes; a rebuild passes the stored run's id, a fresh fit its own.

    Returns:
        The recorded verdict text when one exists, else None — which the printer renders as *pending*, never as a
        pass.
    """
    for prefix, verdict in G3_VERDICTS_BY_RUN_PREFIX.items():
        if run_id.startswith(prefix):
            return verdict
    return None
