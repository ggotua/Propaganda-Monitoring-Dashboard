"""Data-driven boilerplate-phrase tests (SPEC-022 §23, FR-A5.1 … FR-A5.4).

A5 exists because the G3 sample of run `4b591d54…` still showed GPB section labels — `მთავარი პოლიტიკა`,
`მთავარი მსოფლიო` — as a topic's top terms: three topics were 95-100 % GPB and split GPB's coverage of a subject
from the same subject in the other outlets. The rule below finds such phrases from the window itself, so a label a
future outlet invents is caught without anyone naming it here.

Everything is synthetic: no model, no provider, no database.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from gtaf.application.agenda import run_agenda
from gtaf.domain.agenda import (
    BOILERPLATE_MAX_NGRAM,
    BOILERPLATE_MAX_OTHER_SHARE,
    BOILERPLATE_MIN_NGRAM,
    BOILERPLATE_MIN_OUTLET_DOCUMENTS,
    BOILERPLATE_MIN_OUTLET_SHARE,
    GEORGIAN_MONTHS,
    TEXT_CLEANING_VERSION,
    WebPublication,
    WebTopicAssignment,
    WebTopicSummary,
    clean_web_text,
    detect_outlet_boilerplate,
    strip_boilerplate_phrases,
)
from gtaf.infrastructure.web_topics import CHUNKER_VERSION
from gtaf.presentation.cleaning_md import render_cleaning_markdown

MONDAY = date(2026, 11, 2)
N = BOILERPLATE_MIN_OUTLET_DOCUMENTS
"""Documents per fixture outlet: exactly the floor, so a fixture measures what a real outlet measures."""

SECTION = ("მთავარი", "პოლიტიკა")
"""A GPB section label, two tokens: the shape the G3 sample caught."""

FOUR = ("სარეკლამო", "ბლოკი", "გაგრძელება", "იხილეთ")
"""Four tokens: the longest phrase the rule considers."""

FIVE = ("სარეკლამო", "ბლოკი", "გაგრძელება", "იხილეთ", "აქ")
"""Five tokens: one past the ceiling the rule considers."""

OTHER_FIVE = ("ეროვნული", "ბანკი", "ფილიალი", "გრაფიკი", "დღეს")
"""A second five-token phrase on its own tokens, so the two outlets of a fixture never share vocabulary."""


def _corpus(outlet: str, n: int, *, phrase: tuple[str, ...] | None = None, k: int = 0) -> list[str]:
    """Return ``n`` distinct documents, ``k`` of them ending with ``phrase``.

    The phrase goes *after* the document's own words: a label pasted straight onto news text produces n-grams
    that cross the boundary (`მთავარი პოლიტიკა ქირა`), and those are an artefact of a three-word fixture, not of
    the rule under test.
    """
    texts = []
    for index in range(n):
        words = [f"სიტყვა{index}", f"ტექსტი{index}", "სხვა", f"რიცხვი{index}"]
        if phrase is not None and index < k:
            words = words + list(phrase)
        texts.append(" ".join(words))
    return texts


def _phrases(boilerplate: tuple[Any, ...], outlet: str) -> list[tuple[str, ...]]:
    """Return one outlet's detected phrases as plain tuples, in reported order."""
    return [
        phrase.tokens for row in boilerplate if row.source_id == outlet for phrase in row.phrases
    ]


def test_the_thresholds_are_the_ones_a5_approved() -> None:
    """A5 fixes 20 %, 1 %, 2-4 tokens and a 50-document floor; an edit to a constant must fail a test."""
    assert BOILERPLATE_MIN_OUTLET_SHARE == 0.20
    assert BOILERPLATE_MAX_OTHER_SHARE == 0.01
    assert BOILERPLATE_MIN_NGRAM == 2
    assert BOILERPLATE_MAX_NGRAM == 4
    assert BOILERPLATE_MIN_OUTLET_DOCUMENTS == 50


