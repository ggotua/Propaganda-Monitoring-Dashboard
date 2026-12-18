"""SPEC-025 pilot agenda report tests (E1-E24, lettered cases included).

The report is a client-facing finding built from a stored run, so these tests pin three things:
the gate and integrity refusals happen before any file exists, the arithmetic in the report is the
worked example in §4 and never recomputed through the function under test, and both languages render
identically from one string table with the FR-11a review record enforced.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from gtaf.application.pilot_report import (
    PilotRefusedError,
    build_ka_review_record,
    build_pilot_report,
    ka_review_json,
)
from gtaf.domain.agenda import (
    AgendaRunInfo,
    OutletCounts,
    StoredAgendaRun,
    StoredVectors,
    StoredWebTopic,
    TopicDocument,
    TopicLabelReview,
)
from gtaf.domain.pilot_report import (
    NAMED_TOPIC_IDS,
    PILOT_OUTLETS,
    SOURCE_CAMP,
    build_camp_row,
    camp_rows,
    csv_decimal,
    decimal_share,
    extract_numbers,
    format_percent,
    highlighted,
    normalise_line_endings,
    parse_number,
    sha256_normalised,
)
from gtaf.domain.web import WebSource
from gtaf.presentation.pilot_report import render_pilot_outputs
from gtaf.presentation.pilot_strings import STRING_TABLE, STRING_TABLE_KA, missing_ka_keys

RUN = "8585f1fb18ae44a5b64c442bdea3a0e7"
FAIL_RUN = "9997e97fc4354177b63af627dfec6cca"
WINDOW_START = date(2026, 11, 1)
WINDOW_END = date(2026, 11, 30)
GENERATED_ON = date(2026, 12, 17)
GIT_COMMIT = "abcdef1234567890abcdef1234567890abcdef12"
METHOD_VERSION = "webtopic-fake-1"
DRAFT_BANNER = "DRAFT — not for circulation"

SOURCES: tuple[tuple[str, str, str], ...] = (
    ("imedi", "Imedi", "pro-government"),
    ("rustavi2", "Rustavi 2", "pro-government"),
    ("postv", "POSTV", "pro-government"),
    ("gpb", "GPB (First Channel)", "pro-government"),
    ("tvpirveli", "TV Pirveli", "opposition"),
    ("formula", "Formula", "opposition"),
    ("netgazeti", "Netgazeti", "independent"),
    ("publika", "Publika", "independent"),
    ("civil", "Civil.ge", "independent"),
)

# (n_stored, n_with_body, n_modelled, n_outliers) per source, matching the pilot's shape.
OUTLET_METRICS: dict[str, tuple[int, int, int, int]] = {
    "imedi": (1000, 990, 990, 140),
    "rustavi2": (900, 890, 890, 100),
    "postv": (1108, 903, 903, 100),
    "gpb": (800, 790, 790, 60),
    "tvpirveli": (500, 495, 495, 50),
    "formula": (432, 429, 429, 60),
    "netgazeti": (32, 31, 31, 9),
    "publika": (1, 1, 1, 1),
}
TOTAL_MODELLED = 990 + 890 + 903 + 790 + 495 + 429  # 4,497 over the six TV outlets
TOTAL_OUTLIERS = 140 + 100 + 100 + 60 + 50 + 60  # 510
TOTAL_ASSIGNED = TOTAL_MODELLED - TOTAL_OUTLIERS  # 3,987


def named_counts() -> dict[int, dict[str, int]]:
    """Return the fixture's per-outlet counts for the 20 named topics (TV outlets only)."""
    rows: dict[int, dict[str, int]] = {}
    for index, topic_id in enumerate(NAMED_TOPIC_IDS):
        rows[topic_id] = {
            "imedi": 10 + index,
            "rustavi2": 8,
            "postv": 4,
            "gpb": 6,
            "tvpirveli": 2 + (index % 3),
            "formula": 1,
        }
    return rows


NAMED = named_counts()
NAMED_TOTAL = sum(sum(counts.values()) for counts in NAMED.values())  # 829


def other_counts() -> dict[int, dict[str, int]]:
    """Return the two 'other' topics, sized so all assignments add up to the stored total."""
    first = {
        "imedi": 500,
        "rustavi2": 500,
        "postv": 400,
        "gpb": 400,
        "tvpirveli": 300,
        "formula": 200,
    }
    remainder = TOTAL_ASSIGNED - NAMED_TOTAL - sum(first.values())
    second = {
        "imedi": 400,
        "rustavi2": 300,
        "postv": 100,
        "gpb": 40,
        "tvpirveli": 10,
        "formula": remainder - 850,
    }
    return {900: first, 901: second}


OTHER = other_counts()


