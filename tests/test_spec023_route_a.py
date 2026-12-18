"""SPEC-023 FR-17 tests (route A): a saved archive list, replayed at the live outlet.

Written before implementation. Five properties are pinned, each from the requirement text:

* FR-17 — the discovery source is a **file on disk**, every listed URL is fetched at the outlet that owns it,
  every stored row carries ``discovery_source = 'archive'``, the cursor is an index into the list, and the archive
  host itself is never requested;
* FR-17.1 — a listed page that is now the absent template is a hole, counted apart from a URL the walk did not
  reach, and never stored as an undated row;
* FR-17.2 — the publication's date is the page's own stamp; the archive's capture timestamp is never one;
* FR-17.3 — archive rows leave the pilot's denominators, and the two populations are counted separately;
* FR-17.4 — five mid-band ids are replayed before the first walk, once, and their outcome is recorded.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from gtaf.application.backfill import (
    BackfillCursor,
    backfill_source,
    save_archive_list,
    save_cursor,
)
from gtaf.application.ingest_web import store_article
from gtaf.domain.web import (
    DISCOVERY_SOURCE_ARCHIVE,
    DISCOVERY_SOURCE_NATIVE,
    WebFetchError,
    WebSource,
    parse_cdx_article_urls,
)
from gtaf.infrastructure.db import connect
from gtaf.infrastructure.repository import DuckDBRepository

START = date(2026, 10, 1)
MOMENT = datetime(2026, 12, 10, 12, 0)
PERMISSIVE_ROBOTS = "User-agent: *\nAllow: /\n"
IMEDI_PROSE = (
    "ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის და საკმარისად "
    "გრძელია იმისთვის, რომ ამონაწერის წესები მას სრულ ტექსტად აღიარებდეს."
)
# No publishedAt, no <time>, no datetime= — the recogniser's shape for "news not found" (A1, FR-16.2).
ABSENT_PAGE = (
    "<html><head><title>სიახლე ვერ მოიძებნა</title></head>"
    "<body><p>გვერდი ვერ მოიძებნა.</p></body></html>"
)


def imedi_article_page(stamp: str, *, prose: str = IMEDI_PROSE) -> str:
    """Return an Imedi article page carrying only the payload stamp and one prose paragraph."""
    return (
        "<title>იმედის სიახლე</title>"
        '<div><button>უკან</button><span class="text-xs leading-4 font-semibold text-ink-200">'
        f"{stamp}</span></div>"
        f'<div class="article-content"><p>{prose}</p></div>'
        '<script>self.__next_f.push([1,"{\\"publishedAt\\":\\"'
        + stamp
        + '\\",\\"locale\\":\\"ka\\"}"])</script>'
    )


def cdx_line(url: str, *, stamp: str = "20261012120000", status: str = "200") -> str:
    """Return one saved CDX record in the shape the archive answered with (url, timestamp, status)."""
    return f"{url} {stamp} {status}"


def imedi_url(identifier: int, slug: str = "story") -> str:
    """Return an Imedi article URL in the archived (live-site) form."""
    return f"https://imedi.ge/ge/politika/{identifier}/{slug}"


def source(**overrides: object) -> WebSource:
    """Return the configured Imedi source."""
    values: dict[str, object] = {
        "source_id": "imedi",
        "name_en": "Imedi",
        "leaning": "pro-government",
        "base_url": "https://imedi.ge",
        "access_mode": "full",
        "kind": "listing",
        "listing_url": "https://imedi.ge/archive",
        "active": True,
        "feasibility_verdict": "feasible",
        "link_pattern": "/ge/",
    }
    values.update(overrides)
    return WebSource(**values)  # type: ignore[arg-type]


class FakeFetcher:
    """Fetcher over canned pages, with robots rules and a record of every request."""

    def __init__(
        self,
        pages: dict[str, str] | None = None,
        *,
        blocked_paths: tuple[str, ...] = (),
        robots: str = PERMISSIVE_ROBOTS,
    ) -> None:
        self.pages = pages or {}
        self.blocked_paths = blocked_paths
        self._robots = robots
        self.get_calls: list[str] = []

    def get(self, url: str, *, timeout: int = 30) -> str:
        self.get_calls.append(url)
        if url not in self.pages:
            raise WebFetchError(f"no canned page for {url}", status=404)
        return self.pages[url]

    def allowed(self, url: str) -> bool:
        return not any(path in url for path in self.blocked_paths)

    def robots_text(self, url: str) -> str | None:
        return self._robots


class RecordingStore:
    """Store that records the rows a walk writes and the bookkeeping calls it makes."""

    def __init__(self, *, dedupe: bool = False) -> None:
        self.rows: list[tuple[object, ...]] = []
        self.run_calls: list[dict[str, object]] = []
        self._dedupe = dedupe
        self._seen: set[str] = set()

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        self.rows.append(row)
        return 1

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        if not self._dedupe:
            return None
        if body_hash in self._seen:
            return "an earlier publication"
        self._seen.add(body_hash)
        return None

    def record_source_run(self, **kwargs: object) -> None:
        self.run_calls.append(kwargs)


def write_list(tmp_path: Path, lines: tuple[str, ...], *, name: str = "list.txt") -> Path:
    """Write a saved CDX list and return its path."""
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_fr17_parser_keeps_one_url_per_id_and_prefers_the_exact_slug() -> None:
    """FR-17: one URL per id — the exact slug beats the truncated one, which serves only a shell."""
    exact = imedi_url(477001, "irakli-kobakhidze-natsmodzraobis-danashaulebis-shekhseneba")
    text = "\n".join(
        (
            cdx_line(imedi_url(477001, "irakli-kobakhidze-natsmodzraobis-"), status="200"),
            cdx_line(exact),
            cdx_line(f"https://www.imedi.ge/ge/politika/477001/{exact.rsplit('/', 1)[-1]}"),
            cdx_line(imedi_url(477002, "mamuka-tsotseria")),
        )
    )
    pairs = parse_cdx_article_urls(text, lowest_id=477000, highest_id=480999)

    assert [identifier for identifier, _url in pairs] == [477002, 477001]
    assert dict(pairs)[477001] == exact


def test_fr17_parser_drops_ids_outside_the_band_and_unparsable_lines() -> None:
    """The band is an argument: an id outside it is not this route's business, and junk is skipped."""
    text = "\n".join(
        (
            cdx_line(imedi_url(475599, "too-old")),
            cdx_line(imedi_url(475600, "at-low-edge")),
            cdx_line(imedi_url(480815, "at-high-edge")),
            cdx_line(imedi_url(480816, "too-new")),
            "not a cdx line",
            "https://imedi.ge/ge/politika/no-id-here 20261012120000 200",
        )
    )
    pairs = parse_cdx_article_urls(text, lowest_id=475600, highest_id=480815)

    assert [identifier for identifier, _url in pairs] == [480815, 475600]


