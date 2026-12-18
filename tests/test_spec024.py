"""SPEC-024 daily web collection tests.

Every test is named from the examples table (`test_<fr>_<case>`), and none touches the network: the
fetcher and the walk are fakes, the store is an in-memory stub, and the body cache is a temporary
directory. The health record, the marker file and the two alert documents are written to ``tmp_path``,
never to the repository's own ``data/`` or ``docs/`` (a test may not leave the only writer's state or
the status page altered).
"""

from __future__ import annotations

import contextlib
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import gtaf.application.collection_health as collection_health
from gtaf.application.backfill import BackfillResult
from gtaf.application.collection_health import (
    ALERT_DAYS_WITHOUT_SUCCESS,
    ALERT_FAILURE_THRESHOLD,
    WARNING_LINE_PREFIX,
    conclude_run,
    read_health,
)
from gtaf.application.daily_web import (
    BUSIEST_MEASURED_DAY,
    DAILY_LISTING_LIMIT,
    DEFAULT_MAX_REQUESTS_PER_RUN,
    MIN_DAILY_DELAY,
    BudgetedFetcher,
    RequestBudget,
    RequestBudgetExhausted,
    daily_exit_code,
)
from gtaf.application.daily_web import run_daily as _run_daily
from gtaf.domain.web import SiteDownError, WebSource, publication_id
from gtaf.infrastructure.web_body_cache import WebBodyCache
from gtaf.presentation.daily_summary import render_daily_summary

NOW = datetime(2026, 12, 10, 3, 0)  # 07:00 in Tbilisi: a collection run before the working day
WANTED_FROM = date(2026, 12, 9)  # the run wants coverage through yesterday

LISTING_POSTV = "https://postvmedia.ge/?cat=18"
ARTICLE_POSTV = "https://postvmedia.ge/?p=25788"
LISTING_IMEDI = "https://imedi.ge/archive"
CARD_IMEDI = "https://imedi.ge/ge/news/998877"

PROSE = (
    "<p>ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის.</p>"
)


def make_source(**overrides: object) -> WebSource:
    """Return a POSTV-shaped source, overridable per test."""
    defaults: dict[str, object] = dict(
        source_id="postv",
        name_en="POSTV",
        leaning="pro-government",
        base_url="https://postvmedia.ge",
        access_mode="full",
        kind="listing",
        listing_url=LISTING_POSTV,
        link_pattern=r"\?p=\d+",
        feasibility_verdict="feasible",
    )
    defaults.update(overrides)
    return WebSource(**defaults)  # type: ignore[arg-type]


def make_imedi(**overrides: object) -> WebSource:
    """Return Imedi's archive source: cards only in the listing, prose only on the article page."""
    defaults: dict[str, object] = dict(
        source_id="imedi",
        name_en="Imedi",
        leaning="pro-government",
        base_url="https://imedi.ge",
        access_mode="full",
        kind="listing",
        listing_url=LISTING_IMEDI,
        link_pattern=r"/ge/",
        feasibility_verdict="feasible",
    )
    defaults.update(overrides)
    return WebSource(**defaults)  # type: ignore[arg-type]


class FakeFetcher:
    """A page fetcher that answers from a dict and records every request."""

    def __init__(
        self,
        *,
        robots: str | None = "User-agent: *\nAllow: /\n",
        pages: dict[str, str] | None = None,
        errors: dict[str, Exception] | None = None,
        forbidden: tuple[str, ...] = (),
    ) -> None:
        self.robots = robots
        self.pages = pages or {}
        self.errors = errors or {}
        self.forbidden = set(forbidden)
        self.get_calls: list[str] = []
        self.robots_calls: list[str] = []

    def get(self, url: str, *, timeout: int = 30) -> str:
        self.get_calls.append(url)
        if url in self.errors:
            raise self.errors[url]
        if url not in self.pages:
            raise SiteDownError(f"no synthetic page for {url}")
        return self.pages[url]

    def allowed(self, url: str) -> bool:
        return url not in self.forbidden

    def robots_text(self, url: str) -> str | None:
        self.robots_calls.append(url)
        return self.robots


