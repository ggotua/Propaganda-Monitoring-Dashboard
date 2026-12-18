"""Extractor and date tests for SPEC-023 (FR-4, FR-7, FR-14).

Every test is named from the requirement it covers. All of them are offline: the pages are inline strings or
saved fixtures, because the rule being tested — "does this paragraph belong to the article or to the related
block below it" — must be decided by a test rather than by a nightly run over 10,000 pages.
"""

from __future__ import annotations

from datetime import datetime

from gtaf.application.ingest_web import compute_yield, is_low_yield
from gtaf.domain.web import (
    extract_body,
    extract_excerpt,
    parse_article_date,
)

# A Rustavi 2 article as measured on 2026-12-05: the body sits in `<div class="txt" id="nw_txt">`, the lead
# sentence contains "ასევე" mid-sentence, and a related block follows the article.
RUSTAVI2_PAGE = (
    '<html><body><div class="nav">'
    "<p>სიახლეები პოლიტიკა საზოგადოება კრიმინალი მსოფლიო სპორტი ეკონომიკა კულტურა, ტექნოლოგიები</p>"
    "</div>"
    '<div class="txt" id="nw_txt">'
    "<p>პრემიერ-მინისტრმა დღეს განაცხადა, რომ მთავრობა აგრძელებს კურსს და ასევე გეგმავს ახალი "
    "სოციალური პროგრამის დაწყებას, რომელიც ოჯახებს დაეხმარება.</p>"
    "<p>ოპოზიცია აცხადებს, რომ ეს განცხადება წინასაარჩევნო კამპანიის ნაწილია და ბიუჯეტი "
    "ვერ უზრუნველყოფს ასეთ ხარჯს.</p>"
    "</div>"
    '<div class="page__similar"><h3>მსგავსი სიახლე</h3>'
    "<p>სხვა სტატიის ტექსტი, რომელიც არ უნდა მოხვდეს ამ სტატიის სრულ ტექსტში, რადგან ის "
    "სხვა პუბლიკაციას ეკუთვნის და სხვა თემას ეხება.</p>"
    "</div></body></html>"
)

TVPIRVELI_PAGE = (
    '<html><head><script type="application/ld+json">'
    '{"@type": "NewsArticle", "datePublished": "2026-09-26T20:55"}'
    "</script></head><body>"
    '<div class="news__date-text">26.09.26 20:55</div>'
    "<p>პარლამენტმა დღეს მიიღო კანონპროექტი, რომელიც ცვლის საარჩევნო სისტემას და ძალაში "
    "შედის 2027 წლის იანვრიდან, განაცხადა დეპუტატმა სხდომაზე.</p>"
    "</body></html>"
)


def test_fr4_iso_without_seconds_parsed() -> None:
    """E9: TV Pirveli's JSON-LD has no seconds, and it is Tbilisi local time (D-012)."""
    parsed = parse_article_date(TVPIRVELI_PAGE)

    # 20:55 local minus the fixed UTC+4 offset is 16:55 UTC; minute precision, no invented seconds.
    assert parsed == datetime(2026, 9, 26, 16, 55)


def test_fr4_visible_dd_mm_yy_byline() -> None:
    """E10: with no machine-readable date, the visible ``26.09.26 20:55`` byline is the source."""
    page = (
        "<html><body>"
        '<div class="news__date-text">26.09.26 20:55</div>'
        "<p>ტექსტი, რომელიც საკმარისად გრძელია იმისთვის, რომ ამონაწერის წესები მას "
        "სრულ ტექსტად აღიარებდეს და არა ნავიგაციად.</p>"
        "</body></html>"
    )

    assert parse_article_date(page) == datetime(2026, 9, 26, 16, 55)


def test_fr4_page_without_a_date_stays_undated() -> None:
    """FR-4: a page with no date source yields None — it is never guessed from the id or the listing."""
    page = "<html><body><p>ტექსტი, რომელსაც თარიღი არ აქვს.</p></body></html>"

    assert parse_article_date(page) is None


def test_fr7_lead_containing_aseve_keeps_text() -> None:
    """E15: Rustavi 2's lead sentence contains "ასევე"; the old rule emptied the excerpt before keeping it."""
    body = extract_body(RUSTAVI2_PAGE)
    excerpt = extract_excerpt(RUSTAVI2_PAGE)

    # Measured 2026-12-05: /ka/news/373643 carried prose but extracted nothing, because "ასევე" inside the
    # lead sentence read as "another story starts here" and broke *before* any paragraph was kept.
    assert "პრემიერ-მინისტრმა დღეს განაცხადა" in body
    assert "პრემიერ-მინისტრმა დღეს განაცხადა" in excerpt


def test_fr7_rustavi2_body_container() -> None:
    """E16: extraction starts at `<div class="txt" id="nw_txt">`, not at the top of the page."""
    body = extract_body(RUSTAVI2_PAGE)

    assert "ოპოზიცია აცხადებს" in body
    # The navigation paragraph sits above the article container and is never part of the article.
    assert "სიახლეები" not in body


def test_fr7_related_block_still_ends_the_body() -> None:
    """The teaser break is narrowed, not removed: a related block after the lead still ends the article."""
    body = extract_body(RUSTAVI2_PAGE)

    assert "სხვა სტატიის ტექსტი" not in body
    assert "მსგავსი" not in body


def test_fr7_lead_paragraph_survives_a_trailing_label() -> None:
    """The break applies only after the lead paragraphs, so a one-paragraph article keeps its text."""
    page = (
        "<p>მინისტრმა განაცხადა, რომ რეფორმა გაგრძელდება და ასევე დაიწყება ახალი პროგრამა, "
        "რომელიც ოჯახებს დაეხმარება.</p>"
        "<p>ასევე</p>"
        "<p>სხვა სტატიის ტექსტი, რომელიც არ უნდა მოხვდეს ამ სტატიის სრულ ტექსტში, რადგან ის "
        "სხვა პუბლიკაციას ეკუთვნის და სხვა თემას ეხება.</p>"
    )

    body = extract_body(page)

    assert "მინისტრმა განაცხადა" in body
    assert "სხვა სტატიის ტექსტი" not in body


def test_fr7_low_yield_flagged() -> None:
    """E17: D-046's measured 16 of 43 is 37.2 %, below the 40 % threshold."""
    measured = compute_yield(43, 16)

    assert measured is not None
    assert round(measured, 1) == 37.2
    assert is_low_yield(measured) is True
    assert is_low_yield(compute_yield(25, 25)) is False


def test_fr7_yield_of_nothing_is_not_low_yield() -> None:
    """FR-7: a walk that discovered nothing has no measurement, which is not the same as a low one."""
    assert compute_yield(0, 0) is None
    assert is_low_yield(None) is False
