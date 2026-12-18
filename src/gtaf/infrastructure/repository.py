"""DuckDB persistence for the collector (SPEC-002 §3.5).

Raw SQL, no ORM: the workload is analytical SQL and a mapping layer would hide it (`tech-stack.md`).
Idempotency is expressed as upsert on natural keys, and each video's cues are replaced inside one
transaction so a re-run converges instead of accumulating.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from array import array
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb

from gtaf.domain.agenda import (
    AgendaRunInfo,
    CoherenceHeadline,
    EmbeddingKey,
    OutletCounts,
    RunMetrics,
    StoredAgendaRun,
    StoredEmbedding,
    StoredVectors,
    StoredWebTopic,
    TopicDocument,
    TopicLabelReview,
    WebPublication,
    WebTopicAssignment,
    WebTopicRow,
)
from gtaf.domain.collector import CaptionCue
from gtaf.domain.framing import ClusterRecord, EntmanFunctions, FrameRow, TopicPublication
from gtaf.domain.models import Channel, Programme, Video
from gtaf.domain.segment import SegmentDraft
from gtaf.domain.topics import TopicAssignment, TopicSummary
from gtaf.domain.web import (
    DISCOVERY_SOURCE_ARCHIVE,
    PILOT_SHARE_SOURCES,
    PUBLICATION_ACTIVE_STATUS,
    WebSource,
)


def _utc_now() -> datetime:
    """Return the current UTC instant as a naive datetime (storage convention)."""
    return datetime.now(UTC).replace(tzinfo=None)


BOILERPLATE_ROOT = Path("data/boilerplate")
"""Where an agenda run's frozen phrase list is kept (SPEC-022 §A5.5).