class FakeStore:
    """In-memory publication store: the slice the daily run reads and writes."""

    def __init__(self, *, newest: dict[str, datetime] | None = None) -> None:
        self.rows: list[tuple[object, ...]] = []
        self.newest: dict[str, datetime] = dict(newest or {})
        self.run_calls: list[dict[str, object]] = []

    def upsert_publication(self, row: tuple[object, ...]) -> int:
        self.rows.append(row)
        source_id = str(row[1])
        published = row[4]
        if isinstance(published, datetime):
            current = self.newest.get(source_id)
            if current is None or published > current:
                self.newest[source_id] = published
        return 1

    def latest_publication_date(self, *, source_id: str) -> datetime | None:
        return self.newest.get(source_id)

    def set_publication_date(self, publication_id: str, published_at: datetime) -> int:
        return 0

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        return ()

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        return None

    def record_source_run(self, **kwargs: object) -> None:
        self.run_calls.append(kwargs)

    def list_publication_urls(
        self, *, source_id: str, start: date | None = None, end: date | None = None
    ) -> tuple[tuple[str, str, date], ...]:
        return ()

    def list_publication_topics(self) -> tuple[tuple[str, int], ...]:
        return ()


class WalkSpy:
    """Records what the daily run asked the outlet's own walk to do (SPEC-023 FR-1)."""

    def __init__(
        self,
        *,
        complete: bool = True,
        write_cursor: bool = False,
        stalled_reason: str | None = None,
        spend_requests: int = 0,
    ) -> None:
        self.complete = complete
        self.write_cursor = write_cursor
        self.stalled_reason = stalled_reason
        self.spend_requests = spend_requests
        self.calls: list[dict[str, object]] = []

    def __call__(
        self,
        source: WebSource,
        fetcher: object,
        store: object,
        *,
        start: date,
        max_requests: int,
        cursor_path: Path,
        now: datetime | None = None,
        body_cache: object | None = None,
        logger: logging.Logger | None = None,
    ) -> BackfillResult:
        self.calls.append(
            {
                "source_id": source.source_id,
                "start": start,
                "max_requests": max_requests,
                "cursor_path": cursor_path,
            }
        )
        if self.write_cursor:
            cursor_path.parent.mkdir(parents=True, exist_ok=True)
            cursor_path.write_text('{"source_id": "postv"}', encoding="utf-8")
        for _ in range(self.spend_requests):
            with contextlib.suppress(Exception):
                fetcher.get("https://postvmedia.ge/?p=25700")  # type: ignore[attr-defined]
        return BackfillResult(
            source_id=source.source_id,
            mechanism="postv-id",
            complete=self.complete,
            stalled_reason=self.stalled_reason,
        )


def listing(*hrefs: str) -> str:
    """Return a synthetic listing page linking to the given article URLs."""
    return "".join(
        f'<a href="{href}"><h3>მთავრობამ ახალი კანონპროექტი წარადგინა {index}</h3></a>'
        for index, href in enumerate(hrefs)
    )


def run_daily(sources, fetcher, store, cache, *, walk=None, **kwargs):
    """Call the daily run with a walk spy unless the test supplies its own.

    No test reaches the network, and the outlet's own walk is the one part of the daily run that would
    (SPEC-023 FR-1) — so the default here is a spy that records the request and stores nothing.
    """
    return _run_daily(sources, fetcher, store, cache, walk=walk or WalkSpy(), **kwargs)


def health_paths(tmp_path: Path) -> dict[str, Path]:
    """The four runtime documents FR-10 and FR-10.1 write, all inside ``tmp_path``."""
    return {
        "health_path": tmp_path / "data" / "collection-health.json",
        "marker_path": tmp_path / "data" / "COLLECTION-ALERT.txt",
        "alerts_md": tmp_path / "ALERTS.md",
        "status_doc": tmp_path / "docs" / "STATUS.md",
    }


