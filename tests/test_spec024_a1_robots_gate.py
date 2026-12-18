"""SPEC-024 Amendment A1 tests: an unreadable ``robots.txt`` is not a changed one.

Every test is named from the A1.3 table (``test_a1_<case>``) and none touches the network: the fetcher is
a script of typed reads, the store is an in-memory stub, the walk is a spy and every document FR-10 and
FR-10.1 write goes to ``tmp_path``. The fake fetcher surfaces reads the way
``BrowserFetcher.robots_read`` does: one :class:`RobotsRead` per attempt.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from pathlib import Path

from gtaf.application.backfill import BackfillResult, backfill_source
from gtaf.application.collection_health import (
    ALERT_LINE_PREFIX,
    WARNING_LINE_PREFIX,
    conclude_run,
    read_health,
)
from gtaf.application.daily_web import daily_exit_code, run_daily
from gtaf.domain.web import (
    FAILURE_SERVER_ERROR,
    FAILURE_TIMEOUT,
    ROBOTS_ABSENT_HASH,
    ROBOTS_UNCHANGED,
    ROBOTS_UNREADABLE,
    RobotsRead,
    SiteDownError,
    WebSource,
    robots_content_hash,
)
from gtaf.infrastructure.web_body_cache import WebBodyCache
from gtaf.presentation.daily_summary import render_daily_summary

NOW = datetime(2026, 12, 12, 3, 0)  # 07:00 in Tbilisi
LISTING_POSTV = "https://postvmedia.ge/?cat=18"
ARTICLE_POSTV = "https://postvmedia.ge/?p=25788"
ROBOTS_BODY = "User-agent: *\nAllow: /\n"
NEW_ROBOTS_BODY = "User-agent: *\nAllow: /\nDisallow: /private/\n"

PROSE = (
    "<p>ეს არის სტატიის ტექსტი, რომელიც შეიცავს მნიშვნელოვან ინფორმაციას დღევანდელი დღისთვის.</p>"
)


def read(
    body: str | None = None, *, status: int | None = 200, failure: str | None = None
) -> RobotsRead:
    """Return one scripted robots.txt read (a body, or a typed failure)."""
    return RobotsRead(body=body, status=status, failure=failure)


def timeout() -> RobotsRead:
    """A read that timed out: no status, no body."""
    return read(None, status=None, failure=FAILURE_TIMEOUT)


def server_error(status: int = 500) -> RobotsRead:
    """A 5xx: no usable body, the status preserved."""
    return read(None, status=status, failure=FAILURE_SERVER_ERROR)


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


def listing(*hrefs: str) -> str:
    """Return a synthetic listing page linking to the given article URLs."""
    return "".join(
        f'<a href="{href}"><h3>მთავრობამ ახალი კანონპროექტი წარადგინა {index}</h3></a>'
        for index, href in enumerate(hrefs)
    )


class ScriptedFetcher:
    """A fetcher whose robots.txt reads follow a script, one read per attempt."""

    def __init__(self, *, reads: list[RobotsRead], pages: dict[str, str] | None = None) -> None:
        self.reads = list(reads)
        self.pages = pages or {}
        self.robots_reads: list[str] = []
        self.get_calls: list[str] = []

    def _next(self) -> RobotsRead:
        if not self.reads:
            raise AssertionError("the scripted fetcher was read more often than the test scripted")
        if len(self.reads) == 1:
            return self.reads[0]
        return self.reads.pop(0)

    def robots_read(self, url: str) -> RobotsRead:
        self.robots_reads.append(url)
        return self._next()

    def robots_text(self, url: str) -> str | None:
        return self.robots_read(url).body

    def allowed(self, url: str) -> bool:
        return True

    def get(self, url: str, *, timeout: int = 30) -> str:
        self.get_calls.append(url)
        if url not in self.pages:
            raise SiteDownError(f"no synthetic page for {url}")
        return self.pages[url]


class FakeStore:
    """In-memory publication store: the slice the daily run and the walk read and write."""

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


def no_walk(*args: object, **kwargs: object) -> BackfillResult:
    """A walk that finds nothing, so a daily test spends no request on catch-up."""
    return BackfillResult(source_id="postv", mechanism="postv-id", complete=True)


def health_paths(tmp_path: Path) -> dict[str, Path]:
    """The four runtime documents FR-10 and FR-10.1 write, all inside ``tmp_path``."""
    paths = {
        "health_path": tmp_path / "data" / "collection-health.json",
        "marker_path": tmp_path / "data" / "COLLECTION-ALERT.txt",
        "alerts_md": tmp_path / "ALERTS.md",
        "status_doc": tmp_path / "docs" / "STATUS.md",
    }
    paths["status_doc"].parent.mkdir(parents=True, exist_ok=True)
    paths["status_doc"].write_text("# STATUS\n", encoding="utf-8")
    paths["alerts_md"].write_text("# Alerts\n", encoding="utf-8")
    return paths


def daily(
    sources: object,
    fetcher: object,
    store: object,
    cache: object,
    tmp_path: Path,
    *,
    logger: logging.Logger | None = None,
):
    """Run one daily collection with a walk that finds nothing."""
    return run_daily(  # type: ignore[arg-type]
        sources,
        fetcher,
        store,
        cache,
        now=NOW,
        cursor_dir=tmp_path / "cursors",
        walk=no_walk,
        logger=logger,
    )


def conclude(paths: dict[str, Path], *, outcome: str, robots=(), now: datetime = NOW, logger=None):
    """Run one run's health/alert bookkeeping."""
    return conclude_run(outcome=outcome, now=now, robots=tuple(robots), logger=logger, **paths)