def test_a_phrase_in_a_fifth_of_one_outlets_documents_and_nowhere_else_is_boilerplate() -> None:
    """FR-A5.1: >= 20 % of one outlet's documents, <= 1 % of every other outlet's.

    The phrase's own tokens qualify on their shares too, but §A5.5 refuses a single token as a phrase, so the list
    is the phrase itself and nothing shorter: `მთავარი` alone is as likely to be a subject as a section label.
    """
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=N // 5),
        "imedi": _corpus("imedi", N),
    }
    boilerplate = detect_outlet_boilerplate(corpus)
    phrases = _phrases(boilerplate, "gpb")
    assert phrases == [SECTION]
    assert _phrases(boilerplate, "imedi") == []


def test_a_single_token_is_never_a_candidate_however_often_it_recurs() -> None:
    """§A5.5: `2026,` appears in every imedi document and is still not stripped by the phrase rule.

    A date stamp is furniture, but the rule cannot tell it from a subject at one token: the pattern removes the
    stamp, and the phrase rule stays silent rather than deleting a word that might be news.
    """
    texts = [f"სიტყვა{index} 2026, ტექსტი" for index in range(N)]
    corpus = {"imedi": texts, "gpb": _corpus("gpb", N)}
    row = next(item for item in detect_outlet_boilerplate(corpus) if item.source_id == "imedi")
    assert row.measured is True
    assert all(len(phrase.tokens) >= 2 for phrase in row.phrases)
    assert [phrase.tokens for phrase in row.phrases] == [("2026,", "ტექსტი")]


def test_a_phrase_below_the_fifth_of_documents_is_not_boilerplate() -> None:
    """FR-A5.1: just under one document in five is furniture too rare to be the outlet's, and it stays."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=N // 5 - 1),
        "imedi": _corpus("imedi", N),
    }
    assert _phrases(detect_outlet_boilerplate(corpus), "gpb") == []


def test_a_phrase_another_outlet_also_uses_is_not_boilerplate() -> None:
    """FR-A5.1: shared vocabulary describes the news, not the outlet, so it must survive."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=3 * N // 5),
        "imedi": _corpus("imedi", N, phrase=SECTION, k=1),
    }
    assert _phrases(detect_outlet_boilerplate(corpus), "gpb") == []
    assert _phrases(detect_outlet_boilerplate(corpus), "imedi") == []


def test_an_outlet_may_have_no_documents_at_all() -> None:
    """The window is measured, not assumed: an outlet with no bodies contributes no phrases and no error."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=N // 5),
        "imedi": _corpus("imedi", N),
        "formula": [],
    }
    assert SECTION in _phrases(detect_outlet_boilerplate(corpus), "gpb")


def test_an_outlet_below_the_document_floor_is_listed_but_not_measured() -> None:
    """FR-A5.1's floor: one document made every word of it 100 % of that outlet, so publika lost its whole body.

    The outlet is still listed, with ``measured=False`` and no phrases, so the review file can say "not measured"
    instead of showing an outlet that looks measured and clean.
    """
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=N // 5),
        "publika": _corpus("publika", 1, phrase=SECTION, k=1),
    }
    (row,) = [item for item in detect_outlet_boilerplate(corpus) if item.source_id == "publika"]
    assert row.measured is False
    assert row.phrases == ()
    assert _phrases(detect_outlet_boilerplate(corpus), "gpb")[:1] == [SECTION]


def test_a_below_floor_outlet_cannot_veto_another_outlets_phrase() -> None:
    """A one-document outlet is not a comparator: 1 % of one document is 0.01 of a document, not a signal."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=N // 5),
        "publika": _corpus("publika", 1, phrase=SECTION, k=1),
    }
    assert SECTION in _phrases(detect_outlet_boilerplate(corpus), "gpb")