class FakePilotStore:
    """In-memory stand-in for the repository slice :func:`build_pilot_report` reads."""

    def __init__(self, *, run_id: str = RUN) -> None:
        """Build a store holding one complete synthetic pilot run."""
        self.run_id = run_id
        self.reviews: dict[int, TopicLabelReview] = {
            topic_id: TopicLabelReview(
                topic_id=topic_id,
                verdict="renamed",
                label_ka=f"თემა {topic_id}",
                label_en=f"Topic {topic_id} label",
            )
            for topic_id in NAMED_TOPIC_IDS
        }
        self.topics = tuple(
            StoredWebTopic(
                topic_id=topic_id,
                label=f"proposal {topic_id}",
                keywords=("k",),
                n_assignments=sum(counts.values()),
                n_fit_sample=None,
            )
            for topic_id, counts in sorted({**NAMED, **OTHER}.items())
        )
        self.stored_counts: dict[int, int] = {
            topic.topic_id: topic.n_assignments for topic in self.topics
        }
        self.outlet_metrics = tuple(
            OutletCounts(
                source_id=source,
                n_stored=row[0],
                n_with_body=row[1],
                n_modelled=row[2],
                n_outliers=row[3],
            )
            for source, row in sorted(OUTLET_METRICS.items())
        )
        self.sources = tuple(
            WebSource(
                source_id=source_id,
                name_en=name_en,
                leaning=leaning,
                base_url=f"https://{source_id}.example",
                access_mode="full",
                kind="listing",
                listing_url=f"https://{source_id}.example/",
                feasibility_verdict="feasible",
            )
            for source_id, name_en, leaning in SOURCES
        )
        self.daily_rows: list[tuple[int, date, str, int]] = []
        for topic_id, counts in {**NAMED, **OTHER}.items():
            for source_id, count in counts.items():
                day = date(2026, 11, 30) if source_id == "formula" else date(2026, 11, 1)
                self.daily_rows.append((topic_id, day, source_id, count))
        self.daily_rows.append((3, date(2026, 11, 26), "netgazeti", 2))
        self.documents: dict[int, tuple[TopicDocument, ...]] = {}
        self.vectors: dict[int, dict[str, tuple[float, ...]]] = {}
        for index, topic_id in enumerate(NAMED_TOPIC_IDS):
            first_source = PILOT_OUTLETS[index % 4]
            second_source = PILOT_OUTLETS[4 + index % 2]
            docs = [
                TopicDocument(
                    publication_id=f"tv-{topic_id}-a",
                    source_id=first_source,
                    title=f"სათაური {topic_id} ა",
                    body="",
                    published_on=date(2026, 11, 5),
                ),
                TopicDocument(
                    publication_id=f"tv-{topic_id}-b",
                    source_id=second_source,
                    title=f"სათაური {topic_id} ბ",
                    body="",
                    published_on=date(2026, 11, 10),
                ),
            ]
            vectors = {f"tv-{topic_id}-a": (1.0, 0.0), f"tv-{topic_id}-b": (0.0, 1.0)}
            if topic_id == 3:
                docs.append(
                    TopicDocument(
                        publication_id="ng-3",
                        source_id="netgazeti",
                        title="ნეტგაზეთის უახლოესი სტატია",
                        body="",
                        published_on=date(2026, 11, 26),
                    )
                )
                vectors["ng-3"] = (1.0, 1.0)
            self.documents[topic_id] = tuple(docs)
            self.vectors[topic_id] = vectors
        self.first_dates = {
            "imedi": date(2026, 11, 4),
            "rustavi2": date(2026, 11, 1),
            "postv": date(2026, 11, 1),
            "gpb": date(2026, 11, 1),
            "tvpirveli": date(2026, 11, 1),
            "formula": date(2026, 11, 1),
            "netgazeti": date(2026, 11, 26),
            "publika": date(2026, 11, 27),
        }
        self.params = {
            "text_cleaning": "a5-v3",
            "boilerplate_file": "data/boilerplate/abc.json",
            "boilerplate_sha256": "ab" * 32,
        }
        self.n_outliers = TOTAL_OUTLIERS

    def agenda_run(self, run_id: str | None) -> AgendaRunInfo | None:
        """Return the run's metrics, or None for another id."""
        if run_id != self.run_id:
            return None
        return AgendaRunInfo(
            run_id=self.run_id,
            method_version=METHOD_VERSION,
            window_start=WINDOW_START,
            window_end=WINDOW_END,
            n_stored=sum(row[0] for row in OUTLET_METRICS.values()),
            n_with_body=sum(row[1] for row in OUTLET_METRICS.values()),
            n_modelled=TOTAL_MODELLED,
            n_outliers=self.n_outliers,
            outlier_rate=self.n_outliers / TOTAL_MODELLED,
            body_coverage=1.0,
            reportable=True,
        )

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return the run's identity with 122 stored topics."""
        if run_id is not None and run_id != self.run_id:
            return None
        return StoredAgendaRun(
            run_id=self.run_id,
            method_version=METHOD_VERSION,
            window_start=WINDOW_START,
            window_end=WINDOW_END,
            n_topics=122,
        )

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return the stored topics (the 20 named plus two others)."""
        return self.topics if run_id == self.run_id else ()

    def web_topic_stored_counts(self, run_id: str) -> dict[int, int]:
        """Return ``web_topics.n_publications`` per topic."""
        return dict(self.stored_counts) if run_id == self.run_id else {}

    def web_topic_outlet_counts(self, run_id: str) -> tuple[OutletCounts, ...]:
        """Return the per-outlet metrics rows."""
        return self.outlet_metrics if run_id == self.run_id else ()

    def web_topic_label_reviews_latest(self, run_id: str) -> dict[int, TopicLabelReview]:
        """Return the newest review row per topic."""
        return dict(self.reviews) if run_id == self.run_id else {}

    def run_params(self, run_id: str) -> dict[str, object]:
        """Return the run's stored parameters."""
        return dict(self.params) if run_id == self.run_id else {}

    def pilot_topic_daily_counts(self, run_id: str) -> tuple[tuple[int, date, str, int], ...]:
        """Return ``(topic_id, date, source_id, n)`` assignments, archive excluded."""
        return tuple(self.daily_rows) if run_id == self.run_id else ()

    def pilot_topic_documents(self, run_id: str) -> dict[int, tuple[TopicDocument, ...]]:
        """Return the assigned publications per topic, archive excluded."""
        return dict(self.documents) if run_id == self.run_id else {}

    def pilot_first_publication_dates(self, run_id: str) -> dict[str, date]:
        """Return the earliest in-window publication date per source."""
        return dict(self.first_dates) if run_id == self.run_id else {}

    def stored_topic_vectors(self, run_id: str) -> StoredVectors | None:
        """Return the stored vectors for the run."""
        if run_id != self.run_id:
            return None
        return StoredVectors(
            model_id="sentence-transformers/fake",
            chunker_version=1,
            by_topic={topic_id: dict(vectors) for topic_id, vectors in self.vectors.items()},
        )

    def list_web_sources(self, *, active_only: bool = True) -> tuple[WebSource, ...]:
        """Return the configured sources."""
        return self.sources


FINDINGS_EN = "## Key findings\n\n- One thing holds 41 % of the sample.\n"
FINDINGS_KA = "## მთავარი დასკვნები\n\n- ერთი დასკვნა.\n"


def build(store: FakePilotStore | None = None, **overrides: object):
    """Build the pilot report from the fake store, with per-test overrides."""
    source = store or FakePilotStore()
    params: dict[str, object] = {
        "run_id": source.run_id,
        "generated_on": GENERATED_ON,
        "git_commit": GIT_COMMIT,
        "findings_en": FINDINGS_EN,
        "findings_ka": FINDINGS_KA,
        "ka_review_text": None,
        "draft": True,
        "strings_ka": dict(STRING_TABLE_KA),
        "string_keys": tuple(STRING_TABLE),
    }
    params.update(overrides)
    return build_pilot_report(source, **params)  # type: ignore[arg-type]