def conclude(paths: dict[str, Path], *, outcome: str, now: datetime, logger=None):
    """Run the health/alert bookkeeping one run performs (FR-10)."""
    return conclude_run(outcome=outcome, now=now, logger=logger, **paths)


# --- E1 / FR-1: bodies cached at discovery -------------------------------------------------------


def test_fr1_daily_caches_the_body_it_stored(tmp_path: Path) -> None:
    """E1: one new article on the listing is stored *and* its body lands in the cache."""
    source = make_source()
    fetcher = FakeFetcher(pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE})
    store = FakeStore()
    cache = WebBodyCache(tmp_path / "web-body")

    run = run_daily((source,), fetcher, store, cache, now=NOW, cursor_dir=tmp_path / "cursors")

    assert [row[1] for row in store.rows] == ["postv"]
    assert cache.read(publication_id("postv", ARTICLE_POSTV)) is not None
    assert run.sources[0].bodies_cached == 1
    assert run.outcome == "success"


def test_fr1_daily_requests_the_listing_and_the_article_once(tmp_path: Path) -> None:
    """FR-1: one request per publication, no second pass over the same page later."""
    source = make_source()
    fetcher = FakeFetcher(pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE})

    run_daily(
        (source,),
        fetcher,
        FakeStore(),
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        cursor_dir=tmp_path / "cursors",
    )

    assert fetcher.get_calls.count(ARTICLE_POSTV) == 1


# --- E2 / FR-2: a lock is a normal outcome -------------------------------------------------------


def test_fr2_locked_run_exits_zero() -> None:
    """E2: locked by another writer is exit 0, not an error (FR-2, FR-6)."""
    assert daily_exit_code("locked", None) == 0


def test_fr2_locked_run_writes_no_publication(tmp_path: Path, caplog) -> None:
    """FR-2: a locked run writes nothing at all — the daily job cannot open the database."""
    from gtaf.application.collection_health import record_locked_run

    store = FakeStore()
    paths = health_paths(tmp_path)

    with caplog.at_level(logging.WARNING, logger="gtaf.test.daily"):
        conclusion = record_locked_run(
            now=NOW, logger=logging.getLogger("gtaf.test.daily"), **paths
        )

    assert daily_exit_code("locked", conclusion.alert_reason) == 0
    assert store.rows == []
    events = [record.getMessage() for record in caplog.records]
    assert "collect.skipped_locked" in events
    record = read_health(paths["health_path"])
    assert record.last_outcome == "locked"
    assert record.consecutive_failures == 0
    assert not paths["marker_path"].exists()


def test_fr2_cli_lock_exits_zero(tmp_path: Path, monkeypatch, capsys) -> None:
    """FR-2 through the command line: `ingest-web --daily` exits 0 when the writer is held."""
    import gtaf.cli as cli

    paths = health_paths(tmp_path)
    monkeypatch.setattr(cli, "DAILY_HEALTH_FILE", paths["health_path"])
    monkeypatch.setattr(cli, "DAILY_ALERT_MARKER", paths["marker_path"])
    monkeypatch.setattr(cli, "DAILY_ALERTS_MD", paths["alerts_md"])
    monkeypatch.setattr(cli, "DAILY_STATUS_DOC", paths["status_doc"])

    def locked(*args: object, **kwargs: object) -> None:
        raise cli.DatabaseLockedError("held by a walk")

    monkeypatch.setattr(cli, "connect", locked)

    code = cli.main(
        [
            "ingest-web",
            "--daily",
            "--db",
            str(tmp_path / "unused.duckdb"),
            "--log-dir",
            str(tmp_path / "logs"),
        ]
    )

    assert code == 0
    assert "another writer held the database" in capsys.readouterr().out
    assert read_health(paths["health_path"]).last_outcome == "locked"
    assert not paths["marker_path"].exists()


