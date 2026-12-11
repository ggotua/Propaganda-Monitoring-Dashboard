"""Text-cleaning tests (SPEC-022 §22.2, FR-A4.1).

The cleaning is the first thing A4 changes and the cheapest to get wrong in a way that costs a two-hour fit: a rule
that leaves `| Rustavi2` in the text leaves a word every article of that outlet shares, and c-TF-IDF will name the
outlet as a topic. These tests pin each rule and the report George asked for.

RUF001 is suppressed for this file on purpose: the em and en dashes below are the characters the outlets publish,
and the cleaner must handle them literally.
"""

# ruff: noqa: RUF001

from __future__ import annotations

from datetime import date

from gtaf.application.agenda import cleaning_examples
from gtaf.domain.agenda import (
    CLEANING_REPORT_CHARS,
    CleaningExample,
    WebPublication,
    build_topic_text,
    clean_web_text,
    normalise_document_text,
)
from gtaf.presentation.cleaning_md import render_cleaning_markdown

MONDAY = date(2026, 11, 2)


def test_html_entities_are_decoded() -> None:
    """FR-A4.1: `&nbsp;`, `&quot;` and `&#39;` are markup, not words."""
    cleaned = clean_web_text("ფასი&nbsp;გაიზარდა &quot;სახლი&quot; &#39;ახალი&#39;")
    assert cleaned.text == "ფასი გაიზარდა \"სახლი\" 'ახალი'"


def test_a_double_encoded_entity_is_decoded_too() -> None:
    """FR-A4.1: `&amp;nbsp;` is how a scraper's escaping reaches the cache, and it must not survive."""
    assert clean_web_text("a&amp;nbsp;b").text == "a b"
    assert clean_web_text("a&amp;amp;quot;b").text == 'a"b'


def test_the_trailing_outlet_segment_is_cut() -> None:
    """FR-A4.1: `| Rustavi2` names the outlet, which the sample already prints in its own column."""
    cleaned = clean_web_text("ქირა გაიზარდა | Rustavi2")
    assert cleaned.text == "ქირა გაიზარდა"
    assert cleaned.removed == ("Rustavi2",)


def test_every_separator_and_marker_shape_is_recognised() -> None:
    """FR-A4.1: the outlets use ` | `, ` - ` and an em dash, in Latin and Georgian."""
    assert clean_web_text("ამბავი | TV პირველი - სიახლეები").text == "ამბავი"
    assert clean_web_text("ამბავი - imedi").text == "ამბავი"
    assert clean_web_text("ამბავი — GPB").text == "ამბავი"
    assert clean_web_text("ამბავი – პოსტვ").text == "ამბავი – პოსტვ", "not an outlet name"
    assert clean_web_text("ამბავი | ტვ პირველი").text == "ამბავი"


def test_a_genuine_sentence_is_not_cut_for_containing_a_marker_word() -> None:
    """FR-A4.1: the rule cuts a *trailing segment that names an outlet*, never the story itself."""
    assert (
        clean_web_text("იმედი არ დაკარგა - განაცხადა მან").text
        == "იმედი არ დაკარგა - განაცხადა მან"
    )
    assert clean_web_text("მთავრობა - იმედის თქმით").text == "მთავრობა - იმედის თქმით"


def test_hashtags_and_channel_tags_are_dropped() -> None:
    """FR-A4.1: `#1TVSPORT` and `1tvმეცნიერება` are channel furniture, not subject vocabulary."""
    cleaned = clean_web_text("მატჩი დასრულდა #1TVSPORT 1tvმეცნიერება")
    assert cleaned.text == "მატჩი დასრულდა"
    assert cleaned.removed == ("#1TVSPORT", "1tvმეცნიერება")


def test_the_rule_never_drops_a_word_that_merely_starts_with_the_tag_letters() -> None:
    """FR-A4.1: `1tv…` is a prefix rule on the token, not a substring rule inside it."""
    assert clean_web_text("პირველი არხი").text == "პირველი არხი"
    assert clean_web_text("მან 1ტვ-ზე თქვა").text == "მან 1ტვ-ზე თქვა"


def test_zero_width_and_non_breaking_characters_become_spaces() -> None:
    """FR-A4.1: an invisible character inside a word would make two unrelated words for c-TF-IDF."""
    assert clean_web_text("მეცნიერება\u200bდა\u00a0განათლება").text == "მეცნიერება და განათლება"


def test_cleaning_is_idempotent() -> None:
    """FR-A4.1: the engine embeds cleaned text; a second pass must not change it."""
    once = clean_web_text("ამბავი ქირაზე #news | Rustavi2&nbsp;")
    twice = clean_web_text(once.text)
    assert twice.text == once.text
    assert twice.removed == ()


def test_a_title_of_nothing_but_its_tags_keeps_its_text() -> None:
    """FR-A4.1: an empty title would be a claim that the publication is untitled, so it is refused."""
    rendered = build_topic_text("#1TVSPORT 1tvმეცნიერება", "", strategy="title_only")
    assert rendered.text == "#1TVSPORT 1tvმეცნიერება"