def matching_record(store: FakePilotStore | None = None, **overrides: object) -> dict[str, object]:
    """Return the FR-11a record that matches the fixture's current texts."""
    source = store or FakePilotStore()
    params: dict[str, object] = {
        "strings_ka": dict(STRING_TABLE_KA),
        "labels_ka": {topic_id: review.label_ka for topic_id, review in source.reviews.items()},
        "findings_ka": FINDINGS_KA,
        "reviewed_on": GENERATED_ON,
    }
    params.update(overrides)
    return build_ka_review_record(**params)  # type: ignore[arg-type]


def outputs_of(report) -> dict[str, str]:
    """Return the rendered outputs keyed by relative path."""
    return dict(render_pilot_outputs(report))


# --- §4 worked example and display rules (E7-E11) ------------------------------------------

WORKED_CAMPS = {"A": "pro", "C": "pro", "B": "opp", "D": "opp"}
WORKED_DENOMINATORS = {"A": 1000, "C": 500, "B": 200, "D": 400}
WORKED_COUNTS = {"A": 50, "C": 25, "B": 2, "D": 0}


def test_e7_worked_example_camp_arithmetic() -> None:
    """E7: S(pro)=0.050000, S(opp)=0.005000, G=4.5, R=10.0, split=false."""
    row = build_camp_row(1, WORKED_COUNTS, WORKED_DENOMINATORS, camps=WORKED_CAMPS)

    assert row.s_pro == Decimal("0.050000")
    assert row.s_opp == Decimal("0.005000")
    assert row.gap == Decimal("4.5")
    assert row.ratio is not None and row.ratio.quantize(Decimal("0.1")) == Decimal("10.0")
    assert row.split is False
    assert row.only is None


def test_e7_pooled_share_and_worked_display() -> None:
    """E7: pooled pro = 75/1500 = 5.0 %, opp = 2/600 = 0.333… % displayed 0.3 %."""
    assert format_percent(decimal_share(75, 1500)) == "5.0 %"
    assert format_percent(decimal_share(2, 600)) == "0.3 %"


def test_e8_zero_denominator_camp_reports_only_text_and_gap() -> None:
    """E8: S(opp)=0, S(pro)=0.012 → 'pro-government outlets only' and G=1.2."""
    row = build_camp_row(
        1, {"A": 12, "B": 0}, {"A": 1000, "B": 200}, camps={"A": "pro", "B": "opp"}
    )

    assert row.only == "pro"
    assert row.ratio is None
    assert row.gap == Decimal("1.2")


def test_e8_reverse_only_text() -> None:
    """E8 reverse: S(pro)=0 → the opposition-only text."""
    row = build_camp_row(1, {"A": 0, "B": 2}, {"A": 1000, "B": 200}, camps={"A": "pro", "B": "opp"})

    assert row.only == "opp"
    assert row.ratio is None


def test_e9_both_camp_shares_zero_is_omitted_from_camps() -> None:
    """E9: a topic with both camp shares zero is absent from the camp table."""
    rows = camp_rows({1: {"A": 0, "B": 0}}, {"A": 1000, "B": 200}, camps={"A": "pro", "B": "opp"})

    assert rows == ()


def test_e10_split_flag_when_opposition_outlets_straddle_pro_mean() -> None:
    """E10: opp shares 0.040 and 0.002 against S(pro)=0.020 → split=true."""
    counts = {"A": 20, "B1": 40, "B2": 2}
    denominators = {"A": 1000, "B1": 1000, "B2": 1000}
    camps = {"A": "pro", "B1": "opp", "B2": "opp"}
    row = build_camp_row(1, counts, denominators, camps=camps)

    assert row.s_pro == Decimal("0.020")
    assert row.split is True


def test_e11_display_boundaries() -> None:
    """E11: 0 → 0.0 %, 0.00049 → <0.1 %, 0.0005 → 0.1 %, 0.12345 → 12.3 %."""
    assert format_percent(Decimal(0)) == "0.0 %"
    assert format_percent(Decimal("0.00049")) == "<0.1 %"
    assert format_percent(Decimal("0.0005")) == "0.1 %"
    assert format_percent(Decimal("0.12345")) == "12.3 %"


def test_e11_csv_shares_carry_six_decimals() -> None:
    """FR-14: shares in CSV are decimals to 6 places."""
    assert csv_decimal(decimal_share(2, 600)) == "0.003333"
    assert csv_decimal(decimal_share(1, 2)) == "0.500000"


def test_e11b_ka_display_uses_decimal_comma_at_the_same_boundaries() -> None:
    """FR-11/D-067: KA display uses a decimal comma; EN keeps the point."""
    from gtaf.presentation.pilot_report import localise_number

    assert localise_number("ka", format_percent(Decimal(0))) == "0,0 %"
    assert localise_number("ka", format_percent(Decimal("0.00049"))) == "<0,1 %"
    assert localise_number("ka", format_percent(Decimal("0.0005"))) == "0,1 %"
    assert localise_number("ka", format_percent(Decimal("0.12345"))) == "12,3 %"
    assert localise_number("en", format_percent(Decimal("0.12345"))) == "12.3 %"


def test_e11b_ka_report_uses_decimal_commas_and_en_and_csvs_keep_points() -> None:
    """FR-11/D-067: rendered KA HTML uses commas; EN HTML and CSVs keep periods."""
    report = build(ka_review_text=ka_review_json(matching_record()))
    outputs = outputs_of(report)
    en = outputs["report.en.html"]
    ka = outputs["report.ka.html"]

    assert "11.3 %" in en and "18.4 %" in en
    assert "11,3 %" in ka and "18,4 %" in ka and "81,5 %" in ka
    assert "11.3 %" not in ka
    first_data = outputs["tables/agenda.csv"].splitlines()[1].split(",")
    assert first_data[5].count(".") == 1 and first_data[5].replace(".", "").isdigit()