def test_fr17_save_archive_list_is_idempotent_and_records_a_digest(tmp_path: Path) -> None:
    """FR-17's list is a saved file with a sidecar: the same bytes are stored once, with their sha256."""
    text = cdx_line(imedi_url(477001))
    first, written = save_archive_list(tmp_path, text, saved_at=MOMENT, details={"ids": 1})
    again, written_again = save_archive_list(tmp_path, text, saved_at=MOMENT, details={"ids": 1})

    assert written is True
    assert written_again is False
    assert first == again
    assert first.read_text(encoding="utf-8") == text
    payload = first.with_suffix(".json").read_text(encoding="utf-8")
    assert '"sha256"' in payload
    assert '"ids": 1' in payload


def _run(
    tmp_path: Path,
    list_path: Path,
    fetcher: FakeFetcher,
    store: RecordingStore,
    **kwargs: object,
):
    """Run route A over one saved list with the defaults a CLI run uses."""
    options: dict[str, object] = {
        "start": START,
        "max_requests": 50,
        "cursor_path": tmp_path / "imedi-archive-list.json",
        "now": MOMENT,
        "mechanism": "imedi-archive-list",
        "list_path": list_path,
    }
    options.update(kwargs)
    return backfill_source(source(), fetcher, store, **options)  # type: ignore[arg-type]