def test_fr2_next_run_proceeds_after_lock(tmp_path: Path) -> None:
    """E3: the lock is external state — the next run collects normally and says so."""
    source = make_source()
    fetcher = FakeFetcher(pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE})
    store = FakeStore()

    run = run_daily(
        (source,),
        fetcher,
        store,
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        cursor_dir=tmp_path / "cursors",
    )

    assert run.outcome == "success"
    assert len(store.rows) == 1


# --- E4 / E5 / FR-3: catch-up --------------------------------------------------------------------


def test_fr3_catches_up_missed_days(tmp_path: Path) -> None:
    """E4: the newest stored publication is four days old, so the outlet's walk runs."""
    source = make_source()
    store = FakeStore(newest={"postv": datetime(2026, 12, 6, 9, 0)})
    fetcher = FakeFetcher(pages={LISTING_POSTV: listing()})
    walk = WalkSpy()

    run = run_daily(
        (source,),
        fetcher,
        store,
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        cursor_dir=tmp_path / "cursors",
        walk=walk,
    )

    assert len(walk.calls) == 1
    assert walk.calls[0]["start"] == WANTED_FROM
    assert walk.calls[0]["max_requests"] == DEFAULT_MAX_REQUESTS_PER_RUN - run.requests
    assert run.sources[0].wanted_from == WANTED_FROM


def test_fr3_no_walk_when_yesterday_is_held(tmp_path: Path) -> None:
    """FR-3: a source already holding yesterday needs no walk, only the listing pass."""
    source = make_source()
    store = FakeStore(newest={"postv": datetime(2026, 12, 9, 20, 0)})
    fetcher = FakeFetcher(pages={LISTING_POSTV: listing()})
    walk = WalkSpy()

    run_daily(
        (source,),
        fetcher,
        store,
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        cursor_dir=tmp_path / "cursors",
        walk=walk,
    )

    assert walk.calls == []


def test_fr3_unreachable_day_is_recorded(tmp_path: Path, caplog) -> None:
    """E5: a day the outlet cannot reach is reported as a shortfall, never guessed."""
    source = make_source()
    store = FakeStore(newest={"postv": datetime(2026, 12, 6, 9, 0)})
    fetcher = FakeFetcher(pages={LISTING_POSTV: listing()})
    walk = WalkSpy(complete=True)

    with caplog.at_level(logging.WARNING, logger="gtaf.test.daily"):
        run = run_daily(
            (source,),
            fetcher,
            store,
            WebBodyCache(tmp_path / "web-body"),
            now=NOW,
            cursor_dir=tmp_path / "cursors",
            walk=walk,
            logger=logging.getLogger("gtaf.test.daily"),
        )

    gaps = [record for record in caplog.records if record.getMessage() == "collect.coverage_gap"]
    assert len(gaps) == 1
    assert gaps[0].fields["coverage_from"] == "2026-12-06"
    assert gaps[0].fields["wanted_from"] == WANTED_FROM.isoformat()
    assert run.sources[0].shortfall is True


# --- E6 / E10 / FR-4: the shared request budget --------------------------------------------------


def test_fr4_cap_pauses_and_resumes(tmp_path: Path, caplog) -> None:
    """E6: the run spends its cap, says so, and keeps the cursor for the next run."""
    source = make_source()
    articles = [f"https://postvmedia.ge/?p={postv_id}" for postv_id in range(25780, 25790)]
    pages = {LISTING_POSTV: listing(*articles)}
    pages.update({url: PROSE for url in articles})

    with caplog.at_level(logging.WARNING, logger="gtaf.test.daily"):
        run = run_daily(
            (source,),
            FakeFetcher(pages=pages),
            FakeStore(),
            WebBodyCache(tmp_path / "web-body"),
            now=NOW,
            max_requests=3,
            cursor_dir=tmp_path / "cursors",
            logger=logging.getLogger("gtaf.test.daily"),
        )

    assert run.paused is True
    assert run.requests == 3
    events = [record.getMessage() for record in caplog.records]
    assert "collect.paused" in events