def test_highlighted_lists_positive_and_negative_gaps() -> None:
    """FR-5: top five positive gaps (descending) and top five negative (most negative first)."""
    counts = {
        index: {"A": 10 * index, "B": (200 - 10 * index) if index <= 2 else 0}
        for index in range(1, 8)
    }
    rows = camp_rows(counts, {"A": 1000, "B": 1000}, camps={"A": "pro", "B": "opp"})
    positive, negative = highlighted(rows)

    assert len(positive) == 5
    assert all(row.gap > 0 for row in positive)
    assert [row.gap for row in positive] == sorted((row.gap for row in positive), reverse=True)
    assert len(negative) == 2
    assert all(row.gap < 0 for row in negative)
    assert negative[0].gap <= negative[1].gap


def test_line_endings_are_normalised_before_hashing() -> None:
    """FR-11a: hashes are over UTF-8 with line endings normalised to LF."""
    assert normalise_line_endings("a\r\nb\rc\n") == "a\nb\nc\n"
    assert sha256_normalised("a\r\nb\n") == sha256_normalised("a\nb\n")


# --- FR-11 string table completeness -------------------------------------------------------


def test_e16_a_missing_ka_string_key_is_refused_and_named() -> None:
    """E16: removing one `ka` entry fails the build with exit 2 and the key named."""
    broken = dict(STRING_TABLE_KA)
    missing = "h_limits"
    del broken[missing]

    with pytest.raises(PilotRefusedError, match=missing):
        build(strings_ka=broken)
    assert missing_ka_keys(STRING_TABLE_KA) == ()
    assert missing in missing_ka_keys(broken)


# --- Gate, scope, totals and arithmetic through the use case -------------------------------


def test_e1_normal_build_renders_the_seven_files() -> None:
    """E1: normal pilot run; 2 HTML + 4 CSV + manifest, both languages, self-contained."""
    report = build(ka_review_text=ka_review_json(matching_record()))
    outputs = outputs_of(report)

    assert set(outputs) == {
        "report.en.html",
        "report.ka.html",
        "tables/agenda.csv",
        "tables/camps.csv",
        "tables/daily.csv",
        "tables/coverage.csv",
        "manifest.json",
    }
    assert report.warnings == ("41 %",)
    en = outputs["report.en.html"]
    ka = outputs["report.ka.html"]
    assert '<meta charset="utf-8">' in en and '<meta charset="utf-8">' in ka
    assert "http" not in en and "http" not in ka
    assert "<svg" in en and "<svg" in ka
    assert "Noto Sans Georgian" in en and "Sylfaen" in en and "DejaVu Sans" in en
    assert "abcdef1" in en
    assert "8585f1fb" in en
    assert "Atlas project — Ilia Chavchavadze Center" in en
    assert DRAFT_BANNER in en and DRAFT_BANNER in ka
    assert "Georgian text" not in ka, "the record matches, so no ka-review banner is added"
    # FR-10 values, read from stored values and never hard-coded.
    assert "11.3 %" in en, "outlier share 510/4497"
    assert "18.4 %" in en, "named-topic share 829/4497"
    assert "432 collected, 429 with text" in en
    assert "903" in en and "81.5 %" in en
    assert "2026-11-01" in en and "2026-11-03" in en
    assert "2 of 20" in en
    assert "20 of 122" in en
    # The manifest names its inputs and hashes every output, never itself.
    manifest = json.loads(outputs["manifest.json"])
    assert manifest["run_id"] == RUN
    assert manifest["method_version"] == METHOD_VERSION
    assert manifest["generated_on"] == "2026-12-17"
    assert manifest["git_commit"] == GIT_COMMIT
    assert manifest["boilerplate"]["path"] == "data/boilerplate/abc.json"
    assert manifest["boilerplate"]["sha256"] == "ab" * 32
    assert manifest["cleaning_rule"] == "a5-v3"
    assert sorted(manifest["outputs"]) == [
        "report.en.html",
        "report.ka.html",
        "tables/agenda.csv",
        "tables/camps.csv",
        "tables/coverage.csv",
        "tables/daily.csv",
    ]
    assert "manifest.json" not in manifest["outputs"]
    assert set(manifest["inputs"]) == {"findings.en.md", "findings.ka.md", "ka_review.json"}
    assert manifest["traceability_warnings"] == ["41 %"]


def test_e2_a_run_without_a_pass_verdict_is_refused() -> None:
    """E2: the FAIL run has no PASS verdict → exit 2 with no file written."""
    store = FakePilotStore(run_id=FAIL_RUN)

    with pytest.raises(PilotRefusedError, match="PASS"):
        build(store)


def test_e3_a_named_topic_without_a_review_row_is_refused() -> None:
    """E3: topic 16 missing from the review table → message names topic 16."""
    store = FakePilotStore()
    del store.reviews[16]

    with pytest.raises(PilotRefusedError, match="topic 16"):
        build(store)


def test_e3_newest_review_row_with_null_label_en_is_refused() -> None:
    """E3: the newest row of topic 16 has no label_en → message names topic 16."""
    store = FakePilotStore()
    store.reviews[16] = TopicLabelReview(
        topic_id=16, verdict="renamed", label_ka="თემა 16", label_en=None
    )

    with pytest.raises(PilotRefusedError, match="topic 16"):
        build(store)


def test_e3_newest_review_row_with_empty_label_en_is_refused() -> None:
    """E3: FR-1 says an empty label_en refuses just like a missing one."""
    store = FakePilotStore()
    store.reviews[16] = TopicLabelReview(
        topic_id=16, verdict="renamed", label_ka="თემა 16", label_en="   "
    )

    with pytest.raises(PilotRefusedError, match="topic 16"):
        build(store)


def test_e4_an_unknown_run_is_refused() -> None:
    """E4: --run nosuchrun is unknown → exit 2 and no file written."""
    with pytest.raises(PilotRefusedError, match="nosuchrun"):
        build(run_id="nosuchrun")


def test_e5_missing_findings_without_draft_is_refused() -> None:
    """E5: findings.ka.md missing without --draft → exit 2."""
    with pytest.raises(PilotRefusedError, match=r"findings\.ka\.md"):
        build(findings_ka=None, draft=False)