def test_build_topic_text_cleans_for_every_strategy() -> None:
    """FR-A4.1: keywords and embeddings read one string, so all three strategies see cleaned text."""
    title = "ქირა გაიზარდა | Rustavi2"
    body = "ბინის ფასი&nbsp;იზრდება #1TVSPORT"
    for strategy in ("title_lead", "chunk_mean", "title_only"):
        rendered = build_topic_text(title, body, strategy=strategy)
        assert "Rustavi2" not in rendered.text
        assert "&nbsp;" not in rendered.text
        assert "#1TVSPORT" not in rendered.text
        assert "ქირა გაიზარდა" in rendered.text


def test_normalised_text_pairs_two_copies_of_one_story() -> None:
    """FR-A4.3: cleaning runs before deduplication, so two copies differing by furniture are one document."""
    first = normalise_document_text("ქირა გაიზარდა | Rustavi2", "ბინის ფასი იზრდება")
    second = normalise_document_text("ქირა გაიზარდა", "ბინის  ფასი იზრდება ")
    assert first == second


def _publication(publication_id: str, *, title: str, source_id: str = "imedi") -> WebPublication:
    """Return one stored publication."""
    return WebPublication(
        publication_id=publication_id,
        source_id=source_id,
        published_on=MONDAY,
        title=title,
        body_chars=10,
        body_hash=None,
    )


class FakeBodies:
    """Minimal body cache for the report tests."""

    def __init__(self, bodies: dict[str, str]) -> None:
        """Store the bodies."""
        self._bodies = bodies

    def read(self, publication_id: str) -> str | None:
        """Return the cached body, or None."""
        return self._bodies.get(publication_id)


def test_the_report_shows_only_publications_the_cleaner_changed() -> None:
    """FR-A4.1: twenty identical pairs would say the cleaner does nothing — and hide the one case that matters."""
    publications = [
        _publication("changed", title="ამბავი | Rustavi2"),
        _publication("clean", title="ამბავი"),
    ]
    bodies = FakeBodies({"changed": "ტექსტი #1TVSPORT", "clean": "ტექსტი"})
    examples = cleaning_examples(publications, bodies, limit=20)
    assert [example.publication_id for example in examples] == ["changed"]
    assert examples[0].title_changed
    assert examples[0].after_title == "ამბავი"
    assert examples[0].removed == ("Rustavi2", "#1TVSPORT")


def test_a_publication_without_a_body_is_skipped_not_guessed() -> None:
    """FR-5: no body means no example, never a title-only stand-in."""
    publications = [_publication("nobody", title="ამბავი | Rustavi2")]
    assert cleaning_examples(publications, FakeBodies({}), limit=20) == ()


def test_the_report_honours_its_limit() -> None:
    """A4 asks for twenty examples; the command must not print the whole corpus."""
    publications = [_publication(f"p{i}", title=f"ამბავი {i} | Rustavi2") for i in range(30)]
    bodies = FakeBodies({f"p{i}": "ტექსტი" for i in range(30)})
    assert len(cleaning_examples(publications, bodies, limit=20)) == 20


def test_a_change_beyond_the_display_window_still_reads_as_changed() -> None:
    """FR-A4.1: the flags describe the document; only the quoted body is capped for the report.

    The first delivered report selected a pair and then printed "Body changed: no" for it, because the flags
    compared the 400 characters the file quotes rather than the text the fit reads: an entity past that window
    is a real change the auditor was told was none.
    """
    filler = "უცვლელი ტექსტი " * 40
    assert len(filler) > CLEANING_REPORT_CHARS
    publications = [_publication("late", title="ამბავი")]
    bodies = FakeBodies({"late": filler + "&nbsp;დასასრული"})
    examples = cleaning_examples(publications, bodies, limit=20)
    assert len(examples) == 1, "the body changed, so the pair belongs in the report"
    assert examples[0].body_changed
    text = render_cleaning_markdown(
        examples,
        window_start=MONDAY,
        window_end=MONDAY,
        generated_on=MONDAY,
        requested=20,
    )
    assert "Body changed: yes" in text
    assert text.count(filler[:CLEANING_REPORT_CHARS]) == 2, (
        "the quote is still capped, both sides of it"
    )


def test_the_report_names_what_was_removed_and_says_when_it_is_short() -> None:
    """FR-A4.1: a removal is auditable, and a short file is stated rather than passed off as twenty."""
    example = CleaningExample(
        publication_id="p1",
        source_id="imedi",
        published_on=MONDAY,
        before_title="ამბავი | Rustavi2",
        after_title="ამბავი",
        before_body="x" * (CLEANING_REPORT_CHARS + 50),
        after_body="x" * CLEANING_REPORT_CHARS,
        removed=("Rustavi2",),
    )
    text = render_cleaning_markdown(
        (example,),
        window_start=MONDAY,
        window_end=MONDAY,
        generated_on=MONDAY,
        requested=20,
    )
    assert "`Rustavi2`" in text
    assert "fewer, because fewer publications in this window changed" in text
    assert text.count("x" * CLEANING_REPORT_CHARS) == 2, "each body capped once"
