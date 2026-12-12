"""Tests for the single-outlet diagnostic the G3 review reads (D-057)."""

from __future__ import annotations

from datetime import date

from gtaf.domain.agenda import (
    SINGLE_OUTLET_SHARE,
    TopicDocument,
    WebTopicAssignment,
    outlet_dominance,
    outlet_dominance_from_mixes,
)

PUBLISHED_ON = date(2026, 11, 4)


def document(publication_id: str, source_id: str) -> TopicDocument:
    """Return one publication as the model saw it, with the outlet just called out."""
    return TopicDocument(
        publication_id=publication_id,
        source_id=source_id,
        title=f"title {publication_id}",
        body="body text " * 10,
        published_on=PUBLISHED_ON,
    )


def test_dominance_counts_the_largest_outlet_of_each_topic() -> None:
    """The share is counted over the window's assignments, outlet by outlet."""
    documents = (
        document("a1", "gpb"),
        document("a2", "gpb"),
        document("a3", "gpb"),
        document("a4", "imedi"),
    )
    assignments = tuple(WebTopicAssignment(f"a{i}", topic_id=4) for i in range(1, 5))
    (row,) = outlet_dominance(assignments, documents)
    assert (row.topic_id, row.outlet, row.n_outlet, row.n_assigned) == (4, "gpb", 3, 4)
    assert row.share == 0.75
    assert not row.single_outlet, f"{SINGLE_OUTLET_SHARE:.0%} is the line, 75 % is below it"


def test_dominance_treats_exactly_the_threshold_as_single_outlet() -> None:
    """The boundary is inclusive, so a 90 % topic is listed rather than argued about."""
    documents = tuple(document(f"b{i}", "postv" if i < 9 else "formula") for i in range(10))
    assignments = tuple(WebTopicAssignment(f"b{i}", topic_id=2) for i in range(10))
    (row,) = outlet_dominance(assignments, documents)
    assert row.share == 0.9
    assert row.single_outlet


def test_dominance_skips_outliers_and_unknown_documents() -> None:
    """An outlier has no topic and an unknown publication has no outlet; neither is attributed."""
    documents = (document("c1", "imedi"), document("c2", "imedi"))
    assignments = (
        WebTopicAssignment("c1", topic_id=1),
        WebTopicAssignment("c2", topic_id=1),
        WebTopicAssignment("c3", topic_id=1),
        WebTopicAssignment("c4", topic_id=-1),
    )
    (row,) = outlet_dominance(assignments, documents)
    assert row.n_assigned == 2, "the unknown document must not be guessed into the topic"
    assert row.n_outlet == 2


def test_the_mix_only_form_agrees_with_the_assignment_form() -> None:
    """A rebuild counts outlets it never modelled, so both entry points must give identical rows."""
    documents = (
        document("e1", "gpb"),
        document("e2", "gpb"),
        document("e3", "gpb"),
        document("e4", "imedi"),
        document("e5", "imedi"),
    )
    assignments = (
        WebTopicAssignment("e1", topic_id=3),
        WebTopicAssignment("e2", topic_id=3),
        WebTopicAssignment("e3", topic_id=3),
        WebTopicAssignment("e4", topic_id=3),
        WebTopicAssignment("e5", topic_id=5),
    )
    mixes = {
        3: {"gpb": 3, "imedi": 1},
        5: {"imedi": 1},
    }
    assert outlet_dominance_from_mixes(mixes) == outlet_dominance(assignments, documents), (
        "the same counts must not produce a different diagnostic because of how they were read"
    )


def test_the_mix_only_form_drops_a_topic_with_no_assignments() -> None:
    """A topic nothing was assigned to has no largest outlet and is not invented as a 0 % row."""
    rows = outlet_dominance_from_mixes({7: {}, 8: {"postv": 2}})
    assert [(row.topic_id, row.outlet, row.n_assigned) for row in rows] == [(8, "postv", 2)]
    assert rows[0].single_outlet, "2 of 2 postv is the single-outlet case this diagnostic names"


def test_dominance_orders_by_share_then_size_then_topic() -> None:
    """A reader sees the widest topic first, and ties break deterministically (size, then id)."""
    documents = tuple(document(f"d{i}", "gpb" if i < 6 else "imedi") for i in range(10))
    assignments = tuple(
        WebTopicAssignment(f"d{i}", topic_id=topic_id)
        for i in range(10)
        for topic_id in (0 if i % 2 else 1, 2)
    )
    rows = outlet_dominance(assignments, documents)
    assert [(row.topic_id, row.outlet, row.n_assigned) for row in rows] == [
        (2, "gpb", 10),
        (0, "gpb", 5),
        (1, "gpb", 5),
    ], "all three topics are 60 % gpb; the larger topic leads and the tie breaks on topic id"
    assert {row.share for row in rows} == {0.6}