def test_e6_missing_findings_with_draft_builds_with_both_banners() -> None:
    """E6: same as E5 with --draft → exit 0 and both pages carry the DRAFT banner."""
    report = build(findings_ka=None, draft=True)
    outputs = outputs_of(report)

    assert DRAFT_BANNER in outputs["report.en.html"]
    assert DRAFT_BANNER in outputs["report.ka.html"]
    assert report.findings_en == FINDINGS_EN
    assert report.findings_ka is None


def test_e12_non_tv_rows_stay_out_of_every_figure_and_only_enter_coverage() -> None:
    """E12: a netgazeti assignment is never counted; netgazeti appears in coverage.csv only."""
    report = build(findings_ka=None, draft=True)
    outputs = outputs_of(report)

    assert report.total_n == TOTAL_MODELLED
    assert report.named_n == NAMED_TOTAL
    topic3 = next(row for row in report.agenda_rows if row.topic_id == 3)
    assert topic3.n == sum(NAMED[3].values()), "topic 3's netgazeti row is not counted"
    assert "netgazeti" not in {name for name, _ in report.n_by_outlet}
    assert "netgazeti" in outputs["tables/coverage.csv"]
    for name in ("tables/agenda.csv", "tables/camps.csv", "tables/daily.csv"):
        assert "netgazeti" not in outputs[name]


def test_e14_totals_rows_make_the_agenda_add_up_to_one() -> None:
    """E14: the 20 named shares + other topics + not assigned sum to 1.000 ± 0.001."""
    report = build(findings_ka=None, draft=True)

    assert report.other_n == sum(sum(counts.values()) for counts in OTHER.values())
    assert report.not_assigned_n == TOTAL_OUTLIERS
    total = report.named_n + report.other_n + report.not_assigned_n
    assert total == report.total_n
    shares = [row.pooled_share for row in report.agenda_rows]
    shares += [Decimal(report.other_n) / Decimal(report.total_n)]
    shares += [Decimal(report.not_assigned_n) / Decimal(report.total_n)]
    assert abs(sum(shares) - Decimal(1)) <= Decimal("0.001")
    outputs = outputs_of(report)
    assert "other topics (102)" in outputs["report.en.html"]
    assert "not assigned to any topic" in outputs["report.en.html"]


def test_e15_two_builds_from_the_same_inputs_are_byte_identical() -> None:
    """E15: determinism — identical sha256 for every output file across two runs."""
    record = ka_review_json(matching_record())
    first = outputs_of(build(ka_review_text=record))
    second = outputs_of(build(ka_review_text=record))

    assert first == second
    for name in first:
        digest = hashlib.sha256(first[name].encode("utf-8")).hexdigest()
        other = hashlib.sha256(second[name].encode("utf-8")).hexdigest()
        assert digest == other


def test_e17_findings_number_absent_from_tables_is_warned_and_recorded() -> None:
    """E17: '41 %' appears in no table → warning on the report and in the manifest."""
    report = build(findings_ka=None, draft=True)
    outputs = outputs_of(report)

    assert "41 %" in report.warnings
    assert json.loads(outputs["manifest.json"])["traceability_warnings"] == list(report.warnings)


def test_e17_findings_numbers_present_in_tables_are_not_warned() -> None:
    """E17 negative case: numbers the tables hold produce no warning."""
    findings = "Modelled over the six outlets: 4497 publications; share 11.3 %.\n"
    report = build(findings_en=findings, findings_ka=None, draft=True)

    assert report.warnings == ()


def test_e17_decimal_comma_is_the_same_number_as_a_decimal_point() -> None:
    """E17: KA '11,3 %' matches the table's 11.3 % and is not warned."""
    findings_ka = "მოდელში: 11,3 %.\n"
    report = build(findings_en=None, findings_ka=findings_ka, draft=True)

    assert extract_numbers(findings_ka) == ("11,3 %",)
    assert parse_number("3,8 %") == parse_number("3.8 %") == (Decimal("3.8"), True)
    assert parse_number("4,497") == (Decimal(4497), False)
    assert report.warnings == ()


def test_e17_decimal_comma_absent_from_tables_still_warns_the_written_token() -> None:
    """E17: a decimal-comma number absent from the tables is still warned verbatim."""
    report = build(findings_en=None, findings_ka="წილი 99,9 %.\n", draft=True)

    assert report.warnings == ("99,9 %",)


FORBIDDEN = ("disinformation", "propaganda", "campaign", "lie")


def test_e18_generated_text_avoids_the_forbidden_words() -> None:
    """E18: no §2 forbidden word outside the findings section, in either language."""
    report = build(
        findings_en="Findings text without any listed word.\n",
        findings_ka="ტექსტი.\n",
        draft=True,
    )
    outputs = outputs_of(report)
    for lang in ("en", "ka"):
        page = outputs[f"report.{lang}.html"]
        before = page.split('<section class="findings">')[0]
        after = page.split("</section>")[-1]
        lowered = (before + after).lower()
        for word in FORBIDDEN:
            assert f" {word}" not in lowered and f">{word}" not in lowered, word


def test_fr17_camp_names_are_classified_wording_on_first_use_in_each_language() -> None:
    """FR-17: 'outlets the project classifies as …' on first use in each language."""
    outputs = outputs_of(build(findings_ka=None, draft=True))

    assert "outlets the project classifies as pro-government" in outputs["report.en.html"]
    assert "outlets the project classifies as opposition-leaning" in outputs["report.en.html"]
    assert STRING_TABLE["camp.pro.full"]["ka"] in outputs["report.ka.html"]
    assert STRING_TABLE["camp.opp.full"]["ka"] in outputs["report.ka.html"]


# --- FR-11a Georgian review record (E19-E21c) ----------------------------------------------


def test_e19_matching_ka_review_record_allows_the_build() -> None:
    """E19: ka_review.json matches strings, labels and findings → builds."""
    report = build(ka_review_text=ka_review_json(matching_record()), draft=False)

    assert report.ka_banner is None
    assert report.draft is False


