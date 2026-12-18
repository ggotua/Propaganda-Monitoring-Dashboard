"""Repository and idempotency tests against a real DuckDB file (SPEC-002 FR-3).

These are the tests that make "re-running a window must not duplicate a row" a fact rather than an
intention.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from gtaf.domain.collector import CaptionCue
from gtaf.domain.models import Channel, Programme, Video
from gtaf.infrastructure.db import connect
from gtaf.infrastructure.repository import DuckDBRepository


def _video(video_id: str = "vid1", programme_id: str | None = "imedi_news") -> Video:
    """Build a video fixture."""
    return Video(
        video_id=video_id,
        channel_id="imedi",
        programme_id=programme_id,
        published_at=datetime(2026, 11, 1, 19, 0),
        broadcast_date_local=date(2026, 11, 1),
        title="ქრონიკა 19:00",
        duration_s=1800,
        caption_kind="auto",
        caption_lang="ka",
        status="captioned",
    )


def _seed(repo: DuckDBRepository) -> None:
    """Insert the channel and programme that the video fixtures reference.

    Required because DuckDB 2.0 enforces the schema's FOREIGN KEY constraints on write — which
    corrects an earlier assumption in SPEC-001 §5.2 that `REFERENCES` was documentation only.
    """
    repo.upsert_channel(
        Channel(channel_id="imedi", name_en="Imedi", name_ka=None, youtube_handle="@tvimedi")
    )
    repo.upsert_programme(
        Programme(
            programme_id="imedi_news",
            channel_id="imedi",
            name_en="Chronicle",
            name_ka="ქრონიკა",
            type="news",
            title_patterns=("ქრონიკა",),
        )
    )


def test_video_upsert_is_idempotent(initialized_db: Path) -> None:
    """FR-3: upserting the same video twice leaves one row and one cue set."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(repo)
        cues = (CaptionCue(0, 0.0, 2.0, "a"), CaptionCue(1, 2.0, 4.0, "b"))
        repo.upsert_video(_video(), cues)
        repo.upsert_video(_video(), cues)

        videos = conn.execute("SELECT count(*) FROM videos").fetchone()
        captions = conn.execute("SELECT count(*) FROM captions").fetchone()
    finally:
        conn.close()
    assert videos is not None and videos[0] == 1
    assert captions is not None and captions[0] == 2


def test_upsert_replaces_cues_rather_than_appending(initialized_db: Path) -> None:
    """A changed cue set converges instead of accumulating duplicates."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(repo)
        repo.upsert_video(_video(), (CaptionCue(0, 0.0, 2.0, "a"), CaptionCue(1, 2.0, 4.0, "b")))
        repo.upsert_video(_video(), (CaptionCue(0, 0.0, 3.0, "a"),))

        rows = conn.execute("SELECT idx, end_s, text FROM captions ORDER BY idx").fetchall()
    finally:
        conn.close()
    assert rows == [(0, 3.0, "a")]


def test_channel_and_programme_upsert(initialized_db: Path) -> None:
    """Config is mirrored into the database, including array patterns."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        repo.upsert_channel(
            Channel(channel_id="imedi", name_en="Imedi", name_ka="იმედი", youtube_handle="@tvimedi")
        )
        programme = Programme(
            programme_id="imedi_news",
            channel_id="imedi",
            name_en="Chronicle",
            name_ka="ქრონიკა",
            type="news",
            title_patterns=("ქრონიკა",),
        )
        repo.upsert_programme(programme)
        repo.upsert_programme(programme)

        rows = conn.execute("SELECT programme_id, type, title_patterns FROM programmes").fetchall()
    finally:
        conn.close()
    assert len(rows) == 1
    assert rows[0][0] == "imedi_news"
    assert rows[0][1] == "news"
    assert list(rows[0][2]) == ["ქრონიკა"]


def test_programme_for_unknown_channel_is_rejected_by_the_database(initialized_db: Path) -> None:
    """The FOREIGN KEY rejects a programme whose channel does not exist.

    This test previously asserted the opposite (that the row was silently created), on the belief
    that DuckDB did not enforce `REFERENCES`. It does, in 2.0.0 — so the belief was wrong and the
    schema is stronger than documented.
    """
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        repo.upsert_channel(
            Channel(channel_id="imedi", name_en="Imedi", name_ka=None, youtube_handle="@tvimedi")
        )
        with pytest.raises(duckdb.Error):
            repo.upsert_programme(
                Programme(
                    programme_id="ghost_news",
                    channel_id="ghost",
                    name_en="Ghost",
                    name_ka=None,
                    type="news",
                    title_patterns=("x",),
                )
            )
        programmes = conn.execute("SELECT count(*) FROM programmes").fetchone()
        channels = conn.execute("SELECT count(*) FROM channels").fetchone()
    finally:
        conn.close()
    assert programmes is not None and programmes[0] == 0
    assert channels is not None and channels[0] == 1


def test_replace_segments_is_idempotent(initialized_db: Path) -> None:
    """FR-7: re-running segmentation leaves the row count unchanged."""
    from gtaf.domain.segment import SegmentDraft

    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(repo)
        repo.upsert_video(_video(), (CaptionCue(0, 0.0, 2.0, "a"),))
        drafts = (
            SegmentDraft(segment_id="vid1:00000000", start_s=0.0, end_s=60.0, text="a"),
            SegmentDraft(segment_id="vid1:00060000", start_s=60.0, end_s=120.0, text="b"),
        )
        first = repo.replace_segments("vid1", drafts, "fixed", "1")
        second = repo.replace_segments("vid1", drafts, "fixed", "1")
        rows = conn.execute("SELECT count(*) FROM segments").fetchone()
    finally:
        conn.close()
    assert (first, second) == (2, 2)
    assert rows is not None and rows[0] == 2