def test_fr4_paused_walk_keeps_its_cursor(tmp_path: Path) -> None:
    """FR-4: a walk that ran out of budget resumes from the same cursor next time."""
    source = make_source()
    store = FakeStore(newest={"postv": datetime(2026, 12, 6, 9, 0)})
    cursor_dir = tmp_path / "cursors"
    walk = WalkSpy(complete=False, write_cursor=True, spend_requests=1)

    run = run_daily(
        (source,),
        FakeFetcher(pages={LISTING_POSTV: listing()}),
        store,
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        max_requests=3,
        cursor_dir=cursor_dir,
        walk=walk,
    )

    assert run.paused is True
    assert any(path.suffix == ".json" for path in cursor_dir.glob("*.json"))


def test_fr4_budget_covers_the_measured_busiest_day() -> None:
    """E10: 800 requests covers 677 publications plus listings and robots, with headroom."""
    six_outlets = 6
    robots = six_outlets
    listing_pages = six_outlets * 5  # ~21-52 items a page; five pages an outlet is generous
    assert DEFAULT_MAX_REQUESTS_PER_RUN == 800
    assert BUSIEST_MEASURED_DAY + robots + listing_pages <= DEFAULT_MAX_REQUESTS_PER_RUN
    assert int(BUSIEST_MEASURED_DAY * 1.1) <= DEFAULT_MAX_REQUESTS_PER_RUN
    assert DAILY_LISTING_LIMIT > 52  # a listing page never carries more than 52 items
    assert MIN_DAILY_DELAY >= 2.0  # SPEC-020 FR-5's floor is never lowered for a schedule


def test_fr4_budget_refuses_the_request_past_the_cap() -> None:
    """FR-4 boundary: the request at the cap is allowed, the next one is refused."""
    budget = RequestBudget(limit=1)
    fetch = BudgetedFetcher(FakeFetcher(pages={}), budget)
    with contextlib.suppress(SiteDownError):
        fetch.get("https://example.test/one")
    assert budget.spent == 1
    with pytest.raises(RequestBudgetExhausted):
        fetch.get("https://example.test/two")


# --- E7 / E9 / FR-5, FR-8: what the run logs and prints ------------------------------------------


def test_fr5_collect_source_logged(tmp_path: Path, caplog) -> None:
    """E7: one collect.source per outlet with its counts, and one collect.run for the run."""
    sources = (make_source(), make_imedi())
    fetcher = FakeFetcher(
        pages={
            LISTING_POSTV: listing(ARTICLE_POSTV),
            ARTICLE_POSTV: PROSE,
            LISTING_IMEDI: listing(CARD_IMEDI),
            CARD_IMEDI: PROSE,
        }
    )

    with caplog.at_level(logging.INFO, logger="gtaf.test.daily"):
        run_daily(
            sources,
            fetcher,
            FakeStore(),
            WebBodyCache(tmp_path / "web-body"),
            now=NOW,
            cursor_dir=tmp_path / "cursors",
            logger=logging.getLogger("gtaf.test.daily"),
        )

    per_source = [record for record in caplog.records if record.getMessage() == "collect.source"]
    assert sorted(record.fields["source_id"] for record in per_source) == ["imedi", "postv"]
    for record in per_source:
        for field_name in (
            "source_id",
            "discovered",
            "stored",
            "with_text",
            "yield_pct",
            "bodies_cached",
            "requests",
            "coverage_from",
        ):
            assert field_name in record.fields
    assert any(record.getMessage() == "collect.run" for record in caplog.records)