def test_e20_changed_ka_string_without_draft_is_refused_naming_the_key() -> None:
    """E20: one ka string edited after the record → exit 2 naming the string key."""
    record = ka_review_json(matching_record())
    changed = dict(STRING_TABLE_KA)
    changed["h_agenda"] = changed["h_agenda"] + "!"

    with pytest.raises(PilotRefusedError, match="h_agenda"):
        build(ka_review_text=record, strings_ka=changed, draft=False)


def test_e20b_changed_findings_ka_without_draft_names_findings_ka_md() -> None:
    """E20b: findings.ka.md edited after the record → exit 2 naming findings.ka.md."""
    record = ka_review_json(matching_record())

    with pytest.raises(PilotRefusedError, match=r"findings\.ka\.md"):
        build(ka_review_text=record, findings_ka=FINDINGS_KA + "ცვლილება\n", draft=False)


def test_e20c_new_review_row_changes_label_ka_and_refuses_naming_topic_3() -> None:
    """E20c: a new review row changes topic 3's label_ka → exit 2 naming topic 3."""
    store = FakePilotStore()
    record = ka_review_json(matching_record(store))
    store.reviews[3] = TopicLabelReview(
        topic_id=3, verdict="renamed", label_ka="ახალი სახელი", label_en="Topic 3 label"
    )

    with pytest.raises(PilotRefusedError, match="topic 3"):
        build(store, ka_review_text=record, draft=False)


def test_e20d_crlf_conversion_of_findings_ka_only_still_matches() -> None:
    """E20d: findings.ka.md converted LF→CRLF only → still matches (normalised line endings)."""
    record = ka_review_json(matching_record())
    crlf = FINDINGS_KA.replace("\n", "\r\n")

    report = build(ka_review_text=record, findings_ka=crlf, draft=False)

    assert report.ka_banner is None


def test_e21_missing_record_with_draft_banners_only_the_ka_report() -> None:
    """E21: ka_review.json missing with --draft → ka banner 'not yet reviewed', en none."""
    report = build(ka_review_text=None, draft=True)
    outputs = outputs_of(report)

    assert report.ka_banner == "not_reviewed"
    assert "Georgian text not yet reviewed" in outputs["report.ka.html"]
    assert "Georgian text not yet reviewed" not in outputs["report.en.html"]


def test_e21b_missing_record_without_draft_is_refused() -> None:
    """E21b: ka_review.json missing without --draft → exit 2."""
    with pytest.raises(PilotRefusedError, match=r"ka_review\.json"):
        build(ka_review_text=None, draft=False)


def test_e21c_changed_string_with_draft_banners_the_ka_report() -> None:
    """E21c: one string changed after the record, with --draft → 'changed since review'."""
    record = ka_review_json(matching_record())
    changed = dict(STRING_TABLE_KA)
    changed["h_agenda"] = changed["h_agenda"] + "!"
    report = build(ka_review_text=record, strings_ka=changed, draft=True)
    outputs = outputs_of(report)

    assert report.ka_banner == "changed"
    assert "Georgian text changed since review" in outputs["report.ka.html"]


# --- FR-2a integrity check (E22) ------------------------------------------------------------


def test_e22_assignment_count_differing_by_one_is_refused_naming_the_topic() -> None:
    """E22: a topic's assignments differ from web_topics.n_publications by 1 → exit 2."""
    store = FakePilotStore()
    store.stored_counts[5] = store.stored_counts[5] + 1

    with pytest.raises(PilotRefusedError, match="topic 5"):
        build(store)


def test_e22_total_not_matching_the_runs_assigned_total_is_refused() -> None:
    """E22 second check: assignments total must equal n_modelled - n_outliers."""
    store = FakePilotStore()
    store.n_outliers = TOTAL_OUTLIERS + 1

    with pytest.raises(PilotRefusedError, match="total"):
        build(store)


# --- FR-7 representative headlines (E24) ----------------------------------------------------


def test_e24_representatives_never_include_a_non_tv_publication() -> None:
    """E24: a Netgazeti publication nearest the topic's centre is never shown."""
    report = build(findings_ka=None, draft=True)
    examples = [example for example in report.examples if example.topic_id == 3]

    assert len(examples) == 2
    assert all(example.source_id in SOURCE_CAMP for example in examples)
    assert all("ნეტგაზეთის" not in example.title for example in examples)
    assert len(report.examples) == 2 * len(NAMED_TOPIC_IDS)


def test_e24_every_example_stays_georgian_in_both_reports() -> None:
    """FR-7: headlines stay in Georgian, marked as original text, never translated."""
    outputs = outputs_of(build(findings_ka=None, draft=True))

    for lang in ("en", "ka"):
        page = outputs[f"report.{lang}.html"]
        assert "სათაური 3 ა" in page
        assert "ნეტგაზეთის უახლოესი სტატია" not in page


# --- Helper command record (E23) ------------------------------------------------------------


def test_e23_helper_refuses_a_missing_ka_key_and_records_nothing() -> None:
    """E23: report-pilot-ka-review with one ka key missing → refused, naming the key."""
    broken = dict(STRING_TABLE_KA)
    del broken["title"]

    with pytest.raises(PilotRefusedError, match="title"):
        build_ka_review_record(
            strings_ka=broken,
            labels_ka={topic_id: f"თემა {topic_id}" for topic_id in NAMED_TOPIC_IDS},
            findings_ka=FINDINGS_KA,
            reviewed_on=GENERATED_ON,
        )


def test_e23_helper_refuses_missing_findings_ka() -> None:
    """E23: findings.ka.md missing → refused, naming the file."""
    with pytest.raises(PilotRefusedError, match=r"findings\.ka\.md"):
        build_ka_review_record(
            strings_ka=dict(STRING_TABLE_KA),
            labels_ka={topic_id: f"თემა {topic_id}" for topic_id in NAMED_TOPIC_IDS},
            findings_ka=None,
            reviewed_on=GENERATED_ON,
        )


def test_e23_helper_refuses_a_named_topic_without_a_review_row() -> None:
    """E23: one of the 20 labels has no review row → refused, naming the topic."""
    labels = {topic_id: f"თემა {topic_id}" for topic_id in NAMED_TOPIC_IDS}
    del labels[16]

    with pytest.raises(PilotRefusedError, match="topic 16"):
        build_ka_review_record(
            strings_ka=dict(STRING_TABLE_KA),
            labels_ka=labels,
            findings_ka=FINDINGS_KA,
            reviewed_on=GENERATED_ON,
        )