def test_phrases_of_one_to_four_tokens_are_found_and_five_are_not() -> None:
    """FR-A5.1: n-grams of 1-4 tokens; a fifth token is a sentence, and stripping sentences would rewrite the news."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=FOUR, k=3 * N // 10),
        "rustavi2": _corpus("rustavi2", N, phrase=OTHER_FIVE, k=3 * N // 10),
    }
    boilerplate = detect_outlet_boilerplate(corpus)
    gpb = _phrases(boilerplate, "gpb")
    assert FOUR in gpb
    assert all(len(tokens) <= 4 for tokens in gpb)
    rustavi2 = _phrases(boilerplate, "rustavi2")
    assert OTHER_FIVE[:4] in rustavi2
    assert all(len(tokens) <= 4 for tokens in rustavi2)
    assert OTHER_FIVE not in rustavi2


def test_phrases_are_reported_longest_first() -> None:
    """FR-A5.2: stripping takes the longest phrase first, so the report must list them that way."""
    half = N // 2
    corpus = {
        "gpb": _corpus("gpb", half, phrase=FOUR, k=half)
        + _corpus("gpb", half, phrase=SECTION, k=half),
        "imedi": _corpus("imedi", N),
    }
    phrases = _phrases(detect_outlet_boilerplate(corpus), "gpb")
    assert FOUR in phrases and SECTION in phrases
    assert all(len(tokens) >= 2 for tokens in phrases)
    assert phrases == sorted(phrases, key=lambda tokens: (-len(tokens), tokens))


def test_each_phrase_carries_the_evidence_it_was_selected_on() -> None:
    """FR-A5.2: the review file must show the share it cleared, not just the phrase."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=15),
        "imedi": _corpus("imedi", N),
    }
    (row,) = [item for item in detect_outlet_boilerplate(corpus) if item.source_id == "gpb"]
    (phrase,) = [item for item in row.phrases if item.tokens == SECTION]
    assert (phrase.n_documents, phrase.n_outlet_documents) == (15, N)
    assert phrase.share == 0.3
    assert phrase.other_max_share == 0.0
    assert row.n_documents == N


def test_stripping_removes_every_occurrence_and_never_the_rest() -> None:
    """FR-A5.3: the phrase is furniture; the story around it is the document."""
    text = "მთავარი პოლიტიკა ქირა გაიზარდა მთავარი პოლიტიკა ბინის ფასი"
    assert strip_boilerplate_phrases(text, [SECTION]) == "ქირა გაიზარდა ბინის ფასი"


def test_stripping_prefers_the_longest_phrase() -> None:
    """FR-A5.3: two phrases overlap; the longer one is taken, once, and the shorter never gets a second bite."""
    text = "მთავარი პოლიტიკა დღის ამბები გაგრძელება"
    shorter = ("დღის", "ამბები")
    longer = ("დღის", "ამბები", "გაგრძელება")
    assert strip_boilerplate_phrases(text, [shorter, longer]) == "მთავარი პოლიტიკა"


def test_stripping_is_case_folded() -> None:
    """FR-A5.3: `GPB` and `gpb` are the same furniture; the report shows the window's own spelling."""
    assert strip_boilerplate_phrases("GPB news დღეს", [("gpb", "news")]) == "დღეს"


def test_stripping_can_never_empty_the_text() -> None:
    """FR-A4.1 carried forward: an empty document is a claim the pipeline cannot make."""
    text = "მთავარი პოლიტიკა"
    assert strip_boilerplate_phrases(text, [SECTION]) == text


def test_a_text_without_the_phrases_is_returned_unchanged() -> None:
    """FR-A5.3: the strip is a no-op on the rest of the corpus."""
    text = "ქირა გაიზარდა ბინის ფასი"
    assert strip_boilerplate_phrases(text, [SECTION]) == text


def test_a5_moves_the_versions_that_invalidate_a_cache() -> None:
    """FR-A5.4, §A5.5: the embedded text changed twice — the strip and then the stamps — so both move."""
    assert TEXT_CLEANING_VERSION == "a5-v3"
    assert CHUNKER_VERSION == 5


def test_a_date_stamp_is_removed_by_its_pattern_in_every_month() -> None:
    """§A5.5: `უკან 11 დეკემბერი 2026, 23:09` is furniture on every article, in every window.

    The measured token list could only ever catch the month a window covered; the pattern catches all twelve, which
    is why George moved the stamp out of the list and into the cleaner.
    """
    for month in GEORGIAN_MONTHS:
        text = f"უკან 11 {month} 2026, 23:09 ბინის ფასი გაიზარდა"
        cleaned = clean_web_text(text)
        assert cleaned.text == "ბინის ფასი გაიზარდა", month
        assert cleaned.removed == (f"უკან 11 {month} 2026, 23:09",), month