def test_segments_of_another_method_are_preserved(initialized_db: Path) -> None:
    """A temporary segmenter must not destroy real segmentation when re-run."""
    from gtaf.domain.segment import SegmentDraft

    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(repo)
        repo.upsert_video(_video(), (CaptionCue(0, 0.0, 2.0, "a"),))
        repo.replace_segments(
            "vid1",
            (SegmentDraft(segment_id="vid1:llm:1", start_s=0.0, end_s=30.0, text="a"),),
            "llm",
            "1",
        )
        repo.replace_segments(
            "vid1",
            (SegmentDraft(segment_id="vid1:fixed:1", start_s=0.0, end_s=90.0, text="a"),),
            "fixed",
            "1",
        )
        methods = conn.execute("SELECT seg_method FROM segments ORDER BY seg_method").fetchall()
    finally:
        conn.close()
    assert [row[0] for row in methods] == ["fixed", "llm"]


def test_has_video_reports_presence(initialized_db: Path) -> None:
    """The resumability check must not report a stored video as absent."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        _seed(repo)
        assert repo.has_video("vid1") is False
        repo.upsert_video(_video(), (CaptionCue(0, 0.0, 2.0, "a"),))
        assert repo.has_video("vid1") is True
    finally:
        conn.close()


def test_freeze_boilerplate_is_content_addressed_and_hashes_its_bytes(
    initialized_db: Path, tmp_path: Path
) -> None:
    """§A5.5: the file a run cites is the list it stripped, and the digest is of exactly those bytes."""
    import hashlib

    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn, boilerplate_root=tmp_path)
        payload = '{"outlets": []}\n'
        path, digest = repo.freeze_boilerplate(payload)
        again_path, again_digest = repo.freeze_boilerplate(payload)
    finally:
        conn.close()

    assert digest == hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert (again_path, again_digest) == (path, digest), "the same list never grows a second file"
    written = Path(path).read_text(encoding="utf-8")
    assert written == payload
    assert Path(path).name == f"{digest[:16]}.json"
    assert len(list(tmp_path.glob("*.json"))) == 1, "the same list never grows a second file"


def test_the_frozen_list_on_disk_hashes_to_the_digest_the_run_records(
    initialized_db: Path, tmp_path: Path
) -> None:
    """A5.7: the cited sha256 is the file's own digest, so an outside `sha256sum` must agree.

    `Path.write_text` translates `\\n` to `\\r\\n` on Windows, so the bytes on disk were not the bytes that
    were hashed and every external check of the citation failed.
    """
    import hashlib

    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn, boilerplate_root=tmp_path)
        payload = '{"window_start": "2026-11-01",\n "window_end": "2026-11-30"}\n'
        path, digest = repo.freeze_boilerplate(payload)
    finally:
        conn.close()

    on_disk = Path(path).read_bytes()
    assert on_disk == payload.encode("utf-8"), "the file keeps the payload's LF endings"
    assert hashlib.sha256(on_disk).hexdigest() == digest, "the cited digest is the file's own"


def test_run_lifecycle(initialized_db: Path) -> None:
    """A run opens as `running` and finalises with status, counts and watermark (INV-8)."""
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        run_id = repo.start_run("collect", '{"limit": 5}')
        running = conn.execute(
            "SELECT status, finished_at FROM runs WHERE run_id = ?", [run_id]
        ).fetchone()
        repo.finish_run(run_id, status="ok", n_items=7, watermark="2026-11-01", error=None)
        finished = conn.execute(
            "SELECT status, n_items, watermark, finished_at FROM runs WHERE run_id = ?", [run_id]
        ).fetchone()
    finally:
        conn.close()
    assert running is not None
    assert running[0] == "running"
    assert running[1] is None
    assert finished is not None
    assert finished[0] == "ok"
    assert finished[1] == 7
    assert finished[2] == "2026-11-01"
    assert finished[3] is not None


def test_fr6_yield_survives_a_run_that_does_not_measure_it(initialized_db: Path) -> None:
    """FR-6: a bookkeeping call without a yield leaves a measured yield in place.

    One ingest writes the source's robots hash at the start of a run and its yield at the end, and the FR-8
    walk writes robots and coverage from a second path. ``record_source_run`` used to set ``yield_pct = ?``
    unconditionally, so the next robots-only call overwrote the measurement with NULL — which is how the
    smoke-run yields recorded in SPEC-020 did not survive in the database.
    """
    conn = connect(initialized_db)
    try:
        repo = DuckDBRepository(conn)
        repo.record_source_run(source_id="postv", yield_pct=37.2, coverage_from=date(2026, 10, 1))
        repo.record_source_run(source_id="postv", robots_hash="abc123")
        row = conn.execute(
            "SELECT yield_pct, coverage_from, robots_hash FROM sources WHERE source_id = 'postv'"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    # The column is REAL (float32), so compare with a tolerance rather than for bit equality.
    assert float(str(row[0])) == pytest.approx(37.2, abs=0.01)
    assert date.fromisoformat(str(row[1])) == date(2026, 10, 1)
    assert row[2] == "abc123"