def test_fr8_summary_states_coverage_and_yield(tmp_path: Path) -> None:
    """E9: the summary prints days held, this run's yield, bodies cached and the cache size."""
    source = make_source(coverage_from=date(2026, 11, 1))
    fetcher = FakeFetcher(pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE})
    cache = WebBodyCache(tmp_path / "web-body")
    run = run_daily(
        (source,), fetcher, FakeStore(), cache, now=NOW, cursor_dir=tmp_path / "cursors"
    )

    summary = render_daily_summary(run, (source,), cache.versions())

    assert "2026-11-01" in summary
    assert "yield" in summary
    assert "bodies" in summary
    assert "cache" in summary
    assert "postv" in summary


# --- E8 / E17 / FR-6: the scheduled entry point --------------------------------------------------


def test_fr6_expected_outcomes_exit_zero() -> None:
    """E8: 0 on success, 0 on lock and on a resting outlet, 1 on a real error."""
    assert daily_exit_code("success", None) == 0
    assert daily_exit_code("locked", None) == 0
    assert daily_exit_code("blocked", None) == 0
    assert daily_exit_code("error", None) == 1
    assert daily_exit_code("success", "consecutive_failures") == 1


def test_fr6_registration_sets_start_when_available(repo_root: Path) -> None:
    """E17: the registration sets StartWhenAvailable, IgnoreNew, a time limit and no wake."""
    script = (repo_root / "scripts" / "register_daily_web_task.ps1").read_text(encoding="utf-8")
    assert "-StartWhenAvailable" in script
    assert "IgnoreNew" in script
    assert "ExecutionTimeLimit" in script
    assert "WakeToRun" in script


def test_fr6_entry_point_is_ascii_and_registers_nothing(repo_root: Path) -> None:
    """FR-6: both scripts are ASCII-only, and the runner never registers a task."""
    for name in ("run_daily_web_collection.ps1", "register_daily_web_task.ps1"):
        text = (repo_root / "scripts" / name).read_text(encoding="utf-8")
        assert text.isascii(), f"{name} must stay ASCII-only for PowerShell 5.1"
    runner = (repo_root / "scripts" / "run_daily_web_collection.ps1").read_text(encoding="utf-8")
    assert "Register-ScheduledTask" not in runner
    assert "ingest-web" in runner
    assert "--daily" in runner


# --- E11 / E12 / FR-9: Imedi's cards are followed to their bodies --------------------------------


def test_fr9_imedi_card_is_followed_to_its_body(tmp_path: Path) -> None:
    """E11: a card whose article page is reachable becomes one publication with its body."""
    source = make_imedi()
    fetcher = FakeFetcher(pages={LISTING_IMEDI: listing(CARD_IMEDI), CARD_IMEDI: PROSE})
    store = FakeStore()
    cache = WebBodyCache(tmp_path / "web-body")

    run = run_daily((source,), fetcher, store, cache, now=NOW, cursor_dir=tmp_path / "cursors")

    assert [row[1] for row in store.rows] == ["imedi"]
    assert cache.read(publication_id("imedi", CARD_IMEDI)) is not None
    assert fetcher.get_calls.count(CARD_IMEDI) == 1
    assert run.sources[0].bodies_cached == 1


def test_fr9_imedi_absent_card_is_a_hole(tmp_path: Path) -> None:
    """E12: a card whose page is the "news not found" template stores nothing and is counted."""
    source = make_imedi()
    absent = (
        "<html><head><title>გვერდი ვერ მოიძებნა</title></head>"
        '<body><div class="not-found">სიახლე ვერ მოიძებნა</div></body></html>'
    )
    fetcher = FakeFetcher(pages={LISTING_IMEDI: listing(CARD_IMEDI), CARD_IMEDI: absent})
    store = FakeStore()

    run = run_daily(
        (source,),
        fetcher,
        store,
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        cursor_dir=tmp_path / "cursors",
    )

    assert store.rows == []
    assert run.sources[0].holes == 1


# --- E13-E16 / FR-10, FR-10.1: the consecutive-failure alert -------------------------------------