def test_a_date_the_story_is_about_is_not_a_stamp() -> None:
    """§A5.5: without a clock time the date belongs to the sentence, so the cleaner leaves it alone."""
    for text in (
        "4 დეკემბერი 2026 ბინის ფასი გაიზარდა",
        "2026 წლის ნოემბერი ბინის ფასი გაიზარდა",
        "ნოემბრის ბოლოს ბინის ფასი გაიზარდა",
    ):
        assert clean_web_text(text).text == text


def test_the_navigation_word_alone_is_never_removed() -> None:
    """§A5.5: `უკან` is only consumed when a stamp follows it; the word itself belongs to prose."""
    text = "უკან დაბრუნება ბინის ფასი"
    assert clean_web_text(text).text == text


def test_a_numeric_stamp_is_removed_by_its_pattern() -> None:
    """§A5.5: `10:51, 01.11.2026` is GPB's byline; the clock time anchors it, so the shape is furniture."""
    cleaned = clean_web_text("10:51, 01.11.2026 ბინის ფასი გაიზარდა")
    assert cleaned.text == "ბინის ფასი გაიზარდა"
    assert cleaned.removed == ("10:51, 01.11.2026",)


def test_a_numeric_stamp_is_recognised_without_the_space_after_the_comma() -> None:
    """The comma spacing is the outlet's rendering, not part of the shape."""
    for stamp in ("10:51,01.11.2026", "9:05, 1.11.2026", "23:59, 31.12.2026"):
        cleaned = clean_web_text(f"ბინის ფასი გაიზარდა {stamp}")
        assert cleaned.text == "ბინის ფასი გაიზარდა", stamp
        assert cleaned.removed == (stamp,), stamp


def test_a_time_or_a_dotted_date_alone_is_not_a_numeric_stamp() -> None:
    """§A5.5: the pattern is anchored on the *pair*; either half alone is prose or a date the story is about."""
    for text in (
        "10:51 ბინის ფასი გაიზარდა",
        "01.11.2026 ბინის ფასი გაიზარდა",
        "01.11.2026 10:51 ბინის ფასი გაიზარდა",
        "ბინის ფასი 10:51-ზე გაიზარდა",
    ):
        assert clean_web_text(text).text == text


def test_a_numeric_stamp_does_not_eat_digits_of_a_longer_number() -> None:
    """The boundaries are digits, so a stamp glued to a longer figure stays a figure and is not rewritten."""
    for text in (
        "110:51, 01.11.2026 ბინის ფასი",
        "10:51, 01.11.20265 ბინის ფასი",
    ):
        assert clean_web_text(text).text == text, text


def test_cleaning_a_numeric_stamp_twice_changes_nothing_more() -> None:
    """Idempotent with both stamp shapes in the cleaner."""
    once = clean_web_text("10:51, 01.11.2026 ბინის ფასი გაიზარდა")
    twice = clean_web_text(once.text)
    assert twice.text == once.text
    assert twice.removed == ()


def test_both_stamp_shapes_can_appear_in_one_text() -> None:
    """GPB prints the numeric stamp and Imedi the Georgian one; a page carrying both loses both."""
    cleaned = clean_web_text("უკან 11 დეკემბერი 2026, 23:09 10:51, 01.11.2026 ბინის ფასი")
    assert cleaned.text == "ბინის ფასი"
    assert cleaned.removed == ("უკან 11 დეკემბერი 2026, 23:09", "10:51, 01.11.2026")


def test_cleaning_a_date_stamp_twice_changes_nothing_more() -> None:
    """The cleaner stays idempotent with the stamp rule in it: a second pass finds no stamp to cut."""
    once = clean_web_text("უკან 11 დეკემბერი 2026, 23:09 ბინის ფასი")
    twice = clean_web_text(once.text)
    assert twice.text == once.text
    assert twice.removed == ()