Git-ignored runtime evidence, like the body cache: the list a run stripped is data about a window, not code. The
file name is the first 16 hex characters of its sha256, so two runs that measured the same list share one file and
a run whose file is missing is noticed by hashing it again against ``params_json``.
"""


def _as_int(value: object) -> int:
    """Coerce a driver value (int or numeric string) to int.

    Args:
        value: Raw value from a row.

    Returns:
        The integer value.
    """
    return value if isinstance(value, int) else int(str(value))


class DuckDBRepository:
    """Repository implementation backed by an open DuckDB connection."""

    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        *,
        boilerplate_root: Path = BOILERPLATE_ROOT,
    ) -> None:
        """Initialise the repository.

        Args:
            conn: An open read-write connection (D-005: exactly one writer).
            boilerplate_root: Where a run's frozen phrase list is written (SPEC-022 §A5.5); overridable so a
                test can freeze into a temporary directory instead of the workspace's ``data/``.
        """
        self._conn = conn
        self._boilerplate_root = boilerplate_root

    def upsert_channel(self, channel: Channel) -> None:
        """Insert or update one channel.

        Args:
            channel: Channel to persist.

        Notes:
            No ``ON CONFLICT DO UPDATE``: DuckDB rejects it while child rows reference the row
            (videos and programmes both reference ``channels``). Instead the row is read first and
            written only when something actually differs, which also makes a config-unchanged re-run
            a genuine no-op.
        """
        existing = self._conn.execute(
            "SELECT name_en, name_ka, youtube_handle, youtube_channel_id, active "
            "FROM channels WHERE channel_id = ?",
            [channel.channel_id],
        ).fetchone()

        if existing is None:
            self._conn.execute(
                "INSERT INTO channels "
                "(channel_id, name_en, name_ka, youtube_handle, youtube_channel_id, active) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    channel.channel_id,
                    channel.name_en,
                    channel.name_ka,
                    channel.youtube_handle,
                    channel.youtube_channel_id,
                    channel.active,
                ],
            )
            return

        resolved_channel_id = channel.youtube_channel_id or existing[3]
        desired = (
            channel.name_en,
            channel.name_ka,
            channel.youtube_handle,
            resolved_channel_id,
            channel.active,
        )
        if tuple(existing) == desired:
            return

        self._conn.execute(
            "UPDATE channels SET name_en = ?, name_ka = ?, youtube_handle = ?, "
            "youtube_channel_id = ?, active = ? WHERE channel_id = ?",
            [
                channel.name_en,
                channel.name_ka,
                channel.youtube_handle,
                resolved_channel_id,
                channel.active,
                channel.channel_id,
            ],
        )

    def upsert_programme(self, programme: Programme) -> None:
        """Insert or update one programme.

        Args:
            programme: Programme to persist.

        Notes:
            Same read-then-write approach as ``upsert_channel``, for the same DuckDB reason.
        """
        patterns = list(programme.title_patterns)
        playlists = list(programme.playlist_ids)
        existing = self._conn.execute(
            "SELECT channel_id, name_en, name_ka, type, title_patterns, playlist_ids, active "
            "FROM programmes WHERE programme_id = ?",
            [programme.programme_id],
        ).fetchone()

        if existing is None:
            self._conn.execute(
                "INSERT INTO programmes "
                "(programme_id, channel_id, name_en, name_ka, type, title_patterns, "
                "playlist_ids, active) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    programme.programme_id,
                    programme.channel_id,
                    programme.name_en,
                    programme.name_ka,
                    programme.type,
                    patterns,
                    playlists,
                    programme.active,
                ],
            )
            return

        desired = (
            programme.channel_id,
            programme.name_en,
            programme.name_ka,
            programme.type,
            patterns,
            playlists,
            programme.active,
        )
        current = (
            existing[0],
            existing[1],
            existing[2],
            existing[3],
            list(existing[4]),
            list(existing[5]),
            existing[6],
        )
        if current == desired:
            return

        self._conn.execute(
            "UPDATE programmes SET channel_id = ?, name_en = ?, name_ka = ?, type = ?, "
            "title_patterns = ?, playlist_ids = ?, active = ? WHERE programme_id = ?",
            [
                programme.channel_id,
                programme.name_en,
                programme.name_ka,
                programme.type,
                patterns,
                playlists,
                programme.active,
                programme.programme_id,
            ],
        )

    def upsert_video(self, video: Video, cues: Sequence[CaptionCue]) -> None:
        """Insert or update one video and replace its cue rows atomically.

        Args:
            video: Video to persist.
            cues: Cues to store; an empty sequence clears any previous rows, which is correct for a
                video whose captions became unavailable.

        Notes:
            Two transactions, and the split is a DuckDB limitation rather than a design choice.
            DuckDB 2.0 enforces FOREIGN KEYs and rejects an UPDATE of a parent row while child rows
            still reference it — and it does not see a same-transaction child delete, so
            "delete then update in one transaction" fails too. Committing the cue deletion first
            makes the video row unreferenced, after which the UPDATE is allowed even when it touches
            the indexed ``channel_id``/``programme_id`` columns.

            The cost is a window in which a crash could leave a video row with its cues
            removed. That is acceptable because it is repairable: the raw payload is already on
            disk (§3.4) and a re-run rewrites both the row and its cues, so the state converges.
        """
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.execute("DELETE FROM captions WHERE video_id = ?", [video.video_id])
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        self._conn.execute("BEGIN TRANSACTION")
        try:
            exists = self._conn.execute(
                "SELECT 1 FROM videos WHERE video_id = ?", [video.video_id]
            ).fetchone()
            if exists:
                self._conn.execute(
                    """
                    UPDATE videos SET
                        channel_id = ?,
                        programme_id = ?,
                        published_at = ?,
                        broadcast_date_local = ?,
                        title = ?,
                        duration_s = ?,
                        caption_kind = ?,
                        caption_lang = ?,
                        status = ?
                    WHERE video_id = ?
                    """,
                    [
                        video.channel_id,
                        video.programme_id,
                        video.published_at,
                        video.broadcast_date_local,
                        video.title,
                        video.duration_s,
                        video.caption_kind,
                        video.caption_lang,
                        video.status,
                        video.video_id,
                    ],
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO videos
                        (video_id, channel_id, programme_id, published_at,
                         broadcast_date_local, title, duration_s, caption_kind, caption_lang,
                         status, first_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        video.video_id,
                        video.channel_id,
                        video.programme_id,
                        video.published_at,
                        video.broadcast_date_local,
                        video.title,
                        video.duration_s,
                        video.caption_kind,
                        video.caption_lang,
                        video.status,
                        _utc_now(),
                    ],
                )

            if cues:
                self._conn.executemany(
                    "INSERT INTO captions (video_id, idx, start_s, end_s, text) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [(video.video_id, cue.idx, cue.start_s, cue.end_s, cue.text) for cue in cues],
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

    def has_video(self, video_id: str) -> bool:
        """Report whether a video is already stored.

        Args:
            video_id: YouTube video id.

        Returns:
            True when the row exists.
        """
        row = self._conn.execute("SELECT 1 FROM videos WHERE video_id = ?", [video_id]).fetchone()
        return row is not None

    def fetch_cues(self, video_id: str) -> tuple[CaptionCue, ...]:
        """Return a video's caption cues in cue order (SPEC-003 input).

        Args:
            video_id: YouTube video id.

        Returns:
            Cues ordered by ``idx``; an empty tuple when the video has none.
        """
        rows = self._conn.execute(
            "SELECT idx, start_s, end_s, text FROM captions WHERE video_id = ? ORDER BY idx",
            [video_id],
        ).fetchall()
        return tuple(
            CaptionCue(
                idx=int(row[0]), start_s=float(row[1]), end_s=float(row[2]), text=str(row[3])
            )
            for row in rows
        )

    def list_video_ids(self) -> tuple[str, ...]:
        """Return every stored video id.

        Returns:
            Video ids in publication order, newest first.
        """
        rows = self._conn.execute(
            "SELECT video_id FROM videos ORDER BY published_at DESC"
        ).fetchall()
        return tuple(str(row[0]) for row in rows)

    def replace_segments(
        self,
        video_id: str,
        drafts: Sequence[SegmentDraft],
        seg_method: str,
        seg_version: str,
    ) -> int:
        """Replace one video's segments for a given method.

        Args:
            video_id: Owning video.
            drafts: Segments to insert; an empty sequence clears existing rows for the method.
            seg_method: Method name, e.g. ``fixed``.
            seg_version: Version of the method's rules.

        Returns:
            Number of rows written.

        Notes:
            Two transactions, for the same DuckDB reason as ``upsert_video`` (D-013): the delete is
            committed before the insert so a constraint check never sees a half-replaced set. Only
            rows with the same ``seg_method`` are removed, so a future SPEC-006 segmentation
            survives a re-run of this temporary one.
        """
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.execute(
                "DELETE FROM segments WHERE video_id = ? AND seg_method = ?",
                [video_id, seg_method],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        if not drafts:
            return 0

        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.executemany(
                "INSERT INTO segments (segment_id, video_id, start_s, end_s, text, title_ka, "
                "title_en, seg_method, seg_version) VALUES (?, ?, ?, ?, ?, NULL, NULL, ?, ?)",
                [
                    (
                        draft.segment_id,
                        video_id,
                        draft.start_s,
                        draft.end_s,
                        draft.text,
                        seg_method,
                        seg_version,
                    )
                    for draft in drafts
                ],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(drafts)

    def get_cached_call(self, key: str) -> str | None:
        """Return the stored payload for a call hash.

        Args:
            key: Call hash.

        Returns:
            The stored JSON payload, or None when the call has not been made.
        """
        row = self._conn.execute(
            "SELECT response_json FROM llm_calls WHERE call_hash = ?", [key]
        ).fetchone()
        return str(row[0]) if row else None

    def store_call(
        self,
        key: str,
        *,
        provider: str,
        model: str,
        prompt_version: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        payload_json: str,
    ) -> None:
        """Persist one LLM call.

        Args:
            key: Call hash (primary key, so a repeated call is cached rather than duplicated).
            provider: Provider key.
            model: Model id.
            prompt_version: Prompt template version.
            input_tokens: Prompt tokens.
            output_tokens: Completion tokens.
            cost_usd: Computed cost.
            payload_json: Response payload including reasoning-token totals.
        """
        self._conn.execute(
            "INSERT INTO llm_calls (call_hash, provider, model, prompt_version, input_tokens, "
            "output_tokens, cost_usd, response_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                key,
                provider,
                model,
                prompt_version,
                input_tokens,
                output_tokens,
                cost_usd,
                payload_json,
                _utc_now(),
            ],
        )

    def spent_between(self, start: datetime) -> float:
        """Return total LLM cost recorded since an instant.

        Args:
            start: Inclusive lower bound, naive UTC.

        Returns:
            Sum of `cost_usd`; zero when nothing was spent.
        """
        row = self._conn.execute(
            "SELECT coalesce(sum(cost_usd), 0) FROM llm_calls WHERE created_at >= ?", [start]
        ).fetchone()
        return float(row[0]) if row else 0.0

    def store_stance(
        self,
        rows: Sequence[tuple[str, str, str, float, str, str, str | None, str, bool]],
        *,
        run_id: str | None,
    ) -> int:
        """Write stance labels, replacing a previous label for the same key.

        Args:
            rows: ``(segment_id, target, label, confidence, model, rationale, prompt_version, quote,
                quote_verified)``.
            run_id: Optional run to attribute the labels to.

        Returns:
            Number of rows written.
        """
        if not rows:
            return 0
        moment = _utc_now()
        self._conn.execute("BEGIN TRANSACTION")
        try:
            for (
                segment_id,
                target,
                label,
                confidence,
                model,
                rationale,
                prompt_version,
                quote,
                quote_verified,
            ) in rows:
                self._conn.execute(
                    "DELETE FROM stance WHERE segment_id = ? AND target = ? AND model = ? "
                    "AND prompt_version = ?",
                    [segment_id, target, model, prompt_version],
                )
                self._conn.execute(
                    "INSERT INTO stance (segment_id, target, label, confidence, model, "
                    "prompt_version, run_id, rationale, quote, quote_verified, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        segment_id,
                        target,
                        label,
                        confidence,
                        model,
                        prompt_version,
                        run_id,
                        rationale,
                        quote,
                        quote_verified,
                        moment,
                    ],
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(rows)

    def stance_counts(
        self, target: str, *, prompt_version: str | None = None
    ) -> tuple[tuple[str, int], ...]:
        """Return label counts for a target.

        Args:
            target: Actor id.
            prompt_version: Restrict to one prompt version. Without it the counts mix label sets produced by
                different prompts, which is how a v1 figure can appear beside a v2 one.

        Returns:
            ``(label, count)`` rows ordered by label.
        """
        if prompt_version is None:
            rows = self._conn.execute(
                "SELECT label, count(*) FROM stance WHERE target = ? GROUP BY 1 ORDER BY 1",
                [target],
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT label, count(*) FROM stance WHERE target = ? AND prompt_version = ? "
                "GROUP BY 1 ORDER BY 1",
                [target, prompt_version],
            ).fetchall()
        return tuple((str(row[0]), _as_int(row[1])) for row in rows)

    def stance_rows(
        self, target: str, *, prompt_version: str | None = None
    ) -> tuple[tuple[str, str, float, str, str], ...]:
        """Return stored stance labels for a target with their segment text.

        Args:
            target: Actor id.
            prompt_version: Restrict to one prompt version; None mixes versions, which is only safe for
                diagnostics — a review must never compare labels produced by different prompts.

        Returns:
            ``(segment_id, label, confidence, rationale, segment_text)`` ordered by segment id.
        """
        if prompt_version is None:
            rows = self._conn.execute(
                "SELECT s.segment_id, s.label, s.confidence, coalesce(s.rationale, ''), g.text "
                "FROM stance s JOIN segments g ON g.segment_id = s.segment_id "
                "WHERE s.target = ? ORDER BY s.segment_id",
                [target],
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT s.segment_id, s.label, s.confidence, coalesce(s.rationale, ''), g.text "
                "FROM stance s JOIN segments g ON g.segment_id = s.segment_id "
                "WHERE s.target = ? AND s.prompt_version = ? ORDER BY s.segment_id",
                [target, prompt_version],
            ).fetchall()
        return tuple(
            (
                str(row[0]),
                str(row[1]),
                float(row[2]) if row[2] is not None else 0.0,
                str(row[3]),
                str(row[4]),
            )
            for row in rows
        )

    def list_segments_with_date(
        self, method: str | None = None
    ) -> tuple[tuple[str, str, str], ...]:
        """Return segments with their broadcast date.

        Args:
            method: Restrict to one ``seg_method``; None returns every method mixed.

        Returns:
            ``(segment_id, date_iso, text)`` ordered by date and time.
        """
        if method is None:
            rows = self._conn.execute(
                "SELECT s.segment_id, CAST(v.broadcast_date_local AS VARCHAR), s.text "
                "FROM segments s JOIN videos v ON v.video_id = s.video_id "
                "ORDER BY v.broadcast_date_local, s.start_s"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT s.segment_id, CAST(v.broadcast_date_local AS VARCHAR), s.text "
                "FROM segments s JOIN videos v ON v.video_id = s.video_id "
                "WHERE s.seg_method = ? ORDER BY v.broadcast_date_local, s.start_s",
                [method],
            ).fetchall()
        return tuple((str(row[0]), str(row[1]), str(row[2])) for row in rows)

    def topic_counts_by_day(self) -> tuple[tuple[str, str, int], ...]:
        """Return ``(date_iso, topic_id, count)`` for the latest topics run.

        Returns:
            One row per date and topic, outliers included under topic ``-1``.
        """
        rows = self._conn.execute(
            "SELECT CAST(v.broadcast_date_local AS VARCHAR), CAST(r.topic_id AS VARCHAR), count(*) "
            "FROM res_topics r "
            "JOIN segments s ON s.segment_id = r.segment_id "
            "JOIN videos v ON v.video_id = s.video_id "
            "WHERE r.run_id = ("
            "  SELECT run_id FROM runs WHERE stage = 'topics' ORDER BY started_at DESC LIMIT 1) "
            "GROUP BY 1, 2 ORDER BY 1, 2"
        ).fetchall()
        return tuple((str(row[0]), str(row[1]), _as_int(row[2])) for row in rows)

    def stance_labels(self, target: str, *, prompt_version: str) -> dict[str, str]:
        """Return segment id to primary label for one target and prompt version.

        Args:
            target: Actor id.
            prompt_version: Only labels produced by this prompt.

        Returns:
            Mapping of segment id to label.
        """
        rows = self._conn.execute(
            "SELECT segment_id, label FROM stance WHERE target = ? AND prompt_version = ?",
            [target, prompt_version],
        ).fetchall()
        return {str(row[0]): str(row[1]) for row in rows}

    def store_validation(
        self, rows: Sequence[tuple[str, str, float]], *, validator_model: str
    ) -> int:
        """Write validation results.

        Args:
            rows: ``(segment_id, validator_label, agreement)``.
            validator_model: Model that produced the verdicts.

        Returns:
            Number of rows written.
        """
        if not rows:
            return 0
        self._conn.execute("BEGIN TRANSACTION")
        try:
            for segment_id, validator_label, agreement in rows:
                self._conn.execute(
                    "DELETE FROM validation WHERE segment_id = ? AND validator_model = ?",
                    [segment_id, validator_model],
                )
                self._conn.execute(
                    "INSERT INTO validation (run_id, segment_id, validator_model, agreement, "
                    "validator_label) VALUES (?, ?, ?, ?, ?)",
                    [None, segment_id, validator_model, agreement, validator_label],
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(rows)

    def validated_segments(self, validator_model: str) -> set[str]:
        """Return segment ids already validated by a model.

        Args:
            validator_model: Model name.

        Returns:
            Segment ids, so a later run can skip them and accumulate instead of repeating.
        """
        rows = self._conn.execute(
            "SELECT segment_id FROM validation WHERE validator_model = ?", [validator_model]
        ).fetchall()
        return {str(row[0]) for row in rows}

    def validation_labels(self, validator_model: str) -> dict[str, str]:
        """Return the validator's label per segment, for cumulative statistics.

        Args:
            validator_model: Model name.

        Returns:
            Mapping of segment id to validator label, skipping rows stored before labels were kept.
        """
        rows = self._conn.execute(
            "SELECT segment_id, validator_label FROM validation "
            "WHERE validator_model = ? AND validator_label IS NOT NULL",
            [validator_model],
        ).fetchall()
        return {str(row[0]): str(row[1]) for row in rows}

    def publication_stance_rows(
        self, target: str, *, prompt_version: str | None = None
    ) -> tuple[tuple[str, str, str, str, str, float, str], ...]:
        """Return labelled publications for a review sample.

        Args:
            target: Actor id.
            prompt_version: Restrict to one prompt version; None returns every version.

        Returns:
            ``(publication_id, source_id, leaning, title, label, confidence, target)`` rows, newest first.

        Notes:
            Only rows the model labelled: a review measures agreement with the model, so an unlabelled
            publication has nothing to agree with. The prompt filter exists because a label written by prompt v2
            is not comparable with one written by v3 — mixing them would average two different instruments.
        """
        query = (
            "SELECT ps.publication_id, p.source_id, s.leaning, p.title, ps.label, "
            "coalesce(ps.confidence, 0), ps.target "
            "FROM publication_stance ps "
            "JOIN publications p ON p.publication_id = ps.publication_id "
            "JOIN sources s ON s.source_id = p.source_id "
            "WHERE ps.target = ?"
        )
        parameters: list[object] = [target]
        if prompt_version is not None:
            query += " AND ps.prompt_version = ?"
            parameters.append(prompt_version)
        query += " ORDER BY p.published_at DESC NULLS LAST, p.fetched_at DESC"
        rows = self._conn.execute(query, parameters).fetchall()
        return tuple(
            (
                str(row[0]),
                str(row[1]),
                str(row[2]),
                str(row[3]),
                str(row[4]),
                float(str(row[5])),
                str(row[6]),
            )
            for row in rows
        )

    def publication_excerpts(self, publication_ids: Sequence[str]) -> dict[str, str]:
        """Return stored excerpts for the given publications.

        Args:
            publication_ids: Ids to read.

        Returns:
            Id to excerpt.
        """
        if not publication_ids:
            return {}
        placeholders = ", ".join("?" for _ in publication_ids)
        rows = self._conn.execute(
            f"SELECT publication_id, coalesce(excerpt, '') FROM publications "
            f"WHERE publication_id IN ({placeholders})",
            list(publication_ids),
        ).fetchall()
        return {str(row[0]): str(row[1]) for row in rows}

    def duplicate_by_body(self, *, source_id: str, body_hash: str, url: str) -> str | None:
        """Return an existing publication with the same body text, if any.

        Args:
            source_id: Source to search.
            body_hash: Hash of the extracted body.
            url: URL being ingested, which is allowed to match itself.

        Returns:
            The other publication's URL, or None.

        Notes:
            Measured 2026-11-28: Imedi republished one article under two URLs, and both rows carried the same
            labels, so a single opinion was counted twice.
        """
        row = self._conn.execute(
            "SELECT url FROM publications WHERE source_id = ? AND body_hash = ? AND url <> ? LIMIT 1",
            [source_id, body_hash, url],
        ).fetchone()
        return str(row[0]) if row is not None else None

    def publication_stats(self) -> tuple[tuple[str, str, int, int, str | None, str | None], ...]:
        """Return per-source counts and date coverage.

        Returns:
            ``(source_id, leaning, total, dated, first_day, last_day)``.
        """
        rows = self._conn.execute(
            "SELECT p.source_id, s.leaning, count(*), count(p.published_at), "
            "CAST(min(p.published_at) AS DATE), CAST(max(p.published_at) AS DATE) "
            "FROM publications p JOIN sources s ON s.source_id = p.source_id "
            "WHERE p.status = ? "
            "GROUP BY 1, 2 ORDER BY 1",
            [PUBLICATION_ACTIVE_STATUS],
        ).fetchall()
        return tuple(
            (
                str(row[0]),
                str(row[1]),
                _as_int(row[2]),
                _as_int(row[3]),
                str(row[4]) if row[4] is not None else None,
                str(row[5]) if row[5] is not None else None,
            )
            for row in rows
        )

    def list_publications_in_window(
        self, *, source_id: str, start: object, end: object
    ) -> tuple[tuple[str, str, str], ...]:
        """Return publications inside a date window.

        Args:
            source_id: Source to read.
            start: First day, inclusive.
            end: Last day, inclusive.

        Returns:
            ``(publication_id, title, excerpt)`` rows.
        """
        rows = self._conn.execute(
            "SELECT publication_id, title, coalesce(excerpt, '') FROM publications "
            "WHERE source_id = ? AND published_at IS NOT NULL "
            "AND CAST(published_at AS DATE) BETWEEN ? AND ? AND status = ?",
            [source_id, start, end, PUBLICATION_ACTIVE_STATUS],
        ).fetchall()
        return tuple((str(row[0]), str(row[1]), str(row[2])) for row in rows)

    def set_publication_date(self, publication_id_value: str, published_at: object) -> int:
        """Write a publication's timestamp when it has none.

        Args:
            publication_id_value: Publication id.
            published_at: Timestamp to write.

        Returns:
            Number of rows changed.

        Notes:
            Only fills a missing value: an explicit date parsed from a listing is more trustworthy than a
            sitemap ``lastmod``, which records the last edit rather than publication.
        """
        before = self._conn.execute(
            "SELECT count(*) FROM publications WHERE publication_id = ? AND published_at IS NULL",
            [publication_id_value],
        ).fetchone()
        if not before or int(str(before[0])) == 0:
            return 0
        self._conn.execute(
            "UPDATE publications SET published_at = ? WHERE publication_id = ?",
            [published_at, publication_id_value],
        )
        return 1

    def list_web_sources(self, *, active_only: bool = True) -> tuple[WebSource, ...]:
        """Return configured web sources.

        Args:
            active_only: Restrict to sources taking part in runs.

        Returns:
            Sources ordered by id.
        """
        query = (
            "SELECT source_id, name_en, leaning, base_url, access_mode, kind, listing_url, "
            "active, leaning_note, sitemap_url, leaning_assigned, link_pattern, feasibility_verdict, "
            "robots_hash, coverage_from, yield_pct FROM sources"
        )
        if active_only:
            query += " WHERE active"
        query += " ORDER BY source_id"
        rows = self._conn.execute(query).fetchall()
        return tuple(
            WebSource(
                source_id=str(row[0]),
                name_en=str(row[1]),
                leaning=str(row[2]),
                base_url=str(row[3]),
                access_mode=str(row[4]),
                kind=str(row[5]),
                listing_url=str(row[6]),
                active=bool(row[7]),
                leaning_note=str(row[8]) if row[8] is not None else None,
                sitemap_url=str(row[9]) if row[9] is not None else None,
                leaning_assigned=bool(row[10]),
                link_pattern=str(row[11]) if row[11] is not None else r"/ka/siaxleebi/|/ge/",
                feasibility_verdict=str(row[12]) if row[12] is not None else None,
                robots_hash=str(row[13]) if row[13] is not None else None,
                coverage_from=date.fromisoformat(str(row[14])) if row[14] is not None else None,
                yield_pct=float(str(row[15])) if row[15] is not None else None,
            )
            for row in rows
        )

    def record_source_run(
        self,
        *,
        source_id: str,
        robots_hash: str | None = None,
        coverage_from: date | None = None,
        yield_pct: float | None = None,
    ) -> None:
        """Update a source's ingest bookkeeping columns after a run (SPEC-020 FR-6, FR-8, FR-12).

        Args:
            source_id: Source that ran.
            robots_hash: Content hash of the robots.txt just read, or None to leave unchanged.
            coverage_from: Earliest publication date reached; only moves backwards.
            yield_pct: Latest per-run yield, or None to leave unchanged.

        Notes:
            Every field is coalesced onto the stored value, and ``yield_pct`` is why that matters: one run
            writes robots and coverage, another writes the yield, so an unconditional assignment would erase
            a measured yield with NULL — which is exactly how the smoke-run yields in SPEC-020 were lost
            before 2026-12-05 (FR-6). A caller that means "no yield this run" passes None and keeps the last
            measurement; the column records the latest measurement, not the latest run.
        """
        self._conn.execute(
            "UPDATE sources SET robots_hash = coalesce(?, robots_hash), "
            "coverage_from = CASE "
            "  WHEN ? IS NULL THEN coverage_from "
            "  WHEN coverage_from IS NULL THEN ? "
            "  WHEN ? < coverage_from THEN ? "
            "  ELSE coverage_from END, "
            "yield_pct = coalesce(?, yield_pct) "
            "WHERE source_id = ?",
            [
                robots_hash,
                coverage_from,
                coverage_from,
                coverage_from,
                coverage_from,
                yield_pct,
                source_id,
            ],
        )

    def undated_publication_count(self, *, source_id: str) -> int:
        """Return how many stored publications of a source have no reliable date (SPEC-020 FR-9).

        Args:
            source_id: Source to count.

        Returns:
            Number of rows whose ``published_at`` is NULL.
        """
        row = self._conn.execute(
            "SELECT count(*) FROM publications WHERE source_id = ? AND published_at IS NULL",
            [source_id],
        ).fetchone()
        return _as_int(row[0]) if row else 0

    def undated_publication_urls(self, *, source_id: str) -> tuple[tuple[str, str], ...]:
        """Return ``(publication_id, url)`` for stored publications of a source that have no date.

        Args:
            source_id: Source to read.

        Returns:
            Rows whose ``published_at`` is NULL, so a re-date pass can fetch each article page once.
            Retired (``status = 'gone'``) rows are skipped: the pass exists to fetch the page, and a
            retired page is the outlet's "not found" template rather than an article (FR-A1.3).
        """
        rows = self._conn.execute(
            "SELECT publication_id, url FROM publications "
            "WHERE source_id = ? AND published_at IS NULL AND status = ?",
            [source_id, PUBLICATION_ACTIVE_STATUS],
        ).fetchall()
        return tuple((str(row[0]), str(row[1])) for row in rows)

    def upsert_publication(self, row: Sequence[object]) -> int:
        """Insert or update one publication.

        Args:
            row: ``(publication_id, source_id, url, title, published_at, programme, excerpt, body_hash,
                body_chars, fetched_at, discovery_source)``.

        Returns:
            Number of rows written.

        Notes:
            The update path exists so a re-fetch refreshes the title or excerpt without creating a second row;
            a publication's identity is its URL within its source.

            ``discovery_source`` is written on insert and **never rewritten** by an update: a row recovered from
            the saved archive list stays archive-discovered even when a later native walk re-fetches the same
            URL, because the fact that matters (how this row first entered the corpus, SPEC-023 FR-17.3) is
            history, not current state.
        """
        self._conn.execute("BEGIN TRANSACTION")
        try:
            previous = self._conn.execute(
                "SELECT body_hash FROM publications WHERE publication_id = ?", [row[0]]
            ).fetchone()
            existing = previous is not None
            if existing:
                # A plain UPDATE, not ON CONFLICT DO UPDATE: DuckDB implements the latter as delete+insert,
                # and `publication_stance` references this row, so it fails with a foreign-key error
                # (measured 2026-11-26). The key never changes here, so the reference stays valid.
                self._conn.execute(
                    "UPDATE publications SET "
                    "title = ?, "
                    "published_at = coalesce(?, published_at), "
                    "programme = coalesce(?, programme), "
                    "excerpt = ?, "
                    "body_hash = ?, "
                    "body_chars = ?, "
                    "fetched_at = ? "
                    "WHERE publication_id = ?",
                    [row[3], row[4], row[5], row[6], row[7], row[8], row[9], row[0]],
                )
            else:
                self._conn.execute(
                    "INSERT INTO publications (publication_id, source_id, url, title, published_at, "
                    "programme, excerpt, body_hash, body_chars, fetched_at, discovery_source) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    list(row),
                )
            # Labels computed on the previous text are stale: measured 2026-11-28, a `critical` label for
            # Ivanishvili survived a re-extraction that removed his only mention (it was a related-article
            # teaser). A label must always describe the text that is stored now.
            if existing and (previous is None or previous[0] != row[7]):
                self._conn.execute(
                    "DELETE FROM publication_stance WHERE publication_id = ?", [row[0]]
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return 1

    def list_publications(
        self, *, source_id: str | None = None, limit: int = 500
    ) -> tuple[tuple[str, str, str, str, str], ...]:
        """Return stored publications with their source leaning.

        Args:
            source_id: Restrict to one source, or None for all.
            limit: Maximum rows.

        Returns:
            ``(publication_id, source_id, title, excerpt, leaning)`` ordered by publication time.
        """
        query = (
            "SELECT p.publication_id, p.source_id, p.title, coalesce(p.excerpt, ''), s.leaning "
            "FROM publications p JOIN sources s ON s.source_id = p.source_id"
        )
        parameters: list[object] = []
        if source_id is not None:
            query += " WHERE p.source_id = ?"
            parameters.append(source_id)
        query += " ORDER BY coalesce(p.published_at, p.fetched_at) DESC LIMIT ?"
        parameters.append(limit)
        rows = self._conn.execute(query, parameters).fetchall()
        return tuple(
            (str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4])) for row in rows
        )

    def store_publication_stance(
        self,
        rows: Sequence[tuple[str, str, str, float, str, str, str, bool]],
        *,
        prompt_version: str,
    ) -> int:
        """Write stance labels for publications.

        Args:
            rows: ``(publication_id, target, label, confidence, model, rationale, quote, verified)``.
            prompt_version: Prompt that produced the labels.

        Returns:
            Number of rows written.
        """
        if not rows:
            return 0
        moment = _utc_now()
        self._conn.execute("BEGIN TRANSACTION")
        try:
            for (
                publication_id,
                target,
                label,
                confidence,
                model,
                rationale,
                quote,
                verified,
            ) in rows:
                self._conn.execute(
                    "DELETE FROM publication_stance WHERE publication_id = ? AND target = ? "
                    "AND model = ? AND prompt_version = ?",
                    [publication_id, target, model, prompt_version],
                )
                self._conn.execute(
                    "INSERT INTO publication_stance (publication_id, target, label, confidence, "
                    "model, prompt_version, quote, quote_verified, rationale, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        publication_id,
                        target,
                        label,
                        confidence,
                        model,
                        prompt_version,
                        quote,
                        verified,
                        rationale,
                        moment,
                    ],
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(rows)

    def publication_stance_counts(
        self, target: str, *, prompt_version: str | None = None
    ) -> tuple[tuple[str, str, str, int], ...]:
        """Return label counts for a target grouped by source leaning.

        Args:
            target: Actor id.
            prompt_version: Restrict to one prompt version; None mixes them, which is only safe for a
                diagnostic.

        Returns:
            ``(leaning, source_id, label, count)`` rows.
        """
        query = (
            "SELECT s.leaning, p.source_id, ps.label, count(*) "
            "FROM publication_stance ps "
            "JOIN publications p ON p.publication_id = ps.publication_id "
            "JOIN sources s ON s.source_id = p.source_id "
            "WHERE ps.target = ?"
        )
        parameters: list[object] = [target]
        if prompt_version is not None:
            query += " AND ps.prompt_version = ?"
            parameters.append(prompt_version)
        query += " GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
        rows = self._conn.execute(query, parameters).fetchall()
        return tuple((str(row[0]), str(row[1]), str(row[2]), _as_int(row[3])) for row in rows)

    def latest_topics_run(self) -> str | None:
        """Return the newest run that produced topics.

        Returns:
            The run id, or None when no topic run exists.
        """
        row = self._conn.execute(
            "SELECT t.run_id FROM topics t JOIN runs r ON r.run_id = t.run_id "
            "ORDER BY r.started_at DESC LIMIT 1"
        ).fetchone()
        return str(row[0]) if row else None

    def latest_framing_run(self) -> str | None:
        """Return the newest run that stored frame clusters (SPEC-014).

        Returns:
            The run id, or None when no framing run exists.
        """
        row = self._conn.execute(
            "SELECT c.run_id FROM frame_clusters c JOIN runs r ON r.run_id = c.run_id "
            "ORDER BY r.started_at DESC LIMIT 1"
        ).fetchone()
        return str(row[0]) if row else None

    def list_topics(self, run_id: str) -> tuple[tuple[int, str | None, tuple[str, ...], int], ...]:
        """Return topics of one run.

        Args:
            run_id: Topics run.

        Returns:
            Rows of ``(topic_id, label_ka, keywords, n_segments)`` ordered by size.
        """
        rows = self._conn.execute(
            "SELECT topic_id, label_ka, keywords, n_segments FROM topics "
            "WHERE run_id = ? ORDER BY n_segments DESC",
            [run_id],
        ).fetchall()
        return tuple(
            (
                _as_int(row[0]),
                str(row[1]) if row[1] is not None else None,
                tuple(str(word) for word in (row[2] or [])),
                _as_int(row[3]),
            )
            for row in rows
        )

    def update_topic_labels(self, run_id: str, labels: Mapping[int, tuple[str, str | None]]) -> int:
        """Write LLM labels onto topic rows.

        Args:
            run_id: Topics run.
            labels: Mapping of topic id to ``(label_ka, label_en)``.

        Returns:
            Number of rows updated.
        """
        if not labels:
            return 0
        self._conn.execute("BEGIN TRANSACTION")
        try:
            for topic_id, (label_ka, label_en) in labels.items():
                self._conn.execute(
                    "UPDATE topics SET label_ka = ?, label_en = ? "
                    "WHERE run_id = ? AND topic_id = ?",
                    [label_ka, label_en, run_id, topic_id],
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(labels)

    def list_segments(self, method: str | None = None) -> tuple[tuple[str, str], ...]:
        """Return stored segments as ``(segment_id, text)``.

        Args:
            method: Restrict to one ``seg_method``; None returns every method mixed.

        Returns:
            Segments in video and time order.

        Notes:
            The default is deliberately "all": a caller that wants one segmentation must say so,
            because after D-027 two segmentations coexist and a silent mix would double the corpus.
            The analysis passes ``ACTIVE_SEG_METHOD`` explicitly.
        """
        if method is None:
            rows = self._conn.execute(
                "SELECT segment_id, text FROM segments ORDER BY video_id, start_s"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT segment_id, text FROM segments WHERE seg_method = ? "
                "ORDER BY video_id, start_s",
                [method],
            ).fetchall()
        return tuple((str(row[0]), str(row[1])) for row in rows)

    def list_segments_with_video(
        self, method: str | None = None
    ) -> tuple[tuple[str, str, str], ...]:
        """Return segments with their owning video.

        Args:
            method: Restrict to one ``seg_method``; None returns every method mixed.

        Returns:
            ``(segment_id, video_id, text)`` in video and time order.
        """
        if method is None:
            rows = self._conn.execute(
                "SELECT segment_id, video_id, text FROM segments ORDER BY video_id, start_s"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT segment_id, video_id, text FROM segments WHERE seg_method = ? "
                "ORDER BY video_id, start_s",
                [method],
            ).fetchall()
        return tuple((str(row[0]), str(row[1]), str(row[2])) for row in rows)

    def replace_topic_results(
        self,
        run_id: str,
        assignments: Sequence[TopicAssignment],
        summaries: Sequence[TopicSummary],
        method_version: str,
    ) -> int:
        """Replace the active topic assignment for every segment.

        Args:
            run_id: Owning run.
            assignments: One assignment per segment.
            summaries: One summary per topic, including the outlier bucket.
            method_version: Version recorded on every assignment row.

        Returns:
            Number of assignment rows written.

        Notes:
            Two transactions (D-013): the previous assignments are deleted and committed before the
            new ones are inserted, because `res_topics` references both `segments` and `runs`. Only
            the *active* assignment is replaced — `topics` rows are scoped by `run_id`, so an
            earlier run's topic metadata survives for comparison (SPEC-007 §4).
        """
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.execute("DELETE FROM res_topics")
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        if not assignments:
            return 0

        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.executemany(
                "INSERT INTO topics (run_id, topic_id, label_ka, label_en, keywords, n_segments) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        run_id,
                        summary.topic_id,
                        summary.label_ka,
                        summary.label_en,
                        list(summary.keywords),
                        summary.n_segments,
                    )
                    for summary in summaries
                ],
            )
            self._conn.executemany(
                "INSERT INTO res_topics "
                "(segment_id, run_id, topic_id, probability, method_version) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        assignment.segment_id,
                        run_id,
                        assignment.topic_id,
                        assignment.probability,
                        method_version,
                    )
                    for assignment in assignments
                ],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(assignments)

    def start_run(self, stage: str, params_json: str) -> str:
        """Open a run row.

        Args:
            stage: Pipeline stage name, e.g. ``collect``.
            params_json: JSON of the run parameters.

        Returns:
            The new run id.
        """
        run_id = uuid.uuid4().hex
        self._conn.execute(
            """
            INSERT INTO runs (run_id, stage, params_json, started_at, status)
            VALUES (?, ?, ?, ?, 'running')
            """,
            [run_id, stage, params_json, _utc_now()],
        )
        return run_id

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        n_items: int,
        watermark: str | None,
        error: str | None,
    ) -> None:
        """Finalise a run row.

        Args:
            run_id: Run to finalise.
            status: ``ok``, ``failed`` or ``blocked``.
            n_items: Items successfully processed.
            watermark: Newest processed date, ISO-8601, or None.
            error: Error summary when not ``ok``.
        """
        self._conn.execute(
            """
            UPDATE runs
               SET status = ?, finished_at = ?, n_items = ?, watermark = ?, error = ?
             WHERE run_id = ?
            """,
            [status, _utc_now(), n_items, watermark, error, run_id],
        )

    def freeze_boilerplate(self, payload: str) -> tuple[str, str]:
        """Write one window's phrase list and return ``(path, sha256)`` of the file (SPEC-022 §A5.5).

        Args:
            payload: The deterministic JSON :func:`gtaf.application.agenda.boilerplate_payload` produced.

        Returns:
            The path written, as a POSIX-style string for the run parameters, and the digest of the bytes.

        Notes:
            The name is content-addressed, so re-running the same window rewrites identical bytes instead of growing
            a new file per attempt, and a run row can never cite a list that a later measurement overwrote.

            The bytes are written as they were hashed. `Path.write_text` would translate ``\\n`` to ``\\r\\n`` on
            Windows, so the file on disk would not hash to the digest the run records and every outside check
            of the citation would fail (SPEC-022 A5.7).
        """
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        path = self._boilerplate_root / f"{digest[:16]}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload.encode("utf-8"))
        return path.as_posix(), digest

    def list_topic_publications(self) -> tuple[TopicPublication, ...]:
        """Return every publication that carries a topic, oldest first (SPEC-014 FR-1).

        Returns:
            One record per publication/topic assignment.

        Notes:
            An empty result is a real answer: nothing in the pipeline assigns topics to web publications
            yet, so the framing stage must refuse rather than derive a topic from a headline.
        """
        rows = self._conn.execute(
            """
            SELECT t.topic_id, t.topic_label, p.publication_id, p.source_id, p.published_at,
                   p.title, COALESCE(p.excerpt, p.title)
              FROM publication_topics t
              JOIN publications p ON p.publication_id = t.publication_id
             ORDER BY p.published_at, p.publication_id
            """
        ).fetchall()
        return tuple(
            TopicPublication(
                topic_id=_as_int(row[0]),
                topic_label=str(row[1]),
                publication_id=str(row[2]),
                source_id=str(row[3]),
                published_at=row[4],
                title=str(row[5]),
                excerpt=str(row[6]),
            )
            for row in rows
        )

    def store_framing(self, rows: Sequence[FrameRow], *, run_id: str) -> int:
        """Write extracted frames.

        Args:
            rows: One frame per publication.
            run_id: Owning run.

        Returns:
            Number of rows written.

        Notes:
            Keyed on ``(publication_id, prompt_version)``, so re-extracting a publication replaces its
            earlier frame instead of leaving two answers for the same text.
        """
        if not rows:
            return 0
        moment = _utc_now()
        self._conn.execute("BEGIN TRANSACTION")
        try:
            for row in rows:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO res_framing (
                        run_id, publication_id, topic_id, source_id, published_on, problem, cause,
                        moral_judgement, remedy, n_functions, partial, model, prompt_version,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        run_id,
                        row.publication_id,
                        row.topic_id,
                        row.source_id,
                        row.published_on,
                        row.functions.problem,
                        row.functions.cause,
                        row.functions.moral_judgement,
                        row.functions.remedy,
                        len(row.functions.present()),
                        row.functions.is_partial(),
                        row.model,
                        row.prompt_version,
                        moment,
                    ],
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(rows)

    def store_topic_status(
        self, rows: Sequence[tuple[int, date, str, int, str]], *, run_id: str
    ) -> int:
        """Write the outlet-week status marker for every topic cell (FR-1).

        Args:
            rows: ``(topic_id, week_start, source_id, n_publications, status)``.
            run_id: Owning run.

        Returns:
            Number of cells written.
        """
        if not rows:
            return 0
        self._conn.executemany(
            """
            INSERT INTO framing_topic_status (
                run_id, topic_id, week_start, source_id, n_publications, status
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                [run_id, topic_id, week, source_id, count, status]
                for topic_id, week, source_id, count, status in rows
            ],
        )
        return len(rows)

    def store_frame_clusters(self, rows: Sequence[ClusterRecord], *, run_id: str) -> int:
        """Write the run's inductive frame clusters (FR-3).

        Args:
            rows: One record per cluster.
            run_id: Owning run.

        Returns:
            Number of clusters written.
        """
        if not rows:
            return 0
        self._conn.executemany(
            """
            INSERT OR REPLACE INTO frame_clusters (
                run_id, cluster_id, size, label_en, label_ka, functions_present, partial,
                method_version, prompt_version, validation_sample, agreement, validator_model,
                validated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                [
                    run_id,
                    record.cluster_id,
                    record.size,
                    record.label_en,
                    record.label_ka,
                    list(record.functions_present),
                    record.partial,
                    record.method_version,
                    record.prompt_version,
                    record.validation_sample,
                    record.agreement,
                    record.validator_model,
                    record.validated,
                ]
                for record in rows
            ],
        )
        return len(rows)

    def list_window_publications(
        self,
        *,
        start: date,
        end: date,
        sources: Sequence[str] | None = PILOT_SHARE_SOURCES,
    ) -> tuple[WebPublication, ...]:
        """Return the window's stored publications that belong in a pilot figure, oldest first (SPEC-022 FR-1).

        Args:
            start: First day of the window.
            end: Last day, inclusive.
            sources: Provenance values to include (``discovery_source``). Defaults to the pilot's native rows;
                pass ``None`` to read every provenance, which only a coverage count should do (FR-17.3).

        Returns:
            One record per publication. Publications without a stored date are excluded: a publication
            whose date is unknown cannot be placed in an outlet-week, so counting it would inflate the
            window.

        Notes:
            ``body_chars`` is the excerpt length the database knows; the agenda reads the full body from
            the cache and never trusts this column as body text (FR-5).

            The provenance filter is **on by default**, and that is the point: SPEC-023 §10.2.6 asks that no
            query include archive-discovered rows in a pilot share by accident. A caller that wants the
            recovered rows as well says so, and reads them as a separate count beside the pilot's (D-053).
        """
        query = (
            "SELECT publication_id, source_id, CAST(published_at AS DATE), title, "
            "body_chars, body_hash "
            "FROM publications "
            "WHERE published_at IS NOT NULL "
            "AND CAST(published_at AS DATE) BETWEEN ? AND ? "
            "AND status = ?"
        )
        parameters: list[object] = [start, end, PUBLICATION_ACTIVE_STATUS]
        if sources is not None:
            placeholders = ", ".join("?" for _ in sources)
            query += f" AND discovery_source IN ({placeholders})"
            parameters.extend(sources)
        query += " ORDER BY published_at, publication_id"
        rows = self._conn.execute(query, parameters).fetchall()

        return tuple(
            WebPublication(
                publication_id=str(row[0]),
                source_id=str(row[1]),
                published_on=row[2],
                title=str(row[3]),
                body_chars=_as_int(row[4]),
                body_hash=None if row[5] is None else str(row[5]),
            )
            for row in rows
        )

    def discovery_source_counts(
        self,
        *,
        source_id: str | None = None,
        start: date | None = None,
        end: date | None = None,
    ) -> tuple[tuple[str, str, int], ...]:
        """Return ``(source_id, discovery_source, count)`` over active dated rows (SPEC-023 FR-17.3).

        Args:
            source_id: Restrict to one outlet, or None for every outlet.
            start: First publication day to include, or None for no lower bound.
            end: Last publication day to include, or None for no upper bound.

        Returns:
            One row per outlet and provenance, ordered by outlet then provenance.

        Notes:
            FR-17.3 asks for the recovered rows to be *counted and reported separately* from the pilot's. This is
            the count that does it: the pilot's denominators are the native rows, and the archive rows sit beside
            them, never inside them (D-053).
        """
        query = (
            "SELECT source_id, discovery_source, count(*) FROM publications "
            "WHERE status = ? AND published_at IS NOT NULL"
        )
        parameters: list[object] = [PUBLICATION_ACTIVE_STATUS]
        if source_id is not None:
            query += " AND source_id = ?"
            parameters.append(source_id)
        if start is not None:
            query += " AND CAST(published_at AS DATE) >= ?"
            parameters.append(start)
        if end is not None:
            query += " AND CAST(published_at AS DATE) <= ?"
            parameters.append(end)
        query += " GROUP BY source_id, discovery_source ORDER BY source_id, discovery_source"
        return tuple(
            (str(row[0]), str(row[1]), _as_int(row[2]))
            for row in self._conn.execute(query, parameters).fetchall()
        )

    def list_publication_urls(
        self, *, source_id: str, start: date | None = None, end: date | None = None
    ) -> tuple[tuple[str, str, date], ...]:
        """Return ``(publication_id, url, published_on)`` for a source's dated publications (§4.4).

        Args:
            source_id: Source whose publications are listed.
            start: First publication day to include, or None for no lower bound.
            end: Last publication day to include, or None for no upper bound.

        Returns:
            One triple per dated publication, oldest first. Undated publications are excluded: the
            backfill is bounded by publication day, and a publication with no day cannot be placed.
            Retired (``status = 'gone'``) rows are excluded too: their page is still the outlet's
            "not found" template, so a pass that listed them would spend a request per row for ever and
            its work list would not match the denominator the coverage report quotes (FR-A1.3).

        Notes:
            Only the URL is read — the body lives in the file cache, never in the database (FR-5).
        """
        clauses = [
            "source_id = ?",
            "published_at IS NOT NULL",
            "url IS NOT NULL",
            "status = ?",
        ]
        params: list[object] = [source_id, PUBLICATION_ACTIVE_STATUS]
        if start is not None:
            clauses.append("CAST(published_at AS DATE) >= ?")
            params.append(start)
        if end is not None:
            clauses.append("CAST(published_at AS DATE) <= ?")
            params.append(end)
        rows = self._conn.execute(
            f"SELECT publication_id, url, CAST(published_at AS DATE) FROM publications "
            f"WHERE {' AND '.join(clauses)} ORDER BY published_at, publication_id",
            params,
        ).fetchall()
        return tuple((str(row[0]), str(row[1]), row[2]) for row in rows)

    def latest_publication_date(self, *, source_id: str) -> datetime | None:
        """Return the newest stored publication instant for a source (SPEC-024 FR-3).

        Args:
            source_id: Source whose newest publication is asked about.

        Returns:
            The newest ``published_at`` among the source's active publications, or None when it holds
            none.

        Notes:
            Retired (``status = 'gone'``) rows are excluded for the same reason
            :meth:`list_publication_urls` excludes them: a dead link is not coverage, and counting it
            would tell the daily run it had reached a day it never read (SPEC-024 FR-3).
        """
        row = self._conn.execute(
            "SELECT max(published_at) FROM publications WHERE source_id = ? AND status = ?",
            [source_id, PUBLICATION_ACTIVE_STATUS],
        ).fetchone()
        if row is None or row[0] is None:
            return None
        value = row[0]
        return value if isinstance(value, datetime) else None

    def replace_publication_topics(
        self,
        assignments: Sequence[WebTopicAssignment],
        *,
        method_version: str,
        labels: Mapping[int, str | None],
    ) -> int:
        """Replace the current web topic assignment with one fit's (SPEC-022 FR-17, D-013).

        Args:
            assignments: One assignment per modelled publication.
            method_version: Version recorded on every row.
            labels: ``topic_id -> Georgian label``, stored as ``topic_label``.

        Returns:
            Number of assignment rows written.

        Notes:
            Two transactions for the same reason as :meth:`replace_topic_results`: the previous
            generation is deleted and committed before the new one is inserted, so a crash between the
            two leaves an empty assignment rather than a mixture of two fits.
        """
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.execute("DELETE FROM publication_topics")
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        # Outliers are not written: a publication without a topic must stay absent, so a reader cannot
        # mistake it for a topic member (SPEC-022 §3 Never).
        members = [a for a in assignments if a.topic_id >= 0]
        if not members:
            return 0

        moment = _utc_now()
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.executemany(
                "INSERT INTO publication_topics "
                "(publication_id, topic_id, topic_label, method_version, assigned_at) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        assignment.publication_id,
                        assignment.topic_id,
                        labels.get(assignment.topic_id) or f"topic {assignment.topic_id}",
                        method_version,
                        moment,
                    )
                    for assignment in members
                ],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(members)

    def store_web_topics(self, rows: Sequence[WebTopicRow], *, run_id: str) -> int:
        """Write one ``web_topics`` row per discovered topic (SPEC-022 §6).

        Args:
            rows: Topics that survived the size floor.
            run_id: Owning run.

        Returns:
            Number of rows written.
        """
        if not rows:
            return 0
        self._conn.executemany(
            "INSERT INTO web_topics "
            "(run_id, topic_id, label_ka, label_en, keywords, n_publications, n_fit_sample, "
            " method_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    run_id,
                    row.topic_id,
                    row.label_ka,
                    row.label_en,
                    list(row.keywords),
                    row.n_publications,
                    row.n_fit_sample,
                    row.method_version,
                )
                for row in rows
            ],
        )
        return len(rows)

    def store_web_topic_metrics(self, metrics: RunMetrics, *, run_id: str) -> None:
        """Write the run's ``web_topic_metrics`` row (SPEC-022 §6, FR-14).

        Args:
            metrics: The figures the printer must show.
            run_id: Owning run.
        """
        self._conn.execute(
            """
            INSERT INTO web_topic_metrics
            (run_id, window_start, window_end, n_stored, n_with_body, n_modelled, n_outliers,
             outlier_rate, body_coverage, duplicate_rate, embedding_window, truncation_share,
             reportable, coherence_sample, label_agreement, label_validator_model)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                run_id,
                metrics.window_start,
                metrics.window_end,
                metrics.n_stored,
                metrics.n_with_body,
                metrics.n_modelled,
                metrics.n_outliers,
                metrics.outlier_rate,
                metrics.body_coverage,
                metrics.duplicate_rate,
                metrics.embedding_window,
                metrics.truncation_share,
                metrics.reportable,
                metrics.coherence_sample,
                metrics.label_agreement,
                metrics.label_validator_model,
            ],
        )

    def store_web_topic_outlet_metrics(self, rows: Sequence[OutletCounts], *, run_id: str) -> int:
        """Write one ``web_topic_outlet_metrics`` row per outlet (SPEC-022 FR-6).

        Args:
            rows: Each outlet's counts.
            run_id: Owning run.

        Returns:
            Number of rows written.
        """
        if not rows:
            return 0
        self._conn.executemany(
            "INSERT INTO web_topic_outlet_metrics "
            "(run_id, source_id, n_stored, n_with_body, n_modelled, n_outliers, outlier_rate) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    run_id,
                    row.source_id,
                    row.n_stored,
                    row.n_with_body,
                    row.n_modelled,
                    row.n_outliers,
                    row.outlier_rate,
                )
                for row in rows
            ],
        )
        return len(rows)

    def load_embeddings(self, keys: Sequence[EmbeddingKey]) -> dict[str, tuple[float, ...]]:
        """Return the vectors already stored for these keys (SPEC-022 A3).

        Args:
            keys: Cache keys to look for.

        Returns:
            ``publication_id -> vector``, containing only the keys that are stored.

        Notes:
            Rows keyed by another model, strategy or chunker version are never returned: a vector is
            only valid for the text and rule that produced it. A missing row is not an error — it is
            work the caller still has to do.
        """
        if not keys:
            return {}
        found: dict[str, tuple[float, ...]] = {}
        triples = {(key.model_id, key.strategy, key.chunker_version) for key in keys}
        for model_id, strategy, chunker_version in sorted(triples):
            wanted = [
                key.publication_id
                for key in keys
                if (key.model_id, key.strategy, key.chunker_version)
                == (model_id, strategy, chunker_version)
            ]
            placeholders = ", ".join("?" for _ in wanted)
            rows = self._conn.execute(
                "SELECT publication_id, vector FROM publication_embeddings"
                " WHERE model_id = ? AND strategy = ? AND chunker_version = ?"
                f" AND publication_id IN ({placeholders})",
                [model_id, strategy, chunker_version, *wanted],
            ).fetchall()
            for row in rows:
                found.setdefault(str(row[0]), tuple(float(value) for value in (row[1] or ())))
        return found

    def store_embeddings(
        self, rows: Sequence[StoredEmbedding], *, created_at: datetime | None = None
    ) -> int:
        """Write embedded vectors, replacing a row with the same key (SPEC-022 A3).

        Args:
            rows: One key and vector per publication.
            created_at: When the vectors were produced; defaults to now.

        Returns:
            Number of rows written.

        Notes:
            Delete-then-insert inside one transaction: DuckDB refuses an upsert that touches a
            referenced table, and ``publications`` is referenced by every child here (the same reason
            :meth:`replace_publication_topics` is written in two steps).
        """
        if not rows:
            return 0
        moment = created_at or _utc_now()
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.executemany(
                "DELETE FROM publication_embeddings"
                " WHERE publication_id = ? AND model_id = ? AND strategy = ?"
                " AND chunker_version = ?",
                [
                    (
                        row.key.publication_id,
                        row.key.model_id,
                        row.key.strategy,
                        row.key.chunker_version,
                    )
                    for row in rows
                ],
            )
            self._conn.executemany(
                "INSERT INTO publication_embeddings"
                " (publication_id, model_id, strategy, chunker_version, dims, vector, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        row.key.publication_id,
                        row.key.model_id,
                        row.key.strategy,
                        row.key.chunker_version,
                        len(row.vector),
                        list(row.vector),
                        moment,
                    )
                    for row in rows
                ],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(rows)

    def update_web_topic_labels(
        self, run_id: str, labels: Mapping[int, tuple[str | None, str | None]]
    ) -> int:
        """Complete a staged run's topic rows with their labels (SPEC-022 A3).

        Args:
            run_id: Run whose topics were staged unlabelled.
            labels: ``topic_id -> (label_ka, label_en)``.

        Returns:
            Number of rows updated.
        """
        if not labels:
            return 0
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.executemany(
                "UPDATE web_topics SET label_ka = ?, label_en = ? WHERE run_id = ? AND topic_id = ?",
                [
                    (label_ka, label_en, run_id, topic_id)
                    for topic_id, (label_ka, label_en) in labels.items()
                ],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(labels)

    def insert_web_topic_label_reviews(
        self,
        run_id: str,
        reviews: Sequence[TopicLabelReview],
        *,
        reviewed_on: date,
        reviewer: str,
        source: str,
    ) -> int:
        """Record human verdicts on a run's topic labels (D-062 §4, D-064).

        Args:
            run_id: The run the verdicts judge.
            reviews: One entry per judged topic.
            reviewed_on: The date the verdicts carry; the primary key includes it, so a re-review on a
                later date is a new row and an earlier verdict stays readable.
            reviewer: Who recorded them.
            source: The document the verdicts were copied from.

        Returns:
            How many rows were new. A verdict already stored for that run, topic and date is left
            untouched and not counted, which is what makes a repeated pass idempotent.

        Notes:
            Append-only, as D-062 §4 requires: there is no ``UPDATE`` here and no ``ON CONFLICT``
            clause, so nothing can overwrite an existing verdict. The proposals in ``web_topics`` are
            never touched either — they are the record D-062 §3 measured.
        """
        if not reviews:
            return 0
        existing = {
            _as_int(row[0])
            for row in self._conn.execute(
                "SELECT topic_id FROM web_topic_label_reviews WHERE run_id = ? AND reviewed_on = ?",
                [run_id, reviewed_on],
            ).fetchall()
        }
        pending = [review for review in reviews if review.topic_id not in existing]
        if not pending:
            return 0
        self._conn.execute("BEGIN TRANSACTION")
        try:
            self._conn.executemany(
                "INSERT INTO web_topic_label_reviews"
                " (run_id, topic_id, reviewed_on, reviewer, verdict, label_ka, label_en,"
                " review_source) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        run_id,
                        review.topic_id,
                        reviewed_on,
                        reviewer,
                        review.verdict,
                        review.label_ka,
                        review.label_en,
                        source,
                    )
                    for review in pending
                ],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(pending)

    def update_publication_topic_labels(
        self, method_version: str, labels: Mapping[int, str | None]
    ) -> int:
        """Replace the placeholder labels the staged assignment wrote (SPEC-022 A3).

        Args:
            method_version: The generation that was staged.
            labels: ``topic_id -> label_ka``; a ``None`` label becomes ``topic <id>`` (FR-16).

        Returns:
            Number of topic labels applied (the rows they cover are not counted; DuckDB does not
            report a reliable row count for an ``UPDATE``).
        """
        if not labels:
            return 0
        self._conn.execute("BEGIN TRANSACTION")
        try:
            for topic_id, label_ka in labels.items():
                self._conn.execute(
                    "UPDATE publication_topics SET topic_label = ?"
                    " WHERE method_version = ? AND topic_id = ?",
                    [label_ka or f"topic {topic_id}", method_version, topic_id],
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(labels)

    def update_web_topic_label_validation(
        self, run_id: str, *, agreement: float | None, validator_model: str | None
    ) -> None:
        """Record the cross-vendor agreement on a staged run's metrics row (SPEC-022 A3, FR-17).

        Args:
            run_id: The staged run.
            agreement: Share of topics whose labels the two vendors agreed on, or None (E27).
            validator_model: The second vendor's model id, or None.
        """
        self._conn.execute(
            "UPDATE web_topic_metrics SET label_agreement = ?, label_validator_model = ?"
            " WHERE run_id = ?",
            [agreement, validator_model, run_id],
        )

    def stored_topic_members(self, run_id: str) -> dict[int, tuple[TopicDocument, ...]]:
        """Return ``topic_id -> its assigned publications`` from a stored run (FR-A4.6).

        Args:
            run_id: The run whose window and method version the membership is read in.

        Returns:
            Per topic, the publications its assignments cover inside the run's window; empty when the run
            is unknown or its assignments are no longer stored.

        Notes:
            The bodies are not read: a sample prints headlines and dates, and a rebuild must not touch the
            body cache to do so. ``body`` is empty for that reason, never a substitute for text.
        """
        info = self.stored_agenda_run(run_id)
        if info is None:
            return {}
        rows = self._conn.execute(
            """
            SELECT p.topic_id, p.publication_id, pub.source_id, pub.title,
                   CAST(pub.published_at AS DATE)
              FROM publication_topics p
              JOIN publications pub ON pub.publication_id = p.publication_id
             WHERE p.method_version = ?
               AND pub.status = ?
               AND pub.published_at IS NOT NULL
               AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
             ORDER BY p.topic_id, p.publication_id
            """,
            [info.method_version, PUBLICATION_ACTIVE_STATUS, info.window_start, info.window_end],
        ).fetchall()
        members: dict[int, list[TopicDocument]] = {}
        for row in rows:
            members.setdefault(_as_int(row[0]), []).append(
                TopicDocument(
                    publication_id=str(row[1]),
                    source_id=str(row[2]),
                    title=str(row[3]),
                    body="",
                    published_on=row[4],
                )
            )
        return {topic_id: tuple(found) for topic_id, found in members.items()}

    def stored_topic_vectors(self, run_id: str) -> StoredVectors | None:
        """Return the vectors a run was fitted with, per topic, or None when they cannot be attributed (A3).

        Args:
            run_id: The run whose vectors the sample rebuild judges with.

        Returns:
            ``topic_id -> {publication_id: vector}`` plus the model and chunking rule they belong to, or
            None when no generation can be attributed to this run.

        Notes:
            The generation is named in the run's parameters when it was recorded there (``model_id`` and
            ``chunker_version``). An older run that recorded neither is resolved by evidence: the generation
            whose rows were written **inside that run's own hours**. Two generations written inside one run,
            or none, leaves the answer unknown, and unknown returns None rather than the newest generation:
            judging a sample with the vectors of another text rule would describe a corpus this run never
            fitted (never guess, FR-A4.7).
        """
        info = self.stored_agenda_run(run_id)
        if info is None:
            return None
        row = self._conn.execute(
            "SELECT params_json, started_at, finished_at FROM runs WHERE run_id = ?", [run_id]
        ).fetchone()
        if row is None or row[2] is None:
            return None
        params = json.loads(str(row[0]) or "{}")
        strategy = params.get("strategy")
        if not isinstance(strategy, str) or not strategy:
            return None
        model_id = params.get("model_id")
        chunker_version = params.get("chunker_version")
        if not (isinstance(model_id, str) and isinstance(chunker_version, int)):
            candidates = self._conn.execute(
                """
                SELECT e.model_id, e.chunker_version
                  FROM publication_embeddings e
                  JOIN publications pub ON pub.publication_id = e.publication_id
                 WHERE e.strategy = ?
                   AND pub.status = ?
                   AND pub.published_at IS NOT NULL
                   AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
                   AND e.created_at BETWEEN ? AND ?
                 GROUP BY 1, 2
                 ORDER BY 1, 2
                """,
                [
                    strategy,
                    PUBLICATION_ACTIVE_STATUS,
                    info.window_start,
                    info.window_end,
                    row[1],
                    row[2],
                ],
            ).fetchall()
            if len(candidates) != 1:
                return None
            model_id, chunker_version = str(candidates[0][0]), _as_int(candidates[0][1])
        rows = self._conn.execute(
            """
            SELECT p.topic_id, p.publication_id, e.vector
              FROM publication_topics p
              JOIN publications pub ON pub.publication_id = p.publication_id
              JOIN publication_embeddings e ON e.publication_id = p.publication_id
             WHERE p.method_version = ?
               AND pub.status = ?
               AND pub.published_at IS NOT NULL
               AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
               AND e.model_id = ?
               AND e.strategy = ?
               AND e.chunker_version = ?
            """,
            [
                info.method_version,
                PUBLICATION_ACTIVE_STATUS,
                info.window_start,
                info.window_end,
                model_id,
                strategy,
                chunker_version,
            ],
        ).fetchall()
        by_topic: dict[int, dict[str, Sequence[float]]] = {}
        for row in rows:
            if not row[2]:
                continue
            by_topic.setdefault(_as_int(row[0]), {})[str(row[1])] = array("f", row[2])
        return StoredVectors(model_id=model_id, chunker_version=chunker_version, by_topic=by_topic)

    def latest_agenda_run(self) -> AgendaRunInfo | None:
        """Return the newest stored agenda figures, or None when the stage never ran."""
        return self.agenda_run(None)

    def agenda_run(self, run_id: str | None) -> AgendaRunInfo | None:
        """Return one stored agenda run's figures, or None when that run (or any) is absent (D-061).

        Args:
            run_id: The run to read; None reads the newest stored run.

        Returns:
            The run's figures, or None.
        """
        query = (
            "SELECT m.run_id, t.method_version, m.window_start, m.window_end, m.n_stored,"
            " m.n_with_body, m.n_modelled, m.n_outliers, m.outlier_rate, m.body_coverage,"
            " m.reportable"
            "  FROM web_topic_metrics m"
            "  JOIN (SELECT run_id, min(method_version) AS method_version"
            "          FROM web_topics GROUP BY run_id) t"
            "    ON t.run_id = m.run_id"
        )
        parameters: list[object] = []
        if run_id is not None:
            query += " WHERE m.run_id = ?"
            parameters.append(run_id)
        query += " ORDER BY m.window_end DESC, m.run_id DESC LIMIT 1"
        rows = self._conn.execute(query, parameters).fetchall()
        if not rows:
            return None
        row = rows[0]
        return AgendaRunInfo(
            run_id=str(row[0]),
            method_version=str(row[1]),
            window_start=row[2],
            window_end=row[3],
            n_stored=_as_int(row[4]),
            n_with_body=_as_int(row[5]),
            n_modelled=_as_int(row[6]),
            n_outliers=_as_int(row[7]),
            outlier_rate=float(row[8]),
            body_coverage=float(row[9]),
            reportable=bool(row[10]),
        )

    def agenda_topic_labels(self, run_id: str) -> dict[int, str | None]:
        """Return ``topic_id -> label_ka`` for one run's topics (``None`` where no label survived).

        Notes:
            A reviewed name wins over the labeller's proposal (D-062 §4): the newest
            ``web_topic_label_reviews`` row for the topic is printed where one exists, and
            ``web_topics.label_ka`` otherwise. The proposal stays in its column untouched, so the two
            can always be told apart (D-064).
        """
        rows = self._conn.execute(
            "SELECT t.topic_id, coalesce("
            "        (SELECT v.label_ka FROM web_topic_label_reviews v"
            "          WHERE v.run_id = t.run_id AND v.topic_id = t.topic_id"
            "          ORDER BY v.reviewed_on DESC LIMIT 1), t.label_ka)"
            "  FROM web_topics t"
            " WHERE t.run_id = ? ORDER BY t.topic_id",
            [run_id],
        ).fetchall()
        return {_as_int(row[0]): (None if row[1] is None else str(row[1])) for row in rows}

    def stored_agenda_run(self, run_id: str | None = None) -> StoredAgendaRun | None:
        """Return one stored agenda run's identity and window, or None when it is absent (A1).

        Args:
            run_id: The run to read; None reads the newest run that has metrics and topics.

        Returns:
            The run's id, method version, window and topic count, or None.

        Notes:
            The method version is read from ``web_topics`` rather than from ``runs.params_json``: the
            version is what a rebuilt sample must quote (G-6), and parsing JSON for it would be a
            second definition.
        """
        query = (
            "SELECT m.run_id, min(t.method_version), m.window_start, m.window_end,"
            " count(DISTINCT t.topic_id) "
            "  FROM web_topic_metrics m JOIN web_topics t ON t.run_id = m.run_id "
        )
        parameters: list[object] = []
        if run_id is not None:
            query += " WHERE m.run_id = ? "
            parameters.append(run_id)
        query += " GROUP BY m.run_id, m.window_start, m.window_end "
        query += " ORDER BY m.window_end DESC, m.run_id DESC LIMIT 1"
        rows = self._conn.execute(query, parameters).fetchall()
        if not rows:
            return None
        row = rows[0]
        return StoredAgendaRun(
            run_id=str(row[0]),
            method_version=str(row[1]),
            window_start=row[2],
            window_end=row[3],
            n_topics=_as_int(row[4]),
        )

    def stored_web_topics(self, run_id: str) -> tuple[StoredWebTopic, ...]:
        """Return a run's topics with their window size and their fit-sample size (SPEC-022 A1).

        Args:
            run_id: The run to read.

        Returns:
            One row per stored topic, ordered by topic id; empty when the run is unknown.

        Notes:
            ``n_assignments`` is counted from ``publication_topics`` joined to the run's window, not
            copied from ``web_topics.n_publications``. That is deliberate: the pilot stored the fit
            sample there, and a rebuild must not repeat a stored mistake (A1).

            ``label`` is the newest reviewed name where one exists and the labeller's proposal
            otherwise (D-062 §4, D-064), so the sample and the report print the name a person judged.
        """
        info = self.stored_agenda_run(run_id)
        if info is None:
            return ()
        rows = self._conn.execute(
            """
            SELECT t.topic_id,
                   coalesce(
                       (SELECT v.label_ka FROM web_topic_label_reviews v
                         WHERE v.run_id = t.run_id AND v.topic_id = t.topic_id
                         ORDER BY v.reviewed_on DESC LIMIT 1),
                       t.label_ka),
                   t.keywords, coalesce(c.n, 0), t.n_fit_sample
              FROM web_topics t
              LEFT JOIN (
                    SELECT p.topic_id, count(*) AS n
                      FROM publication_topics p
                      JOIN publications pub ON pub.publication_id = p.publication_id
                     WHERE p.method_version = ?
                       AND pub.status = ?
                       AND pub.published_at IS NOT NULL
                       AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
                     GROUP BY p.topic_id
                   ) c ON c.topic_id = t.topic_id
             WHERE t.run_id = ?
             ORDER BY t.topic_id
            """,
            [
                info.method_version,
                PUBLICATION_ACTIVE_STATUS,
                info.window_start,
                info.window_end,
                info.run_id,
            ],
        ).fetchall()
        return tuple(
            StoredWebTopic(
                topic_id=_as_int(row[0]),
                label=None if row[1] is None else str(row[1]),
                keywords=tuple(str(term) for term in row[2] or ()),
                n_assignments=_as_int(row[3]),
                n_fit_sample=None if row[4] is None else _as_int(row[4]),
            )
            for row in rows
        )

    def stored_topic_headlines(
        self, run_id: str, *, limit_per_topic: int
    ) -> dict[int, tuple[CoherenceHeadline, ...]]:
        """Return each topic's example headlines from the stored assignments (SPEC-022 A1).

        Args:
            run_id: The run whose window and method version the headlines are read in.
            limit_per_topic: Headlines kept per topic, newest first.

        Returns:
            ``topic_id -> headlines``; topics with no dated headline are absent.

        Notes:
            The window comes from ``web_topic_metrics`` and the method version from ``web_topics``, so
            an older run's sample describes its own corpus rather than the current generation's.
        """
        info = self.stored_agenda_run(run_id)
        if info is None:
            return {}
        rows = self._conn.execute(
            """
            SELECT p.topic_id, CAST(pub.published_at AS DATE), pub.source_id, pub.title
              FROM publication_topics p
              JOIN publications pub ON pub.publication_id = p.publication_id
             WHERE p.method_version = ?
               AND pub.status = ?
               AND pub.published_at IS NOT NULL
               AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
             ORDER BY p.topic_id, pub.published_at DESC, pub.source_id, pub.title
            """,
            [info.method_version, PUBLICATION_ACTIVE_STATUS, info.window_start, info.window_end],
        ).fetchall()
        headlines: dict[int, list[CoherenceHeadline]] = {}
        for row in rows:
            topic_id = _as_int(row[0])
            bucket = headlines.setdefault(topic_id, [])
            if len(bucket) >= limit_per_topic:
                continue
            bucket.append(
                CoherenceHeadline(
                    published_on=row[1],
                    source_id=str(row[2]),
                    title=str(row[3]),
                )
            )
        return {topic_id: tuple(found) for topic_id, found in headlines.items()}

    def stored_topic_outlets(self, run_id: str) -> dict[int, dict[str, int]]:
        """Return ``topic_id -> {source_id: publications}`` from a run's stored assignments (D-057).

        Args:
            run_id: The run whose window and method version the counts are read in.

        Returns:
            Per topic, how many of its window assignments each outlet contributed; empty when the run
            is unknown or its assignments are no longer stored.

        Notes:
            ``publication_topics`` holds one generation at a time, keyed by ``method_version`` — the same
            figure the run's topics were written with. Reading it through the run's own window keeps a
            rebuild inside the corpus the run described, so the G3 single-outlet count costs no refit.
        """
        info = self.stored_agenda_run(run_id)
        if info is None:
            return {}
        rows = self._conn.execute(
            """
            SELECT p.topic_id, pub.source_id, count(*)
              FROM publication_topics p
              JOIN publications pub ON pub.publication_id = p.publication_id
             WHERE p.method_version = ?
               AND pub.status = ?
               AND pub.published_at IS NOT NULL
               AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
             GROUP BY p.topic_id, pub.source_id
             ORDER BY p.topic_id, count(*) DESC, pub.source_id
            """,
            [
                info.method_version,
                PUBLICATION_ACTIVE_STATUS,
                info.window_start,
                info.window_end,
            ],
        ).fetchall()
        mixes: dict[int, dict[str, int]] = {}
        for row in rows:
            mixes.setdefault(_as_int(row[0]), {})[str(row[1])] = _as_int(row[2])
        return mixes

    def list_publication_topics(self) -> tuple[tuple[str, int], ...]:
        """Return ``(publication_id, topic_id)`` for every publication that carries a topic."""
        rows = self._conn.execute(
            "SELECT publication_id, topic_id FROM publication_topics ORDER BY publication_id"
        ).fetchall()
        return tuple((str(row[0]), _as_int(row[1])) for row in rows)

    def web_topic_stored_counts(self, run_id: str) -> dict[int, int]:
        """Return ``topic_id -> web_topics.n_publications`` for one run (SPEC-025 FR-2a).

        This is the count the fit recorded; the report compares it with the assignments read
        through the run's ``method_version`` and window before publishing a figure.
        """
        rows = self._conn.execute(
            "SELECT topic_id, n_publications FROM web_topics WHERE run_id = ? ORDER BY topic_id",
            [run_id],
        ).fetchall()
        return {_as_int(row[0]): _as_int(row[1]) for row in rows}

    def web_topic_outlet_counts(self, run_id: str) -> tuple[OutletCounts, ...]:
        """Return a run's ``web_topic_outlet_metrics`` rows, ordered by source (FR-10)."""
        rows = self._conn.execute(
            "SELECT source_id, n_stored, n_with_body, n_modelled, n_outliers"
            " FROM web_topic_outlet_metrics WHERE run_id = ? ORDER BY source_id",
            [run_id],
        ).fetchall()
        return tuple(
            OutletCounts(
                source_id=str(row[0]),
                n_stored=_as_int(row[1]),
                n_with_body=_as_int(row[2]),
                n_modelled=_as_int(row[3]),
                n_outliers=_as_int(row[4]),
            )
            for row in rows
        )

    def web_topic_label_reviews_latest(self, run_id: str) -> dict[int, TopicLabelReview]:
        """Return the newest review row per topic for one run (D-064, SPEC-025 FR-1).

        The newest ``reviewed_on`` wins, exactly as :meth:`agenda_topic_labels` reads it, so a
        corrected label recorded as a new dated row is the one the report prints.
        """
        rows = self._conn.execute(
            "SELECT v.topic_id, v.verdict, v.label_ka, v.label_en"
            "  FROM web_topic_label_reviews v"
            " WHERE v.run_id = ?"
            "   AND v.reviewed_on = (SELECT max(w.reviewed_on) FROM web_topic_label_reviews w"
            "                        WHERE w.run_id = v.run_id AND w.topic_id = v.topic_id)"
            " ORDER BY v.topic_id",
            [run_id],
        ).fetchall()
        return {
            _as_int(row[0]): TopicLabelReview(
                topic_id=_as_int(row[0]),
                verdict=str(row[1]),
                label_ka=str(row[2]),
                label_en=None if row[3] is None else str(row[3]),
            )
            for row in rows
        }

    def run_params(self, run_id: str) -> dict[str, object]:
        """Return one run's stored ``params_json`` as a mapping (FR-15), or ``{}``."""
        row = self._conn.execute(
            "SELECT params_json FROM runs WHERE run_id = ?", [run_id]
        ).fetchone()
        if row is None:
            return {}
        params = json.loads(str(row[0]) or "{}")
        return params if isinstance(params, dict) else {}

    def pilot_topic_daily_counts(self, run_id: str) -> tuple[tuple[int, date, str, int], ...]:
        """Return ``(topic_id, date, source_id, n)`` assignments for the report (FR-3, FR-6).

        Rows excluded from every figure by §3 are excluded here too: only ``status = active``,
        ``discovery_source <> archive`` and dated inside the run's window count.
        """
        info = self.stored_agenda_run(run_id)
        if info is None:
            return ()
        rows = self._conn.execute(
            """
            SELECT p.topic_id, CAST(pub.published_at AS DATE), pub.source_id, count(*)
              FROM publication_topics p
              JOIN publications pub ON pub.publication_id = p.publication_id
             WHERE p.method_version = ?
               AND pub.status = ?
               AND pub.discovery_source <> ?
               AND pub.published_at IS NOT NULL
               AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
             GROUP BY 1, 2, 3
             ORDER BY 1, 2, 3
            """,
            [
                info.method_version,
                PUBLICATION_ACTIVE_STATUS,
                DISCOVERY_SOURCE_ARCHIVE,
                info.window_start,
                info.window_end,
            ],
        ).fetchall()
        return tuple((_as_int(row[0]), row[1], str(row[2]), _as_int(row[3])) for row in rows)

    def pilot_topic_documents(self, run_id: str) -> dict[int, tuple[TopicDocument, ...]]:
        """Return ``topic_id -> assigned publications`` for the latest headline candidates (FR-7).

        Bodies are not read: the report shows headlines and dates. ``archive`` and ``gone`` rows are
        excluded so a headline never comes from a row no figure counts.
        """
        info = self.stored_agenda_run(run_id)
        if info is None:
            return {}
        rows = self._conn.execute(
            """
            SELECT p.topic_id, p.publication_id, pub.source_id, pub.title,
                   CAST(pub.published_at AS DATE)
              FROM publication_topics p
              JOIN publications pub ON pub.publication_id = p.publication_id
             WHERE p.method_version = ?
               AND pub.status = ?
               AND pub.discovery_source <> ?
               AND pub.published_at IS NOT NULL
               AND CAST(pub.published_at AS DATE) BETWEEN ? AND ?
             ORDER BY p.topic_id, p.publication_id
            """,
            [
                info.method_version,
                PUBLICATION_ACTIVE_STATUS,
                DISCOVERY_SOURCE_ARCHIVE,
                info.window_start,
                info.window_end,
            ],
        ).fetchall()
        members: dict[int, list[TopicDocument]] = {}
        for row in rows:
            members.setdefault(_as_int(row[0]), []).append(
                TopicDocument(
                    publication_id=str(row[1]),
                    source_id=str(row[2]),
                    title=str(row[3]),
                    body="",
                    published_on=row[4],
                )
            )
        return {topic_id: tuple(found) for topic_id, found in members.items()}

    def pilot_first_publication_dates(self, run_id: str) -> dict[str, date]:
        """Return ``source_id -> earliest active non-archive date`` in the window (FR-10)."""
        info = self.stored_agenda_run(run_id)
        if info is None:
            return {}
        rows = self._conn.execute(
            """
            SELECT source_id, min(CAST(published_at AS DATE))
              FROM publications
             WHERE status = ?
               AND discovery_source <> ?
               AND published_at IS NOT NULL
               AND CAST(published_at AS DATE) BETWEEN ? AND ?
             GROUP BY source_id
             ORDER BY source_id
            """,
            [
                PUBLICATION_ACTIVE_STATUS,
                DISCOVERY_SOURCE_ARCHIVE,
                info.window_start,
                info.window_end,
            ],
        ).fetchall()
        return {str(row[0]): row[1] for row in rows}

    def assign_frame_clusters(self, rows: Sequence[tuple[str, int]], *, run_id: str) -> int:
        """Write ``(publication_id, cluster_id)`` for every framed publication.

        Args:
            rows: Assignments, including the outlier bucket ``-1``.
            run_id: Owning run.

        Returns:
            Number of assignments written.

        Notes:
            Outliers are stored too. A publication nobody could place is still evidence about coverage,
            and dropping it would make the run look cleaner than it was.
        """
        if not rows:
            return 0
        self._conn.executemany(
            """
            INSERT OR REPLACE INTO frame_cluster_members (run_id, publication_id, cluster_id)
            VALUES (?, ?, ?)
            """,
            [[run_id, publication_id, cluster_id] for publication_id, cluster_id in rows],
        )
        return len(rows)

    def frame_clusters(self, run_id: str) -> tuple[ClusterRecord, ...]:
        """Return the clusters a run stored, in cluster order.

        Args:
            run_id: Framing run.

        Returns:
            One record per cluster.
        """
        rows = self._conn.execute(
            """
            SELECT cluster_id, size, label_en, label_ka, functions_present, partial,
                   method_version, prompt_version, validation_sample, agreement, validator_model,
                   validated
              FROM frame_clusters
             WHERE run_id = ?
             ORDER BY cluster_id
            """,
            [run_id],
        ).fetchall()
        return tuple(
            ClusterRecord(
                cluster_id=_as_int(row[0]),
                size=_as_int(row[1]),
                label_en=None if row[2] is None else str(row[2]),
                label_ka=None if row[3] is None else str(row[3]),
                functions_present=tuple(str(name) for name in (row[4] or ())),
                partial=bool(row[5]),
                method_version=str(row[6]),
                prompt_version=str(row[7]),
                validation_sample=None if row[8] is None else _as_int(row[8]),
                agreement=None if row[9] is None else float(row[9]),
                validator_model=None if row[10] is None else str(row[10]),
                validated=bool(row[11]),
            )
            for row in rows
        )

    def frame_cluster_members(self, run_id: str) -> tuple[tuple[int, str, str, str], ...]:
        """Return ``(cluster_id, publication_id, source_id, frame_text)`` for every member.

        Args:
            run_id: Framing run to validate.

        Returns:
            The members of every cluster, outliers excluded.

        Notes:
            The frame text is the extracted functions, rebuilt from the stored columns, not the article
            body: FR-4 checks whether the validator agrees with the *frame* the primary model read.
        """
        rows = self._conn.execute(
            """
            SELECT m.cluster_id, m.publication_id, f.source_id, f.problem, f.cause,
                   f.moral_judgement, f.remedy
              FROM frame_cluster_members m
              JOIN res_framing f
                ON f.publication_id = m.publication_id AND f.run_id = m.run_id
             WHERE m.run_id = ? AND m.cluster_id >= 0
             ORDER BY m.cluster_id, m.publication_id
            """,
            [run_id],
        ).fetchall()
        return tuple(
            (
                _as_int(row[0]),
                str(row[1]),
                str(row[2]),
                EntmanFunctions(
                    problem=None if row[3] is None else str(row[3]),
                    cause=None if row[4] is None else str(row[4]),
                    moral_judgement=None if row[5] is None else str(row[5]),
                    remedy=None if row[6] is None else str(row[6]),
                ).clustering_text(),
            )
            for row in rows
        )

    def store_frame_validation(
        self,
        rows: Sequence[tuple[str, int | None, bool]],
        *,
        run_id: str,
        validator_model: str,
    ) -> int:
        """Write the validator's verdict for each sampled publication (FR-4, FR-5).

        Args:
            rows: ``(publication_id, validator_cluster_id, agreed)``.
            run_id: Framing run being validated.
            validator_model: Model that judged.

        Returns:
            Number of verdicts written.

        Notes:
            An unreadable reply is stored with a NULL choice and ``agreed = FALSE``: it counts against
            agreement rather than silently leaving the sample.
        """
        if not rows:
            return 0
        moment = _utc_now()
        self._conn.executemany(
            """
            INSERT OR REPLACE INTO frame_validation (
                run_id, publication_id, validator_cluster_id, agreed, validator_model, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                [run_id, publication_id, choice, agreed, validator_model, moment]
                for publication_id, choice, agreed in rows
            ],
        )
        return len(rows)

    def update_cluster_validation(self, rows: Sequence[ClusterRecord], *, run_id: str) -> int:
        """Write the validation state back onto the clusters (FR-5).

        Args:
            rows: Clusters carrying their sample, agreement, validator and verdict.
            run_id: Owning run.

        Returns:
            Number of clusters updated.
        """
        if not rows:
            return 0
        self._conn.executemany(
            """
            UPDATE frame_clusters
               SET validation_sample = ?, agreement = ?, validator_model = ?, validated = ?
             WHERE run_id = ? AND cluster_id = ?
            """,
            [
                [
                    record.validation_sample,
                    record.agreement,
                    record.validator_model,
                    record.validated,
                    run_id,
                    record.cluster_id,
                ]
                for record in rows
            ],
        )
        return len(rows)