def test_fr17_walk_stores_archive_rows_and_marks_their_provenance(tmp_path: Path) -> None:
    """FR-17: each listed URL is fetched at the live outlet and stored as ``archive``-discovered."""
    first, second = imedi_url(476250, "a"), imedi_url(476252, "b")
    list_path = write_list(tmp_path, (cdx_line(first), cdx_line(second)))
    fetcher = FakeFetcher(
        {
            first: imedi_article_page("01 ოქტომბერი 2026, 09:00"),
            second: imedi_article_page("02 ოქტომბერი 2026, 09:00"),
        }
    )
    store = RecordingStore()

    result = _run(tmp_path, list_path, fetcher, store)

    assert result.stored == 2
    assert result.complete is True
    assert [row[10] for row in store.rows] == [
        DISCOVERY_SOURCE_ARCHIVE,
        DISCOVERY_SOURCE_ARCHIVE,
    ]
    # FR-17: the archive supplies the list, never the text — no request leaves the outlet.
    assert all(call.startswith("https://imedi.ge/") for call in fetcher.get_calls)
    assert not any("web.archive.org" in call for call in fetcher.get_calls)


def test_fr17_1_absent_template_is_a_hole_counted_apart_from_an_unreached_url(
    tmp_path: Path,
) -> None:
    """FR-17.1: a listed page now serving the not-found template is a hole, never an undated row."""
    present, dead = imedi_url(476250, "a"), imedi_url(476252, "b")
    list_path = write_list(tmp_path, (cdx_line(present), cdx_line(dead)))
    fetcher = FakeFetcher(
        {
            present: imedi_article_page("01 ოქტომბერი 2026, 09:00"),
            dead: ABSENT_PAGE,
        }
    )
    store = RecordingStore()

    result = _run(tmp_path, list_path, fetcher, store)

    assert result.stored == 1
    assert result.absent_pages == 1  # a hole in the recovered set
    assert result.gaps == 0  # and not a 404 on the id space
    assert result.undated == 0
    assert len(store.rows) == 1


def test_fr17_2_date_comes_from_the_page_never_from_the_capture_timestamp(tmp_path: Path) -> None:
    """FR-17.2: the archive's capture stamp is not a publication date, even when it is the only one in reach."""
    url = imedi_url(476250, "a")
    list_path = write_list(tmp_path, (cdx_line(url, stamp="20261012120000"),))
    fetcher = FakeFetcher({url: imedi_article_page("05 ოქტომბერი 2026, 21:26")})
    store = RecordingStore()

    result = _run(tmp_path, list_path, fetcher, store)

    assert result.stored == 1
    assert store.rows[0][4].date() == date(2026, 10, 5)
    assert result.earliest == date(2026, 10, 5)


def test_fr17_2_a_page_without_a_stamp_is_undated_not_dated_by_the_capture(tmp_path: Path) -> None:
    """FR-17.2's other half: no stamp and not the absent template is undated, and stays visible as such."""
    url = imedi_url(476250, "a")
    list_path = write_list(tmp_path, (cdx_line(url, stamp="20261012120000"),))
    fetcher = FakeFetcher({url: f"<html><body><p>{IMEDI_PROSE}</p></body></html>"})
    store = RecordingStore()

    result = _run(tmp_path, list_path, fetcher, store)

    assert result.undated == 1
    assert store.rows[0][4] is None
    assert result.earliest is None