# --- the fit -----------------------------------------------------------------------------------


def _publication(publication_id: str, source_id: str) -> WebPublication:
    """Return one stored publication."""
    return WebPublication(
        publication_id=publication_id,
        source_id=source_id,
        published_on=MONDAY,
        title=f"სათაური {publication_id}",
        body_chars=100,
        body_hash=None,
    )


class FakeReader:
    """Reader that returns the fixture corpus."""

    def __init__(self, publications: list[WebPublication]) -> None:
        """Store the corpus."""
        self._publications = publications

    def list_window_publications(self, *, start: date, end: date) -> tuple[WebPublication, ...]:
        """Return the corpus, as the real reader filters by date."""
        return tuple(self._publications)


class FakeBodies:
    """Body cache over a dictionary."""

    def __init__(self, bodies: dict[str, str]) -> None:
        """Store the bodies."""
        self._bodies = bodies

    def read(self, publication_id: str) -> str | None:
        """Return the cached body."""
        return self._bodies.get(publication_id)


class CapturingEngine:
    """Engine that records the texts it was given and puts everything in one topic."""

    method_version = "fake-model"
    embedding_window = 512

    def __init__(self) -> None:
        """Start with nothing recorded."""
        self.fit_texts: list[str] = []
        self.fit_pairs: list[tuple[str, str]] = []
        self.assign_texts: list[str] = []

    def fit(
        self, document_ids: list[str], texts: list[str]
    ) -> tuple[tuple[WebTopicAssignment, ...], tuple[WebTopicSummary, ...]]:
        """Record the texts and assign topic 1."""
        self.fit_texts = list(texts)
        self.fit_pairs = list(zip(document_ids, texts, strict=True))
        assignments = tuple(
            WebTopicAssignment(publication_id=document_id, topic_id=1)
            for document_id in document_ids
        )
        summary = WebTopicSummary(topic_id=1, keywords=("k",), n_fit_sample=len(assignments))
        return assignments, (summary,)

    def assign(self, document_ids: list[str], texts: list[str]) -> tuple[WebTopicAssignment, ...]:
        """Record the texts and assign topic 1."""
        self.assign_texts = list(texts)
        return tuple(
            WebTopicAssignment(publication_id=document_id, topic_id=1)
            for document_id in document_ids
        )

    def representatives(
        self, assignments: Any, *, per_topic: int = 2
    ) -> dict[int, tuple[str, ...]]:
        """Return no representative ids, as a fake engine without vectors does."""
        return {}


class FakeRepo:
    """Repository that keeps only what the assertions read."""

    def __init__(self) -> None:
        """Start empty."""
        self.params: dict[str, Any] = {}
        self.assignments: list[Any] = []
        self.metrics: Any = None
        self.finished: list[tuple[str, str]] = []
        self.boilerplate_payload: str = ""
        self.boilerplate_file: str = ""

    def start_run(self, stage: str, params_json: str) -> str:
        """Parse and keep the run's parameters."""
        import json

        self.params = json.loads(params_json)
        return "run-1"

    def freeze_boilerplate(self, payload: str) -> tuple[str, str]:
        """Keep the frozen list and cite it by its digest, as the real repository does."""
        import hashlib

        self.boilerplate_payload = payload
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        self.boilerplate_file = f"data/boilerplate/{digest[:16]}.json"
        return self.boilerplate_file, digest

    def finish_run(
        self, run_id: str, *, status: str, n_items: int, watermark: str | None, error: str | None
    ) -> None:
        """Record the run closing."""
        self.finished.append((run_id, status))

    def store_web_topics(self, rows: list[Any], *, run_id: str) -> int:
        """Accept the topic rows."""
        return len(rows)

    def replace_publication_topics(
        self, assignments: list[Any], *, method_version: str, labels: dict[int, str | None]
    ) -> int:
        """Keep the assignments."""
        self.assignments.extend(assignments)
        return len(assignments)

    def store_web_topic_metrics(self, metrics: Any, *, run_id: str) -> None:
        """Keep the metrics."""
        self.metrics = metrics

    def store_web_topic_outlet_metrics(self, rows: list[Any], *, run_id: str) -> int:
        """Accept the per-outlet rows."""
        return len(rows)

    def update_web_topic_labels(
        self, run_id: str, labels: dict[int, tuple[str | None, str | None]]
    ) -> int:
        """Accept labels; the fit has no labeller here, so this is never called."""
        return len(labels)

    def update_publication_topic_labels(
        self, method_version: str, labels: dict[int, str | None]
    ) -> int:
        """Accept assignment labels."""
        return len(labels)


