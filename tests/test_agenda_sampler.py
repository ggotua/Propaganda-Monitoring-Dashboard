"""G3 sampler tests (SPEC-022 §22.2, FR-A4.6, FR-A4.7).

Newest-first headlines are the least typical members of a recurring template: the pilot's condolence notice looked
like a subject because its three newest copies were three different days, and its catch-all looked varied for the
same reason (D-056). A4 samples each topic as two representative documents plus five random headlines across the
window and the outlets, and prints the outlet mix. These tests pin that shape.
"""

from __future__ import annotations

from datetime import date, timedelta

from gtaf.domain.agenda import (
    COHERENCE_HEADLINES_PER_TOPIC,
    RANDOM_HEADLINES_PER_TOPIC,
    REPRESENTATIVE_PER_TOPIC,
    CoherenceEntry,
    CoherenceHeadline,
    StoredWebTopic,
    TopicDocument,
    WebTopicAssignment,
    WebTopicSummary,
    coherence_entries,
    coherence_entries_from_rows,
)

START = date(2026, 11, 1)


def document(
    publication_id: str,
    *,
    source_id: str = "imedi",
    day: int = 0,
    title: str | None = None,
) -> TopicDocument:
    """Return one publication as the model sees it."""
    return TopicDocument(
        publication_id=publication_id,
        source_id=source_id,
        title=title if title is not None else f"headline {publication_id}",
        body="body",
        published_on=START + timedelta(days=day),
    )


def entry_for(
    documents: list[TopicDocument],
    *,
    representatives: dict[int, tuple[str, ...]] | None = None,
    topic_id: int = 1,
) -> CoherenceEntry:
    """Build the sample for one topic made of ``documents``."""
    summaries = (WebTopicSummary(topic_id=topic_id, keywords=("k",), n_fit_sample=len(documents)),)
    assignments = tuple(
        WebTopicAssignment(publication_id=item.publication_id, topic_id=topic_id)
        for item in documents
    )
    entries = coherence_entries(
        summaries, assignments, documents, {}, representatives=representatives or {}
    )
    return entries[0]


def test_the_two_representative_documents_lead_the_sample() -> None:
    """FR-A4.6: the engine's most typical documents are shown first, in its order."""
    documents = [document(f"p{i}", day=i) for i in range(8)]
    entry = entry_for(documents, representatives={1: ("p5", "p2")})
    assert [headline.title for headline in entry.headlines[:REPRESENTATIVE_PER_TOPIC]] == [
        "headline p5",
        "headline p2",
    ]
    assert [headline.kind for headline in entry.headlines[:REPRESENTATIVE_PER_TOPIC]] == [
        "representative",
        "representative",
    ]


def test_the_sample_shows_two_plus_five_headlines_and_no_more() -> None:
    """FR-A4.6: seven slots per topic — two representative, five random."""
    documents = [document(f"p{i}", day=i) for i in range(40)]
    entry = entry_for(documents, representatives={1: ("p0", "p1")})
    assert len(entry.headlines) == COHERENCE_HEADLINES_PER_TOPIC == 7
    kinds = [headline.kind for headline in entry.headlines]
    assert kinds.count("representative") == REPRESENTATIVE_PER_TOPIC
    assert kinds.count("random") == RANDOM_HEADLINES_PER_TOPIC


def test_a_topic_smaller_than_the_sample_shows_what_it_has() -> None:
    """FR-A4.6: a topic of three shows three; the file is never padded with a document it does not have."""
    documents = [document(f"p{i}", day=i) for i in range(3)]
    entry = entry_for(documents, representatives={1: ("p0", "p1")})
    assert len(entry.headlines) == 3
    assert [headline.title for headline in entry.headlines] == [
        "headline p0",
        "headline p1",
        "headline p2",
    ]


def test_no_headline_is_shown_twice_in_one_topic() -> None:
    """FR-A4.6: a repeated title reads as a bigger cluster than it is, and wastes a slot."""
    documents = [document(f"p{i}", day=i, title="ბინათ მფლობელებო") for i in range(4)]
    documents += [document(f"q{i}", source_id="gpb", day=i) for i in range(3)]
    entry = entry_for(documents)
    titles = [headline.title for headline in entry.headlines]
    assert len(titles) == len(set(titles))
    assert titles.count("ბინათ მფლობელებო") == 1


def test_the_random_picks_cover_each_outlet_before_repeating_one() -> None:
    """FR-A4.6: stratified by outlet, so a topic of five imedi stories does not show five imedi stories."""
    documents = [document(f"imedi-{i}", day=i) for i in range(6)]
    documents.append(document("gpb-0", source_id="gpb", day=2))
    entry = entry_for(documents)
    outlets = [headline.source_id for headline in entry.headlines]
    assert "gpb" in outlets, "the single gpb story is not squeezed out by volume"
    assert outlets.count("imedi") <= RANDOM_HEADLINES_PER_TOPIC - 1


def test_the_random_picks_are_reproducible() -> None:
    """FR-11: the same corpus produces the same sample, or the sample cannot be argued with."""
    documents = [document(f"p{i}", day=i) for i in range(20)]
    first = entry_for(documents)
    second = entry_for(list(documents))
    assert [h.title for h in first.headlines] == [h.title for h in second.headlines]


def test_the_random_picks_span_the_window_rather_than_its_newest_day() -> None:
    """FR-A4.6: drawn over the whole membership, so a topic is not sampled from one day."""
    documents = [document(f"p{i}", day=i * 3) for i in range(30)]
    entry = entry_for(documents)
    days = {headline.published_on for headline in entry.headlines}
    assert len(days) > 1
    assert max(days) - min(days) >= timedelta(days=10)


def test_the_outlet_mix_counts_the_whole_topic_not_the_sample() -> None:
    """FR-A4.6: the mix describes the topic, so a dominant outlet is visible without reading headlines."""
    documents = [document(f"imedi-{i}") for i in range(30)]
    documents += [document(f"gpb-{i}", source_id="gpb") for i in range(10)]
    entry = entry_for(documents)
    assert entry.outlet_mix == (("imedi", 30), ("gpb", 10))
    assert sum(count for _, count in entry.outlet_mix) == entry.n_assignments


def test_a_rebuild_marks_every_headline_newest() -> None:
    """FR-A4.7: a rebuild has no vectors, so it says *newest* instead of implying representativeness."""
    topics = (
        StoredWebTopic(topic_id=1, label=None, keywords=("k",), n_assignments=2, n_fit_sample=2),
    )
    headlines = {
        1: (
            CoherenceHeadline(START + timedelta(days=1), "imedi", "b"),
            CoherenceHeadline(START, "gpb", "a"),
        )
    }
    entries = coherence_entries_from_rows(topics, headlines)
    assert [headline.kind for headline in entries[0].headlines] == ["newest", "newest"]
    assert entries[0].outlet_mix == (), "a rebuild cannot count the mix and does not pretend to"


def test_a_representative_id_the_topic_does_not_hold_is_ignored() -> None:
    """FR-A4.6: an id outside the topic is not a document of it; the slot falls through, never invented."""
    documents = [document(f"p{i}", day=i) for i in range(6)]
    entry = entry_for(documents, representatives={1: ("not-in-this-topic",)})
    assert all(headline.kind == "random" for headline in entry.headlines)
    assert len(entry.headlines) == RANDOM_HEADLINES_PER_TOPIC