def test_fr10_three_failures_raise_the_alert(tmp_path: Path, caplog) -> None:
    """E13: three consecutive real errors raise the alert, write the marker and exit non-zero."""
    paths = health_paths(tmp_path)
    paths["alerts_md"].write_text("# Alerts\n", encoding="utf-8")
    paths["status_doc"].parent.mkdir(parents=True, exist_ok=True)
    paths["status_doc"].write_text("# STATUS\n", encoding="utf-8")

    with caplog.at_level(logging.ERROR, logger="gtaf.test.daily"):
        conclusions = [
            conclude(
                paths,
                outcome="error",
                now=NOW + timedelta(days=day),
                logger=logging.getLogger("gtaf.test.daily"),
            )
            for day in range(ALERT_FAILURE_THRESHOLD)
        ]

    last = conclusions[-1]
    assert last.alert_reason == "consecutive_failures"
    assert last.record.consecutive_failures == ALERT_FAILURE_THRESHOLD
    assert paths["marker_path"].is_file()
    assert daily_exit_code("error", last.alert_reason) == 1
    assert any(record.getMessage() == "collect.alert" for record in caplog.records)
    # FR-10.1: the alert is appended to ALERTS.md and a line is put at the top of STATUS.md.
    assert "consecutive_failures" in paths["alerts_md"].read_text(encoding="utf-8")
    status_lines = paths["status_doc"].read_text(encoding="utf-8").splitlines()
    assert status_lines[0].startswith("> **COLLECTION ALERT**")


def test_fr10_health_persists_when_warning_banner_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed STATUS.md write must not freeze last_run_at: health is persisted first."""
    paths = health_paths(tmp_path)

    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError("STATUS.md denied")

    monkeypatch.setattr(collection_health, "_sync_warning_banners", denied)

    with pytest.raises(PermissionError):
        conclude(paths, outcome="error", now=NOW)

    assert read_health(paths["health_path"]).last_run_at == NOW


def test_fr10_health_persists_when_alert_banner_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The alert branch's STATUS write also happens after health is persisted."""
    paths = health_paths(tmp_path)
    for day in range(ALERT_FAILURE_THRESHOLD - 1):
        conclude(paths, outcome="error", now=NOW + timedelta(days=day))

    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError("STATUS.md denied")

    monkeypatch.setattr(collection_health, "_prepend_status_banner", denied)
    alert_now = NOW + timedelta(days=ALERT_FAILURE_THRESHOLD - 1)

    with pytest.raises(PermissionError):
        conclude(paths, outcome="error", now=alert_now)

    record = read_health(paths["health_path"])
    assert record.last_run_at == alert_now
    assert record.consecutive_failures == ALERT_FAILURE_THRESHOLD
    assert record.alerted_since == alert_now