def _fit_corpus() -> tuple[list[WebPublication], dict[str, str]]:
    """Return N GPB and N imedi publications, a third of the GPB bodies trailing a section label."""
    publications: list[WebPublication] = []
    bodies: dict[str, str] = {}
    for outlet in ("gpb", "imedi"):
        for index in range(N):
            publication_id = f"{outlet}{index}"
            publications.append(_publication(publication_id, outlet))
            label = " მთავარი პოლიტიკა" if outlet == "gpb" and index < N // 2 else ""
            bodies[publication_id] = f"ქირა გაიზარდა დღეს ბინის ფასი {index}{label}"
    return publications, bodies


def test_the_fit_strips_boilerplate_before_the_model_sees_the_text() -> None:
    """FR-A5.3: the embedder and c-TF-IDF read the stripped text, and nothing else re-cleans it."""
    publications, bodies = _fit_corpus()
    engine = CapturingEngine()
    run_agenda(
        FakeReader(publications),
        FakeBodies(bodies),
        engine,
        FakeRepo(),
        start=MONDAY,
        end=MONDAY,
        min_publications=1,
        min_topic_size=1,
    )
    assert any("ქირა გაიზარდა" in text for text in engine.fit_texts)
    assert not any("მთავარი პოლიტიკა" in text for text in engine.fit_texts)
    assert not any("მთავარი პოლიტიკა" in text for text in engine.assign_texts)


def test_the_run_records_what_it_stripped() -> None:
    """FR-A5.4, §A5.5: the parameters carry the cleaning version, the phrase count and the frozen list."""
    publications, bodies = _fit_corpus()
    repo = FakeRepo()
    run_agenda(
        FakeReader(publications),
        FakeBodies(bodies),
        CapturingEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=1,
        min_topic_size=1,
    )
    assert repo.params["text_cleaning"] == "a5-v3"
    assert repo.params["boilerplate_phrases"] == {"gpb": 1}
    assert repo.params["boilerplate_texts_changed"] == N // 2
    assert repo.params["boilerplate_file"] == repo.boilerplate_file
    assert (
        repo.params["boilerplate_sha256"]
        == hashlib.sha256(repo.boilerplate_payload.encode("utf-8")).hexdigest()
    )


def test_the_frozen_list_is_the_list_the_run_stripped() -> None:
    """§A5.5: the file records the phrases, their evidence, the thresholds and the window it was measured in.

    The point of freezing is that a pilot report can cite a list that no later window can move; a reader must be
    able to check the file against the run without re-measuring anything.
    """
    publications, bodies = _fit_corpus()
    repo = FakeRepo()
    result = run_agenda(
        FakeReader(publications),
        FakeBodies(bodies),
        CapturingEngine(),
        repo,
        start=MONDAY,
        end=MONDAY,
        min_publications=1,
        min_topic_size=1,
    )
    frozen = json.loads(repo.boilerplate_payload)
    assert frozen["text_cleaning"] == TEXT_CLEANING_VERSION
    assert (frozen["window_start"], frozen["window_end"]) == ("2026-11-02", "2026-11-02")
    assert frozen["thresholds"]["min_ngram"] == BOILERPLATE_MIN_NGRAM
    assert frozen["thresholds"]["min_outlet_documents"] == BOILERPLATE_MIN_OUTLET_DOCUMENTS
    by_outlet = {row["source_id"]: row for row in frozen["outlets"]}
    assert [phrase["tokens"] for phrase in by_outlet["gpb"]["phrases"]] == [list(SECTION)]
    assert by_outlet["imedi"]["phrases"] == []
    assert result.boilerplate_file == repo.boilerplate_file
    assert result.boilerplate_sha256 == repo.params["boilerplate_sha256"]


