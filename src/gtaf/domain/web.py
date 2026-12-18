"""Web publication parsing (SPEC-018).

Pure functions: raw bytes in, feed items out. No network here, so every parser is testable against a saved
fixture and a site redesign breaks a test rather than a nightly run.

Three discovery mechanisms are supported because the sources differ: RSS where a feed exists, a listing page
where it does not, and a sitemap where the listing is JavaScript-driven.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urljoin

# Georgia is UTC+4 year-round (D-012); a listing timestamp is read as local and converted to UTC.
TBILISI = timedelta(hours=4)


class WebFetchError(RuntimeError):
    """Base for web-fetch failures, so the application can distinguish outcomes without importing an adapter.

    Attributes:
        status: HTTP status code the failure carried, or None when there was no HTTP response at all (a timeout,
            a transport failure) or the code did not matter to the caller.
        retry_after: Seconds the origin asked us to wait before retrying, from a ``Retry-After`` header, or None
            when the response named none. Only a rate block carries one.
    """

    def __init__(
        self, message: str, *, status: int | None = None, retry_after: int | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class HttpBlockedError(WebFetchError):
    """HTTP 403 — a permission block, not a transient failure (SPEC-020 FR-10)."""


class RateLimitError(HttpBlockedError):
    """HTTP 429/503 — the origin asked us to slow down (a rate block, not a permission one).

    A subclass of :class:`HttpBlockedError` so every walk that already stops on a permission block stops on a
    rate block the same way, while a caller that must tell the two apart — the SPEC-023 backfill circuit breaker
    (D-052) — can. Distinct from a 403 because a 429/503 is politeness, not permission: the outlet will answer
    again once it has rested, so the correct response is a cooldown, never a retry against the wall.
    """


# HTTP statuses that mean "slow down" rather than "forbidden" (SPEC-020 FR-10, D-052).
RATE_LIMIT_HTTP = frozenset({429, 503})


class SiteDownError(WebFetchError):
    """The host could not be reached at the transport level (SPEC-020 FR-10)."""


class RequestTimeoutError(WebFetchError):
    """A request exceeded its timeout (SPEC-020 FR-10)."""


KA_MONTHS = {
    "იანვარი": 1,
    "თებერვალი": 2,
    "მარტი": 3,
    "აპრილი": 4,
    "მაისი": 5,
    "ივნისი": 6,
    "ივლისი": 7,
    "აგვისტო": 8,
    "სექტემბერი": 9,
    "ოქტომბერი": 10,
    "ნოემბერი": 11,
    "დეკემბერი": 12,
}

# Abbreviated Georgian month names, as used in a visible byline such as Formula's ``02 დეკ 2026 20:00``.
KA_MONTHS_ABBR = {
    "იან": 1,
    "თებ": 2,
    "მარ": 3,
    "აპრ": 4,
    "მაი": 5,
    "ივნ": 6,
    "ივლ": 7,
    "აგვ": 8,
    "სექ": 9,
    "ოქტ": 10,
    "ნოე": 11,
    "დეკ": 12,
}


@dataclass(frozen=True, slots=True)
class WebSource:
    """A configured web source.

    Attributes:
        source_id: Stable key.
        name_en: Display name.
        leaning: ``pro-government``, ``opposition`` or ``independent`` — an editorial judgement stored as data.
        base_url: Origin.
        access_mode: ``full``, ``headline`` or ``archive``; controls whether article pages are requested.
        kind: Discovery mechanism: ``rss``, ``listing`` or ``sitemap``.
        listing_url: Page or feed used for discovery.
        active: Whether the source takes part in a run.
        leaning_note: Who assigned the leaning and on what basis.
    """

    source_id: str
    name_en: str
    leaning: str
    base_url: str
    access_mode: str
    kind: str
    listing_url: str
    active: bool = True
    leaning_note: str | None = None
    sitemap_url: str | None = None
    leaning_assigned: bool = True
    link_pattern: str = r"/ka/siaxleebi/|/ge/"
    feasibility_verdict: str | None = None
    robots_hash: str | None = None
    coverage_from: date | None = None
    yield_pct: float | None = None


@dataclass(frozen=True, slots=True)
class RawItem:
    """One discovered publication before storage.

    Attributes:
        url: Absolute article URL.
        title: Headline.
        published_at: UTC timestamp when the listing provided one.
        programme: Programme label when the site exposes it.
    """

    url: str
    title: str
    published_at: datetime | None = None
    programme: str | None = None


def clean_text(value: str) -> str:
    """Collapse whitespace and decode entities in a scraped string.

    Args:
        value: Raw text, possibly with markup entities.

    Returns:
        Single-spaced, decoded text.
    """
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split())


def parse_iso(value: str) -> datetime | None:
    """Parse an RSS timestamp into a naive UTC datetime.

    Args:
        value: An RFC-822 or ISO-8601 timestamp.

    Returns:
        Naive UTC datetime, or None when unparseable.
    """
    cleaned = value.strip()
    for pattern in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            parsed = datetime.strptime(cleaned, pattern)
        except ValueError:
            continue
        if parsed.tzinfo is not None:
            return parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed
    return None


def parse_ka_date(value: str) -> datetime | None:
    """Parse a Georgian listing date such as ``17 ოქტომბერი 2026, 11:28``.

    Args:
        value: Text containing a date.

    Returns:
        Naive UTC datetime, or None.
    """
    match = re.search(r"(\d{1,2})\s+(\S+)\s+(\d{4})[^\d]*(\d{1,2}):(\d{2})", value)
    if not match:
        return None
    day, month_name, year, hour, minute = match.groups()
    month = KA_MONTHS.get(month_name)
    if month is None:
        return None
    try:
        local = datetime(int(year), month, int(day), int(hour), int(minute))
    except ValueError:
        return None
    return local - TBILISI


def parse_ka_abbrev_date(value: str) -> datetime | None:
    """Parse a Georgian abbreviated byline date such as ``02 დეკ 2026 20:00`` (Formula, SPEC-020 FR-9).

    Args:
        value: Text containing the date.

    Returns:
        Naive UTC datetime, or None.

    Notes:
        Formula's article page carries no meta tag; its only date is a visible byline with an abbreviated
        month and a clock time. The listing's "similar articles" write the same date with a comma
        (``02 დეკ, 2026``), which the ``\\s+`` between month and year deliberately does not match, so a
        whole-page fallback does not read a neighbour's date.
    """
    match = re.search(
        r"(\d{1,2})\s+(იან|თებ|მარ|აპრ|მაი|ივნ|ივლ|აგვ|სექ|ოქტ|ნოე|დეკ)\s+(\d{4})"
        r"(?:[^\d]*(\d{1,2}):(\d{2}))?",
        value,
    )
    if not match:
        return None
    day, month_abbr, year, hour, minute = match.groups()
    month = KA_MONTHS_ABBR.get(month_abbr)
    if month is None:
        return None
    try:
        local = datetime(int(year), month, int(day), int(hour or 0), int(minute or 0))
    except ValueError:
        return None
    return local - TBILISI


def parse_rss(xml: str) -> tuple[RawItem, ...]:
    """Extract items from an RSS 2.0 feed.

    Args:
        xml: Feed body.

    Returns:
        Items in feed order.

    Notes:
        Regex rather than a DOM: feeds are flat, and a strict parser would throw away an entire source on one
        malformed entity.
    """
    items: list[RawItem] = []
    for block in re.findall(r"<item>(.*?)</item>", xml, re.DOTALL):
        link = re.search(r"<link>(.*?)</link>", block, re.DOTALL)
        title = re.search(r"<title>(.*?)</title>", block, re.DOTALL)
        if not link or not title:
            continue
        date = re.search(r"<pubDate>(.*?)</pubDate>", block, re.DOTALL)
        items.append(
            RawItem(
                url=clean_text(link.group(1)),
                title=clean_text(title.group(1)),
                published_at=parse_iso(date.group(1)) if date else None,
            )
        )
    return tuple(items)


def parse_sitemap(xml: str, *, base_url: str, pattern: str) -> tuple[str, ...]:
    """Return sitemap URLs matching a path pattern.

    Args:
        xml: Sitemap body.
        base_url: Origin used to join relative locations.
        pattern: Regular expression the path must match.

    Returns:
        Absolute URLs, in sitemap order.

    Notes:
        The sitemap is the discovery path for TV Pirveli, whose listing is JavaScript-driven: without it the
        pipeline would scrape an empty shell and report zero articles every night.
    """
    urls: list[str] = []
    for loc in re.findall(r"<loc>(.*?)</loc>", xml):
        candidate = urljoin(base_url, clean_text(loc))
        if re.search(pattern, candidate):
            urls.append(candidate)
    return tuple(urls)


def parse_listing(
    html_body: str, *, base_url: str, link_pattern: str, title_tag: str = "h3"
) -> tuple[RawItem, ...]:
    """Extract headline cards from a listing page.

    Args:
        html_body: Page body.
        base_url: Origin for relative links.
        link_pattern: Regular expression the href must match.
        title_tag: Preferred tag for the headline; any ``h1`` to ``h4`` is accepted as a fallback, then the
            anchor's own text.

    Returns:
        Items, de-duplicated by URL and in page order.
    """
    items: list[RawItem] = []
    seen: set[str] = set()
    # The caller's pattern is wrapped in a non-capturing group: it may contain an alternation, and without
    # the group the `|` splits the whole href expression instead of the pattern (measured 2026-11-26, when
    # `/ka/siaxleebi/|/ge/` silently matched nothing).
    for match in re.finditer(
        rf'<a[^>]+href="(?P<href>[^"]*(?:{link_pattern})[^"]*)"[^>]*>(?P<body>.*?)</a>',
        html_body,
        re.DOTALL,
    ):
        href = match.group("href")
        url = urljoin(base_url, href)
        if url in seen:
            continue
        body = match.group("body")
        title_match = (
            re.search(rf"<{title_tag}[^>]*>(.*?)</{title_tag}>", body, re.DOTALL)
            or re.search(r"<h[1-4][^>]*>(.*?)</h[1-4]>", body, re.DOTALL)
            or re.search(r"<p[^>]*>(.*?)</p>", body, re.DOTALL)
        )
        title = clean_text(title_match.group(1)) if title_match else clean_text(body)
        if not title or len(title) < 12:
            # A card whose text is a thumbnail or a nav label is not an article.
            continue
        seen.add(url)
        items.append(RawItem(url=url, title=title, published_at=parse_ka_date(clean_text(body))))
    return tuple(items)


# Category words that appear together in a site's navigation and almost never together in a sentence.
NAV_TOKENS = frozenset(
    {
        "სიახლეები",
        "პოლიტიკა",
        "საზოგადოება",
        "კრიმინალი",
        "მსოფლიო",
        "სპორტი",
        "ეკონომიკა",
        "კულტურა",
        "ტექნოლოგიები",
        "ტაბლოიდი",
        "გადაცემები",
    }
)


def _is_navigation(text: str) -> bool:
    """Return True when a paragraph is the site menu rather than prose.

    Args:
        text: Paragraph text.

    Returns:
        True when at least three category words appear in it.

    Notes:
        Measured 2026-11-26: requiring sentence punctuation was not enough, because the menu paragraph carried
        a separator mark; the excerpt of every publication began with "სიახლეები პოლიტიკა …".
    """
    hits = sum(1 for token in NAV_TOKENS if token in text)
    return hits >= 3


# A paragraph that is mostly markup rather than prose: measured 2026-11-26, a TV Pirveli article's first
# "paragraph" was 12,858 characters of `<path d="M18.759,7.066...">` SVG data. It passed every length and
# punctuation check, so the stored excerpt for that publication was icon geometry, and stance was labelled on it.
_MARKUP_MARKERS = ("data-name=", 'd="M', "<path", "svg", "&nbsp;")
_GEORGIAN = re.compile(r"[\u10A0-\u10FF]")
# Related-article blocks carry a heading like this; everything after it belongs to another story.
TEASER_MARKERS = ("ასევე", "მსგავსი", "სხვა სიახლე", "read also", "related")
# A teaser is a short standalone label ("ვაპირებთ ბრძოლას მანამ..."), not a paragraph of prose.
TEASER_MAX_CHARS = 140
LEAD_PARAGRAPHS_KEPT = 2


def _is_markup(text: str) -> bool:
    """Return True when a "paragraph" is markup or a placeholder rather than prose.

    Args:
        text: Paragraph text.

    Returns:
        True when it contains SVG or HTML fragments, or is mostly non-Georgian.
    """
    lowered = text.lower()
    if any(marker in lowered for marker in _MARKUP_MARKERS):
        return True
    georgian = len(_GEORGIAN.findall(text))
    return georgian < max(20, int(len(text) * 0.5))


def _is_teaser(text: str) -> bool:
    """Return True when a paragraph looks like a related-article label.

    Args:
        text: Paragraph text.

    Returns:
        True for a short line that is not a sentence.
    """
    return len(text) < TEASER_MAX_CHARS and not text.rstrip().endswith((".", "!", "?"))


# Longest paragraph that can still be a related-article heading rather than a sentence of the story.
TEASER_LABEL_MAX_CHARS = 200
_LEADING_PUNCTUATION = " \t\n„“”\"'«»-\u2014\u2013:·()[].,"


def _starts_with_teaser(text: str) -> bool:
    """Return True when a paragraph *opens* with a related-article marker.

    Args:
        text: Paragraph text.

    Returns:
        True when the first visible word is one of :data:`TEASER_MARKERS`.

    Notes:
        Measured 2026-12-05: Rustavi 2's ``/ka/news/373643`` had prose and extracted nothing, because its
        **lead sentence contained "ასევე"** — not at its start — and the old rule broke there, before keeping
        a single paragraph. Position is the whole signal: a related block *begins* with its marker, a
        sentence merely uses the word somewhere inside.
    """
    stripped = text.lstrip(_LEADING_PUNCTUATION)
    lowered = stripped.lower()
    return any(lowered.startswith(marker.lower()) for marker in TEASER_MARKERS)


def _is_related_label(text: str) -> bool:
    """Return True when a paragraph looks like the heading of a related-articles block.

    Args:
        text: Paragraph text.

    Returns:
        True when it opens with a marker and is short enough to be a label rather than prose.

    Notes:
        "სხვა სიახლე" as a heading is a label; "ასევე, მინისტრმა განაცხადა, რომ …" is a sentence that happens
        to begin with the same word. Length separates the two without a vocabulary list, and the cost of
        choosing the shorter reading is truncation — never another story's text in this article's body.
    """
    return _starts_with_teaser(text) and len(text) <= TEASER_LABEL_MAX_CHARS


def _breaks_the_article(text: str, *, kept: int) -> bool:
    """Return True when this paragraph opens the related-articles block after the article (FR-7).

    Args:
        text: Paragraph text.
        kept: Prose paragraphs kept so far for this article.

    Returns:
        True when the break should fire: the paragraph is a marker label *and* at least one prose paragraph of
        this article is already kept.

    Notes:
        The guard is one kept paragraph rather than :data:`LEAD_PARAGRAPHS_KEPT`: a one-paragraph article has
        no second lead to wait for, and waiting for two let the next story's text into the body (measured
        2026-12-05 against a page shaped like Rustavi 2's short video items).
    """
    return kept >= 1 and _is_related_label(text)


# Article bodies live in one container on each CMS. Restricting extraction to it removes related-article teasers,
# which sit outside: measured 2026-11-27, TV Pirveli wraps the body in `<div class="page__usercontent">` and puts
# "მსგავსი" blocks elsewhere on the page, yet a teaser sentence still reached the stored excerpt.
BODY_CONTAINERS = (
    "page__usercontent",
    "article-body",
    "post-content",
    "entry-content",
    "news-text",
)

# Markers searched for verbatim, in precedence order. A container is named either by its class or by an
# attribute that only the article carries: measured 2026-12-05, Rustavi 2 wraps its text in
# `<div class="txt" id="nw_txt">` (and sometimes `<span itemprop="articleBody">`), and `class="txt"` alone is
# a two-letter class name that could belong to anything on the page.
BODY_CONTAINER_MARKERS = (
    *(f'class="{container}"' for container in BODY_CONTAINERS),
    'id="nw_txt"',
    'itemprop="articleBody"',
)

# A container ends at the next block that is not the article: related items, comments, footer.
_CONTAINER_END_MARKERS = (
    'class="page__similar',
    'class="page__related',
    'class="page__comments',
    'class="page__footer',
    'class="page__share',
    "<aside",
)


def _article_region(page: str) -> str:
    """Return the article body region of a page, or the page itself when no container is found.

    Args:
        page: Full page HTML.

    Returns:
        The region to extract paragraphs from.

    Notes:
        Measured 2026-11-27, the first version cut at the next ``class="page__`` marker, which on TV Pirveli is
        ``page__comments`` **inside** the article container — the region came out 65 characters long and 14 of
        30 reviewed rows had an empty excerpt. The end is now the nearest related/comments/footer block, and the
        fallback is the whole page: a template change must degrade the excerpt, never empty the corpus.
    """
    for marker in BODY_CONTAINER_MARKERS:
        start = page.find(marker)
        if start < 0:
            continue
        body_start = start + len(marker)
        ends = [
            position
            for position in (
                page.find(marker_text, body_start) for marker_text in _CONTAINER_END_MARKERS
            )
            if position > 0
        ]
        end = min(ends) if ends else len(page)
        return page[start:end]
    return page


def extract_excerpt(page: str, *, max_chars: int = 1500) -> str:
    """Return the first meaningful prose from an article page.

    Args:
        page: Article HTML.
        max_chars: Maximum excerpt length.

    Returns:
        The longest gap-free run of opening paragraphs that looks like prose, or an empty string.

    Notes:
        Navigation renders as paragraphs too. The first paragraph of a Georgian news page is typically the
        category menu, so the extractor skips short and menu-like lines instead of trusting position.
    """
    region = _article_region(page)
    paragraphs = [
        clean_text(match) for match in re.findall(r"<p[^>]*>(.*?)</p>", region, re.DOTALL)
    ]
    prose = [
        text
        for text in paragraphs
        if len(text) > 60
        and not _is_markup(text)
        and not _is_navigation(text)
        # A category menu renders as one long paragraph of capitalised words with no sentence
        # punctuation. Requiring punctuation is crude, but it is exactly the difference between
        # "სიახლეები პოლიტიკა საზოგადოება" and a sentence, and it needs no vocabulary list.
        and any(mark in text for mark in (".", ",", "!", "?", "—"))
    ]

    kept: list[str] = []
    for index, text in enumerate(prose):
        if _breaks_the_article(text, kept=len(kept)):
            break  # everything from here on belongs to another story
        if index < LEAD_PARAGRAPHS_KEPT or not _is_teaser(text):
            kept.append(text)
    if not kept:
        return ""
    joined = " ".join(kept)
    return joined[:max_chars]


FULL_BODY_PARAGRAPH_MIN = 60
"""Shortest paragraph the body cache keeps: below this it is a label, a credit or a teaser (see
:func:`extract_excerpt`)."""


def extract_body(page: str) -> str:
    """Return the article's full prose, not the stored 1,500-character excerpt (§4.4, SPEC-022).

    Args:
        page: Article HTML.

    Returns:
        The article's paragraphs joined by blank lines, teasers and navigation excluded; an empty string
        when nothing prose-like survives.

    Notes:
        The excerpt is a *preview*: it is capped at 1,500 characters because the database stores it, and it
        stops after the lead paragraphs. The agenda's fit needs the whole article, so this function keeps
        every prose paragraph up to the related-articles block and applies no character cap — the text is not
        stored in the database, only in the git-ignored cache (§4.4).

        A paragraph is dropped rather than truncated when it is markup, navigation, a teaser label or shorter
        than :data:`FULL_BODY_PARAGRAPH_MIN`. The break at a related block is the same rule
        :func:`extract_excerpt` uses: it fires only on a **short paragraph that opens with** a marker, and only
        after the lead paragraphs are kept (FR-7) — everything after such a heading belongs to another story,
        while a word like "ასევე" inside a sentence does not end the article.
    """
    region = _article_region(page)
    paragraphs = [
        clean_text(match) for match in re.findall(r"<p[^>]*>(.*?)</p>", region, re.DOTALL)
    ]
    kept: list[str] = []
    for text in paragraphs:
        if _breaks_the_article(text, kept=len(kept)):
            break
        if (
            len(text) <= FULL_BODY_PARAGRAPH_MIN
            or _is_markup(text)
            or _is_navigation(text)
            or _is_teaser(text)
        ):
            continue
        kept.append(text)
    return "\n\n".join(kept)


# Version of the extraction rules that produced a cached body (SPEC-023 FR-13). Bump it whenever
# `extract_body`, `extract_excerpt`, `BODY_CONTAINERS`/`BODY_CONTAINER_MARKERS`, `TEASER_MARKERS` or the
# related-block rule changes: the version is written beside each cached body, and a body whose version differs
# from this one is the only body a re-fetch may replace.
#
#   1 — the rules as they stood on 2026-12-05, before SPEC-023 (never written to a file: the 333 bodies cached
#       that day carry no sidecar, so they read as `unknown` and are treated as stale).
#   2 — SPEC-023 FR-7: the related-block break fires only on a short paragraph that opens with a marker and only
#       after the lead paragraphs, and the Rustavi 2 containers (`id="nw_txt"`, `itemprop="articleBody"`) are
#       searched.
EXTRACTOR_VERSION = 2

# Publication lifecycle (SPEC-022 Amendment A1). A row is 'active' while its page is the stored
# publication, and 'gone' once a 200 now answers the outlet's "news not found" template. Every
# denominator filters on this value (FR-A1.3), so a retired row is never counted.
PUBLICATION_ACTIVE_STATUS = "active"

# Where a publication was discovered (SPEC-023 FR-17, D-054). 'native' is the outlet's own listing,
# sitemap or feed; 'archive' is a URL recovered from the saved Internet-Archive CDX list and fetched at
# the live outlet. One shared pair of constants, because the filter that keeps archive-discovered rows
# out of the pilot's denominators (FR-17.3, D-053) must never be spelled per query.
DISCOVERY_SOURCE_NATIVE = "native"
DISCOVERY_SOURCE_ARCHIVE = "archive"

# The provenance values a pilot share may count. Deliberately a tuple rather than a boolean negation:
# a third value added later is then a visible edit here, not a row that silently joins the denominator.
PILOT_SHARE_SOURCES = (DISCOVERY_SOURCE_NATIVE,)


def is_pilot_share_row(discovery_source: str) -> bool:
    """Return True when a stored publication belongs in a pilot share's denominator (FR-17.3).

    Args:
        discovery_source: The row's ``discovery_source``.

    Returns:
        True for a native row, False for an archive-discovered one.

    Notes:
        The recovered October rows are evidence about what Imedi published; they are not an equally
        sampled corpus, so mixing them into the pilot's counts would change a denominator by an amount
        nobody measured (D-053, D-054).
    """
    return discovery_source in PILOT_SHARE_SOURCES


# Typographic quote marks normalised out of the dedupe key. Written as escapes so the linter does not read them
# as ambiguous punctuation: U+201E, U+201C, U+201D, U+0022, U+0027, U+2018, U+2019, U+00AB, U+00BB.
_QUOTE_MARKS = str.maketrans(
    {chr(code): " " for code in (0x201E, 0x201C, 0x201D, 0x22, 0x27, 0x2018, 0x2019, 0xAB, 0xBB)}
)
_EXTRA_SPACE = re.compile(r"\s+")
# Imedi prefixes the stored excerpt with its own publication stamp ("უკან 25 ნოემბერი 2026, 10:13"), which
# differs between two fetches of the same article and made identical republications look different.
_LEADING_STAMP = re.compile(r"^\s*უკან\s+\d{1,2}\s+\S+\s+\d{4},?\s*\d{1,2}:\d{2}\s*")


def dedupe_key(title: str, excerpt: str, *, prefix_chars: int = 200) -> str:
    """Return a normalised key for detecting a republished article.

    Args:
        title: Headline.
        excerpt: Stored excerpt.
        prefix_chars: How much of the excerpt to compare.

    Returns:
        Case-folded text with typographic quotes, a leading publication stamp and runs of whitespace removed.

    Notes:
        Measured 2026-11-28: Imedi published one article under two ids; the titles differed only in quote
        characters („ოცნების” vs „ოცნების“) and the excerpts only in the leading timestamp.
    """
    body = f"{title}|{excerpt[:prefix_chars]}".translate(_QUOTE_MARKS)
    body = (
        _LEADING_STAMP.sub("", body.split("|", 1)[0])
        + "|"
        + _LEADING_STAMP.sub("", body.split("|", 1)[1])
    )
    return _EXTRA_SPACE.sub(" ", body).strip().casefold()


def body_fingerprint(text: str) -> str:
    """Return a stable hash of article text.

    Args:
        text: Extracted text.

    Returns:
        Hex sha256, used to detect republication and to compare without storing the text.
    """
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


def publication_id(source_id: str, url: str) -> str:
    """Return a stable id for a publication.

    Args:
        source_id: Source key.
        url: Article URL.

    Returns:
        Deterministic id, so re-ingesting updates rather than duplicates.
    """
    return hashlib.sha256(f"{source_id}\x1f{url}".encode()).hexdigest()[:32]


def looks_like_article(url: str) -> bool:
    """Return True when a URL points at an article rather than a section.

    Args:
        url: Absolute URL.

    Returns:
        True when the URL carries an article-shaped path or query.

    Notes:
        Three CMSs name articles with a numeric id in the path; POSTV is WordPress with ``?p=<id>`` in the
        query, and GPB writes ``/news/<slug>`` with no number at all. The three shapes are recognised together
        so a listing that links to a sibling section is still dropped.
    """
    from urllib.parse import urlparse

    parsed = urlparse(url)
    path = parsed.path
    if re.search(r"/\d{3,}(?:-|/|$)", path) is not None:
        return True
    if re.search(r"(?:^|[?&])p=\d{3,}", parsed.query) is not None:
        return True
    # GPB article pages live at `/news/<slug>` with no numeric id; `/news/` alone is the section root.
    return re.match(r"^/news/.+", path) is not None


def parse_sitemap_dates(xml: str) -> dict[str, datetime | None]:
    """Return URL to last-modified timestamp from a sitemap.

    Args:
        xml: Sitemap body.

    Returns:
        Mapping of absolute URL to a naive UTC datetime (or None when a timestamp is unparseable).

    Notes:
        Imedi's sitemap carries ``<lastmod>`` for every URL. Reading it avoids re-fetching 400 article pages
        just to learn when they were published — which is the difference between a one-request backfill and a
        seven-minute one.
    """
    dates: dict[str, datetime | None] = {}
    for block in re.findall(r"<url>(.*?)</url>", xml, re.DOTALL):
        loc = re.search(r"<loc>(.*?)</loc>", block, re.DOTALL)
        if not loc:
            continue
        lastmod = re.search(r"<lastmod>(.*?)</lastmod>", block, re.DOTALL)
        parsed: datetime | None = None
        if lastmod:
            raw = clean_text(lastmod.group(1))
            for pattern in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
                try:
                    parsed = datetime.strptime(raw, pattern)
                except ValueError:
                    continue
                break
        dates[clean_text(loc.group(1))] = parsed
    return dates


def newest_first(urls: Iterable[str], *, limit: int) -> tuple[str, ...]:
    """Order article URLs newest-first by their embedded id.

    Args:
        urls: Article URLs.
        limit: Maximum to keep.

    Returns:
        The URLs with the highest numeric id, newest first.

    Notes:
        Both CMSs encode a monotonic id in the path (``/ka/siaxleebi/politika/139842-…``,
        ``/ge/politika/484181/…``). Sorting by it is a cheap approximation of recency that needs no per-site
        pagination logic — and a backfill of "the last N articles" is exactly what a comparison needs.
    """
    numbered: list[tuple[int, str]] = []
    for url in urls:
        match = re.search(r"/(\d{3,})(?:-|/)", url)
        if match:
            numbered.append((int(match.group(1)), url))
    numbered.sort(key=lambda pair: pair[0], reverse=True)
    return tuple(url for _id, url in numbered[:limit])


def dedupe_by_title(items: Iterable[RawItem]) -> tuple[RawItem, ...]:
    """Drop items whose headline repeats an earlier one.

    Args:
        items: Discovered items.

    Returns:
        Items whose normalised title appears once.

    Notes:
        Sites republish the same story under two URLs; storing both inflates counts and makes a topic look
        twice as busy as it is.
    """
    seen: set[str] = set()
    kept: list[RawItem] = []
    for item in items:
        key = " ".join(item.title.lower().split())
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return tuple(kept)


# DL-3 verdicts a source must carry before ingest proceeds (SPEC-020 FR-1); anything else is refused.
FEASIBILITY_INGESTIBLE = frozenset({"feasible", "headline-only"})

# POSTV's official domain (SPEC-020 FR-7); ``postv.ge`` does not answer and must be rejected at config load.
POSTV_OFFICIAL_HOST = "postvmedia.ge"

# The precision attached to a date read from a sitemap ``lastmod`` (SPEC-020 FR-9): it records the last edit,
# not necessarily the publication (the existing report decision of 2026-11-28).
SITEMAP_DATE_PRECISION_LABEL = "sitemap lastmod (last edit, not publication)"


def is_postv_official_base(base_url: str) -> bool:
    """Return True when a POSTV base URL uses the official host (SPEC-020 FR-7).

    Args:
        base_url: Configured base URL.

    Returns:
        True only for ``postvmedia.ge``; ``postv.ge`` (which does not respond) is False.
    """
    from urllib.parse import urlparse

    host = urlparse(base_url).netloc.lower().split(":")[0]
    return host == POSTV_OFFICIAL_HOST


def canonical_url(url: str) -> str:
    """Return a normalised form of a URL for deduplication (SPEC-020 FR-13).

    Args:
        url: Absolute URL.

    Returns:
        Scheme and host lower-cased, the fragment and a default port dropped, one trailing slash removed from
        the path, and the query preserved verbatim.

    Notes:
        POSTV's categories all link the same ``?p=<id>`` article, so one article is reachable from several
        listing pages. The identity is the URL itself, normalised so incidental differences (fragment, case,
        trailing slash) cannot create a second row.
    """
    from urllib.parse import urlsplit, urlunsplit

    scheme, netloc, path, query, _fragment = urlsplit(url)
    if scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return urlunsplit((scheme.lower(), netloc.lower(), path, query, ""))


def robots_content_hash(text: str) -> str:
    """Return a stable hash of a robots.txt body, for change detection (SPEC-020 FR-12).

    Args:
        text: robots.txt content.

    Returns:
        Hex sha256.

    Notes:
        Line endings differ across fetches; normalising them makes the hash a statement about the rules rather
        than the transport, so a spurious newline change does not read as a policy change.
    """
    normalised = "\n".join(text.replace("\r\n", "\n").replace("\r", "\n").splitlines())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


# Browsers treat a bare `robots.txt` as a 404; the two share one outcome (allow-all) so a missing file is not
# mistaken for a block. This sentinel is the hash stored for an absent file, so its later appearance reads as a
# change.
#
# SPEC-024 A1: it is no longer written by the change detector. A failed read is not an absent file, and writing
# this sentinel over a stored hash made the file's return look like a second change (D-061 §3, D-063).
ROBOTS_ABSENT_HASH = "absent"


def stored_robots_hash(value: str | None) -> str | None:
    """Return the stored robots.txt hash, treating the legacy ``absent`` sentinel as no hash.

    Args:
        value: ``sources.robots_hash`` as stored, or None.

    Returns:
        A real hash, or None when nothing has been read yet.

    Notes:
        Before A1 an absent file was stored as :data:`ROBOTS_ABSENT_HASH`. That sentinel is not the hash of
        a held document: treating it as one made a first readable file look like a change and a 4xx look
        like the loss of a held file. Stored rows are left untouched; the meaning is normalised here.
    """
    if value is None or value == ROBOTS_ABSENT_HASH:
        return None
    return value


# ------------------------------------------------ SPEC-024 A1: one robots.txt read, four states (FR-A1.1)

ROBOTS_UNCHANGED = "unchanged"
"""A body was read and its hash equals the stored hash (or nothing was stored yet: first contact)."""

ROBOTS_CHANGED = "changed"
"""A body was read and its hash differs from the stored hash."""

ROBOTS_NO_RULES = "no_rules"
"""The origin answered 4xx: RFC 9309 §2.3.1 treats that as no restrictions."""

ROBOTS_UNREADABLE = "unreadable"
"""No usable body: a transport failure, a timeout, a 5xx, or a 429/503 rate block."""

# The failure classes a read may carry. Strings rather than an enum so the same value can be logged, stored
# in the health file and printed without a conversion at each boundary.
FAILURE_TIMEOUT = "timeout"
FAILURE_UNREACHABLE = "unreachable"
FAILURE_RATE_LIMIT = "rate_limit"
FAILURE_SERVER_ERROR = "server_error"
FAILURE_TRANSPORT = "transport"


@dataclass(frozen=True, slots=True)
class RobotsRead:
    """What one attempt to read an origin's ``robots.txt`` produced (FR-A1.1).

    Attributes:
        body: The document, when one was read.
        status: The HTTP status the origin answered, or None when there was no HTTP response at all.
        failure: The failure class from the constants above, or None when the attempt produced an answer.
        retry_after: Seconds a rate block asked us to wait, or None.
    """

    body: str | None = None
    status: int | None = None
    failure: str | None = None
    retry_after: int | None = None


@dataclass(frozen=True, slots=True)
class RobotsOutcome:
    """The classified result of reading ``robots.txt`` once (FR-A1.1).

    Attributes:
        state: :data:`ROBOTS_UNCHANGED`, :data:`ROBOTS_CHANGED`, :data:`ROBOTS_NO_RULES` or
            :data:`ROBOTS_UNREADABLE`.
        status: The HTTP status, when the origin answered with one.
        failure: The failure class, when the read was ``unreadable``.
        hash: The hash of a body that was actually read; None for every other state. A failure never
            yields :data:`ROBOTS_ABSENT_HASH`.
        body: The document that was read, or None.
        first_contact: True when no hash was stored before this read.
    """

    state: str
    status: int | None = None
    failure: str | None = None
    hash: str | None = None
    body: str | None = None
    first_contact: bool = False

    @property
    def unreadable(self) -> bool:
        """Return True when no usable body was read."""
        return self.state == ROBOTS_UNREADABLE

    @property
    def changed(self) -> bool:
        """Return True when a body was read whose hash differs from the stored one."""
        return self.state == ROBOTS_CHANGED

    @property
    def no_rules(self) -> bool:
        """Return True when the origin answered 4xx."""
        return self.state == ROBOTS_NO_RULES


def classify_robots_read(read: RobotsRead, *, stored_hash: str | None) -> RobotsOutcome:
    """Classify one ``robots.txt`` read as exactly one of four states (FR-A1.1).

    Args:
        read: What the attempt produced.
        stored_hash: ``sources.robots_hash`` as stored, or None when nothing has been read yet.

    Returns:
        The classified outcome. A failed read is ``unreadable`` and carries no hash, so it can never be
        mistaken for an absent or changed file.

    Notes:
        A body-less answer with a 4xx status is ``no_rules`` (RFC 9309 §2.3.1). A 429/503 is not read as
        permission: the adapter reports it as :data:`FAILURE_RATE_LIMIT`, so it lands in ``unreadable``
        (A1.5 reading 1, accepted by George).
    """
    stored = stored_robots_hash(stored_hash)
    if read.failure is not None:
        return RobotsOutcome(
            state=ROBOTS_UNREADABLE,
            status=read.status,
            failure=read.failure,
            first_contact=stored is None,
        )
    if read.body is not None:
        current = robots_content_hash(read.body)
        changed = stored is not None and stored != current
        return RobotsOutcome(
            state=ROBOTS_CHANGED if changed else ROBOTS_UNCHANGED,
            status=read.status,
            hash=current,
            body=read.body,
            first_contact=stored is None,
        )
    if read.status is not None and 400 <= read.status < 500 and read.status not in RATE_LIMIT_HTTP:
        return RobotsOutcome(
            state=ROBOTS_NO_RULES,
            status=read.status,
            first_contact=stored is None,
        )
    return RobotsOutcome(
        state=ROBOTS_UNREADABLE,
        status=read.status,
        failure=FAILURE_TRANSPORT if read.status is None else FAILURE_SERVER_ERROR,
        first_contact=stored is None,
    )


def _parse_iso_datetime(raw: str) -> datetime | None:
    """Parse an ISO-8601 timestamp into a naive UTC datetime, or None.

    Args:
        raw: Timestamp string, with or without an offset.

    Returns:
        Naive UTC datetime, or None when the string is not a recognised shape.
    """
    # A timestamp that carries a clock but no offset is Tbilisi local time, never UTC (D-012). Measured
    # 2026-12-05: TV Pirveli's JSON-LD says ``2026-12-05T15:23`` while the same page's visible byline says
    # ``05.12.26 15:23``, so the two agree only under the +4 reading. The seconds-less shape is why every
    # one of that outlet's 670 stored rows would otherwise be undated (SPEC-023 FR-4).
    for pattern in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d",
    ):
        try:
            parsed = datetime.strptime(raw.strip(), pattern)
        except ValueError:
            continue
        if parsed.tzinfo is not None:
            return parsed.astimezone(UTC).replace(tzinfo=None)
        if "%H" in pattern:
            return parsed - TBILISI
        return parsed
    return None


# Containers that hold an article's own byline, in precedence order. Formula's `news__inner__images_created`
# and TV Pirveli's `news__date-text` are the two measured on 2026-12-05; both sit above the page's own
# "similar articles" block, which carries dates of its own.
_ARTICLE_DATE_CONTAINERS = ("news__inner__images_created", "news__date-text")


def _article_date_container(page: str) -> str | None:
    """Return the cleaned text of the page's own byline container, or None when there is none.

    Args:
        page: Article HTML.

    Returns:
        Cleaned byline text, or None when no date container is present.

    Notes:
        Scoping matters more than it looks: Formula lists "similar articles" with their own dates lower down
        and TV Pirveli's cards do the same, so a whole-page search can read a neighbour's date as this
        article's.
    """
    for container in _ARTICLE_DATE_CONTAINERS:
        match = re.search(
            rf'<div[^>]+class=["\'][^"\']*{container}[^"\']*["\'][^>]*>(.*?)</div>',
            page,
            re.DOTALL | re.IGNORECASE,
        )
        if match:
            return clean_text(match.group(1))
    return None


def parse_dot_date(value: str) -> datetime | None:
    """Parse a dotted byline date such as ``26.09.26 20:55`` into a naive UTC datetime (SPEC-023 FR-4).

    Args:
        value: Text containing the date, normally an article's own byline container.

    Returns:
        Naive UTC datetime, or None.

    Notes:
        TV Pirveli writes ``26.09.26 20:55`` and, on an older article, ``18.08.26`` alone; both are Tbilisi
        local time (D-012). This parser is only ever handed a *scoped* container, because a bare
        ``\\d{1,2}.\\d{1,2}.\\d{2}`` over a whole page also matches version strings and list numbering.
    """
    match = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})(?:[^\d]*(\d{1,2}):(\d{2}))?", value)
    if not match:
        return None
    day, month, year_text, hour, minute = match.groups()
    year = int(year_text) + (2000 if len(year_text) == 2 else 0)
    try:
        local = datetime(year, int(month), int(day), int(hour or 0), int(minute or 0))
    except ValueError:
        return None
    return local - TBILISI


def parse_article_date(page: str) -> datetime | None:
    """Return the article's publication timestamp from the page, or None (SPEC-020 FR-9).

    Args:
        page: Article HTML.

    Returns:
        Naive UTC datetime, or None when the page carries no parseable publication date.

    Notes:
        The outlets differ in how they expose a date, so the function checks several mechanisms in
        precedence order: the ``article:published_time`` meta tag (POSTV), a JSON-LD ``datePublished``
        (GPB), a ``<time datetime>`` element, the ``article:modified_time`` meta tag, then a visible
        Georgian abbreviated byline (Formula). A page with none of these means "no reliable date", which
        is stored and counted, never guessed.
    """
    published = re.search(
        r'<meta[^>]+(?:property|name)=["\']article:published_time["\'][^>]*content=["\']([^"\']+)["\']',
        page,
        re.IGNORECASE,
    ) or re.search(
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']article:published_time["\']',
        page,
        re.IGNORECASE,
    )
    if published:
        parsed = _parse_iso_datetime(published.group(1))
        if parsed is not None:
            return parsed

    json_ld = re.search(r'["\']datePublished["\']\s*:\s*["\']([^"\']+)["\']', page)
    if json_ld:
        parsed = _parse_iso_datetime(json_ld.group(1))
        if parsed is not None:
            return parsed

    time_tag = re.search(r'<time[^>]+datetime=["\']([^"\']+)["\']', page, re.IGNORECASE)
    if time_tag:
        parsed = _parse_iso_datetime(time_tag.group(1))
        if parsed is not None:
            return parsed

    modified = re.search(
        r'<meta[^>]+(?:property|name)=["\']article:modified_time["\'][^>]*content=["\']([^"\']+)["\']',
        page,
        re.IGNORECASE,
    ) or re.search(
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']article:modified_time["\']',
        page,
        re.IGNORECASE,
    )
    if modified:
        parsed = _parse_iso_datetime(modified.group(1))
        if parsed is not None:
            return parsed

    visible = _article_date_container(page)
    if visible is not None:
        return parse_ka_abbrev_date(visible) or parse_dot_date(visible)
    # No date container: the abbreviated Georgian byline is still readable from the whole page, the dotted
    # one is not — a bare ``26.09.26`` is too easily a version string or a list number.
    return parse_ka_abbrev_date(clean_text(page))


# ---------------------------------------------------------------- SPEC-020 FR-8 backfill discovery
#
# Two outlets expose no archive listing that reaches 2026-10-01 (measured 2026-12-04), so each needs its own
# bounded discovery walk. POSTV is WordPress reached by numeric post id (`?p=<id>`); Formula exposes a
# "load more" AJAX endpoint that returns twelve listing cards per call.

# The newest POSTV post id measured 2026-12-04 was `?p=26108` (an article dated 2026-12-04 10:59), reached from the
# front page's own `?p=` links. The walk starts slightly above it so a post published between that measurement and the
# run is not skipped; the first run spends a few requests on empty ids above the head, which the gap rule absorbs.
POSTV_BACKFILL_START_ID = 26200

# POSTV ids are dense but not contiguous: `?p=25500` and `?p=25900` returned 404 while `?p=25200` did not.
# A 404 is therefore a gap in the id space, not the end of the archive, and never a reason to stop. Any other
# status does not mean "absent" — a 500 over an id that may hold an article has to stop the walk, not step over it.
ABSENT_PAGE_HTTP = (404, 410)

# Heading down a monotonically increasing id space, an article older than the window means every lower id is
# older too. The walk still tolerates this many consecutive older-than-window articles before it stops, so one
# back-dated publication cannot end the backfill early.
POSTV_STOP_GRACE = 30

# Formula's `index.php?module=news_category&category=all&row=<N>` returns twelve cards, and the block at
# `row=N` is exactly contiguous with the block at `row=N+12` (measured 2026-12-04: row 16 → ids
# 135593…135582, row 28 → 135581…135570, row 40 → 135569…135558). Stepping by 12 therefore loses nothing;
# stepping by 16 (the number the page reports as its first block) skipped four articles per block.
FORMULA_ROW_STEP = 12
FORMULA_BACKFILL_START_ROW = 16

# GPB (1tv.ge) declares its own news feed in the `/akhali-ambebi/` markup: `data-endpoint` points at
# `https://1tv.ge/wp-json/witv/posts` and `data-query` binds it to `{"offset":0,"page_id":1426,"lang":"ge",...}`.
# The feed ignores a larger `per_page` and always returns twelve items (measured 2026-12-04: `per_page=100` → 12),
# is ordered newest first, and each item carries `post_permalink` and `post_date_gmt`. Measured depth: offset 0 →
# 2026-12-04, 500 → 2026-11-28, 2000 → 2026-11-12, 6000 → 2026-09-29, i.e. roughly ninety articles a day.
GPB_FEED_PATH = "/wp-json/witv/posts"
GPB_FEED_PAGE_ID = 1426
GPB_FEED_LANG = "ge"
GPB_FEED_PAGE_SIZE = 12


def postv_article_url(base_url: str, post_id: int) -> str:
    """Return the POSTV article URL for a numeric post id.

    Args:
        base_url: POSTV origin, e.g. ``https://postvmedia.ge``.
        post_id: WordPress post id.

    Returns:
        ``<origin>/?p=<id>``, without a trailing slash before the query.

    Notes:
        POSTV's categories all render the same ``?p=<id>`` article, and there is no sitemap and no paginated
        archive (both measured 404 on 2026-12-01), so the id space is the only discovery path SPEC-020 FR-8
        allows for this outlet.
    """
    return f"{base_url.rstrip('/')}/?p={post_id}"


def formula_load_more_url(base_url: str, row: int) -> str:
    """Return the Formula ``load more`` AJAX URL for a row offset.

    Args:
        base_url: Formula origin, e.g. ``https://formulanews.ge``.
        row: Row offset into ``/Category/All``.

    Returns:
        The AJAX URL that serves the listing cards starting at ``row``.

    Notes:
        Formula's ``robots.txt`` disallows ``/?m=46&kw`` and ``/index.php?m=46&kw`` (literal, no wildcard), so
        this endpoint — a different query — is not disallowed. The walk still asks the fetcher before every
        request, so a future robots change stops it.
    """
    return f"{base_url.rstrip('/')}/index.php?module=news_category&category=all&row={row}"


def parse_formula_cards(fragment: str, *, base_url: str) -> tuple[RawItem, ...]:
    """Parse one Formula ``load more`` fragment into listing cards.

    Args:
        fragment: HTML returned by the AJAX endpoint (or the ``/Category/All`` page itself).
        base_url: Formula origin, used to resolve the relative ``News/<id>`` links.

    Returns:
        Cards in page order, de-duplicated by URL, with no dates.

    Notes:
        The cards carry a *relative* time ("1 დღის"), not a date, so ``published_at`` is left None and the
        article page supplies the date (FR-9: the byline is the per-outlet source). The card headline is
        parsed by the shared listing parser, whose minimum-length rule already drops image-only anchors.
    """
    return parse_listing(fragment, base_url=base_url, link_pattern=r"News/\d+")


def parse_gpb_listing_date(value: str) -> datetime | None:
    """Parse GPB's feed date ``11:18, 04.12.2026`` into a naive UTC datetime.

    Args:
        value: The feed item's ``post_date`` (Georgian local time).

    Returns:
        Naive UTC datetime, or None when unparseable.

    Notes:
        The feed also carries ``post_date_gmt``, which is preferred; this parse is the fallback so that a feed that
        stops sending the GMT field does not silently lose every date.
    """
    match = re.search(r"(\d{1,2}):(\d{2}),\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", value)
    if not match:
        return None
    hour, minute, day, month, year = (int(part) for part in match.groups())
    try:
        local = datetime(year, month, day, hour, minute)
    except ValueError:
        return None
    return local - TBILISI


def gpb_feed_url(base_url: str, offset: int) -> str:
    """Return the GPB news feed URL for an offset.

    Args:
        base_url: GPB origin, e.g. ``https://1tv.ge``.
        offset: Number of items to skip, counted from the newest.

    Returns:
        The ``witv/posts`` URL that serves the twelve items starting at ``offset``.

    Notes:
        The endpoint and its parameters are the ones the outlet's own ``/akhali-ambebi/`` markup declares
        (``data-endpoint`` plus ``data-query``), so this is the site's documented public interface rather than a
        guessed URL. It ignores a larger ``per_page`` (measured 2026-12-04: 100 returned twelve), which is why the
        walk steps by twelve.
    """
    return (
        f"{base_url.rstrip('/')}{GPB_FEED_PATH}?offset={offset}"
        f"&page_id={GPB_FEED_PAGE_ID}&lang={GPB_FEED_LANG}&per_page={GPB_FEED_PAGE_SIZE}"
    )


def parse_gpb_feed(body: str) -> tuple[RawItem, ...]:
    """Parse one GPB ``witv/posts`` page into listing cards.

    Args:
        body: JSON body of the feed response.

    Returns:
        Cards in feed order, de-duplicated by URL; empty when the body is not the expected JSON.

    Notes:
        Items are ``post_type = news`` and carry ``post_permalink`` (the canonical ``/news/<slug>/`` URL) and
        ``post_date_gmt``, so a card's date is the feed's own UTC timestamp — minute precision, which is what FR-9
        records for GPB when the article page has no meta tag. Anything unparseable stays None rather than guessed.
    """
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return ()
    if not isinstance(payload, dict):
        return ()
    items = payload.get("data")
    if not isinstance(items, list):
        return ()

    cards: list[RawItem] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        url = item.get("post_permalink")
        if not isinstance(url, str) or not url:
            continue
        if url in seen:
            continue
        seen.add(url)
        title = item.get("post_title")
        published = None
        gmt = item.get("post_date_gmt")
        if isinstance(gmt, str):
            try:
                published = datetime.strptime(gmt.strip(), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                published = None
        if published is None:
            local = item.get("post_date")
            if isinstance(local, str):
                published = parse_gpb_listing_date(local)
        cards.append(
            RawItem(
                url=url,
                title=clean_text(title) if isinstance(title, str) else "",
                published_at=published,
            )
        )
    return tuple(cards)


def is_browser_user_agent(value: str) -> bool:
    """Return True when a User-Agent string identifies a browser (SPEC-020 FR-11).

    Args:
        value: User-Agent string.

    Returns:
        True for a browser string such as Chrome/Firefox/Safari; False for an honest project UA.

    Notes:
        SPEC-018 sent browser headers because one site refused a bare client; SPEC-020 overrides that with an
        honest UA naming the project and a contact. A browser string is rejected at config validation, never sent.
    """
    lowered = value.lower()
    return any(token in lowered for token in ("mozilla/", "applewebkit", "chrome/", "gecko"))


# ---------------------------------------------------------------- SPEC-023 FR-1 mechanisms
#
# Three outlets stop short of the 2026-10-01 window for three different reasons, so each gets its own bounded
# walk (SPEC-023 §1). What they share is the shape of the answer: a position that moves in one direction, a
# hard request cap, and a grace rule that ends the walk on *consecutive* old articles rather than on the first
# one. Nothing here decides when to stop — that is the walk's job in `application/backfill.py`.

# Imedi's `/archive` does paginate: `?page=N` serves twenty dated cards per page (measured 2026-12-05:
# `?page=120` reached 2026-11-19 and `?page=300` reached 2026-11-07). Cards only — no article page is
# requested, per George's A2, so the walk costs one request per twenty publications.
IMEDI_ARCHIVE_PATH = "/archive"


def imedi_archive_url(base_url: str, page_number: int) -> str:
    """Return the Imedi archive-page URL for a page number (SPEC-023 FR-1).

    Args:
        base_url: Imedi origin, e.g. ``https://imedi.ge``.
        page_number: One-based page number.

    Returns:
        ``<origin>/archive?page=<n>``. Page 1 is also reachable as plain ``/archive``.

    Notes:
        ``/archive/page/2`` answers 200 with the "no news found" template and zero cards (measured
        2026-12-05), so the query form is the only pagination this site actually serves.
    """
    return f"{base_url.rstrip('/')}{IMEDI_ARCHIVE_PATH}?page={page_number}"


def parse_imedi_cards(
    fragment: str, *, base_url: str, link_pattern: str = "/ge/"
) -> tuple[RawItem, ...]:
    """Parse one Imedi archive page into dated cards (SPEC-023 FR-1).

    Args:
        fragment: HTML of the archive page.
        base_url: Imedi origin, for resolving relative links.
        link_pattern: Regular expression an article href must match.

    Returns:
        Cards in page order, de-duplicated by URL, each with the stamp the card shows.

    Notes:
        Imedi's article pages carry no machine-readable date at all (``parse_article_date`` returns None on
        them), so the card's own stamp is the only publication date this outlet offers, and the walk stores it.
    """
    return parse_listing(fragment, base_url=base_url, link_pattern=link_pattern)


# Imedi's robots.txt declares `Sitemap: https://imedi.ge/sitemap.xml`, and that sitemap is the one listing that
# still reaches October: measured 2026-12-06, 1.59 MB, 5,013 `<url>` entries, 5,000 article ids 476,269…485,817,
# `lastmod` running 2026-10-05 … 2026-12-06. Its `/archive` cannot go there — page 199 is its last real page
# (SPEC-023 §10) — so the sitemap is the discovery mechanism and the article page supplies the date (FR-16).
IMEDI_SITEMAP_PATH = "/sitemap.xml"

# The article page's own publication stamp, measured on 15 pages on 2026-12-06 (SPEC-023 §10.1): the byline
# element `<button>უკან</button><span class="text-xs leading-4 font-semibold text-ink-200">05 ოქტომბერი 2026,
# 21:26</span>` sitting directly above the `<h1>`, and the same string inside the page payload as
# `{"publishedAt":"05 ოქტომბერი 2026, 21:26","locale":"ka"}`. Both say the same thing on every page measured,
# so the page *is* a date source — which the archive walk could not use, because A2 kept it to cards.
IMEDI_STAMP_CLASS = "text-xs leading-4 font-semibold text-ink-200"
IMEDI_BYLINE_PREFIX = "უკან</button>"
_IMEDI_PAYLOAD_STAMP = re.compile(r'\\?"publishedAt\\?"\s*:\s*\\?"([^"\\]+)')
_IMEDI_BYLINE = re.compile(
    re.escape(IMEDI_BYLINE_PREFIX)
    + rf'<span[^>]*class="[^"]*{re.escape(IMEDI_STAMP_CLASS)}[^"]*"[^>]*>(.*?)</span>',
    re.DOTALL,
)
# An id Imedi no longer serves answers 200 with this template and nothing else (measured 2026-12-06, id 482,398).
IMEDI_ABSENT_MARKER = "სიახლე ვერ მოიძებნა"


def imedi_sitemap_url(base_url: str) -> str:
    """Return Imedi's sitemap URL (SPEC-023 FR-16).

    Args:
        base_url: Imedi origin, e.g. ``https://imedi.ge``.

    Returns:
        ``<origin>/sitemap.xml``, the address the outlet's own robots.txt declares.
    """
    return f"{base_url.rstrip('/')}{IMEDI_SITEMAP_PATH}"


def parse_imedi_stamp(page: str) -> datetime | None:
    """Return an Imedi article page's own publication stamp, as a naive UTC datetime (SPEC-023 FR-16.1).

    Args:
        page: Article HTML.

    Returns:
        Naive UTC datetime at minute precision, or None when the page does not date itself.

    Notes:
        The stamp is `05 ოქტომბერი 2026, 21:26` — full Georgian month name, comma, Tbilisi local time — and the
        page carries it twice: in the payload's ``publishedAt`` field and in the byline span above the headline.
        The payload is read first because it is the page's own field and appears exactly once (measured 15/15);
        the byline must then *agree* when it carries a stamp at all, because two renderings that disagree are
        not something this pipeline may choose between (FR-9: never guess). Minute precision is all the page
        offers, which is what FR-16.1 records.
    """
    match = _IMEDI_PAYLOAD_STAMP.search(page)
    if match is None:
        return None
    parsed = parse_ka_date(match.group(1))
    if parsed is None:
        return None
    byline = _IMEDI_BYLINE.search(page)
    if byline is not None:
        visible = parse_ka_date(clean_text(byline.group(1)))
        if visible is not None and visible != parsed:
            return None
    return parsed


def imedi_article_absent(page: str) -> bool:
    """Return True when a 200 response is Imedi's "news not found" template rather than an article.

    Args:
        page: Article HTML.

    Returns:
        True when the page carries no ``publishedAt`` and is the absent-article template.

    Notes:
        Measured 2026-12-06: id 482,398 answers **200** with `<title>სიახლე ვერ მოიძებნა</title>`, no
        ``publishedAt``, no ``<time>``, no ``datetime=`` and no prose. Storing it would invent a publication and
        counting it undated would inflate the undated share, so the walk counts it as a hole in the id space
        instead (FR-16.2), exactly as it counts a 404 on the other two id walks.
    """
    return _IMEDI_PAYLOAD_STAMP.search(page) is None and IMEDI_ABSENT_MARKER in page


# SPEC-023 FR-17 (D-054): route A's discovery source is a **saved** CDX list, never a live index query. The
# response was requested with `fl=original,timestamp,statuscode`, so a line is `<url> <14-digit timestamp>
# <status>`, and the status `-` means the archive listed the URL without a status code for that capture. The
# timestamp is a *capture* stamp and is never a publication date (FR-17.2); the walk reads the page for that.
CDX_LINE_FIELDS = 3
_IMEDI_CDX_ID = re.compile(r"/(\d{6})(?=[-/])")


def parse_cdx_article_urls(
    text: str, *, lowest_id: int, highest_id: int
) -> tuple[tuple[int, str], ...]:
    """Return one live URL per Imedi article id inside a band, newest id first (SPEC-023 FR-17).

    Args:
        text: The saved CDX response body, one `<url> <timestamp> <status>` record per line.
        lowest_id: Smallest article id to keep (inclusive).
        highest_id: Largest article id to keep (inclusive).

    Returns:
        ``(id, url)`` pairs, one per id, ordered by id descending.

    Notes:
        One URL per id is deliberate. The archive lists an article under several forms (a truncated slug, the
        exact slug, the `www.` host and the bare host), and fetching two forms of one article would spend a
        request to rediscover a row the walk already stored.

        Among one id's forms the **exact slug wins over a truncated one**, because SPEC-023 §10.2.1 measured
        that only the exact slug serves an article: every other shape answers 200 with a Next.js shell that
        carries no `<h1>`, no stamp and no prose. The archive's own status code is the next criterion (a 200
        capture is evidence the page existed), then the bare host, because two hosts are two origins with two
        robots files and two request clocks, and one of them is enough.

        The band is an argument, not a constant: route A covers the ids the sitemap route cannot reach, and
        which ids those are is a measurement of the id space, not of this parser.
    """
    candidates: dict[int, list[tuple[str, str]]] = {}
    for raw in text.splitlines():
        fields = raw.split()
        if len(fields) != CDX_LINE_FIELDS:
            continue
        url, _stamp, status = fields
        match = _IMEDI_CDX_ID.search(url)
        if match is None:
            continue
        identifier = int(match.group(1))
        if not lowest_id <= identifier <= highest_id:
            continue
        candidates.setdefault(identifier, []).append((status, url))

    pairs: list[tuple[int, str]] = []
    for identifier in sorted(candidates, reverse=True):
        forms = candidates[identifier]
        # `min` with a key, not a hand-rolled loop: the ordering is the documented rule and nothing else.
        _status, url = min(
            forms,
            key=lambda form: (
                form[1].rstrip("/").endswith("-"),  # False (an exact slug) sorts first
                form[0] != "200",  # a real capture sorts before one without a status
                "//www." in form[1],  # one origin, not two
                -len(form[1]),  # the fuller slug
                form[1],  # and a total order, so two runs cannot disagree
            ),
        )
        pairs.append((identifier, url))
    return tuple(pairs)


# TV Pirveli's listing does not paginate, but its CMS sitemap lists every article URL with an id in the path.
# Every `<lastmod>` in it is the same value — the regeneration time — so the date must come from the article
# page (FR-4), and the sitemap is used only to enumerate ids and their slugs.
TVPIRVELI_SITEMAP_PATH = "/_cmssitemap"


def tvpirveli_sitemap_url(base_url: str) -> str:
    """Return TV Pirveli's CMS sitemap URL (SPEC-023 FR-1).

    Args:
        base_url: TV Pirveli origin, e.g. ``https://tvpirveli.ge``.

    Returns:
        ``<origin>/_cmssitemap`` — 3.10 MB, 13,708 ``<url>`` entries measured 2026-12-05.
    """
    return f"{base_url.rstrip('/')}{TVPIRVELI_SITEMAP_PATH}"


def numbered_article_urls(urls: Iterable[str]) -> tuple[tuple[int, str], ...]:
    """Return ``(numeric id, url)`` pairs ordered newest first (SPEC-023 FR-1).

    Args:
        urls: Article URLs, each carrying a numeric id in its path.

    Returns:
        Pairs with the highest id first; URLs without a numeric id are dropped.

    Notes:
        Both id walks need the same two things from a URL: the id, which is the cursor, and the slug, which is
        the only way to request the article. Sorting by id is a cheap approximation of recency that needs no
        per-site pagination logic.
    """
    numbered: list[tuple[int, str]] = []
    seen: set[int] = set()
    for url in urls:
        match = re.search(r"/(\d{3,})(?:-|/|$)", url)
        if not match:
            continue
        identifier = int(match.group(1))
        if identifier in seen:
            continue
        seen.add(identifier)
        numbered.append((identifier, url))
    numbered.sort(key=lambda pair: pair[0], reverse=True)
    return tuple(numbered)


# Rustavi 2's `/ka/news` shows the newest 52 items and ignores every pagination parameter (`?page=2`,
# `/page/2`, `/ka/news/all` all re-serve the same head), and its sitemap is stale (`lastmod` 2017, ids ≤ 73,901
# while the site is at 373,643). The article URL takes the id directly, so the id space *is* the archive.
RUSTAVI2_NEWS_PATH = "/ka/news"


def rustavi2_news_url(base_url: str) -> str:
    """Return Rustavi 2's news listing URL, the head-id source (SPEC-023 FR-1).

    Args:
        base_url: Rustavi 2 origin, e.g. ``https://rustavi2.ge``.

    Returns:
        ``<origin>/ka/news``.
    """
    return f"{base_url.rstrip('/')}{RUSTAVI2_NEWS_PATH}"


def rustavi2_article_url(base_url: str, article_id: int) -> str:
    """Return the Rustavi 2 article URL for a numeric id (SPEC-023 FR-1).

    Args:
        base_url: Rustavi 2 origin.
        article_id: Id from the listing, or the walk's cursor.

    Returns:
        ``<origin>/ka/news/<id>`` — the request that also *is* the article.
    """
    return f"{base_url.rstrip('/')}{RUSTAVI2_NEWS_PATH}/{article_id}"


def rustavi2_head_id(listing: str) -> int | None:
    """Return the newest article id visible on Rustavi 2's listing, or None.

    Args:
        listing: HTML of ``/ka/news``.

    Returns:
        The highest id among the listing's article links, or None when the page carries none.

    Notes:
        Read rather than hard-coded: the id space moves ~105-121 ids a day, and a constant would either skip
        publications (too low) or spend requests on empty ids (too high).
    """
    ids = [int(match.group(1)) for match in re.finditer(r"/ka/news/(\d{3,})", listing)]
    return max(ids) if ids else None


# Rustavi 2's robots.txt holds a single `User-agent: Googlebot` group with `Disallow: */date/*` and no `*`
# group. Read literally under RFC 9309 nothing is disallowed for this agent; the project honours the rule
# anyway (SPEC-023 A1) — reading a robots file as inapplicable because a `*` group is missing is exactly the
# cleverness SPEC-020 FR-5 exists to prevent.
RUSTAVI2_HONOURED_DISALLOW = ("/date/",)


def path_is_forbidden(url: str) -> bool:
    """Return True when a URL matches a disallow rule the project honours without being named in it.

    Args:
        url: Absolute URL.

    Returns:
        True for a Rustavi 2 path carrying ``/date/``.

    Notes:
        A guard rather than a walk rule: it is applied to every URL any walk is about to request, so a future
        discovery mechanism that starts producing such links is stopped by the same code.
    """
    from urllib.parse import urlparse

    path = urlparse(url).path
    return any(fragment in path for fragment in RUSTAVI2_HONOURED_DISALLOW)