def test_a1_warning_banner_is_not_rewritten_when_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rebuilding an identical warning block does not rewrite STATUS.md."""
    paths = health_paths(tmp_path)
    warning = (f"{WARNING_LINE_PREFIX} - robots_no_rules: postv",)
    collection_health._sync_warning_banners(paths["status_doc"], warning)

    def fail_write(*args: object, **kwargs: object) -> None:
        raise AssertionError("STATUS.md was rewritten although the banners did not change")

    monkeypatch.setattr(collection_health, "_write_status_head", fail_write)

    collection_health._sync_warning_banners(paths["status_doc"], warning)


def test_fr10_locked_runs_are_not_failures(tmp_path: Path) -> None:
    """E14: three locked runs raise no alert, leave the counter alone and exit 0."""
    paths = health_paths(tmp_path)

    conclusions = [
        conclude(paths, outcome="locked", now=NOW + timedelta(days=day)) for day in range(3)
    ]

    assert all(conclusion.alert_reason is None for conclusion in conclusions)
    assert conclusions[-1].record.consecutive_failures == 0
    assert not paths["marker_path"].exists()
    assert daily_exit_code("locked", conclusions[-1].alert_reason) == 0


def test_fr10_clean_run_clears_the_alert(tmp_path: Path) -> None:
    """E15: a clean run after an alert clears the marker, the counter and the status line."""
    paths = health_paths(tmp_path)
    paths["status_doc"].parent.mkdir(parents=True, exist_ok=True)
    paths["status_doc"].write_text("# STATUS\n", encoding="utf-8")
    for day in range(ALERT_FAILURE_THRESHOLD):
        conclude(paths, outcome="error", now=NOW + timedelta(days=day))
    assert paths["marker_path"].is_file()

    cleared = conclude(paths, outcome="success", now=NOW + timedelta(days=4))

    assert cleared.alert_reason is None
    assert cleared.cleared is True
    assert not paths["marker_path"].exists()
    assert cleared.record.consecutive_failures == 0
    assert cleared.record.alerted_since is None
    assert paths["status_doc"].read_text(encoding="utf-8").startswith("# STATUS")
    assert "cleared" in paths["alerts_md"].read_text(encoding="utf-8")


def test_fr10_alert_persists_through_a_locked_run(tmp_path: Path) -> None:
    """E16: a locked run after an alert leaves the alert standing — only a clean run clears it."""
    paths = health_paths(tmp_path)
    for day in range(ALERT_FAILURE_THRESHOLD):
        conclude(paths, outcome="error", now=NOW + timedelta(days=day))
    marker = paths["marker_path"].read_text(encoding="utf-8")
    alerts_before = paths["alerts_md"].read_text(encoding="utf-8")

    conclusion = conclude(paths, outcome="locked", now=NOW + timedelta(days=4))

    assert conclusion.alert_reason is None
    assert conclusion.cleared is False
    assert paths["marker_path"].read_text(encoding="utf-8") == marker
    assert paths["alerts_md"].read_text(encoding="utf-8") == alerts_before


def test_fr10_three_days_without_success_alerts(tmp_path: Path) -> None:
    """FR-10's second threshold: runs keep firing but nothing succeeds for three days."""
    paths = health_paths(tmp_path)
    conclude(paths, outcome="blocked", now=NOW)
    conclude(paths, outcome="blocked", now=NOW + timedelta(days=1))

    conclusion = conclude(
        paths, outcome="blocked", now=NOW + timedelta(days=ALERT_DAYS_WITHOUT_SUCCESS)
    )

    assert conclusion.alert_reason == "no_success_3d"
    assert paths["marker_path"].read_text(encoding="utf-8").startswith("no_success_3d")


def test_fr10_three_zero_stored_runs_are_an_error(tmp_path: Path) -> None:
    """FR-10: an outlet answering 200 with zero stored publications three runs running is an error."""
    paths = health_paths(tmp_path)

    for day in range(ALERT_FAILURE_THRESHOLD):
        conclusion = conclude_run(
            outcome="success",
            now=NOW + timedelta(days=day),
            zero_stored={"formula": True},
            **paths,
        )

    assert conclusion.record.last_outcome == "error"
    assert conclusion.record.consecutive_failures == 3
    assert conclusion.alert_reason == "consecutive_failures"


def test_fr10_health_record_holds_counters_and_instants_only(tmp_path: Path) -> None:
    """FR-10: the health record never carries a headline, a body or a URL."""
    import json

    paths = health_paths(tmp_path)
    conclude(paths, outcome="success", now=NOW)

    payload = json.loads(paths["health_path"].read_text(encoding="utf-8"))

    assert set(payload) == {
        "last_run_at",
        "last_success_at",
        "consecutive_failures",
        "last_outcome",
        "zero_stored_streak",
        "alerted_since",
        "first_run_at",
        # SPEC-024 A1 FR-A1.9 extends the record with the per-outlet robots.txt state; no schema change.
        "robots_unreadable_streak",
        "robots_unreadable_since",
        "robots_no_rules_lost",
    }