def test_fr17_walk_is_resumable_from_the_cursor_position(tmp_path: Path) -> None:
    """FR-17's cursor is an index into the list: a resume reads the rest, not the list again."""
    first, second, third = (
        imedi_url(identifier, "story") for identifier in (476250, 476252, 476254)
    )
    list_path = write_list(tmp_path, (cdx_line(first), cdx_line(second), cdx_line(third)))
    fetcher = FakeFetcher(
        {
            first: imedi_article_page("01 ოქტომბერი 2026, 09:00"),
            second: imedi_article_page("02 ოქტომბერი 2026, 09:00"),
            third: imedi_article_page("03 ოქტომბერი 2026, 09:00"),
        }
    )
    store = RecordingStore()
    save_cursor(
        tmp_path / "imedi-archive-list.json",
        BackfillCursor(
            source_id="imedi-archive-list",
            next_position=2,
            requests_total=2,  # a previous run spent two requests, so the probe is not replayed
            updated_at=MOMENT.isoformat(),
        ),
    )

    result = _run(tmp_path, list_path, fetcher, store)

    assert result.stored == 1
    # The list is ordered newest id first, so index 2 of (476254, 476252, 476250) is the 476250 article.
    assert fetcher.get_calls == [first]
    assert result.archive_probe == ()


def test_fr17_walk_without_a_saved_list_stops_before_a_request(tmp_path: Path) -> None:
    """FR-17: no saved list, no walk — the route never falls back to a live index query."""
    fetcher = FakeFetcher({})
    store = RecordingStore()

    result = _run(tmp_path, tmp_path / "missing.txt", fetcher, store)

    assert result.stopped is True
    assert "no saved CDX list" in (result.stopped_reason or "")
    assert fetcher.get_calls == []
    assert result.requests == 0


def test_fr17_walk_skips_a_robots_disallowed_url_without_requesting_it(tmp_path: Path) -> None:
    """FR-17 keeps the polite read: a disallowed URL is counted, never fetched."""
    url = imedi_url(476250, "a")
    list_path = write_list(tmp_path, (cdx_line(url),))
    fetcher = FakeFetcher({}, blocked_paths=("/ge/politika/476250/",))
    store = RecordingStore()

    result = _run(tmp_path, list_path, fetcher, store)

    assert result.robots_blocked == 1
    assert fetcher.get_calls == []
    assert store.rows == []


def test_fr17_4_five_mid_band_ids_are_replayed_before_the_first_walk(tmp_path: Path) -> None:
    """FR-17.4: the first run probes five mid-band ids, records their outcome, and stores nothing for them."""
    identifiers = [477000, 477200, 477400, 477600, 477800, 478000, 478200, 478400]
    urls = [imedi_url(identifier, "story") for identifier in identifiers]
    list_path = write_list(tmp_path, tuple(cdx_line(url) for url in urls))
    fetcher = FakeFetcher({url: imedi_article_page("12 ოქტომბერი 2026, 09:00") for url in urls})
    store = RecordingStore()

    result = _run(tmp_path, list_path, fetcher, store)

    assert len(result.archive_probe) == 5
    assert all("dated 2026-10-12" in line for line in result.archive_probe)
    # The probe reads five pages before the walk starts, and the walk then reads the same five again: the probe is
    # a measurement of the band, not a shortcut that skips the rows it looked at.
    assert len(store.rows) == len(identifiers)
    assert result.requests == 5 + len(identifiers)


def test_fr17_4_the_probe_is_not_replayed_on_a_later_run(tmp_path: Path) -> None:
    """A resumed run does not pay for the probe again: its outcome is already recorded and its cursor advanced."""
    identifiers = [477000, 477200, 477400, 477600, 477800]
    urls = [imedi_url(identifier, "story") for identifier in identifiers]
    list_path = write_list(tmp_path, tuple(cdx_line(url) for url in urls))
    fetcher = FakeFetcher({url: imedi_article_page("12 ოქტომბერი 2026, 09:00") for url in urls})
    store = RecordingStore()

    first = _run(tmp_path, list_path, fetcher, store)
    second = _run(tmp_path, list_path, fetcher, RecordingStore())

    assert len(first.archive_probe) == 5
    assert second.archive_probe == ()
    assert second.stored == 0  # the list is walked out
    assert second.complete is True