def test_e23_helper_record_has_the_shape_fr11a_states() -> None:
    """FR-11a: strings, labels_ka, findings_ka_sha256, reviewed_on and the exact skill names."""
    record = matching_record()

    assert set(record) == {"strings", "labels_ka", "findings_ka_sha256", "reviewed_on", "skills"}
    assert record["skills"] == [
        "georgian-text-generation-skill",
        "georgian-postedit",
        "georgian-grammar",
    ]
    assert record["reviewed_on"] == "2026-12-17"
    assert len(record["strings"]) == len(STRING_TABLE)  # type: ignore[arg-type]
    assert len(record["labels_ka"]) == 20  # type: ignore[arg-type]
    assert record["findings_ka_sha256"] == sha256_normalised(FINDINGS_KA)


def test_ka_review_json_round_trips_through_the_build() -> None:
    """The helper's output text is exactly what the build's verifier reads."""
    record = matching_record()
    text = ka_review_json(record)

    assert json.loads(text) == record
    report = build(ka_review_text=text, draft=False)
    assert report.ka_banner is None


def test_pilot_outlets_are_the_six_tv_channels_in_spec_order() -> None:
    """§3: the six outlets in figures, four pro-government and two opposition-leaning."""
    assert PILOT_OUTLETS == ("imedi", "rustavi2", "postv", "gpb", "tvpirveli", "formula")
    assert SOURCE_CAMP["formula"] == "opp"
    assert len(NAMED_TOPIC_IDS) == 20
    assert (WINDOW_END - WINDOW_START).days == 29


# --- CLI wiring: exit codes, files, stderr warnings -----------------------------------------


def _patch_cli(monkeypatch, store: FakePilotStore):
    """Point the CLI at the fake store and a fixed git commit."""
    import gtaf.cli as cli

    monkeypatch.setattr(cli, "DuckDBRepository", lambda conn: store)
    monkeypatch.setattr(cli, "_git_commit", lambda: GIT_COMMIT)
    return cli