# --- E19 / E20 / E33 / FR-A1.2: one retry, then the outlet is skipped ------------------------------


def test_a1_network_error_retries_once_then_skips_the_outlet() -> None:
    """E19: a timeout on both attempts costs exactly one retry, then the outlet is skipped."""
    fetcher = ScriptedFetcher(
        reads=[timeout(), timeout()],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )
    store = FakeStore()

    from gtaf.application.ingest_web import ingest_source

    result = ingest_source(make_source(), fetcher, store, limit=20)

    assert len(fetcher.robots_reads) == 2  # one attempt, one retry - never three
    assert result.robots_state == ROBOTS_UNREADABLE
    assert result.robots_attempts == 2
    assert result.robots_unreadable_reason == FAILURE_TIMEOUT
    assert result.stored == 0
    assert fetcher.get_calls == []  # no listing, sitemap or article request
    assert store.run_calls == []  # no hash written


def test_a1_retry_success_proceeds() -> None:
    """E20: a first attempt that times out and a retry that reads the stored file changes nothing."""
    fetcher = ScriptedFetcher(
        reads=[timeout(), read(ROBOTS_BODY)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )
    store = FakeStore()
    source = make_source(robots_hash=robots_content_hash(ROBOTS_BODY))

    from gtaf.application.ingest_web import ingest_source

    result = ingest_source(source, fetcher, store, limit=20)

    assert len(fetcher.robots_reads) == 2
    assert result.robots_state == ROBOTS_UNCHANGED
    assert result.robots_attempts == 2
    assert result.stored == 1
    assert ARTICLE_POSTV in fetcher.get_calls


def test_a1_unreadable_writes_no_hash() -> None:
    """E33: a skipped outlet gets no ``record_source_run(robots_hash=...)`` call."""
    fetcher = ScriptedFetcher(reads=[server_error(503), server_error(503)])
    store = FakeStore()

    from gtaf.application.ingest_web import ingest_source

    ingest_source(make_source(robots_hash="the-last-readable-hash"), fetcher, store, limit=20)

    assert store.run_calls == []


# --- E21 / FR-A1.3: unreadable is recorded as itself ------------------------------------------------


def test_a1_unreadable_is_recorded_as_itself(caplog) -> None:
    """E21: a 5xx on both attempts is ``robots_unreadable`` and nothing calls it a change."""
    fetcher = ScriptedFetcher(reads=[server_error(500), server_error(500)])
    logger = logging.getLogger("gtaf.test.a1.daily")

    from gtaf.application.ingest_web import ingest_source

    with caplog.at_level(logging.INFO, logger="gtaf.test.a1.daily"):
        result = ingest_source(
            make_source(), fetcher, FakeStore(), limit=20, logger=logger, event_prefix="collect"
        )

    assert result.robots_state == ROBOTS_UNREADABLE
    assert result.robots_status == 500
    events = [
        record for record in caplog.records if record.getMessage() == "collect.robots_unreadable"
    ]
    assert len(events) == 1
    assert events[0].fields["source_id"] == "postv"
    assert events[0].fields["reason"] == FAILURE_SERVER_ERROR
    assert events[0].fields["status"] == 500
    assert events[0].fields["attempts"] == 2
    assert "robots changed" not in caplog.text.lower()


# --- E22-E26 / FR-A1.4, FR-A1.5: a partial run, a warning, and the three-run alarm --------------------


def partial_run(tmp_path: Path, *, failure: RobotsRead, logger=None, now: datetime = NOW):
    """Run one daily collection in which one outlet's robots.txt is unreadable and the other is clean.

    ``postv`` spends two reads on the scripted failure and is skipped; ``imedi`` then reads the file and
    is collected, so the run has exactly one casualty (FR-A1.4's ``partial``).
    """
    unreadable = make_source()
    clean = make_source(
        source_id="imedi",
        name_en="Imedi",
        base_url="https://imedi.ge",
        listing_url=LISTING_POSTV,
    )
    fetcher = ScriptedFetcher(
        reads=[failure, failure, read(ROBOTS_BODY)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )
    store = FakeStore()
    cache = WebBodyCache(tmp_path / "web-body")
    run = run_daily(
        (unreadable, clean),
        fetcher,
        store,
        cache,
        now=now,
        cursor_dir=tmp_path / "cursors",
        walk=no_walk,
        logger=logger,
    )
    return run, store, cache


def test_a1_partial_run_exits_zero(tmp_path: Path) -> None:
    """E22: one outlet unreadable and the other clean is ``partial``, and partial exits 0."""
    run, _store, _cache = partial_run(tmp_path, failure=server_error(503))

    assert run.outcome == "partial"
    assert run.sources[0].status == "robots_unreadable"
    assert run.sources[1].status == "ok"
    assert daily_exit_code(run.outcome, None) == 0


def test_a1_partial_run_delivers_the_warning(tmp_path: Path) -> None:
    """E23: the banner, one ALERTS block and the summary's last line all name the outlet."""
    paths = health_paths(tmp_path)
    run, _store, cache = partial_run(tmp_path, failure=server_error(503))

    conclusion = conclude(paths, outcome=run.outcome, robots=run.robots)
    summary = render_daily_summary(run, (make_source(),), cache.versions())

    status_lines = paths["status_doc"].read_text(encoding="utf-8").splitlines()
    assert status_lines[0].startswith(WARNING_LINE_PREFIX)
    assert "postv" in status_lines[0]
    assert "server_error" in status_lines[0]
    assert "2" in status_lines[0]
    alerts = paths["alerts_md"].read_text(encoding="utf-8")
    assert alerts.count("robots_unreadable:") == 1
    assert summary.splitlines()[-1].startswith("robots_unreadable: postv")
    assert conclusion.alert_reason is None
    assert daily_exit_code(run.outcome, conclusion.alert_reason) == 0
    assert read_health(paths["health_path"]).robots_unreadable_streak.get("postv") == 1


def test_a1_warning_is_cleared_by_the_next_readable_run(tmp_path: Path) -> None:
    """E24: a second unreadable run appends nothing new; a readable one clears the banner."""
    paths = health_paths(tmp_path)

    first, _store, _cache = partial_run(tmp_path, failure=timeout())
    conclude(paths, outcome=first.outcome, robots=first.robots)
    second, _store, _cache = partial_run(tmp_path, failure=timeout(), now=NOW)
    conclude(paths, outcome=second.outcome, robots=second.robots, now=NOW)
    alerts_once = paths["alerts_md"].read_text(encoding="utf-8")
    assert alerts_once.count("robots_unreadable:") == 1  # not once per run while it stands

    clean, _store, _cache = partial_run(tmp_path, failure=read(ROBOTS_BODY))
    conclude(paths, outcome=clean.outcome, robots=clean.robots, now=NOW)

    assert paths["status_doc"].read_text(encoding="utf-8").startswith("# STATUS")
    alerts = paths["alerts_md"].read_text(encoding="utf-8")
    assert alerts.count("robots_unreadable:") == 2
    assert "cleared:" in alerts
    assert read_health(paths["health_path"]).robots_unreadable_streak.get("postv") == 0


def test_a1_three_unreadable_runs_raise_the_alert(tmp_path: Path, caplog) -> None:
    """E25: three consecutive unreadable runs raise FR-10's alarm and exit non-zero."""
    paths = health_paths(tmp_path)
    logger = logging.getLogger("gtaf.test.a1.daily")
    conclusions = []
    with caplog.at_level(logging.ERROR, logger="gtaf.test.a1.daily"):
        for day in range(3):
            run, _store, _cache = partial_run(
                tmp_path, failure=timeout(), now=NOW + timedelta(days=day)
            )
            conclusions.append(
                conclude(
                    paths,
                    outcome=run.outcome,
                    robots=run.robots,
                    now=NOW + timedelta(days=day),
                    logger=logger,
                )
            )

    last = conclusions[-1]
    assert last.alert_reason == "robots_unreadable_3runs"
    assert daily_exit_code("partial", last.alert_reason) == 1
    assert paths["marker_path"].read_text(encoding="utf-8").startswith("robots_unreadable_3runs")
    assert any(record.getMessage() == "collect.alert" for record in caplog.records)
    status_lines = paths["status_doc"].read_text(encoding="utf-8").splitlines()
    assert any(line.startswith(ALERT_LINE_PREFIX) for line in status_lines)


def test_a1_streak_resets_when_the_file_reads(tmp_path: Path) -> None:
    """E26: unreadable twice, then readable - the streak is back to 0 and no alarm was raised."""
    paths = health_paths(tmp_path)
    for day in range(2):
        run, _store, _cache = partial_run(
            tmp_path, failure=timeout(), now=NOW + timedelta(days=day)
        )
        conclude(paths, outcome=run.outcome, robots=run.robots, now=NOW + timedelta(days=day))
    assert read_health(paths["health_path"]).robots_unreadable_streak.get("postv") == 2

    clean, _store, _cache = partial_run(tmp_path, failure=read(ROBOTS_BODY))
    conclusion = conclude(paths, outcome=clean.outcome, robots=clean.robots)

    assert read_health(paths["health_path"]).robots_unreadable_streak.get("postv") == 0
    assert conclusion.alert_reason is None
    assert not paths["marker_path"].exists()


def test_a1_4xx_means_no_rules(caplog) -> None:
    """E27: a 404 with no stored hash is allow-all, recorded, and the outlet is collected."""
    fetcher = ScriptedFetcher(
        reads=[read(None, status=404)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )
    store = FakeStore()
    logger = logging.getLogger("gtaf.test.a1.daily")

    from gtaf.application.ingest_web import ingest_source

    with caplog.at_level(logging.INFO, logger="gtaf.test.a1.daily"):
        result = ingest_source(
            make_source(), fetcher, store, limit=20, logger=logger, event_prefix="collect"
        )

    assert result.robots_state == "no_rules"
    assert result.robots_status == 404
    assert result.stored == 1
    assert not any(
        "robots_hash" in call for call in store.run_calls
    )  # never held: no hash to write
    assert any(record.getMessage() == "collect.robots_no_rules" for record in caplog.records)


def test_a1_4xx_does_not_overwrite_the_stored_hash() -> None:
    """E28: a 403 on a file we held leaves ``sources.robots_hash`` exactly as it was."""
    fetcher = ScriptedFetcher(
        reads=[read(None, status=403)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )
    store = FakeStore()

    from gtaf.application.ingest_web import ingest_source

    result = ingest_source(
        make_source(robots_hash="the-last-readable-hash"), fetcher, store, limit=20
    )

    assert result.robots_state == "no_rules"
    assert result.robots_no_rules_lost is True
    assert result.stored == 1
    # E28: 403 must never be written as the sentinel `absent` over the stored hash.
    assert not any("robots_hash" in call for call in store.run_calls)


def test_a1_4xx_after_a_held_file_alerts(tmp_path: Path) -> None:
    """E29: a file that stops answering is news - one ALERTS block and banner, written once."""
    paths = health_paths(tmp_path)
    unreadable = make_source(robots_hash="the-last-readable-hash")
    fetcher = ScriptedFetcher(
        reads=[read(None, status=404)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )

    for _ in range(2):
        run = run_daily(
            (unreadable,),
            fetcher,
            FakeStore(),
            WebBodyCache(tmp_path / "web-body"),
            now=NOW,
            cursor_dir=tmp_path / "cursors",
            walk=no_walk,
        )
        conclude(paths, outcome=run.outcome, robots=run.robots)

    alerts = paths["alerts_md"].read_text(encoding="utf-8")
    assert alerts.count("robots_no_rules:") == 1
    status_lines = paths["status_doc"].read_text(encoding="utf-8").splitlines()
    assert status_lines[0].startswith(WARNING_LINE_PREFIX)
    assert "robots_no_rules" in status_lines[0]


def test_a1_legacy_absent_sentinel_is_not_a_held_file(tmp_path: Path) -> None:
    """A pre-A1 ``absent`` sentinel is not a held file: a 404 raises no lost-file warning."""
    paths = health_paths(tmp_path)
    source = make_source(robots_hash=ROBOTS_ABSENT_HASH)
    fetcher = ScriptedFetcher(
        reads=[read(None, status=404)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )

    run = run_daily(
        (source,),
        fetcher,
        FakeStore(),
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        cursor_dir=tmp_path / "cursors",
        walk=no_walk,
    )
    conclusion = conclude(paths, outcome=run.outcome, robots=run.robots)

    assert run.robots[0].state == "no_rules"
    assert run.robots[0].held_file is False
    assert conclusion.record.robots_no_rules_lost == {}
    assert paths["alerts_md"].read_text(encoding="utf-8") == "# Alerts\n"
    assert paths["status_doc"].read_text(encoding="utf-8") == "# STATUS\n"


def test_a1_legacy_absent_sentinel_body_is_first_contact() -> None:
    """A pre-A1 ``absent`` sentinel followed by a readable file is first contact, not a change."""
    fetcher = ScriptedFetcher(
        reads=[read(ROBOTS_BODY)],
        pages={
            "https://formulanews.ge/Category/All": listing("https://formulanews.ge/News/1001"),
            "https://formulanews.ge/News/1001": PROSE,
        },
    )
    store = FakeStore()

    from gtaf.application.ingest_web import ingest_source

    result = ingest_source(formula_source(robots_hash=ROBOTS_ABSENT_HASH), fetcher, store, limit=20)

    assert result.robots_state == ROBOTS_UNCHANGED
    assert result.robots_changed is False
    assert result.robots_action is None
    assert result.stored == 1
    assert any(
        call.get("robots_hash") == robots_content_hash(ROBOTS_BODY) for call in store.run_calls
    )


# --- E27-E29 / FR-A1.6: a 4xx means no rules ------------------------------------------------


# --- E30 / E31 / FR-A1.7: a readable change halts Formula and alarms everywhere ---------------------


def formula_source(**overrides: object) -> WebSource:
    """Return Formula's source: a readable change halts its ingest until George looks."""
    defaults: dict[str, object] = dict(
        source_id="formula",
        name_en="Formula",
        leaning="pro-government",
        base_url="https://formulanews.ge",
        access_mode="full",
        kind="listing",
        listing_url="https://formulanews.ge/Category/All",
        link_pattern=r"/News/",
        feasibility_verdict="feasible",
    )
    defaults.update(overrides)
    return WebSource(**defaults)  # type: ignore[arg-type]


def test_a1_readable_change_still_halts_formula() -> None:
    """E30: Formula's file reads back different - refused, no new hash, no page requested."""
    fetcher = ScriptedFetcher(reads=[read(NEW_ROBOTS_BODY)])
    store = FakeStore()

    from gtaf.application.ingest_web import ingest_source

    result = ingest_source(
        formula_source(robots_hash="the-previous-hash"), fetcher, store, limit=20
    )

    assert result.robots_changed is True
    assert result.robots_action == "halt"
    assert result.robots_state == "changed"
    assert store.run_calls == []  # the new hash is not recorded
    assert fetcher.get_calls == []


def test_a1_readable_change_on_another_outlet_is_honoured_and_alarms(tmp_path: Path) -> None:
    """E31: another outlet honours a changed file, records its hash, and the run alarms at once."""
    paths = health_paths(tmp_path)
    source = make_source(robots_hash=robots_content_hash(ROBOTS_BODY))
    fetcher = ScriptedFetcher(
        reads=[read(NEW_ROBOTS_BODY)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )
    store = FakeStore()

    run = run_daily(
        (source,),
        fetcher,
        store,
        WebBodyCache(tmp_path / "web-body"),
        now=NOW,
        cursor_dir=tmp_path / "cursors",
        walk=no_walk,
    )
    conclusion = conclude(paths, outcome=run.outcome, robots=run.robots)

    assert run.sources[0].status == "ok"
    assert robots_content_hash(NEW_ROBOTS_BODY) in {
        call.get("robots_hash") for call in store.run_calls
    }
    assert conclusion.alert_reason == "robots_changed"
    assert daily_exit_code(run.outcome, conclusion.alert_reason) == 1
    alerts = paths["alerts_md"].read_text(encoding="utf-8")
    assert "robots_changed: postv" in alerts
    assert "action: honour" in alerts


# --- E32 / FR-A1.8: an unreadable streak is not a failure --------------------------------------------


def test_a1_unreadable_is_not_a_failure(tmp_path: Path) -> None:
    """E32: a partial run after two real failures changes neither counter nor success stamp."""
    paths = health_paths(tmp_path)
    conclude(paths, outcome="error", now=NOW)
    conclude(paths, outcome="error", now=NOW + timedelta(days=1))
    before = read_health(paths["health_path"])

    run, _store, _cache = partial_run(tmp_path, failure=timeout())
    conclusion = conclude(
        paths, outcome=run.outcome, robots=run.robots, now=NOW + timedelta(days=2)
    )

    assert conclusion.record.consecutive_failures == before.consecutive_failures == 2
    assert conclusion.record.last_success_at == before.last_success_at
    assert conclusion.record.last_outcome == "partial"
    assert conclusion.record.robots_unreadable_streak.get("postv") == 1


# --- E34 / FR-A1.1: a walk stops before its first request --------------------------------------------


def test_a1_walk_gate_reports_unreadable(tmp_path: Path) -> None:
    """E34: a walk whose robots.txt read fails twice stops before any request, as unreadable."""
    fetcher = ScriptedFetcher(reads=[timeout(), timeout()])
    store = FakeStore()

    result = backfill_source(
        make_source(),
        fetcher,
        store,
        start=date(2026, 12, 1),
        max_requests=10,
        cursor_path=tmp_path / "cursor.json",
    )

    assert result.robots_unreadable is True
    assert result.robots_unreadable_reason == FAILURE_TIMEOUT
    assert result.robots_attempts == 2
    assert fetcher.get_calls == []
    assert store.run_calls == []


# --- E35 / FR-A1.1: first contact records the hash ----------------------------------------------------


def test_a1_first_read_records_the_hash() -> None:
    """E35: a source with no stored hash whose file reads is ``unchanged`` and stores the hash."""
    fetcher = ScriptedFetcher(
        reads=[read(ROBOTS_BODY)],
        pages={LISTING_POSTV: listing(ARTICLE_POSTV), ARTICLE_POSTV: PROSE},
    )
    store = FakeStore()

    from gtaf.application.ingest_web import ingest_source

    result = ingest_source(make_source(), fetcher, store, limit=20)

    assert result.robots_state == ROBOTS_UNCHANGED
    assert result.robots_changed is False
    assert robots_content_hash(ROBOTS_BODY) in {call.get("robots_hash") for call in store.run_calls}
    assert len(fetcher.robots_reads) == 1