def test_the_same_window_freezes_the_same_bytes() -> None:
    """§A5.5: a re-run of the same window cites the same digest, so a report's citation never expires."""
    publications, bodies = _fit_corpus()
    first, second = FakeRepo(), FakeRepo()
    for repo in (first, second):
        run_agenda(
            FakeReader(publications),
            FakeBodies(bodies),
            CapturingEngine(),
            repo,
            start=MONDAY,
            end=MONDAY,
            min_publications=1,
            min_topic_size=1,
        )
    assert first.boilerplate_payload == second.boilerplate_payload
    assert first.params["boilerplate_sha256"] == second.params["boilerplate_sha256"]


def test_an_under_floor_outlet_keeps_its_whole_text_in_the_fit() -> None:
    """FR-A5.1's floor in the fit: an unmeasured outlet is not stripped, so its one article survives intact."""
    publications, bodies = _fit_corpus()
    publications.append(_publication("publika0", "publika"))
    bodies["publika0"] = "ქირა გაიზარდა დღეს ბინის ფასი მთავარი პოლიტიკა"
    engine = CapturingEngine()
    run_agenda(
        FakeReader(publications),
        FakeBodies(bodies),
        engine,
        FakeRepo(),
        start=MONDAY,
        end=MONDAY,
        min_publications=1,
        min_topic_size=1,
    )
    publika = [text for document_id, text in engine.fit_pairs if document_id.startswith("publika")]
    assert len(publika) == 1
    assert "მთავარი პოლიტიკა" in publika[0]
    gpb = [
        text
        for document_id, text in engine.fit_pairs
        if document_id.startswith("gpb") and "მთავარი პოლიტიკა" in text
    ]
    assert gpb == []


def test_the_review_file_lists_each_outlets_phrases_and_its_evidence() -> None:
    """FR-A5.2: George reviews the list before it is trusted, so the file states phrase, share and contrast."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=15),
        "imedi": _corpus("imedi", N),
    }
    text = render_cleaning_markdown(
        (),
        window_start=MONDAY,
        window_end=MONDAY,
        generated_on=MONDAY,
        requested=20,
        boilerplate=detect_outlet_boilerplate(corpus),
    )
    assert "მთავარი პოლიტიკა" in text
    assert "### gpb —" in text
    assert "30.0%" in text
    assert "0.0%" in text


def test_the_review_file_says_when_an_outlet_has_no_boilerplate() -> None:
    """A silent outlet and an outlet with nothing to strip are different facts, and both are stated."""
    corpus = {"gpb": _corpus("gpb", N), "imedi": _corpus("imedi", N)}
    text = render_cleaning_markdown(
        (),
        window_start=MONDAY,
        window_end=MONDAY,
        generated_on=MONDAY,
        requested=20,
        boilerplate=detect_outlet_boilerplate(corpus),
    )
    assert "No phrase cleared the threshold in this outlet" in text


def test_the_review_file_says_when_an_outlet_was_too_small_to_measure() -> None:
    """FR-A5.1's floor is stated with the number it missed, so a short list is never read as "measured, clean"."""
    corpus = {
        "gpb": _corpus("gpb", N, phrase=SECTION, k=15),
        "publika": _corpus("publika", 1, phrase=SECTION, k=1),
    }
    text = render_cleaning_markdown(
        (),
        window_start=MONDAY,
        window_end=MONDAY,
        generated_on=MONDAY,
        requested=20,
        boilerplate=detect_outlet_boilerplate(corpus),
    )
    assert "### publika — 1 document(s), not measured" in text
    assert f"Fewer than {BOILERPLATE_MIN_OUTLET_DOCUMENTS} documents" in text
    assert "No phrase cleared the threshold" not in text.split("### publika")[1]