def test_fr17_3_store_article_records_the_provenance_it_is_given() -> None:
    """FR-17.3's fact travels on the row: the upsert carries the provenance as its eleventh field."""
    store = FakeStoreForArticle()

    store_article(
        source(),
        url=imedi_url(476250, "a"),
        title="",
        page=imedi_article_page("01 ოქტომბერი 2026, 09:00"),
        published_at=None,
        moment=MOMENT,
        store=store,
        discovery_source=DISCOVERY_SOURCE_ARCHIVE,
    )
    store_article(
        source(),
        url=imedi_url(476252, "b"),
        title="",
        page=imedi_article_page("02 ოქტომბერი 2026, 09:00"),
        published_at=None,
        moment=MOMENT,
        store=store,
    )

    assert [row[10] for row in store.rows] == [DISCOVERY_SOURCE_ARCHIVE, DISCOVERY_SOURCE_NATIVE]


class FakeStoreForArticle(RecordingStore):
    """Recording store that only implements what ``store_article`` needs."""


def _insert(conn, publication_id: str, *, discovery_source: str | None = None) -> None:
    """Insert one dated imedi publication, optionally forcing a provenance (else the column default)."""
    columns = "publication_id, source_id, url, title, published_at, body_chars, fetched_at"
    values: list[object] = [
        publication_id,
        "imedi",
        f"https://imedi.ge/ge/politika/{publication_id}/story",
        "სათაური",
        "2026-11-10 12:00:00",
        0,
        "2026-12-10 00:00:00",
    ]
    if discovery_source is None:
        conn.execute(f"INSERT INTO publications ({columns}) VALUES (?, ?, ?, ?, ?, ?, ?)", values)
    else:
        conn.execute(
            f"INSERT INTO publications ({columns}, discovery_source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [*values, discovery_source],
        )


def test_fr17_3_migration_defaults_every_existing_row_to_native(initialized_db: Path) -> None:
    """Migration 020 adds the column with ``native`` as the default, so no stored row needs a backfill."""
    conn = connect(initialized_db)
    try:
        _insert(conn, "imedi-native-default")
        _insert(conn, "imedi-archive-explicit", discovery_source=DISCOVERY_SOURCE_ARCHIVE)
        stored = dict(
            conn.execute("SELECT publication_id, discovery_source FROM publications").fetchall()
        )
    finally:
        conn.close()

    assert stored["imedi-native-default"] == DISCOVERY_SOURCE_NATIVE
    assert stored["imedi-archive-explicit"] == DISCOVERY_SOURCE_ARCHIVE


def test_fr17_3_pilot_window_excludes_archive_rows_by_default(initialized_db: Path) -> None:
    """FR-17.3, D-053: the pilot's denominator is native-only, and the recovered rows stay reachable on request."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _insert(conn, "imedi-native-1")
        _insert(conn, "imedi-archive-1", discovery_source=DISCOVERY_SOURCE_ARCHIVE)

        pilot = repo.list_window_publications(start=date(2026, 10, 1), end=date(2026, 11, 30))
        everything = repo.list_window_publications(
            start=date(2026, 10, 1), end=date(2026, 11, 30), sources=None
        )
    finally:
        conn.close()

    assert [row.publication_id for row in pilot] == ["imedi-native-1"]
    assert {row.publication_id for row in everything} == {"imedi-native-1", "imedi-archive-1"}


def test_fr17_3_the_two_populations_are_counted_separately(initialized_db: Path) -> None:
    """FR-17.3: the coverage block reports the pilot's rows and the recovered ones as two facts."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _insert(conn, "imedi-native-1")
        _insert(conn, "imedi-native-2")
        _insert(conn, "imedi-archive-1", discovery_source=DISCOVERY_SOURCE_ARCHIVE)

        counts = repo.discovery_source_counts(source_id="imedi")
    finally:
        conn.close()

    assert counts == (
        ("imedi", DISCOVERY_SOURCE_ARCHIVE, 1),
        ("imedi", DISCOVERY_SOURCE_NATIVE, 2),
    )