def _seed_out(out: Path) -> None:
    """Put the two findings files in an output folder, as a draft run expects."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "findings.en.md").write_text(FINDINGS_EN, encoding="utf-8")
    (out / "findings.ka.md").write_text(FINDINGS_KA, encoding="utf-8")


def test_cli_report_pilot_draft_writes_the_report_and_warns_on_stderr(
    initialized_db: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """E1/E6 through the CLI: --draft exits 0, writes the files, warns about '41 %'."""
    cli = _patch_cli(monkeypatch, FakePilotStore())
    out = tmp_path / "pilot"
    out.mkdir()
    (out / "findings.en.md").write_text(FINDINGS_EN, encoding="utf-8")

    code = cli.main(
        [
            "report-pilot",
            "--db",
            str(initialized_db),
            "--run",
            RUN,
            "--out",
            str(out),
            "--generated-on",
            "2026-12-17",
            "--draft",
            "--log-dir",
            str(tmp_path / "logs"),
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    for name in (
        "report.en.html",
        "report.ka.html",
        "tables/agenda.csv",
        "tables/camps.csv",
        "tables/daily.csv",
        "tables/coverage.csv",
        "manifest.json",
    ):
        assert (out / name).exists(), name
    assert "41 %" in captured.err
    assert not (out / "ka_review.json").exists(), "a draft run never records the review"


def test_cli_report_pilot_refusal_exits_two_and_writes_nothing(
    initialized_db: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """E2/FR-19: gate refusal → exit 2, message on stderr, no output file created."""
    cli = _patch_cli(monkeypatch, FakePilotStore(run_id=FAIL_RUN))
    out = tmp_path / "pilot"
    _seed_out(out)

    code = cli.main(
        [
            "report-pilot",
            "--db",
            str(initialized_db),
            "--run",
            FAIL_RUN,
            "--out",
            str(out),
            "--generated-on",
            "2026-12-17",
            "--draft",
            "--log-dir",
            str(tmp_path / "logs"),
        ]
    )

    assert code == 2
    assert "PASS" in capsys.readouterr().err
    assert sorted(path.name for path in out.iterdir()) == ["findings.en.md", "findings.ka.md"]


def test_cli_ka_review_helper_writes_the_record_and_prints_hashes(
    initialized_db: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """E23 helper: writes ka_review.json and prints every hash it records."""
    cli = _patch_cli(monkeypatch, FakePilotStore())
    out = tmp_path / "pilot"
    out.mkdir()
    (out / "findings.ka.md").write_text(FINDINGS_KA, encoding="utf-8")

    code = cli.main(
        [
            "report-pilot-ka-review",
            "--db",
            str(initialized_db),
            "--run",
            RUN,
            "--out",
            str(out),
            "--reviewed-on",
            "2026-12-17",
            "--log-dir",
            str(tmp_path / "logs"),
        ]
    )
    printed = capsys.readouterr().out
    record = json.loads((out / "ka_review.json").read_text(encoding="utf-8"))

    assert code == 0
    assert record["findings_ka_sha256"] == sha256_normalised(FINDINGS_KA)
    assert record["findings_ka_sha256"] in printed
    assert len(record["strings"]) == len(STRING_TABLE)
    assert printed.count("sha256") >= len(STRING_TABLE)


def test_cli_ka_review_helper_refuses_missing_findings_and_records_nothing(
    initialized_db: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """E23: missing findings.ka.md → exit 2 and ka_review.json not written."""
    cli = _patch_cli(monkeypatch, FakePilotStore())
    out = tmp_path / "pilot"
    out.mkdir()

    code = cli.main(
        [
            "report-pilot-ka-review",
            "--db",
            str(initialized_db),
            "--run",
            RUN,
            "--out",
            str(out),
            "--reviewed-on",
            "2026-12-17",
            "--log-dir",
            str(tmp_path / "logs"),
        ]
    )

    assert code == 2
    assert "findings.ka.md" in capsys.readouterr().err
    assert not (out / "ka_review.json").exists()


def test_cli_ka_review_helper_refuses_a_missing_ka_key(
    initialized_db: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """E23: one ka key missing → exit 2 naming the key, ka_review.json not written."""
    cli = _patch_cli(monkeypatch, FakePilotStore())
    broken = dict(STRING_TABLE_KA)
    del broken["title"]
    monkeypatch.setattr(cli, "PILOT_STRINGS_KA", broken)
    out = tmp_path / "pilot"
    out.mkdir()
    (out / "findings.ka.md").write_text(FINDINGS_KA, encoding="utf-8")

    code = cli.main(
        [
            "report-pilot-ka-review",
            "--db",
            str(initialized_db),
            "--run",
            RUN,
            "--out",
            str(out),
            "--reviewed-on",
            "2026-12-17",
            "--log-dir",
            str(tmp_path / "logs"),
        ]
    )

    assert code == 2
    assert "title" in capsys.readouterr().err
    assert not (out / "ka_review.json").exists()


def test_cli_report_pilot_without_draft_and_without_record_exits_two(
    initialized_db: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """E21b through the CLI: no record, no --draft → exit 2."""
    cli = _patch_cli(monkeypatch, FakePilotStore())
    out = tmp_path / "pilot"
    _seed_out(out)

    code = cli.main(
        [
            "report-pilot",
            "--db",
            str(initialized_db),
            "--run",
            RUN,
            "--out",
            str(out),
            "--generated-on",
            "2026-12-17",
            "--log-dir",
            str(tmp_path / "logs"),
        ]
    )

    assert code == 2
    assert "ka_review.json" in capsys.readouterr().err
    assert not (out / "report.en.html").exists()


# --- Repository reads the report adds (E13 archive exclusion included) ---------------------


def _seed_repository(conn) -> None:  # type: ignore[no-untyped-def]
    """Insert one tiny stored run with an active, an archive and a gone publication."""
    conn.execute(
        "INSERT INTO runs (run_id, stage, status, started_at, finished_at, n_items, params_json)"
        " VALUES (?, 'web_topics', 'ok', TIMESTAMP '2026-12-12 14:00:00',"
        " TIMESTAMP '2026-12-12 15:00:00', 0, ?)",
        [
            RUN,
            json.dumps(
                {
                    "text_cleaning": "a5-v3",
                    "boilerplate_file": "data/boilerplate/x.json",
                    "boilerplate_sha256": "cc" * 32,
                }
            ),
        ],
    )
    conn.execute(
        "INSERT INTO web_topic_metrics VALUES"
        " (?, '2026-11-01', '2026-11-30', 3, 3, 3, 0, 0.0, 1.0, 0.0, 3, 0.0, TRUE, 1, NULL, NULL)",
        [RUN],
    )
    conn.execute(
        "INSERT INTO web_topics (run_id, topic_id, label_ka, label_en, keywords, n_publications,"
        " method_version) VALUES (?, 3, 'პროპოზიცია', 'proposal en', [], 2, ?)",
        [RUN, METHOD_VERSION],
    )
    conn.execute(
        "INSERT INTO web_topics (run_id, topic_id, label_ka, label_en, keywords, n_publications,"
        " method_version) VALUES (?, 4, 'მეორე', 'second', [], 0, ?)",
        [RUN, METHOD_VERSION],
    )
    conn.execute(
        "INSERT INTO web_topic_outlet_metrics VALUES (?, 'imedi', 3, 3, 3, 0, 0.0)",
        [RUN],
    )
    rows = [
        ("p-active", "imedi", "active", "native", 3),
        ("p-archive", "imedi", "active", "archive", 3),
        ("p-gone", "imedi", "gone", "native", 3),
        ("p-ng", "netgazeti", "active", "native", 4),
    ]
    for publication_id, source_id, status, source, topic_id in rows:
        conn.execute(
            "INSERT INTO publications (publication_id, source_id, url, title, published_at,"
            " fetched_at, status, discovery_source)"
            " VALUES (?, ?, ?, ?, TIMESTAMP '2026-11-10 10:00:00',"
            " TIMESTAMP '2026-12-12 14:30:00', ?, ?)",
            [
                publication_id,
                source_id,
                f"https://x/{publication_id}",
                f"t {publication_id}",
                status,
                source,
            ],
        )
        conn.execute(
            "INSERT INTO publication_topics VALUES (?, ?, ?, ?, TIMESTAMP '2026-12-12 14:30:00')",
            [publication_id, topic_id, "topic", METHOD_VERSION],
        )
    conn.execute(
        "INSERT INTO web_topic_label_reviews VALUES"
        " (?, 3, '2026-12-13', 'george', 'renamed', 'ძველი', 'old en', 'doc')",
        [RUN],
    )
    conn.execute(
        "INSERT INTO web_topic_label_reviews VALUES"
        " (?, 3, '2026-12-20', 'george', 'renamed', 'ახალი', 'new en', 'doc')",
        [RUN],
    )


def test_repository_pilot_reads_exclude_archive_and_gone_rows(
    initialized_db: Path,
) -> None:
    """E13/FR-3: archive rows are excluded from daily counts, documents and first dates."""
    from gtaf.infrastructure.db import connect
    from gtaf.infrastructure.repository import DuckDBRepository

    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed_repository(conn)
        stored = repo.web_topic_stored_counts(RUN)
        outlets = repo.web_topic_outlet_counts(RUN)
        reviews = repo.web_topic_label_reviews_latest(RUN)
        params = repo.run_params(RUN)
        daily = repo.pilot_topic_daily_counts(RUN)
        documents = repo.pilot_topic_documents(RUN)
        first = repo.pilot_first_publication_dates(RUN)
    finally:
        conn.close()

    assert stored == {3: 2, 4: 0}
    assert [(o.source_id, o.n_modelled) for o in outlets] == [("imedi", 3)]
    assert set(reviews) == {3}
    assert reviews[3].label_ka == "ახალი" and reviews[3].label_en == "new en"
    assert params["text_cleaning"] == "a5-v3"
    assert daily == (
        (3, date(2026, 11, 10), "imedi", 1),
        (4, date(2026, 11, 10), "netgazeti", 1),
    )
    assert [doc.publication_id for doc in documents[3]] == ["p-active"]
    assert first == {"imedi": date(2026, 11, 10), "netgazeti": date(2026, 11, 10)}
