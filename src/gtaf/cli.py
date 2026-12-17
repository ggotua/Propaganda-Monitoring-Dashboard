"""Command-line entry point and composition root.

This is the only module that wires concrete adapters to use cases (D-004). Exit codes are part of
the contract and are asserted by tests:

===  ==========================================================
0    success
1    unexpected error
2    configuration invalid (FR-4)
3    unsupported schema version (FR-2)
4    database locked by another process (FR-8)
===  ==========================================================
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import logging
import os
import platform
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TypedDict

from gtaf.application.actors import (
    audit_sample,
    load_actor_config,
    scan_actors,
    spot_check_sample,
)
from gtaf.application.agenda import (
    AgendaResult,
    InsufficientPublicationsError,
    NotReportableError,
    agenda_shares,
    cleaning_examples,
    coherence_from_store,
    label_stored_topics,
    measure_outlet_boilerplate,
    run_agenda,
)
from gtaf.application.agenda import BudgetExceededError as AgendaBudgetExceededError
from gtaf.application.backfill import (
    DEFAULT_COVERAGE_START,
    DEFAULT_GRACE_STOP,
    IMEDI_ARCHIVE_LIST_PATH,
    BackfillProgress,
    backfill_source,
    cursor_file,
    cursor_name,
)
from gtaf.application.collect import (
    ClientBlockedError,
    CollectPlan,
    VideoUnavailableError,
    run_collection,
)
from gtaf.application.collection_health import conclude_run, record_locked_run
from gtaf.application.concordance import compare
from gtaf.application.config import ConfigError
from gtaf.application.daily_web import (
    DAILY_LISTING_LIMIT,
    DEFAULT_MAX_REQUESTS_PER_RUN,
    MIN_DAILY_DELAY,
    daily_exit_code,
    run_daily,
)
from gtaf.application.framing import (
    FramingBudgetRefusedError,
    FramingError,
    FramingResult,
    NoPublicationTopicsError,
    ValidationSampleTooSmallError,
    build_shares,
    run_framing,
    validate_frames,
)
from gtaf.application.ingest_web import (
    DEFAULT_MAX_PAGES,
    backfill_bodies,
    ingest_all,
    redate_undated,
    refetch_bodies,
)
from gtaf.application.initialize import (
    SchemaVersionError,
    migrate_database,
    read_schema_version,
)
from gtaf.application.methods import ACTIVE_SEG_METHOD, EMBED_STRATEGY, FIT_SAMPLE
from gtaf.application.networks import build_network
from gtaf.application.pilot_report import (
    PilotRefusedError,
    build_ka_review_record,
    build_pilot_report,
    ka_review_json,
)
from gtaf.application.pilot_strings import STRING_TABLE as PILOT_STRINGS
from gtaf.application.pilot_strings import STRING_TABLE_KA as PILOT_STRINGS_KA
from gtaf.application.politeness import delay_for
from gtaf.application.report import build_report
from gtaf.application.report_public import build_public_report
from gtaf.application.report_web import ConcordanceBlock, build_web_report
from gtaf.application.review_web import (
    build_sample,
    in_partition,
    read_labels,
    reviewed_ids,
    score,
    write_sample,
)
from gtaf.application.schedule import (
    DEFAULT_BATCH_LIMIT,
    DEFAULT_DAILY_BUDGET,
    next_batch,
    recent_runs,
)
from gtaf.application.segment import segment_video
from gtaf.application.segment_drift import segment_video_drift
from gtaf.application.stance import label_stance, review_sample
from gtaf.application.stance_web import label_publication_stance
from gtaf.application.text import sentences_for_video
from gtaf.application.timeline import actor_timeline, topic_timeline
from gtaf.application.topic_label_review import (
    ReviewDocumentError,
    record_label_reviews,
)
from gtaf.application.topic_labels import label_topics
from gtaf.application.topics import InsufficientDataError, run_topics
from gtaf.application.validation import cumulative_agreement, validate_stance
from gtaf.domain.actors import MATCHER_VERSION, Actor
from gtaf.domain.agenda import (
    BOILERPLATE_MIN_OUTLET_DOCUMENTS,
    CLEANING_REPORT_EXAMPLES,
    EMBED_STRATEGIES,
    FIT_SAMPLES,
    MIN_TOPIC_SIZE_WEB,
    SINGLE_OUTLET_SHARE,
    CoherenceEntry,
    HeadlineProvenance,
    OutletDominance,
    recorded_g3_verdict,
)
from gtaf.domain.agenda import MIN_BODY_COVERAGE as MIN_AGENDA_BODY_COVERAGE
from gtaf.domain.agenda import MIN_PUBLICATIONS as MIN_AGENDA_PUBLICATIONS
from gtaf.domain.framing import MIN_FRAME_SIZE, MIN_VALIDATION_SAMPLE
from gtaf.domain.invariants import SUPPORTED_SCHEMA_VERSION
from gtaf.domain.llm import (
    PRICES_CHECKED_ON,
    PROVIDER_CHAINS,
    BudgetExceededError,
    LLMError,
    ProviderUnavailableError,
    QuotaExceededError,
    VendorConflictError,
)
from gtaf.domain.models import Programme
from gtaf.domain.networks import top_by_jaccard
from gtaf.domain.segment import MAX_S, MIN_S, TARGET_S
from gtaf.domain.stance import PROMPT_VERSION
from gtaf.domain.timeline import reportability
from gtaf.domain.web import WebSource
from gtaf.infrastructure.config_io import load_configuration
from gtaf.infrastructure.db import (
    DatabaseLockedError,
    DatabaseNotFoundError,
    connect,
    load_migrations,
    open_database,
)
from gtaf.infrastructure.embeddings import SentenceTransformerEmbedder
from gtaf.infrastructure.llm_gateway import Gateway, GatewayConfig, month_start
from gtaf.infrastructure.llm_providers import api_key, build_transport
from gtaf.infrastructure.logging_setup import log_event, setup_logging
from gtaf.infrastructure.raw_store import FileRawStore
from gtaf.infrastructure.repository import DuckDBRepository
from gtaf.infrastructure.topics_bertopic import DEFAULT_MODEL as DEFAULT_TOPIC_MODEL
from gtaf.infrastructure.topics_bertopic import BertopicEngine
from gtaf.infrastructure.web_body_cache import WebBodyCache
from gtaf.infrastructure.web_fetch import BrowserFetcher
from gtaf.infrastructure.web_labeller import GatewayTopicLabeller
from gtaf.infrastructure.web_topics import CHUNKER_VERSION, WebTopicsEngine
from gtaf.infrastructure.youtube import YtDlpSource, list_uploads_rss
from gtaf.presentation.agenda_md import g3_status_lines, render_coherence_markdown
from gtaf.presentation.cleaning_md import render_cleaning_markdown
from gtaf.presentation.daily_summary import render_daily_summary
from gtaf.presentation.pilot_report import render_pilot_outputs
from gtaf.presentation.report_html import render_html
from gtaf.presentation.report_public import render_public_report
from gtaf.presentation.report_web import render_web_report

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFIG = 2
EXIT_SCHEMA = 3
EXIT_LOCKED = 4
EXIT_BLOCKED = 5

_REQUIRED_IMPORTS: tuple[str, ...] = ("duckdb", "pydantic", "yaml")

BODY_CACHE_ROOT = Path("data/web-body")
"""Where `ingest-web` keeps article prose for the agenda (SPEC-022 §4.4); git-ignored, outside DuckDB."""

DAILY_HEALTH_FILE = Path("data/collection-health.json")
"""The daily job's failure state (SPEC-024 FR-10); git-ignored runtime state."""

DAILY_ALERT_MARKER = Path("data/COLLECTION-ALERT.txt")
"""Marker a standing alert leaves behind (SPEC-024 FR-10); git-ignored, checkable."""

DAILY_ALERTS_MD = Path("ALERTS.md")
"""Alert history at the repository root (SPEC-024 FR-10.1)."""

DAILY_STATUS_DOC = Path("docs/STATUS.md")
"""Status page whose top line carries a standing alert (SPEC-024 FR-10.1)."""


class DailyDocuments(TypedDict):
    """The four runtime documents a daily run reads and writes (FR-10, FR-10.1)."""

    health_path: Path
    marker_path: Path
    alerts_md: Path
    status_doc: Path


def _build_parser() -> argparse.ArgumentParser:
    """Construct the argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="gtaf", description="Georgian TV Agenda & Framing — pipeline foundation"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init_db = sub.add_parser("init-db", help="create or verify the database schema")
    init_db.add_argument("path", type=Path, help="database file path")
    init_db.add_argument("--log-dir", type=Path, default=Path("logs"))

    schema_version = sub.add_parser("schema-version", help="print the database schema version")
    schema_version.add_argument("path", type=Path, help="database file path")

    check_config = sub.add_parser("check-config", help="validate the corpus configuration")
    check_config.add_argument("--config-dir", type=Path, default=Path("config"))

    doctor = sub.add_parser("doctor", help="check interpreter and dependencies (FR-12)")
    doctor.add_argument("--json", action="store_true", help="emit a JSON object")
    doctor.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="directory the write probe targets (default: data)",
    )

    collect = sub.add_parser("collect", help="collect videos and captions for in-window videos")
    collect.add_argument(
        "--db",
        type=Path,
        default=Path("data/gtaf.duckdb"),
        help="database file (default: data/gtaf.duckdb)",
    )
    collect.add_argument("--config-dir", type=Path, default=Path("config"))
    collect.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    collect.add_argument("--log-dir", type=Path, default=Path("logs"))
    collect.add_argument(
        "--channel", default=None, help="collect a single channel_id instead of all active channels"
    )
    collect.add_argument("--since", default="2026-10-01", help="earliest publish date (ISO)")
    collect.add_argument(
        "--limit", type=int, default=20, help="maximum videos kept per channel (default: 20)"
    )
    collect.add_argument(
        "--listing-limit",
        type=int,
        default=120,
        help="maximum uploads listed per channel; bounds pagination",
    )
    collect.add_argument(
        "--throttle",
        type=float,
        default=2.0,
        help="seconds to sleep after every network call (default: 2.0)",
    )
    collect.add_argument(
        "--proxy",
        default=None,
        help="HTTP(S) proxy URL; the only lever that works once YouTube blocks this IP (D-033)",
    )
    collect.add_argument(
        "--cookies",
        type=Path,
        default=None,
        help="Netscape cookies.txt from a signed-in browser; makes the session look like a person's",
    )
    collect.add_argument(
        "--skip-existing",
        action="store_true",
        help="do not re-fetch videos already in the database (makes a long "
        "backfill resumable after an interruption)",
    )

    text = sub.add_parser("text", help="print normalised sentences for one video (read-only)")
    text.add_argument("--video-id", required=True, help="YouTube video id")
    text.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    text.add_argument("--limit", type=int, default=40, help="sentences to print (default: 40)")

    segment = sub.add_parser("segment", help="segment one video or all videos (fixed or drift)")
    segment.add_argument("--video-id", default=None, help="segment one video")
    segment.add_argument("--all", action="store_true", help="segment every stored video")
    segment.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    segment.add_argument(
        "--method",
        choices=("fixed", "drift"),
        default="fixed",
        help="fixed windows (control) or drift at semantic boundaries (D-027)",
    )
    segment.add_argument("--target", type=float, default=TARGET_S, help="target window seconds")
    segment.add_argument("--max", type=float, default=MAX_S, help="hard ceiling seconds")
    segment.add_argument("--min", type=float, default=MIN_S, help="minimum trailing remainder")

    topics = sub.add_parser("topics", help="cluster segments into topics (BERTopic, no LLM)")
    topics.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    topics.add_argument("--log-dir", type=Path, default=Path("logs"))
    topics.add_argument(
        "--model", default=DEFAULT_TOPIC_MODEL, help="sentence-transformers model id"
    )
    topics.add_argument(
        "--min-segments", type=int, default=200, help="refuse to cluster fewer segments"
    )
    topics.add_argument("--top", type=int, default=10, help="topics to print")

    report = sub.add_parser("report", help="write a self-contained HTML report (no Quarto)")
    report.add_argument("--out", type=Path, required=True, help="output .html path")
    report.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    report.add_argument("--channel", default=None, help="restrict to one channel_id")
    report.add_argument("--since", default=None, help="earliest broadcast date (ISO)")
    report.add_argument("--until", default=None, help="latest broadcast date (ISO)")

    next_cmd = sub.add_parser("next", help="decide what to collect next (read-only)")
    next_cmd.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    next_cmd.add_argument("--config-dir", type=Path, default=Path("config"))
    next_cmd.add_argument("--budget", type=int, default=DEFAULT_DAILY_BUDGET)
    next_cmd.add_argument("--batch-limit", type=int, default=DEFAULT_BATCH_LIMIT)
    next_cmd.add_argument("--json", action="store_true", help="machine-readable output")

    runs = sub.add_parser("runs", help="show recent runs (read-only)")
    runs.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    runs.add_argument("--limit", type=int, default=20)

    llm_check = sub.add_parser("llm-check", help="one minimal live call per provider")
    llm_check.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    llm_check.add_argument("--env-file", type=Path, default=Path(".env"))
    llm_check.add_argument("--budget", type=float, default=None, help="monthly cap in USD")

    llm_bench = sub.add_parser("llm-benchmark", help="same Georgian task on both providers")
    llm_bench.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    llm_bench.add_argument("--env-file", type=Path, default=Path(".env"))
    llm_bench.add_argument("--limit", type=int, default=3, help="segments to send")
    llm_bench.add_argument("--budget", type=float, default=None, help="monthly cap in USD")
    llm_bench.add_argument("--out", type=Path, default=Path("reports/llm-benchmark.md"))

    label = sub.add_parser("label-topics", help="name topics via the LLM gateway (ka + en)")
    label.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    label.add_argument("--env-file", type=Path, default=Path(".env"))
    label.add_argument("--provider", default="gemini")
    label.add_argument("--budget", type=float, default=None, help="monthly cap in USD")

    actors_cmd = sub.add_parser("actors", help="count actor mentions over segments (SPEC-011)")
    actors_cmd.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    actors_cmd.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    actors_cmd.add_argument("--top", type=int, default=15)
    actors_cmd.add_argument(
        "--audit", type=int, default=0, help="print N fuzzy mentions for the G-5 spot check"
    )
    actors_cmd.add_argument(
        "--spot-check",
        type=int,
        default=0,
        help="write a G-5 verification sample of N mentions",
    )
    actors_cmd.add_argument(
        "--out",
        type=Path,
        default=Path("reports/g5-spot-check.md"),
        help="where to write the spot-check file",
    )

    network = sub.add_parser("network", help="actor co-occurrence network (SPEC-012)")
    network.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    network.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    network.add_argument("--min", type=int, default=2, help="minimum shared segments for a pair")
    network.add_argument("--top", type=int, default=10)
    network.add_argument("--by", choices=("segments", "jaccard"), default="segments")
    network.add_argument(
        "--unit",
        choices=("video", "segment"),
        default="video",
        help="what an edge counts; video is the default because segments are too sparse (D-030)",
    )

    stance = sub.add_parser("stance", help="label stance toward an actor (SPEC-013)")
    stance.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    stance.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    stance.add_argument("--env-file", type=Path, default=Path(".env"))
    stance.add_argument("--target", required=True, help="actor id, English or Georgian name")
    stance.add_argument("--limit", type=int, default=40, help="segments to label; 0 for all")
    stance.add_argument("--provider", default="deepseek")
    stance.add_argument("--budget", type=float, default=None, help="monthly cap in USD")
    stance.add_argument(
        "--export-sample",
        type=int,
        default=0,
        help="write N labelled segments for the G-8 human check instead of labelling",
    )
    stance.add_argument(
        "--seed", type=int, default=42, help="sample seed; change it to draw a fresh review"
    )
    stance.add_argument(
        "--only-labels",
        default="",
        help="comma-separated labels for a targeted review, e.g. neutral,supportive",
    )
    stance.add_argument(
        "--out",
        type=Path,
        default=Path("reports/g8-stance-review.md"),
        help="where to write the G-8 review file",
    )

    framing = sub.add_parser("framing", help="extract and cluster Entman frames (SPEC-014)")
    framing.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    framing.add_argument("--env-file", type=Path, default=Path(".env"))
    framing.add_argument("--provider", default="deepseek")
    framing.add_argument("--limit", type=int, default=0, help="publications to frame; 0 for all")
    framing.add_argument("--budget", type=float, default=None, help="monthly cap in USD")
    framing.add_argument(
        "--model",
        default=DEFAULT_TOPIC_MODEL,
        help="sentence-transformers model id used to cluster the frames",
    )

    frame_validate = sub.add_parser(
        "frame-validate", help="check frames with a second vendor (SPEC-014)"
    )
    frame_validate.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    frame_validate.add_argument("--env-file", type=Path, default=Path(".env"))
    frame_validate.add_argument(
        "--run", default="", help="framing run id; empty means the most recent one"
    )
    frame_validate.add_argument("--primary", default="deepseek", help="provider that framed")
    frame_validate.add_argument("--validator", default="gemini", help="provider that checks")
    frame_validate.add_argument(
        "--sample", type=int, default=MIN_VALIDATION_SAMPLE, help="publications judged per frame"
    )
    frame_validate.add_argument("--budget", type=float, default=None)

    timeline = sub.add_parser("timeline", help="daily topic or actor series (SPEC-015)")
    timeline.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    timeline.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    timeline.add_argument("--by", choices=("topics", "actors"), default="topics")
    timeline.add_argument("--top", type=int, default=8)
    timeline.add_argument("--min-per-day", type=int, default=50)

    validate = sub.add_parser(
        "validate", help="check stance labels with a second vendor (SPEC-016)"
    )
    validate.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    validate.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    validate.add_argument("--env-file", type=Path, default=Path(".env"))
    validate.add_argument("--target", required=True)
    validate.add_argument("--primary", default="deepseek", help="provider that produced the labels")
    validate.add_argument("--validator", default="gemini", help="provider that checks them")
    validate.add_argument("--limit", type=int, default=10)
    validate.add_argument("--budget", type=float, default=None)
    validate.add_argument(
        "--status",
        action="store_true",
        help="print cumulative agreement from stored results without calling any vendor",
    )

    probe = sub.add_parser("probe", help="one caption request, to test the IP block (SPEC-010)")
    probe.add_argument("--config-dir", type=Path, default=Path("config"))
    probe.add_argument("--channel", default="formula")
    probe.add_argument("--proxy", default=None, help="HTTP(S) proxy URL")
    probe.add_argument(
        "--cookies", type=Path, default=None, help="Netscape cookies.txt from a signed-in browser"
    )

    ingest = sub.add_parser("ingest-web", help="ingest web publications (SPEC-018)")
    ingest.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    ingest.add_argument("--source", default=None, help="one source id, or all active")
    ingest.add_argument("--limit", type=int, default=20)
    ingest.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    ingest.add_argument(
        "--sitemap", action="store_true", help="backfill from the source sitemap (newest first)"
    )
    ingest.add_argument("--start", default=None, help="first day to include (ISO date)")
    ingest.add_argument("--end", default=None, help="last day to include (ISO date)")
    ingest.add_argument(
        "--redate",
        action="store_true",
        help="re-fetch undated articles to fill their publication dates (SPEC-020 FR-9)",
    )
    ingest.add_argument(
        "--bodies",
        action="store_true",
        help="back-fill article bodies into the agenda cache (SPEC-022 §4.4); writes no publication",
    )
    ingest.add_argument(
        "--bodies-limit",
        type=int,
        default=200,
        help=(
            "maximum publications to request per source when back-filling bodies; a row already in "
            "the cache does not spend the limit, so a re-run continues where the last one stopped"
        ),
    )
    ingest.add_argument(
        "--backfill",
        action="store_true",
        help="walk one outlet's own discovery mechanism back to --start (SPEC-020 FR-8)",
    )
    ingest.add_argument(
        "--daily",
        action="store_true",
        help=(
            "the scheduled daily collection (SPEC-024): every active outlet, bodies cached at "
            "discovery, one shared request budget, a lock treated as a normal outcome"
        ),
    )
    ingest.add_argument(
        "--max-requests",
        type=int,
        default=None,
        help=(
            "hard cap on requests spent by a --backfill run (FR-10) or by a --daily run "
            f"(SPEC-024 FR-4, default {DEFAULT_MAX_REQUESTS_PER_RUN}); default 200 for --backfill"
        ),
    )
    ingest.add_argument(
        "--cursor-dir",
        type=Path,
        default=Path("data/backfill"),
        help="directory holding resumable --backfill cursors",
    )
    ingest.add_argument(
        "--grace-stop",
        type=int,
        default=DEFAULT_GRACE_STOP,
        help="consecutive articles older than --start that end a --backfill walk (SPEC-023 FR-3)",
    )
    ingest.add_argument(
        "--mechanism",
        default=None,
        help=(
            "explicit walk for --backfill when an outlet has more than one (SPEC-023 FR-16, e.g. "
            "imedi-sitemap-route); default is the outlet's own"
        ),
    )
    ingest.add_argument(
        "--archive-list",
        type=Path,
        default=IMEDI_ARCHIVE_LIST_PATH,
        help=(
            "saved Internet-Archive CDX list for --mechanism imedi-archive-list (SPEC-023 FR-17, D-054); "
            "a file on disk, never a live index query"
        ),
    )
    ingest.add_argument(
        "--refetch-bodies",
        action="store_true",
        help=(
            "replace cached bodies whose extractor version is not the current one (SPEC-023 FR-13); "
            "refuses any publication that already carries a topic"
        ),
    )
    ingest.add_argument("--log-dir", type=Path, default=Path("logs"))

    stance_web = sub.add_parser("stance-web", help="label stance on web publications (SPEC-018)")
    stance_web.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    stance_web.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    stance_web.add_argument("--env-file", type=Path, default=Path(".env"))
    stance_web.add_argument("--target", required=True)
    stance_web.add_argument("--source", default=None, help="restrict to one source id")
    stance_web.add_argument("--limit", type=int, default=60)
    stance_web.add_argument("--provider", default="deepseek")
    stance_web.add_argument("--budget", type=float, default=None)

    concordance = sub.add_parser("concordance", help="website vs broadcast comparison (SPEC-018)")
    concordance.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    concordance.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    concordance.add_argument("--source", default="imedi")
    concordance.add_argument("--start", required=True)
    concordance.add_argument("--end", required=True)

    report_web = sub.add_parser("report-web", help="build the web-corpus HTML report (SPEC-018)")
    report_web.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    report_web.add_argument("--config", type=Path, default=Path("config/actors.yaml"))
    report_web.add_argument("--out", type=Path, default=Path("reports/web-corpus.html"))
    report_web.add_argument("--concordance-source", default="imedi")
    report_web.add_argument("--start", default="2026-11-03")
    report_web.add_argument("--end", default="2026-11-13")

    review_web = sub.add_parser("review-web", help="write a stance review sample (G-8, web corpus)")
    review_web.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    review_web.add_argument("--target", required=True)
    review_web.add_argument("--size", type=int, default=30)
    review_web.add_argument("--seed", type=int, default=42)
    review_web.add_argument("--out", type=Path, default=Path("reports/g8-web-review.csv"))
    review_web.add_argument(
        "--exclude-reviewed",
        action="store_true",
        help="held-out mode: drop publications that appear in an earlier g8-web-review*.csv",
    )
    review_web.add_argument(
        "--partition",
        choices=("tuning", "holdout"),
        default=None,
        help="restrict to the tuning or the held-out half of the corpus (hash split)",
    )
    review_web.add_argument("--holdout-percent", type=int, default=30)
    review_web.add_argument(
        "--enrich",
        action="store_true",
        help="balance the sheet across model labels (for per-class recall only, not the corpus rate)",
    )

    score_web = sub.add_parser("score-web", help="score a filled stance review (G-8, web corpus)")
    score_web.add_argument("--csv", type=Path, required=True)
    score_web.add_argument("--min", type=int, default=30)

    report_public = sub.add_parser("report-public", help="build the bilingual public report")
    report_public.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    report_public.add_argument("--out", type=Path, default=Path("site/index.html"))

    report_pilot = sub.add_parser(
        "report-pilot", help="build the pilot agenda report, EN/KA (SPEC-025)"
    )
    report_pilot.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    report_pilot.add_argument("--run", required=True, help="the stored agenda run to read by id")
    report_pilot.add_argument(
        "--out",
        type=Path,
        required=True,
        help="output folder; findings.en.md and findings.ka.md live here",
    )
    report_pilot.add_argument(
        "--generated-on", dest="generated_on", required=True, help="build date (ISO)"
    )
    report_pilot.add_argument(
        "--draft",
        action="store_true",
        help="allow missing findings or ka_review.json; banners every page DRAFT",
    )
    report_pilot.add_argument("--log-dir", type=Path, default=Path("logs"))

    pilot_ka_review = sub.add_parser(
        "report-pilot-ka-review",
        help="record the FR-11a Georgian review hashes for a report folder (SPEC-025)",
    )
    pilot_ka_review.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    pilot_ka_review.add_argument("--run", required=True, help="the stored agenda run")
    pilot_ka_review.add_argument(
        "--out", type=Path, required=True, help="the report output folder holding findings.ka.md"
    )
    pilot_ka_review.add_argument(
        "--reviewed-on", dest="reviewed_on", required=True, help="review date (ISO)"
    )
    pilot_ka_review.add_argument("--log-dir", type=Path, default=Path("logs"))

    agenda = sub.add_parser("agenda", help="fit one web topic model over a window (SPEC-022)")
    agenda.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    agenda.add_argument("--start", required=True, help="first day of the window (ISO date)")
    agenda.add_argument("--end", required=True, help="last day of the window, inclusive (ISO date)")
    agenda.add_argument(
        "--strategy",
        default=EMBED_STRATEGY,
        choices=EMBED_STRATEGIES,
        help="which text a publication is embedded from (§4.3); title_only never becomes the agenda",
    )
    agenda.add_argument(
        "--fit-sample",
        dest="fit_sample",
        default=FIT_SAMPLE,
        choices=FIT_SAMPLES,
        help="how the fit sample is drawn (§4.3 step 5)",
    )
    agenda.add_argument("--model", default=DEFAULT_TOPIC_MODEL, help="sentence-transformer model")
    agenda.add_argument("--min-publications", type=int, default=MIN_AGENDA_PUBLICATIONS)
    agenda.add_argument("--min-topic-size", type=int, default=MIN_TOPIC_SIZE_WEB)
    agenda.add_argument(
        "--provider",
        default=None,
        help="label the topics through this provider; omit to store NULL labels (FR-16)",
    )
    agenda.add_argument(
        "--validator-provider",
        default=None,
        help="second vendor for the cross-vendor label agreement (FR-17); requires --provider",
    )
    agenda.add_argument("--env-file", type=Path, default=Path(".env"))
    agenda.add_argument("--budget", type=float, default=None, help="monthly cap in USD")
    agenda.add_argument(
        "--coherence-out",
        dest="coherence_out",
        type=Path,
        default=Path("docs/WEB-TOPIC-COHERENCE.md"),
        help="where to write the G3 coherence sample (FR-18)",
    )
    agenda.add_argument("--log-dir", type=Path, default=Path("logs"))

    agenda_shares = sub.add_parser(
        "agenda-shares", help="print one week's per-outlet topic shares (SPEC-022, read-only)"
    )
    agenda_shares.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    agenda_shares.add_argument("--week", required=True, help="any day of the week (ISO date)")
    agenda_shares.add_argument(
        "--run", default=None, help="the stored agenda run to read (default: the newest)"
    )

    agenda_coherence = sub.add_parser(
        "agenda-coherence",
        help="rebuild the G3 coherence sample from a stored run, with no refit (SPEC-022 A1)",
    )
    agenda_coherence.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    agenda_coherence.add_argument(
        "--run", default=None, help="the stored agenda run to rebuild (default: the newest)"
    )
    agenda_coherence.add_argument(
        "--out",
        type=Path,
        default=Path("docs/WEB-TOPIC-COHERENCE.md"),
        help="where to write the sample (FR-18)",
    )
    agenda_coherence.add_argument("--log-dir", type=Path, default=Path("logs"))

    agenda_labels = sub.add_parser(
        "agenda-labels",
        help="name a stored run's topics through the gateway, without a refit (SPEC-022 §10)",
    )
    agenda_labels.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    agenda_labels.add_argument(
        "--run", default=None, help="the stored agenda run to label (default: the newest)"
    )
    agenda_labels.add_argument(
        "--provider", default="deepseek", help="provider key to call (default: deepseek)"
    )
    agenda_labels.add_argument(
        "--validator-provider",
        default=None,
        help="second vendor re-labelling the largest topics (FR-17)",
    )
    agenda_labels.add_argument(
        "--relabel",
        action="store_true",
        help="ask again for topics that already carry a label",
    )
    agenda_labels.add_argument("--env-file", type=Path, default=Path(".env"))
    agenda_labels.add_argument(
        "--budget", type=float, default=None, help="monthly cap in USD, overriding .env"
    )
    agenda_labels_sub = agenda_labels.add_subparsers(dest="label_action")
    agenda_labels_review = agenda_labels_sub.add_parser(
        "review",
        help="record George's verdicts from a review document, with no model call (D-062 §4)",
    )
    agenda_labels_review.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    agenda_labels_review.add_argument(
        "--run", default=None, help="the stored agenda run the verdicts judge"
    )
    agenda_labels_review.add_argument(
        "--from",
        dest="from_file",
        type=Path,
        required=True,
        help="the review document whose verdict lines are copied (e.g. docs/WEB-TOPIC-LABELS-REVIEW.md)",
    )
    agenda_labels_review.add_argument("--reviewer", required=True, help="who recorded the verdicts")
    agenda_labels_review.add_argument(
        "--reviewed-on",
        dest="reviewed_on",
        required=True,
        help="the date the verdicts carry (ISO); a re-review is a new date, never an update",
    )
    agenda_labels_review.add_argument("--log-dir", type=Path, default=Path("logs"))

    agenda_cleaning = sub.add_parser(
        "agenda-cleaning",
        help="show before/after text-cleaning pairs from the stored window (SPEC-022 A4, read-only)",
    )
    agenda_cleaning.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    agenda_cleaning.add_argument(
        "--start", required=True, help="first day of the window (ISO date)"
    )
    agenda_cleaning.add_argument("--end", required=True, help="last day, inclusive (ISO date)")
    agenda_cleaning.add_argument(
        "--limit",
        type=int,
        default=CLEANING_REPORT_EXAMPLES,
        help="how many changed publications to show (A4 asks for 20)",
    )
    agenda_cleaning.add_argument(
        "--out",
        type=Path,
        default=Path("docs/WEB-TEXT-CLEANING.md"),
        help="where to write the before/after report",
    )

    return parser


def _cmd_init_db(path: Path, log_dir: Path) -> int:
    """Create the schema if absent, or migrate it forward (FR-1, FR-2, FR-3)."""
    logger = setup_logging(log_dir)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect(path, read_only=False)
    try:
        result = migrate_database(conn, load_migrations())
    finally:
        conn.close()

    if result.applied:
        action = "created" if result.from_version is None else "migrated"
        log_event(
            logger,
            20,
            "db.migrated",
            path=str(path),
            from_version=result.from_version,
            to_version=result.to_version,
            applied=list(result.applied),
        )
        print(
            f"{action} {path} (schema_version={result.to_version}, "
            f"applied {len(result.applied)} migration(s))"
        )
    else:
        log_event(logger, 20, "db.opened", path=str(path), schema_version=result.to_version)
        print(f"{path} already at schema_version={result.to_version}; nothing to do")
    return EXIT_OK


def _cmd_schema_version(path: Path) -> int:
    """Print the stored schema version, refusing an unsupported one (FR-2)."""
    conn = open_database(path, read_only=True)
    try:
        version = read_schema_version(conn)
    finally:
        conn.close()
    print(version)
    return EXIT_OK


def _cmd_check_config(config_dir: Path) -> int:
    """Validate configuration and report counts (FR-7)."""
    bundle = load_configuration(config_dir)
    print(f"configuration OK: {bundle.channel_count} channels, {bundle.programme_count} programmes")
    return EXIT_OK


def _cmd_doctor(as_json: bool, data_dir: Path) -> int:
    """Report interpreter and dependency health (FR-12)."""
    import duckdb

    checks: list[dict[str, object]] = []
    python_ok = sys.version_info[:2] >= (3, 12)
    checks.append(
        {
            "name": "python",
            "ok": python_ok,
            "detail": platform.python_version(),
            "required": ">=3.12",
        }
    )

    for module_name in _REQUIRED_IMPORTS:
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:  # noqa: BLE001 - a failed import is the result being reported
            checks.append(
                {
                    "name": module_name,
                    "ok": False,
                    "detail": f"{type(exc).__name__}: {exc}",
                    "required": "importable",
                }
            )
        else:
            checks.append(
                {
                    "name": module_name,
                    "ok": True,
                    "detail": str(getattr(module, "__version__", "version unknown")),
                    "required": "importable",
                }
            )

    probe_ok, probe_detail = _write_probe(data_dir)
    checks.append(
        {
            "name": "db_write_probe",
            "ok": probe_ok,
            "detail": probe_detail,
            "required": "can create a database file",
        }
    )

    ok = all(bool(check["ok"]) for check in checks)

    if as_json:
        import json

        print(json.dumps({"ok": ok, "duckdb": duckdb.__version__, "checks": checks}, indent=2))
    else:
        for check in checks:
            mark = "OK  " if check["ok"] else "FAIL"
            detail = check["detail"]
            required = check["required"]
            print(f"  [{mark}] {check['name']:<16} {detail}  (required: {required})")
        print(f"\nVERDICT: {'healthy' if ok else 'problems found'}")
    return EXIT_OK if ok else EXIT_ERROR


def _write_probe(probe_dir: Path) -> tuple[bool, str]:
    """Create and drop a throwaway database where real data will live.

    Probing the project's data directory rather than the OS temp directory is deliberate: a
    machine can have a writable temp dir and an unwritable data dir (or the reverse), and only
    the latter determines whether the pipeline can run. It also avoids reporting a sandboxed
    temp directory as a database problem.

    Args:
        probe_dir: Directory to create and remove the probe database in.

    Returns:
        A ``(ok, detail)`` pair suitable for a doctor check row.
    """
    import duckdb

    probe = probe_dir / "_doctor_probe.duckdb"
    try:
        probe_dir.mkdir(parents=True, exist_ok=True)
        conn = duckdb.connect(str(probe))
        try:
            conn.execute("CREATE TABLE t (x INTEGER)")
        finally:
            conn.close()
        probe.unlink(missing_ok=True)
        return True, f"created and removed a database in {probe_dir}"
    except Exception as exc:  # noqa: BLE001 - the probe exists to catch any failure
        return False, f"{type(exc).__name__}: {exc}"
    finally:
        probe.unlink(missing_ok=True)


def _cmd_collect(
    *,
    config_dir: Path,
    db_path: Path,
    raw_dir: Path,
    log_dir: Path,
    channel: str | None,
    since: str,
    limit: int,
    listing_limit: int,
    throttle: float,
    skip_existing: bool = False,
    proxy: str | None = None,
    cookies: Path | None = None,
) -> int:
    """Collect in-window videos and captions, then print a coverage report (FR-10, §3.7).

    Args:
        config_dir: Directory holding the corpus configuration.
        db_path: Database file.
        raw_dir: Root for immutable raw payloads.
        log_dir: Directory for the JSON log.
        channel: Restrict to one ``channel_id``, or None for all active channels.
        since: Earliest publish date, ISO-8601.
        limit: Maximum videos kept per channel.
        listing_limit: Maximum uploads listed per channel.
        throttle: Seconds to sleep after every network call.

    Returns:
        Process exit code.
    """
    logger = setup_logging(log_dir)
    bundle = load_configuration(config_dir)

    channels = [candidate for candidate in bundle.channels if candidate.active]
    if channel is not None:
        channels = [candidate for candidate in channels if candidate.channel_id == channel]
        if not channels:
            raise ConfigError([f"--channel '{channel}' is not an active configured channel"])

    programmes_by_channel: dict[str, list[Programme]] = {}
    for programme in bundle.programmes:
        programmes_by_channel.setdefault(programme.channel_id, []).append(programme)

    conn = connect(db_path, read_only=False)
    try:
        version = read_schema_version(conn)
        if version != SUPPORTED_SCHEMA_VERSION:
            raise SchemaVersionError(version, SUPPORTED_SCHEMA_VERSION)
        plan = CollectPlan(
            since=date.fromisoformat(since),
            limit=limit,
            listing_limit=listing_limit,
            skip_existing=skip_existing,
        )
        result = run_collection(
            channels,
            programmes_by_channel,
            plan,
            source=YtDlpSource(throttle=throttle, proxy=proxy, cookies=cookies),
            repo=DuckDBRepository(conn),
            raw_store=FileRawStore(raw_dir),
            logger=logger,
        )
    finally:
        conn.close()

    print(f"run {result.run_id}: {result.status}")
    header = (
        f"{'channel':<22}{'listed':>7}{'kept':>6}{'capt':>6}{'nocap':>7}"
        f"{'unclass':>9}{'skip':>6}{'had':>6}"
    )
    print(header)
    print("-" * len(header))
    for report in result.reports:
        print(
            f"{report.name_en[:21]:<22}{report.listed:>7}{report.kept:>6}"
            f"{report.captioned:>6}{report.no_caption:>7}{report.unclassified:>9}"
            f"{report.skipped:>6}{report.already_present:>6}"
        )
    return EXIT_OK


def _cmd_text(video_id: str, db_path: Path, limit: int) -> int:
    """Print normalised sentences for one video (FR-8).

    Args:
        video_id: YouTube video id.
        db_path: Database file, opened read-only.
        limit: Maximum sentences to print.

    Returns:
        Process exit code.
    """
    conn = open_database(db_path, read_only=True)
    try:
        result = sentences_for_video(video_id, DuckDBRepository(conn))
    finally:
        conn.close()

    if not result.sentences:
        print(f"{video_id}: no sentences (no captions, or nothing after normalisation)")
        return EXIT_OK

    print(
        f"{video_id}: {len(result.sentences)} sentences, {result.n_events} non-speech events, "
        f"{result.n_flagged} flagged (normaliser v{result.version})"
    )
    for sentence in result.sentences[:limit]:
        flags = f" [{','.join(sentence.flags)}]" if sentence.flags else ""
        print(
            f"{sentence.start_s:7.1f}-{sentence.end_s:7.1f} t{sentence.turn_index:<3}{flags} "
            f"{sentence.text}"
        )
    return EXIT_OK


def _cmd_segment(
    *,
    db_path: Path,
    video_id: str | None,
    segment_all: bool,
    target_s: float,
    max_s: float,
    min_s: float,
    log_dir: Path,
    method: str = "fixed",
) -> int:
    """Segment one video or all videos (SPEC-004 fixed, SPEC-006 drift).

    Args:
        db_path: Database file, opened read-write.
        video_id: Single video to segment, or None.
        segment_all: Segment every stored video.
        target_s: Window length to aim for.
        max_s: Hard ceiling per segment.
        min_s: Minimum trailing remainder.
        log_dir: Directory for the JSON log.
        method: ``fixed`` or ``drift`` (D-027).

    Returns:
        Process exit code.
    """
    if not video_id and not segment_all:
        print("specify --video-id or --all", file=sys.stderr)
        return EXIT_CONFIG

    logger = setup_logging(log_dir)
    conn = connect(db_path, read_only=False)
    try:
        version = read_schema_version(conn)
        if version != SUPPORTED_SCHEMA_VERSION:
            raise SchemaVersionError(version, SUPPORTED_SCHEMA_VERSION)
        repo = DuckDBRepository(conn)
        targets = (video_id,) if video_id else repo.list_video_ids()
        total = 0
        empty = 0
        embedder = SentenceTransformerEmbedder() if method == "drift" else None
        for target in targets:
            if embedder is None:
                written = segment_video(
                    target, repo, repo, target_s=target_s, max_s=max_s, min_s=min_s
                )
            else:
                written = segment_video_drift(target, repo, repo, embedder)
            total += written
            if written == 0:
                empty += 1
        log_event(
            logger,
            20,
            "segment.done",
            videos=len(targets),
            segments=total,
            empty=empty,
            method=method,
        )
    finally:
        conn.close()

    print(f"segmented {len(targets)} video(s) with {method}: {total} segments, {empty} with none")
    return EXIT_OK


def _cmd_topics(*, db_path: Path, log_dir: Path, model: str, min_segments: int, top: int) -> int:
    """Cluster segments into topics and persist the assignments (SPEC-007 FR-1…FR-7).

    Args:
        db_path: Database file, opened read-write.
        log_dir: Directory for the JSON log.
        model: Sentence-transformers model id.
        min_segments: Refuse below this many segments.
        top: How many topics to print.

    Returns:
        Process exit code.
    """
    logger = setup_logging(log_dir)
    conn = connect(db_path, read_only=False)
    try:
        version = read_schema_version(conn)
        if version != SUPPORTED_SCHEMA_VERSION:
            raise SchemaVersionError(version, SUPPORTED_SCHEMA_VERSION)
        repo = DuckDBRepository(conn)
        engine = BertopicEngine(model)
        result = run_topics(repo, engine, repo, min_segments=min_segments)
        topic_rows = conn.execute(
            "SELECT topic_id, n_segments, label_ka, keywords FROM topics "
            "WHERE run_id = ? ORDER BY n_segments DESC LIMIT ?",
            [result.run_id, top],
        ).fetchall()
    finally:
        conn.close()

    log_event(
        logger,
        20,
        "topics.done",
        run_id=result.run_id,
        segments=result.n_segments,
        topics=result.n_topics,
        outliers=result.n_outliers,
        outlier_rate=round(result.outlier_rate, 4),
        method_version=result.method_version,
    )

    print(f"run {result.run_id}: {result.method_version}")
    print(
        f"segments {result.n_segments} | topics {result.n_topics} | "
        f"outliers {result.n_outliers} ({result.outlier_rate:.1%})"
    )
    print("\n  topic  size  label / keywords")
    for topic_id, n_segments, label, keywords in topic_rows:
        marker = "OUTLIER" if int(topic_id) == -1 else f"t{topic_id}"
        terms = ", ".join(list(keywords)[:8]) if keywords else (label or "")
        print(f"  {marker:>7} {int(n_segments):>5}  {terms}")
    return EXIT_OK


def _cmd_report(
    *,
    db_path: Path,
    out_path: Path,
    channel: str | None,
    since: str | None,
    until: str | None,
    actors_config: Path = Path("config/actors.yaml"),
) -> int:
    """Write a self-contained HTML report for a slice (SPEC-009).

    Args:
        db_path: Database file, opened read-only.
        out_path: Destination HTML file.
        channel: Restrict to one channel id, or None.
        since: Earliest broadcast date, ISO-8601, or None.
        until: Latest broadcast date, ISO-8601, or None.
        actors_config: Actor dictionary; when present, the report gains a mention table.

    Returns:
        Process exit code.
    """
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        scan = None
        actors: tuple[Actor, ...] = ()
        if actors_config.exists():
            actors = load_actor_config(actors_config)
            scan = scan_actors(repo, actors, method=ACTIVE_SEG_METHOD)
        timeline = topic_timeline(repo, top=8)
        actor_series = (
            actor_timeline(repo, actors, method=ACTIVE_SEG_METHOD, top=6) if actors else None
        )
        context = build_report(
            conn,
            channel_id=channel,
            since=date.fromisoformat(since) if since else None,
            until=date.fromisoformat(until) if until else None,
            actor_scan=scan,
            topic_timeline=timeline,
            actor_timeline=actor_series,
        )
    finally:
        conn.close()

    html = render_html(context)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")

    if context.is_empty:
        print(f"wrote {out_path} — slice is empty, the report says so rather than charting nothing")
    else:
        print(
            f"wrote {out_path} ({len(html):,} bytes) — {len(context.shares)} topic(s), "
            f"unclassified {context.outlier_rate:.1%}"
        )
    return EXIT_OK


def _cmd_next(
    *, db_path: Path, config_dir: Path, budget: int, batch_limit: int, as_json: bool
) -> int:
    """Decide whether to collect now, from which channel, and how many (SPEC-010 §2).

    Args:
        db_path: Database file, opened read-only.
        config_dir: Corpus configuration, the source of the channel population.
        budget: Daily video budget.
        batch_limit: Preferred batch size.
        as_json: Emit a JSON object for the scheduled script.

    Returns:
        Process exit code: always 0 unless the database or config cannot be read.
    """
    bundle = load_configuration(config_dir)
    configured = [
        (channel.channel_id, channel.name_en) for channel in bundle.channels if channel.active
    ]
    conn = open_database(db_path, read_only=True)
    try:
        decision = next_batch(conn, configured, budget=budget, batch_limit=batch_limit)
    finally:
        conn.close()

    if as_json:
        print(
            json.dumps(
                {
                    "collect": decision.collect,
                    "channel_id": decision.channel_id,
                    "limit": decision.limit,
                    "collected_today": decision.collected_today,
                    "budget": decision.budget,
                    "reason": decision.reason,
                }
            )
        )
        return EXIT_OK

    print("collect" if decision.collect else "wait")
    print(f"reason: {decision.reason}")
    if decision.collect:
        print(f"channel: {decision.channel_id}  limit: {decision.limit}")
        print(
            f"run: gtaf collect --channel {decision.channel_id} "
            f"--limit {decision.limit} --skip-existing"
        )
    return EXIT_OK


def _cmd_runs(*, db_path: Path, limit: int) -> int:
    """Print recent runs, newest first (SPEC-010 §4).

    Args:
        db_path: Database file, opened read-only.
        limit: Maximum rows.

    Returns:
        Process exit code.
    """
    conn = open_database(db_path, read_only=True)
    try:
        rows = recent_runs(conn, limit=limit)
    finally:
        conn.close()

    if not rows:
        print("no runs recorded")
        return EXIT_OK

    print(f"{'started':<20}{'stage':<10}{'status':<9}{'items':>6}  run")
    for run_id, stage, status, started_at, n_items, watermark, error in rows:
        started = str(started_at)[:19]
        marker = "!" if status in {"failed", "blocked"} else " "
        items = n_items if isinstance(n_items, int) else int(str(n_items))
        print(f"{started:<20}{stage!s:<10}{status!s:<9}{items:>6} {marker} {str(run_id)[:8]}")
        if error:
            print(f"{'':<48}{str(error)[:90]}")
        if watermark:
            print(f"{'':<48}watermark {watermark}")
    return EXIT_OK


def _gateway(conn: object, env_file: Path, budget: float | None) -> Gateway:
    """Build a gateway with every provider whose key is present.

    Args:
        conn: Open read-write connection (the gateway writes `llm_calls`).
        env_file: Path to `.env`.
        budget: Monthly cap in USD, or None for the default.

    Returns:
        A configured gateway.
    """
    repo = DuckDBRepository(conn)  # type: ignore[arg-type]
    transports: dict[str, object] = {}
    for provider in ("gemini", "deepseek"):
        try:
            transports[provider] = build_transport(provider, env_file)
        except LLMError as exc:
            print(f"  {provider}: unavailable — {exc}", file=sys.stderr)
    resolved = budget if budget is not None else _budget_from_env(env_file)
    return Gateway(
        transports,  # type: ignore[arg-type]
        repo,
        config=GatewayConfig(monthly_budget_usd=resolved),
        chains=PROVIDER_CHAINS,
    )


def _budget_from_env(env_file: Path) -> float:
    """Read the monthly budget from the environment or `.env`.

    Args:
        env_file: Path to `.env`.

    Returns:
        Budget in USD, defaulting to 20.
    """
    raw = api_key("GTAF_MONTHLY_BUDGET_USD", env_file)
    try:
        return float(raw) if raw else 20.0
    except ValueError:
        return 20.0


def _cmd_llm_check(*, db_path: Path, env_file: Path, budget: float | None) -> int:
    """Make one minimal live call per provider and report tokens and cost (SPEC-005 FR-7).

    Args:
        db_path: Database file, opened read-write for the call log.
        env_file: Path to `.env`.
        budget: Monthly cap in USD, or None.

    Returns:
        Process exit code: 0 when at least one provider answered.
    """
    print(f"prices checked on {PRICES_CHECKED_ON.isoformat()}")
    conn = connect(db_path, read_only=False)
    try:
        gateway = _gateway(conn, env_file, budget)
        answered = 0
        for provider in ("gemini", "deepseek"):
            try:
                response = gateway.ask(
                    "Reply with the single word OK.", prompt_version="probe-v1", provider=provider
                )
            except BudgetExceededError as exc:
                print(f"  {provider:9} budget refused: {exc}")
            except QuotaExceededError as exc:
                print(f"  {provider:9} quota exhausted: {exc}")
            except (ProviderUnavailableError, LLMError) as exc:
                print(f"  {provider:9} failed: {exc}")
            else:
                answered += 1
                cached = " (cached)" if response.cached else ""
                tokens = (
                    f"{response.usage.input_tokens}/{response.usage.output_tokens}"
                    f"/{response.usage.total_tokens}"
                )
                print(
                    f"  {provider:9} ok  model={response.model} tokens={tokens} "
                    f"cost=${response.cost_usd:.6f}{cached} "
                    f"tier={response.service_tier or 'n/a'} "
                    f"reply={response.text.strip()[:20]!r}"
                )
        spent = DuckDBRepository(conn).spent_between(month_start())
        print(f"spent this month: ${spent:.6f}")
    finally:
        conn.close()
    return EXIT_OK if answered else EXIT_ERROR


@dataclass(frozen=True, slots=True)
class _BenchRow:
    """One provider response in the benchmark table."""

    segment: str
    provider: str
    model: str
    tokens: int
    cost: float
    cached: bool
    text: str


def _cmd_llm_benchmark(
    *, db_path: Path, env_file: Path, limit: int, budget: float | None, out_path: Path
) -> int:
    """Send the same Georgian labelling task to both providers (SPEC-005 §2).

    Args:
        db_path: Database file.
        env_file: Path to `.env`.
        limit: Number of segments to send.
        budget: Monthly cap in USD, or None.
        out_path: Where to write the comparison for human judgement.

    Returns:
        Process exit code.
    """
    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        segments = repo.list_segments()[:limit]
        gateway = _gateway(conn, env_file, budget)
        rows: list[_BenchRow] = []
        for index, (segment_id, text) in enumerate(segments, start=1):
            prompt = (
                "შენ ხარ ქართული ტელევიზიის სიახლეების ანალიტიკოსი. მოცემული ტექსტისთვის "
                "შეადგინე ერთი მოკლე თემის სათაური ქართულად (მაქსიმუმ 6 სიტყვა). "
                'უპასუხე მხოლოდ JSON-ით: {"label_ka": "..."}\n\n'
                f"ტექსტი:\n{text[:600]}"
            )
            for provider in ("gemini", "deepseek"):
                try:
                    response = gateway.ask(prompt, prompt_version="label-v1", provider=provider)
                    rows.append(
                        _BenchRow(
                            segment=segment_id,
                            provider=provider,
                            model=response.model,
                            tokens=response.usage.total_tokens,
                            cost=response.cost_usd,
                            cached=response.cached,
                            text=response.text.strip()[:200],
                        )
                    )
                except LLMError as exc:
                    rows.append(
                        _BenchRow(
                            segment=segment_id,
                            provider=provider,
                            model="-",
                            tokens=0,
                            cost=0.0,
                            cached=False,
                            text=f"FAILED: {exc}",
                        )
                    )
            print(f"  [{index}/{len(segments)}] {segment_id} done")
    finally:
        conn.close()

    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
    lines = [
        "# LLM-BENCHMARK — same Georgian labelling task, two vendors",
        "",
        f"Generated {generated} UTC over {len(segments)} segments.",
        "",
        "Judge the labels by eye: the numbers are objective, the quality is not. "
        "A model that returns valid JSON with a useless label is worse than one that explains "
        "itself.",
        "",
        "| segment | provider | model | tokens | cost USD | cached | label |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        text = row.text.replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {row.segment} | {row.provider} | {row.model} | {row.tokens} | "
            f"{row.cost:.6f} | {row.cached} | {text} |"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    total = sum(row.cost for row in rows)
    print(f"wrote {out_path}; {len(rows)} responses, total cost ${total:.6f}")
    return EXIT_OK


def _cmd_label_topics(*, db_path: Path, env_file: Path, provider: str, budget: float | None) -> int:
    """Give every topic a Georgian and English name through the gateway.

    Args:
        db_path: Database file, opened read-write.
        env_file: Path to `.env`.
        provider: Provider key to call.
        budget: Monthly cap in USD, or None.

    Returns:
        Process exit code.
    """
    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        gateway = _gateway(conn, env_file, budget)
        result = label_topics(gateway, repo, provider=provider)
        rows = repo.list_topics(result.run_id)
    finally:
        conn.close()

    print(
        f"run {result.run_id}: {result.labelled} topic(s) named, "
        f"{result.skipped} left with keywords"
    )
    print("\n  topic  size  ka / en")
    for topic_id, label_ka, keywords, n_segments in rows[:12]:
        marker = "OUTLIER" if topic_id == -1 else f"t{topic_id}"
        english = "" if not label_ka else f"  [{label_ka}]"
        print(f"  {marker:>7} {n_segments:>5}{english}")
        if keywords:
            print(f"  {'':>13}{', '.join(keywords[:6])}")
    return EXIT_OK


def _cmd_actors(
    *,
    db_path: Path,
    config_path: Path,
    top: int,
    audit: int,
    spot_check: int = 0,
    out_path: Path | None = None,
) -> int:
    """Count actor mentions and refuse to present them as publishable (SPEC-011, G-5).

    Args:
        db_path: Database file, read-only.
        config_path: Actor dictionary.
        top: How many actors to print.
        audit: How many fuzzy mentions to print for review.
        spot_check: How many mentions to write into the G-5 verification file.
        out_path: Where to write that file.

    Returns:
        Process exit code.
    """
    actors = load_actor_config(config_path)
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        scan = scan_actors(repo, actors, method=ACTIVE_SEG_METHOD)
        sample = audit_sample(repo, actors, method=ACTIVE_SEG_METHOD, limit=audit) if audit else ()
        spot = (
            spot_check_sample(repo, actors, method=ACTIVE_SEG_METHOD, size=spot_check)
            if spot_check
            else ()
        )
    finally:
        conn.close()

    print(
        f"segment method: {ACTIVE_SEG_METHOD} | analysed {scan.analysed_segments} segments | "
        f"{scan.matched_segments} mention at least one known actor "
        f"({scan.matched_segments / max(scan.analysed_segments, 1):.1%}) | "
        f"excluded {scan.excluded_segments} (title/role contradiction)"
    )
    for note in scan.suspect_notes:
        print(f"  excluded: {note}")
    print(f"\n{'actor':18} {'role':18} {'segments':>8} {'share':>7} {'fuzzy':>6}")
    for stat in scan.stats[:top]:
        print(
            f"{stat.en:18} {stat.role[:18]:18} {stat.segments:>8} {stat.share:>6.1%} "
            f"{stat.fuzzy:>6}"
        )
    print(f"\nfuzzy matches needing review: {scan.fuzzy_mentions}")
    for line in sample:
        print(line)
    print(
        "\nNOT PUBLISHABLE: G-5 requires a 50-mention spot check at agreement >= 0.80 before any "
        "named claim. These counts are candidates, not findings (ANALYTICAL-POLICY.md)."
    )

    if spot and out_path is not None:
        lines = [
            "# G-5 spot check — mark each mention as correct or not",
            "",
            f"Sample of {len(spot)} mentions from {scan.analysed_segments} drift segments "
            f"({scan.matched_segments} segments mention a known actor).",
            "",
            "For each row put `y` (this really is that person) or `n` (wrong: another word, an ASR "
            "artefact, or a different person) in the last column. `fuzzy` rows are weighted in on "
            "purpose — they are the riskiest class and a random draw would barely contain them.",
            "",
            "Agreement = correct / total. The gate needs **>= 0.80**.",
            "",
            "| # | actor | matched token | method | segment text | ok? |",
            "|---|---|---|---|---|---|",
        ]
        for row in spot:
            lines.append(
                f"| {row.number} | {row.actor_en} | `{row.token}` | {row.method} | {row.text} |  |"
            )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"wrote {out_path} ({len(spot)} rows)")
    return EXIT_OK


def _cmd_network(
    *, db_path: Path, config_path: Path, min_segments: int, top: int, by: str, unit: str
) -> int:
    """Print the actor co-occurrence network (SPEC-012).

    Args:
        db_path: Database file, read-only.
        config_path: Actor dictionary.
        min_segments: Minimum shared units for a pair.
        top: How many pairs to print.
        by: ``segments`` or ``jaccard`` ordering.
        unit: ``video`` or ``segment``.

    Returns:
        Process exit code.
    """
    actors = load_actor_config(config_path)
    names = {actor.actor_id: actor.en for actor in actors}
    conn = open_database(db_path, read_only=True)
    try:
        result = build_network(
            DuckDBRepository(conn),
            actors,
            method=ACTIVE_SEG_METHOD,
            unit=unit,
            min_segments=min_segments,
        )
    finally:
        conn.close()

    print(
        f"segment method: {ACTIVE_SEG_METHOD} | unit: {result.unit} | analysed "
        f"{result.analysed_units} {result.unit}s | {result.units_with_two_or_more} mention two or more "
        f"known actors ({result.units_with_two_or_more / max(result.analysed_units, 1):.2%}) | "
        f"{result.actors_seen} distinct actors | {len(result.pairs)} pair(s) at min {min_segments}"
    )
    ranked = (
        top_by_jaccard(result.pairs, limit=top, min_segments=min_segments)
        if by == "jaccard"
        else result.pairs[:top]
    )
    print(f"\n{'pair':44} {'both':>5} {'a':>5} {'b':>5} {'jaccard':>8}")
    for stat in ranked:
        pair = f"{names.get(stat.a, stat.a)} — {names.get(stat.b, stat.b)}"
        print(
            f"{pair[:44]:44} {stat.segments:>5} {stat.a_segments:>5} {stat.b_segments:>5} "
            f"{stat.jaccard:>8.3f}"
        )
    where = "broadcast" if result.unit == "video" else "segment"
    print(
        f"\nAn edge means two names appeared in the same {where} — not a relationship, an alliance or "
        "a conflict. Pairs absent here may be absent from the dictionary rather than from the broadcast."
    )
    return EXIT_OK


def _find_actor(actors: Sequence[Actor], needle: str) -> Actor:
    """Resolve an actor from an id, English name or Georgian name.

    Args:
        actors: Dictionary.
        needle: What the user typed.

    Returns:
        The matching actor.

    Raises:
        KeyError: When nothing matches, with the available ids listed so the failure is actionable.
    """
    wanted = needle.strip().lower()
    for actor in actors:
        if wanted in {actor.actor_id.lower(), actor.en.lower(), actor.ka.lower()}:
            return actor
    raise KeyError(
        f"unknown actor {needle!r}; known ids: {', '.join(actor.actor_id for actor in actors)}"
    )


def _cmd_stance(
    *,
    db_path: Path,
    config_path: Path,
    env_file: Path,
    target: str,
    limit: int,
    provider: str,
    budget: float | None,
    export_sample: int = 0,
    out_path: Path | None = None,
    seed: int = 42,
    only_labels: str = "",
) -> int:
    """Label stance toward one actor, or export a G-8 review sample.

    Args:
        db_path: Database file.
        config_path: Actor dictionary.
        env_file: Path to `.env`.
        target: Actor id, English or Georgian name.
        limit: Segments to label; 0 for all.
        provider: Provider key.
        budget: Monthly cap in USD, or None.
        export_sample: When non-zero, write that many labelled segments instead of labelling.
        out_path: Destination for the review file.

    Returns:
        Process exit code.
    """
    actors = load_actor_config(config_path)
    try:
        actor = _find_actor(actors, target)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG

    if export_sample:
        conn = open_database(db_path, read_only=True)
        try:
            rows = DuckDBRepository(conn).stance_rows(actor.actor_id, prompt_version=PROMPT_VERSION)
        finally:
            conn.close()
        if not rows:
            print(
                f"no stored labels for {actor.actor_id} under {PROMPT_VERSION}; run `gtaf stance "
                f"--target {actor.actor_id}` first",
                file=sys.stderr,
            )
            return EXIT_CONFIG
        sample = review_sample(
            rows,
            actor=actor,
            size=export_sample,
            seed=seed,
            only_labels=tuple(part.strip() for part in only_labels.split(",") if part.strip()),
        )
        counts: dict[str, int] = {}
        for row in sample:
            counts[row.label] = counts.get(row.label, 0) + 1
        lines = [
            f"# G-8 review — stance toward {actor.en} ({PROMPT_VERSION})",
            "",
            f"{len(sample)} labelled segments, stratified by the model's verdict "
            f"({', '.join(f'{label}: {count}' for label, count in sorted(counts.items()))}).",
            "",
            "For each row put `y` if you agree with the model's verdict, `n` if you do not. "
            "Use `n` when the text does not actually evaluate the person, when it says the opposite, "
            "or when the segment is unreadable.",
            "",
            "Agreement = y / total, **and separately per label class**. The gate needs overall >= 0.80 "
            "with no class clearly broken.",
            "",
            "| # | model label | conf | model rationale | segment text | agree? |",
            "|---|---|---|---|---|---|",
        ]
        for row in sample:
            lines.append(
                f"| {row.number} | {row.label} | {row.confidence:.2f} | {row.rationale} | "
                f"{row.text} |  |"
            )
        destination = out_path or Path("reports/g8-stance-review.md")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"wrote {destination} ({len(sample)} rows)")
        return EXIT_OK

    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        gateway = _gateway(conn, env_file, budget)
        result = label_stance(
            gateway,
            repo,
            repo,
            actor=actor,
            provider=provider,
            limit=limit,
            method=ACTIVE_SEG_METHOD,
        )
    finally:
        conn.close()

    total = sum(result.counts.values())
    print(
        f"target: {actor.en} ({actor.ka}) | segments mentioning them: {result.asked} | "
        f"labelled: {result.labelled} | unparsable: {result.unparsable} | "
        f"quote verified: {result.verified}/{result.labelled} | cost: ${result.cost_usd:.6f}"
    )
    if total:
        print()
        for label, count in result.counts.items():
            print(f"  {label:11} {count:>5}  {count / total:>6.1%}")
        print(
            f"\n  denominator is the {total} labelled segment(s) — not the channel's output. "
            "`unclear` is a real answer, not a failure; a high `unclear` share means the text rarely "
            "evaluates the person."
        )
    print(
        "\nNOT PUBLISHABLE: stance labels are a model's reading of ASR text. Before any of these numbers "
        "reaches a report, a human must check a sample and agreement must clear the bar in "
        "ANALYTICAL-POLICY.md (G-8 is currently open)."
    )
    return EXIT_OK


def _cmd_timeline(
    *, db_path: Path, config_path: Path, kind: str, top: int, min_per_day: int
) -> int:
    """Print the daily agenda series (SPEC-015).

    Args:
        db_path: Database file, read-only.
        config_path: Actor dictionary, used when ``kind`` is actors.
        kind: ``topics`` or ``actors``.
        top: How many series to show.
        min_per_day: Threshold below which a day is called thin.

    Returns:
        Process exit code.
    """
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        if kind == "topics":
            result = topic_timeline(repo, top=top)
        else:
            result = actor_timeline(
                repo, load_actor_config(config_path), method=ACTIVE_SEG_METHOD, top=top
            )
    finally:
        conn.close()

    ok, reasons = reportability(result.dates, result.daily_totals, min_per_day=min_per_day)
    print(
        f"{result.kind} | {len(result.dates)} day(s) | "
        f"{sum(result.daily_totals.values())} segment(s) | reportable: {ok}"
    )
    for reason in reasons:
        print(f"  limitation: {reason}")

    header = "key".ljust(22) + "".join(day[-2:].rjust(7) for day in result.dates)
    print(f"\n{header}")
    for item in result.series:
        cells = "".join(f"{cell.share * 100:>6.1f}" for cell in item.days)
        print(f"{item.key[:22].ljust(22)}{cells}")
    print(
        "\ncells are percentages of that day's segments, so a busier day does not look like a spike."
    )
    print(
        "No trend is claimed: a trend needs three complete reporting windows (G-4), and this corpus "
        "covers one period on one channel."
    )
    return EXIT_OK


def _print_agreement(agreement: object, label: str) -> None:
    """Print an agreement block.

    Args:
        agreement: A :class:`~gtaf.domain.validation.Agreement`.
        label: Heading for the block.
    """
    n = getattr(agreement, "n", 0)
    if not n:
        print(f"{label}: nothing compared yet")
        return
    agree = getattr(agreement, "agree", 0)
    rate = getattr(agreement, "rate", 0.0)
    kappa = getattr(agreement, "kappa", 0.0)
    print(f"\n{label}: {agree}/{n} = {rate:.1%} | Cohen's kappa = {kappa:.3f}")
    print(f"\n{'class':11} {'agree':>6} {'total':>6} {'rate':>7}")
    for class_label, class_agree, class_total in getattr(agreement, "per_class", ()):
        print(
            f"{class_label:11} {class_agree:>6} {class_total:>6} {class_agree / class_total:>6.1%}"
        )


def _cmd_validate(
    *,
    db_path: Path,
    config_path: Path,
    env_file: Path,
    target: str,
    primary: str,
    validator: str,
    limit: int,
    budget: float | None,
    status_only: bool = False,
) -> int:
    """Validate stored stance labels with a second vendor (SPEC-016).

    Args:
        db_path: Database file, read-write for the validation rows.
        config_path: Actor dictionary.
        env_file: Path to `.env`.
        target: Actor whose labels are checked.
        primary: Provider that produced the labels.
        validator: Provider that checks them; must be a different vendor.
        limit: Maximum items to check in this pass.
        budget: Monthly cap in USD, or None.
        status_only: Print the cumulative result without calling any vendor.

    Returns:
        Process exit code.
    """
    actors = load_actor_config(config_path)
    try:
        actor = _find_actor(actors, target)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG

    validator_model = PROVIDER_CHAINS[validator][0].model

    if status_only:
        conn = open_database(db_path, read_only=True)
        try:
            repo = DuckDBRepository(conn)
            cumulative = cumulative_agreement(
                repo, target=actor.actor_id, validator_model=validator_model
            )
        finally:
            conn.close()
        _print_agreement(cumulative, f"{actor.en} cumulative ({validator_model})")
        return EXIT_OK

    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        gateway = _gateway(conn, env_file, budget)
        try:
            result = validate_stance(
                gateway,
                repo,
                repo,
                actor=actor,
                primary_provider=primary,
                validator_provider=validator,
                limit=limit,
                method=ACTIVE_SEG_METHOD,
            )
        except VendorConflictError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return EXIT_CONFIG
        except QuotaExceededError as exc:
            print(
                f"blocked: the validator vendor refused for quota ({exc}). "
                "Cross-vendor validation needs a call per item; the Gemini free tier allows about 11 "
                "calls a day, so a 50-item check spans several days or needs a paid tier.",
                file=sys.stderr,
            )
            return EXIT_BLOCKED
    finally:
        conn.close()

    agreement = result.agreement
    print(
        f"{actor.en}: primary={result.primary_provider} validator={result.validator_provider} | "
        f"compared {result.compared} | unparsable {result.unparsable} | "
        f"cost ${result.cost_usd:.6f}"
    )
    if not agreement.n:
        if result.unparsable:
            print(
                f"no usable replies: {result.unparsable} response(s) could not be parsed. "
                "Measured cause: the validator's output was truncated mid-JSON because reasoning "
                "tokens share the output budget; the cap is now 2048 tokens."
            )
        else:
            print("no shared items: nothing to compare")
        return EXIT_OK

    print(
        f"\nagreement: {agreement.agree}/{agreement.n} = {agreement.rate:.1%} | "
        f"Cohen's kappa = {agreement.kappa:.3f}"
    )
    print(f"\n{'class':11} {'agree':>6} {'total':>6} {'rate':>7}")
    for label, agree, total in agreement.per_class:
        print(f"{label:11} {agree:>6} {total:>6} {agree / total:>6.1%}")
    print(
        f"\ndisagreements: {len(agreement.disagreements)}"
        + (
            f" (first: {agreement.disagreements[0][0]} "
            f"{agreement.disagreements[0][1]} vs {agreement.disagreements[0][2]})"
            if agreement.disagreements
            else ""
        )
    )
    print(
        "\nRaw agreement rises when one class dominates; kappa subtracts what chance would produce. "
        "A high rate with a low kappa means both labellers defaulted to the same answer."
    )
    return EXIT_OK


def _cmd_framing(
    *,
    db_path: Path,
    env_file: Path,
    provider: str,
    limit: int,
    budget: float | None,
    model: str,
) -> int:
    """Extract, cluster and label Entman frames (SPEC-014 FR-1…FR-7).

    Args:
        db_path: Database file, opened read-write.
        env_file: Path to `.env`.
        provider: Provider key used for extraction and labelling.
        limit: Publications to frame; 0 for all.
        budget: Monthly cap in USD, or None for the configured default.
        model: Sentence-transformers model id used to cluster the frames.

    Returns:
        Process exit code.
    """
    resolved = budget if budget is not None else _budget_from_env(env_file)
    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        gateway = _gateway(conn, env_file, budget)
        try:
            result = run_framing(
                gateway,
                repo,
                BertopicEngine(model),
                repo,
                provider=provider,
                limit=limit,
                monthly_budget_usd=resolved,
                spent_usd=repo.spent_between(month_start()),
            )
        except NoPublicationTopicsError as exc:
            print(
                f"refused: {exc}. Web publications are ingested (SPEC-018) but nothing assigns them "
                "a topic yet; framing waits for the agenda stage rather than inferring one.",
                file=sys.stderr,
            )
            return EXIT_CONFIG
        except FramingBudgetRefusedError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return EXIT_CONFIG
        except (BudgetExceededError, QuotaExceededError) as exc:
            print(f"blocked: {exc}", file=sys.stderr)
            return EXIT_BLOCKED
    finally:
        conn.close()

    print(
        f"run {result.run_id}: {result.method_version} | prompt {result.prompt_version} | "
        f"cost ${result.cost_usd:.6f}"
    )
    print(
        f"publications with a topic {result.publications_available} | framed {result.framed} | "
        f"unparsable {result.unparsable} | no function {result.empty_frames} | "
        f"outlets {result.outlet_count}"
    )
    if result.skipped:
        reasons = ", ".join(f"{reason} {count}" for reason, count in result.skipped)
        print(f"deferred: {reasons}")

    if not result.clusters:
        print("\nno frame was clustered: nothing to report for this window")
        return EXIT_OK

    print(f"\n{'frame':>7} {'size':>5}  label")
    for cluster in result.clusters:
        marker = f"c{cluster.cluster_id}" if cluster.cluster_id >= 0 else "OUTLIER"
        caveat = "" if cluster.reportable else f"  (below {MIN_FRAME_SIZE}, not a frame)"
        print(f"  {marker:>7} {cluster.size:>5}  {cluster.label_en or '(unlabelled)'}{caveat}")

    if result.start is not None and result.end is not None:
        _print_frame_shares(result)
    print(
        "\nNOT PUBLISHABLE until frame-validate reports agreement over a different vendor. A frame "
        "share describes these publications, not the outlet's output."
    )
    return EXIT_OK


def _print_frame_shares(result: FramingResult) -> None:
    """Print the frame shares that cleared validation.

    Args:
        result: A framing run whose window is known.

    Notes:
        The window is required: a share without its dates cannot be read, so nothing is printed when
        the run framed no publication.
    """
    start, end = result.start, result.end
    if start is None or end is None:  # pragma: no cover - guarded by the caller
        return
    shares = build_shares(
        result.clusters,
        denominator=result.denominator,
        outlet_count=result.outlet_count,
        start=start,
        end=end,
        method_version=result.method_version,
        prompt_version=result.prompt_version,
    )
    print(
        f"\nshares over {result.denominator} framed publication(s) from "
        f"{result.outlet_count} outlet(s), {start}…{end}"
    )
    if not shares:
        print("  none: no frame has cleared validation yet (run frame-validate first)")
    for share in shares:
        partial = "  (partial frame: some functions absent)" if share.partial else ""
        print(
            f"  {share.label_en}: {share.publications}/{share.denominator} "
            f"= {share.publications / share.denominator:.1%}{partial}"
        )


def _cmd_frame_validate(
    *,
    db_path: Path,
    env_file: Path,
    run_id: str,
    primary: str,
    validator: str,
    sample: int,
    budget: float | None,
) -> int:
    """Check stored frames with a different vendor (SPEC-014 FR-4, FR-5).

    Args:
        db_path: Database file, read-write for the validation rows.
        env_file: Path to `.env`.
        run_id: Framing run to validate; empty means the most recent one.
        primary: Provider that framed.
        validator: Provider that checks; must be a different vendor.
        sample: Publications judged per frame.
        budget: Monthly cap in USD, or None.

    Returns:
        Process exit code.
    """
    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        target = run_id or repo.latest_framing_run()
        if not target:
            print("no framing run to validate: run `gtaf framing` first", file=sys.stderr)
            return EXIT_CONFIG
        gateway = _gateway(conn, env_file, budget)
        try:
            result = validate_frames(
                gateway,
                repo,
                run_id=target,
                primary_provider=primary,
                validator_provider=validator,
                sample=sample,
            )
        except (VendorConflictError, ValidationSampleTooSmallError, FramingError) as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return EXIT_CONFIG
        except (BudgetExceededError, QuotaExceededError) as exc:
            print(f"blocked: {exc}", file=sys.stderr)
            return EXIT_BLOCKED
    finally:
        conn.close()

    print(
        f"run {result.run_id}: validated by {result.validator_model} ({result.validator_provider}) | "
        f"sample {result.sample_size} | agreement {result.agreement:.1%} | "
        f"unparsable {result.unparsable} | cost ${result.cost_usd:.6f}"
    )
    if result.validated:
        print(f"\npublished: {', '.join(result.validated)}")
    if result.not_validated:
        print(f"withheld: {', '.join(result.not_validated)}")
    print(
        "\nAn unvalidated frame stays out of every figure: printing its share with a caveat would "
        "still be printing an unsupported number."
    )
    return EXIT_OK


def _cmd_probe(
    *, config_dir: Path, channel: str, proxy: str | None, cookies: Path | None = None
) -> int:
    """Make one caption request to test whether the IP is still blocked (D-032).

    Args:
        config_dir: Corpus configuration, for the channel handle.
        channel: Channel id to probe.
        proxy: Optional HTTP(S) proxy URL.

    Returns:
        ``EXIT_OK`` when a transcript came back, ``EXIT_BLOCKED`` when YouTube refused.

    Notes:
        One request, no listing: measured 2026-11-26, a full run burns the small budget that a single probe
        would have used. This command exists so a human can test the block without spending a run.
    """
    bundle = load_configuration(config_dir)
    configured = next(
        (item for item in bundle.channels if item.channel_id == channel and item.active), None
    )
    if configured is None or not configured.youtube_handle:
        print(f"channel {channel!r} is not configured with a handle", file=sys.stderr)
        return EXIT_CONFIG

    source = YtDlpSource(throttle=0.0, proxy=proxy, cookies=cookies)
    try:
        uploads = list_uploads_rss(configured.youtube_handle, 3)
    except Exception as exc:  # noqa: BLE001 - a probe reports, it does not crash
        print(f"probe: listing failed ({type(exc).__name__}: {str(exc)[:120]})")
        return EXIT_BLOCKED
    if not uploads:
        print("probe: the feed returned no uploads")
        return EXIT_BLOCKED

    # Three outcomes must be distinguishable, because they call for different decisions:
    #   blocked  -> change the egress IP (proxy, VPN, another network);
    #   no text  -> the endpoint answered, this video simply has no Georgian captions;
    #   ok       -> collection can resume.
    empty: list[str] = []
    for upload in uploads:
        try:
            fetched = source.fetch_video(upload.video_id)
        except ClientBlockedError as exc:
            print(f"probe: BLOCKED on {upload.video_id} ({str(exc)[:100]})")
            return EXIT_BLOCKED
        except VideoUnavailableError:
            empty.append(upload.video_id)
            continue
        if fetched.cues:
            print(
                f"probe: OK on {upload.video_id} — cues={len(fetched.cues)} "
                f"payload={len(fetched.raw_payload or '')}B" + (" (via proxy)" if proxy else "")
            )
            return EXIT_OK
        empty.append(upload.video_id)

    print(
        f"probe: endpoint reachable, but none of {len(empty)} video(s) carried a Georgian "
        f"transcript ({', '.join(empty[:3])}) — not a block, just no captions"
    )
    return EXIT_OK


def _describe_versions(distribution: dict[str, int]) -> str:
    """Render a body cache's extractor-version distribution for one console line (SPEC-023 FR-13.4).

    Args:
        distribution: ``{version: bodies}``, as the cache reports it.

    Returns:
        A human-readable summary, or ``"no bodies"`` when the cache is empty.
    """
    if not distribution:
        return "no bodies"
    return ", ".join(f"{version}: {count}" for version, count in distribution.items())


def _print_backfill_progress(progress: BackfillProgress) -> None:
    """Print one line while a walk is still running (SPEC-023 FR-11).

    A capped walk spends more than ten minutes per run, so a step that reports only at the end is
    indistinguishable from one that hung. Flushed, because the line exists to be read live in a log or a
    terminal — never a title or a body, only counts, a position and a date.

    Args:
        progress: Where the walk is, as the walk reports it.
    """
    oldest = progress.oldest_date.isoformat() if progress.oldest_date else "-"
    print(
        f"  {progress.source_id}: request {progress.requests}/{progress.max_requests} | "
        f"next position {progress.next_position} | oldest {oldest}",
        flush=True,
    )


def _run_backfill(
    *,
    source: WebSource | None,
    fetcher_delay: float,
    start: str | None,
    max_requests: int | None,
    cursor_dir: Path,
    store: DuckDBRepository,
    grace_stop: int = DEFAULT_GRACE_STOP,
    mechanism: str | None = None,
    body_cache: WebBodyCache | None = None,
    logger: logging.Logger | None = None,
    archive_list: Path = IMEDI_ARCHIVE_LIST_PATH,
) -> int:
    """Walk one outlet's discovery mechanism back to the coverage window (SPEC-020 FR-8, SPEC-023 FR-1).

    Args:
        source: The single source to walk, or None when ``--source`` was not given.
        fetcher_delay: Seconds between requests, as passed on the command line.
        start: First day to reach (ISO date), or None for the FR-8 coverage start.
        max_requests: Request cap for this run (FR-10), or None for the default.
        cursor_dir: Directory holding resumable cursors.
        store: Publication persistence.
        grace_stop: Consecutive old articles that end the walk (SPEC-023 FR-3).
        mechanism: Explicit walk when an outlet has more than one (SPEC-023 FR-16).
        body_cache: Cache that keeps each walked article's prose (SPEC-023 FR-8).
        logger: Structured logger for the ``ingest.*`` events (SPEC-023 FR-11).
        archive_list: Route A's saved CDX list (SPEC-023 FR-17); unused by the other walks.

    Returns:
        Process exit code — ``EXIT_CONFIG`` when the request is incoherent, else ``EXIT_OK``.

    Notes:
        A walk is per outlet: ``--source`` is required because each outlet has its own cursor and its own
        mechanism, and a bare ``--backfill`` would otherwise crawl nothing while looking successful.
    """
    if source is None:
        print("--backfill needs --source: each outlet has its own walk", file=sys.stderr)
        return EXIT_CONFIG
    if max_requests is not None and max_requests <= 0:
        print("--max-requests must be positive", file=sys.stderr)
        return EXIT_CONFIG
    if grace_stop <= 0:
        print("--grace-stop must be positive", file=sys.stderr)
        return EXIT_CONFIG

    result = backfill_source(
        source,
        BrowserFetcher(delay_s=delay_for(source.source_id, fetcher_delay)),
        store,
        start=date.fromisoformat(start) if start else DEFAULT_COVERAGE_START,
        max_requests=max_requests if max_requests is not None else DEFAULT_MAX_PAGES,
        cursor_path=cursor_file(cursor_dir, cursor_name(source.source_id, mechanism)),
        body_cache=body_cache,
        grace_stop=grace_stop,
        logger=logger,
        on_progress=_print_backfill_progress,
        mechanism=mechanism,
        list_path=archive_list,
    )

    if result.refused_reason is not None:
        print(
            f"{source.source_id}: no backfill mechanism measured ({result.refused_reason})",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    status = "ok"
    if result.robots_action == "halt":
        status = "robots changed — ask George (walk not started)"
    elif result.rate_limited_until is not None:
        retry = f", Retry-After {result.retry_after}s" if result.retry_after is not None else ""
        status = (
            f"rate-limited by the outlet{retry} — resting it; do not walk before "
            f"{result.rate_limited_until.isoformat()}Z, move to the next step (D-052)"
        )
    elif result.complete:
        status = "complete — reached the coverage start"
    elif result.stalled_reason is not None:
        status = f"stalled ({result.stalled_reason}) — this mechanism cannot go further"
    elif result.stopped:
        status = f"stopped ({result.stopped_reason})"
    elif result.robots_changed:
        status = "robots changed (honoured)"
    if result.low_yield:
        status += " · low yield"

    earliest = result.earliest.isoformat() if result.earliest else "-"
    yield_text = f"{result.yield_pct:.0f}%" if result.yield_pct is not None else "-"
    print(f"backfill {source.source_id} via {result.mechanism}")
    if result.archive_probe:
        # FR-17.4: the pre-walk probe's outcome, printed before the walk's own counts so a reader sees what the
        # band answered before reading how far the list got.
        print(f"  probe (FR-17.4), {len(result.archive_probe)} mid-band id(s):")
        for line in result.archive_probe:
            print(f"    {line}")
    print(
        f"  requests {result.requests} | fetched {result.fetched} | stored {result.stored} | "
        f"text {result.with_text} | duplicates {result.duplicates} | undated {result.undated} | "
        f"gaps {result.gaps} | absent pages {result.absent_pages} | failed {result.failed} | "
        f"robots-blocked {result.robots_blocked}"
    )

    print(
        f"  earliest {earliest} | yield {yield_text} (text ÷ fetched) | "
        f"next position {result.next_position} | {status}"
    )
    if result.mechanism == "imedi-archive-list":
        # FR-17.3: the recovered rows are reported beside the pilot's, never inside them. The two counts are
        # printed together precisely so a reader cannot mistake one corpus for the other.
        provenance = store.discovery_source_counts(source_id=source.source_id)
        parts = " | ".join(f"{kind} {count}" for _source, kind, count in provenance) or "-"
        print(f"  stored corpus by provenance ({source.source_id}): {parts}")
    print(
        "\nPublications are a separate corpus: counts here are never added to broadcast segments (D-034)."
    )
    return EXIT_OK


def _daily_document_paths() -> DailyDocuments:
    """Return the four runtime documents a daily run reads and writes (FR-10, FR-10.1).

    Returns:
        Keyword arguments for :func:`~gtaf.application.collection_health.conclude_run`.
    """
    return {
        "health_path": DAILY_HEALTH_FILE,
        "marker_path": DAILY_ALERT_MARKER,
        "alerts_md": DAILY_ALERTS_MD,
        "status_doc": DAILY_STATUS_DOC,
    }


def _cmd_daily_web(
    *,
    db_path: Path,
    source_id: str | None,
    delay: float,
    max_requests: int | None,
    log_dir: Path,
) -> int:
    """Run the scheduled daily web collection (SPEC-024).

    Args:
        db_path: Database file, opened read-write.
        source_id: One outlet to collect, or None for every active source.
        delay: Requested delay between requests; never lowered below SPEC-020 FR-5's 2 s floor.
        max_requests: The run's request budget (FR-4), or None for the derived default.
        log_dir: Directory the ``collect.*`` events are written to.

    Returns:
        Process exit code: 0 for success, a lock, or a resting outlet; 1 for a real error or a
        standing alert (FR-6, FR-10).

    Notes:
        A lock is caught here and nowhere else: the run cannot open the database at all, so the only
        honest thing to do is record the outcome, say so, and let the next day's run collect (FR-2).
    """
    logger = setup_logging(log_dir)
    now = datetime.now(UTC).replace(tzinfo=None)
    effective_delay = max(delay, MIN_DAILY_DELAY)
    budget = max_requests if max_requests is not None else DEFAULT_MAX_REQUESTS_PER_RUN
    paths = _daily_document_paths()
    try:
        conn = connect(db_path, read_only=False)
    except DatabaseLockedError:
        locked = record_locked_run(now=now, logger=logger, **paths)
        print(
            "skipped: another writer held the database. Nothing was collected and nothing failed; "
            "the next run will do the work (SPEC-024 FR-2)."
        )
        return daily_exit_code("locked", locked.alert_reason)

    cache = WebBodyCache(BODY_CACHE_ROOT)
    try:
        repo = DuckDBRepository(conn)
        sources = repo.list_web_sources()
        if source_id:
            sources = tuple(item for item in sources if item.source_id == source_id)
            if not sources:
                print(f"unknown source {source_id!r}", file=sys.stderr)
                return EXIT_CONFIG
        fetcher = BrowserFetcher(delay_s=effective_delay)
        try:
            run = run_daily(
                sources,
                fetcher,
                repo,
                cache,
                now=now,
                max_requests=budget,
                listing_limit=DAILY_LISTING_LIMIT,
                logger=logger,
            )
        except Exception as exc:  # noqa: BLE001 - FR-10 records an unexpected exception as a real error
            # The alternative is a traceback in the task log and no health record: the failure would
            # then be invisible to the alert, which is the one thing FR-10 exists to prevent.
            log_event(
                logger, logging.ERROR, "collect.run", error=type(exc).__name__, outcome="error"
            )
            failed = conclude_run(outcome="error", now=now, logger=logger, **paths)
            print(f"daily collection failed: {type(exc).__name__}")
            return daily_exit_code("error", failed.alert_reason)
        conclusion = conclude_run(
            outcome=run.outcome,
            now=now,
            zero_stored=run.zero_stored,
            robots=run.robots,
            logger=logger,
            **paths,
        )
        print(render_daily_summary(run, repo.list_web_sources(), cache.versions()))
        if conclusion.alert_reason is not None:
            print(
                f"ALERT {conclusion.alert_reason}: consecutive failures "
                f"{conclusion.record.consecutive_failures}; see {DAILY_ALERTS_MD} and "
                f"{DAILY_ALERT_MARKER}"
            )
        return daily_exit_code(run.outcome, conclusion.alert_reason)
    finally:
        conn.close()


def _cmd_ingest_web(
    *,
    db_path: Path,
    source_id: str | None,
    limit: int,
    delay: float,
    sitemap: bool = False,
    start: str | None = None,
    end: str | None = None,
    redate: bool = False,
    bodies: bool = False,
    bodies_limit: int = 200,
    backfill: bool = False,
    max_requests: int | None = None,
    cursor_dir: Path = Path("data/backfill"),
    grace_stop: int = DEFAULT_GRACE_STOP,
    mechanism: str | None = None,
    refetch: bool = False,
    daily: bool = False,
    log_dir: Path = Path("logs"),
    archive_list: Path = IMEDI_ARCHIVE_LIST_PATH,
) -> int:
    """Ingest web publications (SPEC-018).

    Args:
        db_path: Database file, opened read-write.
        source_id: One source to ingest, or None for all active sources.
        limit: Maximum publications per source.
        delay: Seconds between requests to the same origin.
        sitemap: Backfill from each source's sitemap instead of its listing page.
        start: First day to include (ISO date); required by ``backfill``.
        end: Last day to include (ISO date).
        redate: Re-fetch undated articles to fill their publication dates (SPEC-020 FR-9).
        bodies: Back-fill article bodies into the agenda cache (SPEC-022 §4.4).
        bodies_limit: Maximum publications to request per source when back-filling bodies (a cached row
            does not spend the limit, so a re-run continues).
        backfill: Walk one outlet's own discovery mechanism back to ``start`` (SPEC-020 FR-8).
        max_requests: Hard cap on requests for a ``backfill`` run (FR-10) or a ``daily`` run
            (SPEC-024 FR-4).
        cursor_dir: Directory holding resumable backfill cursors.
        grace_stop: Consecutive old articles that end a ``backfill`` walk (SPEC-023 FR-3).
        mechanism: Explicit walk when an outlet has more than one (SPEC-023 FR-16).
        refetch: Replace cached bodies whose extractor version is not current (SPEC-023 FR-13).
        daily: Run the scheduled daily collection instead of the manual ingest (SPEC-024).
        log_dir: Directory for the JSON log the walks write their ``ingest.*`` events to.
        archive_list: Saved Internet-Archive CDX list route A replays (SPEC-023 FR-17).

    Returns:
        Process exit code.
    """
    if daily:
        return _cmd_daily_web(
            db_path=db_path,
            source_id=source_id,
            delay=delay,
            max_requests=max_requests,
            log_dir=log_dir,
        )
    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        sources = repo.list_web_sources()
        if source_id:
            sources = tuple(item for item in sources if item.source_id == source_id)
            if not sources:
                print(f"unknown source {source_id!r}", file=sys.stderr)
                return EXIT_CONFIG
        if backfill:
            return _run_backfill(
                source=sources[0] if source_id else None,
                fetcher_delay=delay,
                start=start,
                max_requests=max_requests,
                cursor_dir=cursor_dir,
                store=repo,
                grace_stop=grace_stop,
                mechanism=mechanism,
                body_cache=WebBodyCache(BODY_CACHE_ROOT),
                logger=setup_logging(log_dir),
                archive_list=archive_list,
            )
        if redate:
            fetcher = BrowserFetcher(delay_s=delay)
            print(f"{'source':12} {'redated':>7}")
            for source in sources:
                fetcher.delay_s = delay_for(source.source_id, delay)
                written = redate_undated(source, fetcher, repo)
                print(f"{source.source_id:12} {written:>7}")
            return EXIT_OK
        if refetch:
            cache = WebBodyCache(BODY_CACHE_ROOT)
            logger = setup_logging(log_dir)
            fetcher = BrowserFetcher(delay_s=delay)
            print(
                f"{'source':12} {'cached':>7} {'stale':>6} {'refetched':>10} {'no body':>7} "
                f"{'refused':>7} {'blocked':>7} {'failed':>6} {'left':>5}"
            )
            for source in sources:
                fetcher.delay_s = delay_for(source.source_id, delay)
                refreshed = refetch_bodies(
                    source,
                    fetcher,
                    repo,
                    cache,
                    limit=bodies_limit,
                    pause=delay,
                    logger=logger,
                )
                print(
                    f"{refreshed.source_id:12} {refreshed.cached:>7} {refreshed.stale:>6} "
                    f"{refreshed.refetched:>10} {refreshed.no_body:>7} {refreshed.refused:>7} "
                    f"{refreshed.blocked:>7} {refreshed.failed:>6} {refreshed.remaining_stale:>5}"
                )
            distribution = cache.versions()
            print(f"\ncache now holds: {_describe_versions(distribution)}")
            print(
                "A body is replaced only when its recorded extractor version is not the current one, and "
                "never when a publication carries a topic: the body a fit used is evidence (SPEC-023 FR-13)."
            )
            return EXIT_OK
        if bodies:
            cache = WebBodyCache(BODY_CACHE_ROOT)
            fetcher = BrowserFetcher(delay_s=delay)
            print(f"body cache holds: {_describe_versions(cache.versions())}")
            print(
                f"{'source':12} {'attempted':>9} {'recovered':>9} {'cached':>6} {'no body':>7} "
                f"{'blocked':>7} {'failed':>6}"
            )
            for source in sources:
                fetcher.delay_s = delay_for(source.source_id, delay)
                filled = backfill_bodies(
                    source,
                    fetcher,
                    repo,
                    cache,
                    limit=bodies_limit,
                    pause=delay,
                    start=date.fromisoformat(start) if start else None,
                    end=date.fromisoformat(end) if end else None,
                )
                if filled.mixed_versions:
                    print(
                        f"\nthe body cache holds more than one extractor version "
                        f"({_describe_versions(filled.versions)}), so this pass refuses to run: a corpus "
                        f"half-read by one set of rules and half by another describes neither. "
                        f"Run `gtaf ingest-web --refetch-bodies` first (SPEC-023 FR-13.4).",
                        file=sys.stderr,
                    )
                    return EXIT_ERROR
                print(
                    f"{filled.source_id:12} {filled.attempted:>9} {filled.recovered:>9} "
                    f"{filled.already_cached:>6} {filled.no_body:>7} {filled.blocked:>7} "
                    f"{filled.failed:>6}"
                )
            print(
                f"\nBodies are written once to {BODY_CACHE_ROOT} and never rewritten; a page that "
                f"answered with no prose is a change to the site, a fetch failure is a change to the "
                f"network — only the first means a publication can never enter the corpus."
            )
            return EXIT_OK
        results = ingest_all(
            sources,
            BrowserFetcher(delay_s=delay),
            repo,
            limit=limit,
            sitemap=sitemap,
            start=date.fromisoformat(start) if start else None,
            end=date.fromisoformat(end) if end else None,
        )
    finally:
        conn.close()

    print(
        f"{'source':12} {'yield':>6} {'found':>6} {'stored':>7} {'text':>5} "
        f"{'undated':>7} {'earliest':>12}  status"
    )
    for result in results:
        status = "ok"
        if result.refused:
            status = f"refused ({result.refused_reason})"
        elif result.robots_action == "halt":
            status = "robots changed — ask George"
        elif result.stopped:
            status = f"stopped ({result.stopped_reason})"
        elif result.skipped:
            status = f"skipped ({result.skipped_reason})"
        elif result.robots_changed:
            status = "robots changed (honoured)"
        if result.low_yield:
            status += " · low yield"
        yield_text = f"{result.yield_pct:.0f}%" if result.yield_pct is not None else "-"
        earliest_text = result.earliest_date.isoformat() if result.earliest_date else "-"
        print(
            f"{result.source_id:12} {yield_text:>6} {result.discovered:>6} {result.stored:>7} "
            f"{result.with_text:>5} {result.undated:>7} {earliest_text:>12}  {status}"
        )
    print(
        "\nPublications are a separate corpus: counts here are never added to broadcast segments (D-034)."
    )
    return EXIT_OK


def _cmd_stance_web(
    *,
    db_path: Path,
    config_path: Path,
    env_file: Path,
    target: str,
    limit: int,
    provider: str,
    budget: float | None,
    source_id: str | None,
) -> int:
    """Label stance toward an actor across web publications (SPEC-018).

    Args:
        db_path: Database file, read-write.
        config_path: Actor dictionary.
        env_file: Path to `.env`.
        target: Actor id, English or Georgian name.
        limit: Maximum publications to label.
        provider: Provider key.
        budget: Monthly cap in USD, or None.
        source_id: Restrict to one source, or None.

    Returns:
        Process exit code.
    """
    actors = load_actor_config(config_path)
    try:
        actor = _find_actor(actors, target)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG

    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        gateway = _gateway(conn, env_file, budget)
        result = label_publication_stance(
            gateway,
            repo,
            repo,
            actor=actor,
            provider=provider,
            limit=limit,
            source_id=source_id,
        )
    finally:
        conn.close()

    print(
        f"{actor.en}: labelled {result.labelled} publication(s) | unparsable {result.unparsable} | "
        f"skipped without body text {result.skipped_no_text} | cost ${result.cost_usd:.6f}"
    )
    if not result.by_source:
        print("no publications mentioning the target; nothing to compare")
        return EXIT_OK

    print(
        f"\n{'source':12} {'leaning':15} {'supportive':>10} {'critical':>9} {'neutral':>8} {'unclear':>8}"
    )
    for source, leaning, counts in result.by_source:
        print(
            f"{source:12} {leaning:15} {counts['supportive']:>10} {counts['critical']:>9} "
            f"{counts['neutral']:>8} {counts['unclear']:>8}"
        )
    print(
        "\nThis is the web corpus (D-034), not airtime. The comparison that matters here is between "
        "leanings: if `critical` stays near zero in the opposition outlet, the model cannot see "
        "criticism of the incumbent."
    )
    return EXIT_OK


def _cmd_concordance(
    *, db_path: Path, config_path: Path, source_id: str, start: str, end: str
) -> int:
    """Compare a channel's website against its broadcast (SPEC-018, D-034 §4).

    Args:
        db_path: Database file, read-only.
        config_path: Actor dictionary.
        source_id: Channel to compare.
        start: First day, ISO date.
        end: Last day, ISO date.

    Returns:
        Process exit code.
    """
    actors = load_actor_config(config_path)
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        report = compare(
            repo,
            source_id=source_id,
            actors=actors,
            start=date.fromisoformat(start),
            end=date.fromisoformat(end),
            method=ACTIVE_SEG_METHOD,
        )
    finally:
        conn.close()

    print(
        f"{report.source_id}: {report.start} .. {report.end} | "
        f"{report.segments} segment(s) vs {report.publications} publication(s) | {MATCHER_VERSION}"
    )
    print(f"\n{'actor':18} {'broadcast':>10} {'web':>8}")
    for item in report.shares:
        print(f"{item.actor_id:18} {item.broadcast_share:>9.2%} {item.web_share:>7.2%}")
    print(f"\nrho = {report.spearman:.3f}" if report.spearman is not None else "\nrho = n/a")
    print(f"verdict: {report.verdict}")
    return EXIT_OK


def _cmd_report_web(
    *,
    db_path: Path,
    config_path: Path,
    out_path: Path,
    concordance_source: str,
    start: str,
    end: str,
) -> int:
    """Build the web-corpus HTML report (SPEC-018).

    Args:
        db_path: Database file, read-only.
        config_path: Actor dictionary.
        out_path: Where to write the HTML.
        concordance_source: Channel used for the website-versus-broadcast check.
        start: First day of the comparison window.
        end: Last day.

    Returns:
        Process exit code.
    """
    actors = load_actor_config(config_path)
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        report = compare(
            repo,
            source_id=concordance_source,
            actors=actors,
            start=date.fromisoformat(start),
            end=date.fromisoformat(end),
            method=ACTIVE_SEG_METHOD,
        )
        concordance = ConcordanceBlock(
            available=report.publications > 0,
            source_id=report.source_id,
            start=report.start,
            end=report.end,
            segments=report.segments,
            publications=report.publications,
            rho=report.spearman,
            verdict=report.verdict,
        )
        stance_targets = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT target FROM publication_stance ORDER BY target"
            ).fetchall()
        ]
        data = build_web_report(
            repo,
            actors=actors,
            stance_targets=stance_targets,
            concordance=concordance,
            generated_on=datetime.now(UTC).date(),
        )
    finally:
        conn.close()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_web_report(data), encoding="utf-8")
    size_kb = out_path.stat().st_size / 1024
    print(f"wrote {out_path} ({size_kb:.0f} KB)")
    print(
        f"sources: {len(data.sources)} | publications: {sum(item.total for item in data.sources)} | "
        f"stance actors: {len(data.stance)} | rho: "
        + (f"{data.concordance.rho:.3f}" if data.concordance.rho is not None else "n/a")
    )
    return EXIT_OK


def _cmd_review_web(
    *,
    db_path: Path,
    target: str,
    size: int,
    seed: int,
    out_path: Path,
    exclude_reviewed: bool = False,
    partition: str | None = None,
    holdout_percent: int = 30,
    enrich: bool = False,
) -> int:
    """Write a publication-stance review sample (G-8 for the web corpus).

    Args:
        db_path: Database file, read-only.
        target: Actor whose labels are reviewed.
        size: Sample size.
        seed: Seed, so the draw can be regenerated and audited.
        out_path: CSV destination.

    Returns:
        Process exit code.
    """
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        targets = [item.strip() for item in target.split(",") if item.strip()]
        pooled: list[tuple[str, str, str, str, str, float, str]] = []
        for one in targets:
            rows = repo.publication_stance_rows(one, prompt_version=PROMPT_VERSION)
            if not rows:
                print(f"no stored labels for {one!r}; run stance-web first", file=sys.stderr)
                return EXIT_CONFIG
            pooled.extend(rows)
        if exclude_reviewed:
            sheets = sorted(out_path.parent.glob("g8-web-review*.csv"))
            excluded = reviewed_ids(sheets)
            before = len(pooled)
            pooled = [row for row in pooled if row[0] not in excluded]
            print(
                f"held-out mode: excluded {before - len(pooled)} publication(s) already used in "
                f"{len(sheets)} earlier sheet(s)"
            )
        if partition:
            before = len(pooled)
            pooled = [
                row
                for row in pooled
                if in_partition(row[0], partition=partition, holdout_percent=holdout_percent)
            ]
            print(
                f"partition {partition!r} ({holdout_percent}% holdout): kept "
                f"{len(pooled)} of {before} labelled publication(s)"
            )
        sample = build_sample(
            pooled,
            repo.publication_excerpts([row[0] for row in pooled]),
            target=",".join(targets),
            size=size,
            seed=seed,
            enrich=enrich,
        )
    finally:
        conn.close()

    written = write_sample(sample, out_path)
    print(f"wrote {written} row(s) to {out_path}")
    print(
        "Fill the `human_label` column with one of: supportive, critical, neutral, unclear. "
        "Then score with `gtaf score-web --csv`."
    )
    counts: dict[str, int] = {}
    for row in sample:
        counts[row.model_label] = counts.get(row.model_label, 0) + 1
    print("model labels in the sample: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return EXIT_OK


def _cmd_score_web(*, csv_path: Path, minimum: int) -> int:
    """Score a filled publication-stance review.

    Args:
        csv_path: Filled CSV.
        minimum: G-8 sample floor.

    Returns:
        Process exit code.
    """
    if not csv_path.exists():
        print(f"{csv_path} does not exist", file=sys.stderr)
        return EXIT_CONFIG
    try:
        rows = read_labels(csv_path)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG
    if not rows:
        print("no filled `human_label` rows yet", file=sys.stderr)
        return EXIT_CONFIG

    results = score(rows, min_items=minimum)
    for target, (agreement, enough) in sorted(results.items()):
        print(
            f"\n{target}: {agreement.agree}/{agreement.n} = {agreement.rate:.1%} | "
            f"Cohen's kappa = {agreement.kappa:.3f}"
        )
        print(f"\n{'class':11} {'agree':>6} {'total':>6} {'rate':>7}")
        for class_label, class_agree, class_total in agreement.per_class:
            print(
                f"{class_label:11} {class_agree:>6} {class_total:>6} {class_agree / class_total:>6.1%}"
            )
        print(f"floor: {agreement.n}/{minimum} — " + ("met" if enough else "NOT met"))
    return EXIT_OK


def _cmd_report_public(*, db_path: Path, out_path: Path) -> int:
    """Build the bilingual public report (SPEC-018).

    Args:
        db_path: Database file, read-only.
        out_path: Destination HTML, normally ``site/index.html``.

    Returns:
        Process exit code.
    """
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        sources = repo.list_web_sources(active_only=False)
        report = build_public_report(
            repo,
            generated_on=datetime.now(UTC).date(),
            leaning_assigned={item.source_id: item.leaning_assigned for item in sources},
            versions=(
                ("schema", SUPPORTED_SCHEMA_VERSION),
                ("matcher", MATCHER_VERSION),
                ("prompt", PROMPT_VERSION),
            ),
        )
    finally:
        conn.close()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_public_report(report), encoding="utf-8")
    print(f"wrote {out_path} ({out_path.stat().st_size / 1024:.0f} KB)")
    print(
        f"publications: {report.publications} | labels: {report.labels} | groups: {len(report.groups)}"
    )
    return EXIT_OK


def _cmd_agenda(
    *,
    db_path: Path,
    start: str,
    end: str,
    strategy: str,
    fit_sample: str,
    model: str,
    min_publications: int,
    min_topic_size: int,
    provider: str | None,
    validator_provider: str | None,
    env_file: Path,
    budget: float | None,
    coherence_out: Path,
    log_dir: Path = Path("logs"),
) -> int:
    """Fit one web topic model over a window and store the agenda (SPEC-022).

    Args:
        db_path: Database file, opened read-write (the fit writes the agenda).
        start: First day of the window (ISO date).
        end: Last day, inclusive (ISO date).
        strategy: §4.3 text strategy.
        fit_sample: ``pooled`` or ``balanced``.
        model: Sentence-transformer model id.
        min_publications: Publications **with body** required before fitting (FR-7).
        min_topic_size: Smallest cluster that counts as a topic (§5).
        provider: Provider key for topic labels, or None to store NULL labels (FR-16).
        validator_provider: Second vendor for the label agreement (FR-17), or None.
        env_file: Path to `.env`.
        budget: Monthly cap in USD, or None.
        coherence_out: Where the G3 coherence sample is written (FR-18).
        log_dir: Directory for the JSON log.

    Returns:
        Process exit code.

    Notes:
        A `title_only` fit is refused as an agenda: it is a control comparison only (D-042), so the only
        way to run one is the eval spike, not this command. A completed fit exits 0 even when its markdown
        sample cannot be written: the run is stored and the failure is reported, not raised (SPEC-022 A5.7).
    """
    logger = setup_logging(log_dir)
    if strategy == "title_only":
        print(
            "title_only is a control comparison, not an agenda (D-042). Measure it with "
            "`python spikes/web_topic_eval.py`; this command will not store it.",
            file=sys.stderr,
        )
        return EXIT_CONFIG
    if validator_provider and not provider:
        print("--validator-provider needs --provider: no labels to validate", file=sys.stderr)
        return EXIT_CONFIG

    try:
        window_start = date.fromisoformat(start)
        window_end = date.fromisoformat(end)
    except ValueError as exc:
        print(f"invalid date: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    if window_start > window_end:
        print("--start is after --end", file=sys.stderr)
        return EXIT_CONFIG

    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        labeller = None
        gateway = None
        if provider:
            gateway = _gateway(conn, env_file, budget)
            try:
                labeller = GatewayTopicLabeller(gateway, provider=provider)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return EXIT_CONFIG
        validator = None
        if validator_provider and gateway is not None:
            validator = GatewayTopicLabeller(gateway, provider=validator_provider)

        result = run_agenda(
            repo,
            WebBodyCache(BODY_CACHE_ROOT),
            WebTopicsEngine(
                model_name=model,
                min_topic_size=min_topic_size,
                strategy=strategy,
                cache=repo,
            ),
            repo,
            start=window_start,
            end=window_end,
            strategy=strategy,
            fit_sample_kind=fit_sample,
            labeller=labeller,
            validator=validator,
            min_publications=min_publications,
            min_topic_size=min_topic_size,
            model_id=model,
            chunker_version=CHUNKER_VERSION,
        )
    except BudgetExceededError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except InsufficientPublicationsError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    finally:
        conn.close()
    return _finish_agenda(result, out=coherence_out, logger=logger)


def _write_coherence_sample(
    path: Path,
    entries: tuple[CoherenceEntry, ...],
    *,
    run_id: str,
    method_version: str,
    window_start: date,
    window_end: date,
    n_topics: int,
    dominance: tuple[OutletDominance, ...] | None = None,
    provenance: HeadlineProvenance | None = None,
    rebuilt: bool = False,
    logger: logging.Logger | None = None,
) -> bool:
    """Write the G3 coherence sample and say where it went (FR-18).

    Args:
        path: Destination file; its parent directory is created when absent.
        entries: The sample, largest topic first.
        run_id: The run the sample belongs to.
        method_version: Method and strategy the run recorded (G-6).
        window_start: First day of the fitted window.
        window_end: Last day, inclusive.
        n_topics: Topics the run discovered.
        dominance: Each topic's largest outlet and its share (D-057), or None for a caller that cannot count it.
        provenance: The stored vectors that judged a rebuilt sample, or None (FR-A4.7).
        rebuilt: Whether the sample came from a stored run, so the header says so.
        logger: Structured logger for ``agenda.coherence_write_failed``; None silences the event.

    Returns:
        True when the file was written, False when the destination refused it — which is not a failure of
        the run, because the run is already stored (SPEC-022 A5.7).

    Notes:
        The document is rendered first and written to ``<name>.tmp`` beside it, then moved into place with
        :func:`os.replace`: a refused or interrupted write can never leave a partial sample where a complete
        one was. Writing after the run succeeded means a failed fit leaves the previous sample in place too.
        The file states that G3 is pending until George records a verdict (FR-19), so its presence is never
        read as an approval.
    """
    text = render_coherence_markdown(
        entries,
        run_id=run_id,
        method_version=method_version,
        window_start=window_start,
        window_end=window_end,
        n_topics=n_topics,
        generated_on=date.today(),
        verdict=recorded_g3_verdict(run_id),
        dominance=dominance,
        provenance=provenance,
        rebuilt=rebuilt,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    except OSError as exc:
        if temporary.exists():
            with contextlib.suppress(OSError):
                temporary.unlink()
        if logger is not None:
            log_event(
                logger,
                logging.WARNING,
                "agenda.coherence_write_failed",
                run=run_id,
                path=str(path),
                error=str(exc),
            )
        return False
    if recorded_g3_verdict(run_id):
        print(
            f"coherence sample: {len(entries)} topic(s) written to {path}; the recorded G3 verdict for this run "
            f"is printed at the top (docs/steering/decisions.md)"
        )
    else:
        print(
            f"coherence sample: {len(entries)} topic(s) written to {path} for G3 (pending until George "
            f"records a verdict; FR-19 keeps topic figures out of reports until then)"
        )
    return True


def _finish_agenda(result: AgendaResult, *, out: Path, logger: logging.Logger | None = None) -> int:
    """Report a finished fit, then write its G3 sample; a refused write never fails the command (A5.7).

    Args:
        result: The run summary — the fit is already stored when this is called.
        out: Where the coherence sample goes (FR-18).
        logger: Structured logger for ``agenda.coherence_write_failed``.

    Returns:
        ``0``, the run's own outcome. A document that could not be written is reported on stderr and does
        not turn a stored fit into an error: the pilot's 85-minute fit was lost from view by a
        `PermissionError` on the doc write, and the fix is to say so and keep the run's evidence visible.

    Notes:
        The run is printed **before** the write, so its id and figures are on screen even when the writer
        fails. Rebuilding the sample later is `gtaf agenda-coherence --run <id>`.
    """
    code = _print_agenda_result(result)
    written = _write_coherence_sample(
        out,
        result.coherence,
        run_id=result.run_id,
        method_version=result.method_version,
        window_start=result.window_start,
        window_end=result.window_end,
        n_topics=result.n_topics,
        dominance=result.dominance,
        logger=logger,
    )
    if not written:
        print(
            f"run {result.run_id} is stored, but its G3 sample was not written to {out}; rebuild it with "
            f"`gtaf agenda-coherence --run {result.run_id}`",
            file=sys.stderr,
        )
    return code


def _print_agenda_result(result: AgendaResult) -> int:
    """Print one agenda run's outcome and whether its shares may be read.

    Args:
        result: The run summary.

    Returns:
        ``0``: the run finished. A non-reportable run is not an error here — it is a stored measurement
        that `agenda-shares` will refuse, and that refusal is the point (FR-8).
    """
    print(
        f"run {result.run_id} | method {result.method_version} | window "
        f"{result.window_start}..{result.window_end}"
    )
    print(
        f"stored {result.n_stored} publication(s) | with body {result.n_with_body} | "
        f"modelled {result.n_modelled} | outliers {result.n_outliers} ({result.outlier_rate:.0%}) | "
        f"topics {result.n_topics}"
    )
    print(
        f"body coverage {result.body_coverage:.0%} (floor {MIN_AGENDA_BODY_COVERAGE:.0%}) | duplicate rate "
        f"{result.duplicate_rate:.1%} | fit sample {result.fit_sample} ({result.n_fit_sample}) | "
        f"embedding window {result.embedding_window} tokens"
    )
    if result.n_missing_bodies:
        print(
            f"{result.n_missing_bodies} publication(s) have no cached body and were left without a "
            f"topic (FR-5); `gtaf ingest-web --bodies` back-fills them."
        )
    if result.n_truncated:
        print(f"{result.n_truncated} text(s) were truncated to the embedding window (§4.3).")
    if result.n_duplicates_collapsed:
        print(
            f"{result.n_duplicates_collapsed} publication(s) repeated another publication's text inside their "
            f"outlet and were fitted once (A4); each still carries its topic."
        )
    print(
        f"boilerplate list frozen: {result.boilerplate_file} (sha256 {result.boilerplate_sha256})"
    )
    if result.dominance:
        single = sum(1 for row in result.dominance if row.single_outlet)
        print(
            f"single-outlet topics: {single} of {len(result.dominance)} carry "
            f"≥{SINGLE_OUTLET_SHARE:.0%} from one outlet (D-057; listed in the coherence sample)"
        )
    if result.label_agreement is not None:
        print(
            f"label agreement between vendors: {result.label_agreement:.0%} over "
            f"{result.coherence_sample} topic(s)"
        )
    if result.reportable:
        print("reportable: yes — `gtaf agenda-shares --week <day>` prints this run's shares")
    else:
        print(
            f"reportable: NO ({result.not_reportable_reason}) — coverage is what this run measures, "
            f"so agenda-shares will refuse it (FR-8)."
        )
    return EXIT_OK


def _cmd_agenda_shares(*, db_path: Path, week: str, run_id: str | None = None) -> int:
    """Print one week's per-outlet topic shares from a stored agenda (SPEC-022, read-only).

    Args:
        db_path: Database file, opened read-only.
        week: Any day of the week to print (ISO date).
        run_id: The agenda run to read, or None for the newest stored run. Naming the run keeps a
            report's figures tied to the fit they were written from (D-061).

    Returns:
        Process exit code: ``2`` when the stored run's own gates refuse it, or when the named run is
        not stored (FR-13).
    """
    try:
        day = date.fromisoformat(week)
    except ValueError as exc:
        print(f"invalid date: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        result = agenda_shares(repo, repo, week=day, run_id=run_id)
    except LookupError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG
    except NotReportableError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    finally:
        conn.close()

    print(
        f"week of {result.week} | run {result.run_id} | method {result.method_version} | "
        f"reportable yes"
    )
    print(f"{'outlet':12} {'topic':32} {'n':>5} {'of stored':>9} {'share':>7}")
    for row in result.rows:
        print(
            f"{row.source_id:12} {row.label:32} {row.n:>5} {row.denominator:>9} {row.share:>6.1%}"
        )
    if result.unlabelled_topics:
        print(
            f"\n{len(result.unlabelled_topics)} topic(s) have no stored label and print as "
            f"`topic <id>` (FR-16); no name was invented for them."
        )
    print(
        "\nShares are within an outlet-week and include the unclassified remainder (G-7); they are "
        "not airtime and are never added to broadcast figures (D-034)."
    )
    verdict = recorded_g3_verdict(result.run_id)
    print()
    for line in g3_status_lines(verdict):
        print(line)
    return EXIT_OK


def _cmd_agenda_labels(
    *,
    db_path: Path,
    env_file: Path,
    run_id: str | None,
    provider: str,
    validator_provider: str | None,
    relabel: bool,
    budget: float | None,
) -> int:
    """Name a stored run's topics through the gateway, without refitting it (SPEC-022 §10).

    Args:
        db_path: Database file, opened read-write: the labels are written to the stored run.
        env_file: Path to `.env`.
        run_id: The run to label, or None for the newest stored run.
        provider: Provider key for the primary labels.
        validator_provider: Second vendor for the FR-17 check, or None.
        relabel: Ask again for topics that already carry a label.
        budget: Monthly cap in USD, or None for the default.

    Returns:
        Process exit code: ``2`` for a config refusal (unknown run, budget, bad provider), ``5`` when a
        provider's quota is exhausted, ``0`` otherwise.

    Notes:
        The pilot run stored ``label_ka`` NULL for all 122 topics; the labels were produced inside the fit
        and that fit ran without a provider. This command is the missing step — it spends money, so the
        estimate is printed with the refusal and the `llm_calls` cache makes a repeat pass free.
    """
    if validator_provider and validator_provider == provider:
        print(
            "--validator-provider must be a different vendor: agreement with itself measures nothing",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    conn = connect(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        gateway = _gateway(conn, env_file, budget)
        try:
            labeller = GatewayTopicLabeller(gateway, provider=provider)
            validator = (
                GatewayTopicLabeller(gateway, provider=validator_provider)
                if validator_provider
                else None
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return EXIT_CONFIG
        try:
            result = label_stored_topics(
                repo,
                labeller,
                validator=validator,
                run_id=run_id,
                relabel=relabel,
            )
        except LookupError as exc:
            print(str(exc), file=sys.stderr)
            return EXIT_CONFIG
        except AgendaBudgetExceededError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return EXIT_CONFIG
        except QuotaExceededError as exc:
            print(
                f"blocked: {exc}. The labels written before the quota ran out are stored.",
                file=sys.stderr,
            )
            return EXIT_BLOCKED
        topics = repo.stored_web_topics(result.run_id)
    finally:
        conn.close()

    print(
        f"run {result.run_id}: {result.labelled} topic(s) named, {result.skipped} unusable reply(ies), "
        f"{result.n_topics} stored in total"
    )
    if result.validator_model is None:
        print("  cross-vendor agreement: not asked (no --validator-provider)")
    elif result.agreement is None:
        print(
            f"  cross-vendor agreement: not measured ({result.validator_model}, "
            f"{result.n_validated} topic(s) compared)"
        )
    else:
        print(
            f"  cross-vendor agreement: {result.agreement:.0%} over {result.n_validated} topic(s) "
            f"({result.validator_model})"
        )
    print("\n  topic  size  label")
    for topic in sorted(topics, key=lambda t: (-t.n_assignments, t.topic_id))[:20]:
        label = topic.label or "(unlabelled)"
        print(f"  {topic.topic_id:>5} {topic.n_assignments:>5}  {label}")
    return EXIT_OK


def _cmd_agenda_labels_review(
    *,
    db_path: Path,
    run_id: str | None,
    from_file: Path,
    reviewer: str,
    reviewed_on: str,
    log_dir: Path = Path("logs"),
) -> int:
    """Record George's verdicts on a stored run's topic labels, with no model call (D-062 §4).

    Args:
        db_path: Database file, opened read-write: the verdicts are rows.
        run_id: The run the verdicts judge, or None for the newest stored run.
        from_file: The review document whose ``verdict:`` lines are copied.
        reviewer: Who recorded the verdicts.
        reviewed_on: ISO date the verdicts carry; a re-review is a new date, never an update.
        log_dir: Where the run log is written.

    Returns:
        Process exit code: ``2`` when the date, the document or the run is refused (an unreadable
        document, a topic the run does not store, an unknown run), ``0`` otherwise.

    Notes:
        The write path is the document: the parser reads the verdict lines, so the row and the file
        cannot disagree, and nothing is asked of a model — a reviewed name is a person's words, copied
        (D-062 §4). A re-run of the same document on the same date records nothing new and says how
        much was already there.
    """
    try:
        day = date.fromisoformat(reviewed_on)
    except ValueError as exc:
        print(f"invalid --reviewed-on date: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    try:
        document = from_file.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"cannot read {from_file}: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    conn = open_database(db_path, read_only=False)
    try:
        repo = DuckDBRepository(conn)
        result = record_label_reviews(
            repo,
            run_id=run_id,
            document=document,
            reviewer=reviewer,
            reviewed_on=day,
            source=str(from_file).replace("\\", "/"),
        )
    except (ReviewDocumentError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except LookupError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG
    finally:
        conn.close()

    logger = setup_logging(log_dir)
    log_event(
        logger,
        20,
        "agenda.labels_reviewed",
        run_id=result.run_id,
        recorded=result.recorded,
        already_recorded=result.already_recorded,
        reviewer=reviewer,
        reviewed_on=day.isoformat(),
        source=str(from_file),
    )
    print(
        f"run {result.run_id}: {result.recorded} verdict(s) recorded, "
        f"{result.already_recorded} already recorded for {day.isoformat()} "
        f"(reviewer {reviewer}, from {from_file})"
    )
    print(
        "  agenda-shares and the coherence sample now print the reviewed name; the labeller's "
        "proposal stays in web_topics untouched (D-062 §4)."
    )
    return EXIT_OK


def _cmd_agenda_coherence(
    *, db_path: Path, run_id: str | None, out: Path, log_dir: Path = Path("logs")
) -> int:
    """Rebuild the G3 coherence sample from a stored run and write it (SPEC-022 A1, read-only).

    Args:
        db_path: Database file, opened read-only: a rebuild never writes the corpus.
        run_id: The run to rebuild, or None for the newest stored run.
        out: Destination file for the sample.
        log_dir: Directory for the JSON log.

    Returns:
        Process exit code: ``2`` when no such run is stored, ``0`` otherwise — a document that could not be
        written is reported on stderr and does not make the rebuild look like a failed read (A5.7).

    Notes:
        The command exists so a presentation fix costs nothing: re-running the pilot fit would cost
        two hours and a provider call, and the run already stored everything the sample needs.
    """
    logger = setup_logging(log_dir)
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        sample = coherence_from_store(repo, run_id=run_id)
    except LookupError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG
    finally:
        conn.close()

    written = _write_coherence_sample(
        out,
        sample.entries,
        run_id=sample.run_id,
        method_version=sample.method_version,
        window_start=sample.window_start,
        window_end=sample.window_end,
        n_topics=sample.n_topics,
        dominance=sample.dominance,
        provenance=sample.provenance,
        rebuilt=True,
        logger=logger,
    )
    if not written:
        print(
            f"run {sample.run_id} is stored, but its G3 sample was not written to {out}; the rebuild read "
            f"everything it needed, so re-run this command once the destination is writable",
            file=sys.stderr,
        )
        return EXIT_OK
    counted = sum(entry.n_assignments for entry in sample.entries)
    print(
        f"rebuilt from the stored run, no fit and no label call: {counted} assignment(s) counted "
        "over the window"
    )
    return EXIT_OK


def _cmd_agenda_cleaning(*, db_path: Path, start: str, end: str, limit: int, out: Path) -> int:
    """Show before/after text-cleaning pairs from the stored window (SPEC-022 A4, read-only).

    Args:
        db_path: Database file, opened read-only: the report describes the corpus, it never writes it.
        start: First day of the window (ISO date).
        end: Last day, inclusive (ISO date).
        limit: How many changed publications to show; A4 asks for twenty.
        out: Destination file for the report.

    Returns:
        Process exit code: ``2`` for a bad date or an empty window, ``0`` otherwise.

    Notes:
        Nothing is embedded and no provider is called, so the report is free and can be regenerated at will.
        It exists because a cleaning rule nobody can see is a rule nobody can check, and because George asked
        for twenty before/after examples when he approved A4.
    """
    try:
        window_start = date.fromisoformat(start)
        window_end = date.fromisoformat(end)
    except ValueError as exc:
        print(f"invalid date: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    if window_start > window_end:
        print("--start is after --end", file=sys.stderr)
        return EXIT_CONFIG
    if limit <= 0:
        print("--limit must be positive", file=sys.stderr)
        return EXIT_CONFIG

    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        publications = repo.list_window_publications(start=window_start, end=window_end)
        bodies = WebBodyCache(BODY_CACHE_ROOT)
        examples = cleaning_examples(publications, bodies, limit=limit)
        boilerplate = measure_outlet_boilerplate(publications, bodies)
    finally:
        conn.close()

    if not publications:
        print(
            f"no publications are stored between {window_start} and {window_end}; nothing to clean",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        render_cleaning_markdown(
            examples,
            window_start=window_start,
            window_end=window_end,
            generated_on=date.today(),
            requested=limit,
            boilerplate=boilerplate,
        ),
        encoding="utf-8",
    )
    with_phrases = [row for row in boilerplate if row.phrases]
    not_measured = [row.source_id for row in boilerplate if not row.measured]
    printable = sum(len(row.phrases) for row in with_phrases)
    print(
        f"cleaning report: showing {len(examples)} A4-cleaned publication(s) of {len(publications)} stored, "
        f"{printable} boilerplate phrase(s) across {len(with_phrases)} outlet(s), written to {out}"
    )
    if not_measured:
        print(
            f"not measured (fewer than {BOILERPLATE_MIN_OUTLET_DOCUMENTS} documents in the window): "
            f"{', '.join(not_measured)}"
        )
    return EXIT_OK


def _git_commit() -> str:
    """Return the current git commit hash, or ``"unknown"`` outside a checkout (FR-15, FR-18)."""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return "unknown"
    value = completed.stdout.strip()
    return value if completed.returncode == 0 and value else "unknown"


def _read_optional(path: Path) -> str | None:
    """Return the file's UTF-8 text, or None when it does not exist / cannot be read."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def _cmd_report_pilot(
    *,
    db_path: Path,
    run_id: str,
    out_path: Path,
    generated_on: str,
    draft: bool,
    log_dir: Path = Path("logs"),
) -> int:
    """Build the pilot agenda report, EN/KA, into ``out_path`` (SPEC-025).

    Args:
        db_path: Database file, opened read-only: the report never writes the corpus.
        run_id: The stored run to read by id, never as the newest.
        out_path: Output folder; ``findings.en.md``, ``findings.ka.md`` and ``ka_review.json`` are
            read from here and the seven outputs written here.
        generated_on: The build date (ISO), printed in the footer and the manifest.
        draft: Allow missing findings or review record, banner every page ``DRAFT``.
        log_dir: Directory for the JSON log.

    Returns:
        Process exit code: ``0`` ok, ``2`` refused (gate, integrity, findings, string table, review
        record), ``1``/``3``/``4`` from the shared database contract.
    """
    try:
        day = date.fromisoformat(generated_on)
    except ValueError as exc:
        print(f"invalid --generated-on date: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    logger = setup_logging(log_dir)
    log_event(logger, 20, "report.started", run_id=run_id, out=str(out_path), draft=draft)
    findings_en = _read_optional(out_path / "findings.en.md")
    findings_ka = _read_optional(out_path / "findings.ka.md")
    ka_review_text = _read_optional(out_path / "ka_review.json")

    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        report = build_pilot_report(
            repo,
            run_id=run_id,
            generated_on=day,
            git_commit=_git_commit(),
            findings_en=findings_en,
            findings_ka=findings_ka,
            ka_review_text=ka_review_text,
            draft=draft,
            strings_ka=dict(PILOT_STRINGS_KA),
            string_keys=tuple(PILOT_STRINGS),
            out_dir=str(out_path).replace("\\", "/"),
        )
    except PilotRefusedError as exc:
        log_event(logger, 30, "report.gate_refused", run_id=run_id, reason=str(exc))
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    finally:
        conn.close()

    outputs = render_pilot_outputs(report)
    for relative, text in outputs:
        target = out_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    for warning in report.warnings:
        print(
            f"traceability warning: findings number {warning!r} appears in no generated table",
            file=sys.stderr,
        )
    if report.warnings:
        log_event(
            logger,
            30,
            "report.traceability_warning",
            run_id=run_id,
            count=len(report.warnings),
            numbers=list(report.warnings),
        )
    log_event(
        logger,
        20,
        "report.written",
        run_id=run_id,
        path=str(out_path),
        files=len(outputs),
        draft=draft,
    )
    print(
        f"wrote {len(outputs)} files to {out_path} for run {run_id[:8]} "
        f"(generated {report.generated_on.isoformat()})"
    )
    if report.ka_banner:
        print(f"ka review state: {report.ka_banner} — banner added to report.ka.html only")
    return EXIT_OK


def _cmd_report_pilot_ka_review(
    *,
    db_path: Path,
    run_id: str,
    out_path: Path,
    reviewed_on: str,
    log_dir: Path = Path("logs"),
) -> int:
    """Record the FR-11a Georgian review hashes in ``<out>/ka_review.json`` (SPEC-025).

    Args:
        db_path: Database file, opened read-only.
        run_id: The stored run whose 20 labels are hashed.
        out_path: The report folder holding ``findings.ka.md``; the record is written here.
        reviewed_on: The date the review is recorded under (ISO).
        log_dir: Directory for the JSON log.

    Returns:
        Process exit code: ``2`` when ``findings.ka.md`` is missing, a ``ka`` key is missing or a
        named topic has no review row (nothing is written), ``0`` otherwise.
    """
    try:
        day = date.fromisoformat(reviewed_on)
    except ValueError as exc:
        print(f"invalid --reviewed-on date: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    logger = setup_logging(log_dir)
    findings_ka = _read_optional(out_path / "findings.ka.md")
    conn = open_database(db_path, read_only=True)
    try:
        repo = DuckDBRepository(conn)
        if repo.agenda_run(run_id) is None:
            raise PilotRefusedError(f"run {run_id} is not a stored agenda run")
        reviews = repo.web_topic_label_reviews_latest(run_id)
        labels_ka = {
            topic_id: review.label_ka
            for topic_id, review in reviews.items()
            if review.label_ka and review.label_ka.strip()
        }
        record = build_ka_review_record(
            strings_ka=dict(PILOT_STRINGS_KA),
            labels_ka=labels_ka,
            findings_ka=findings_ka,
            reviewed_on=day,
        )
    except PilotRefusedError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    finally:
        conn.close()

    out_path.mkdir(parents=True, exist_ok=True)
    record_path = out_path / "ka_review.json"
    record_path.write_text(ka_review_json(record), encoding="utf-8", newline="\n")
    print(
        f"wrote {record_path} (run {run_id[:8]}, reviewed_on {day.isoformat()}); "
        "every hash it records:"
    )
    strings = record["strings"]
    labels = record["labels_ka"]
    if isinstance(strings, dict):
        for key, digest in strings.items():
            print(f"  sha256 strings[{key}] = {digest}")
    if isinstance(labels, dict):
        for key, digest in labels.items():
            print(f"  sha256 labels_ka[{key}] = {digest}")
    print(f"  sha256 findings_ka_sha256 = {record['findings_ka_sha256']}")
    log_event(
        logger,
        20,
        "report.ka_review_recorded",
        run_id=run_id,
        path=str(record_path),
        reviewed_on=day.isoformat(),
    )
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv[1:]``.

    Returns:
        Process exit code.
    """
    # This tool prints Georgian text. A Windows console in a legacy code page raises
    # UnicodeEncodeError on the first Georgian character, which turned a working command into exit
    # 1 with a traceback. Reconfigure once, with replacement, so unprintable characters degrade
    # instead of killing the command — the data is never altered, only its terminal rendering.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")

    args = _build_parser().parse_args(argv)
    try:
        if args.command == "init-db":
            return _cmd_init_db(args.path, args.log_dir)
        if args.command == "schema-version":
            return _cmd_schema_version(args.path)
        if args.command == "check-config":
            return _cmd_check_config(args.config_dir)
        if args.command == "doctor":
            return _cmd_doctor(args.json, args.data_dir)
        if args.command == "text":
            return _cmd_text(args.video_id, args.db, args.limit)
        if args.command == "segment":
            return _cmd_segment(
                db_path=args.db,
                video_id=args.video_id,
                segment_all=args.all,
                target_s=args.target,
                max_s=args.max,
                min_s=args.min,
                log_dir=Path("logs"),
                method=args.method,
            )
        if args.command == "topics":
            return _cmd_topics(
                db_path=args.db,
                log_dir=args.log_dir,
                model=args.model,
                min_segments=args.min_segments,
                top=args.top,
            )
        if args.command == "report":
            return _cmd_report(
                db_path=args.db,
                out_path=args.out,
                channel=args.channel,
                since=args.since,
                until=args.until,
            )
        if args.command == "next":
            return _cmd_next(
                db_path=args.db,
                config_dir=args.config_dir,
                budget=args.budget,
                batch_limit=args.batch_limit,
                as_json=args.json,
            )
        if args.command == "runs":
            return _cmd_runs(db_path=args.db, limit=args.limit)
        if args.command == "report-public":
            return _cmd_report_public(db_path=args.db, out_path=args.out)
        if args.command == "report-pilot":
            return _cmd_report_pilot(
                db_path=args.db,
                run_id=args.run,
                out_path=args.out,
                generated_on=args.generated_on,
                draft=bool(args.draft),
                log_dir=args.log_dir,
            )
        if args.command == "report-pilot-ka-review":
            return _cmd_report_pilot_ka_review(
                db_path=args.db,
                run_id=args.run,
                out_path=args.out,
                reviewed_on=args.reviewed_on,
                log_dir=args.log_dir,
            )
        if args.command == "agenda":
            return _cmd_agenda(
                db_path=args.db,
                start=args.start,
                end=args.end,
                strategy=args.strategy,
                fit_sample=args.fit_sample,
                model=args.model,
                min_publications=args.min_publications,
                min_topic_size=args.min_topic_size,
                provider=args.provider,
                validator_provider=args.validator_provider,
                env_file=args.env_file,
                budget=args.budget,
                coherence_out=args.coherence_out,
                log_dir=args.log_dir,
            )
        if args.command == "agenda-shares":
            return _cmd_agenda_shares(db_path=args.db, week=args.week, run_id=args.run)
        if args.command == "agenda-coherence":
            return _cmd_agenda_coherence(
                db_path=args.db, run_id=args.run, out=args.out, log_dir=args.log_dir
            )
        if args.command == "agenda-labels":
            if args.label_action == "review":
                return _cmd_agenda_labels_review(
                    db_path=args.db,
                    run_id=args.run,
                    from_file=args.from_file,
                    reviewer=args.reviewer,
                    reviewed_on=args.reviewed_on,
                    log_dir=args.log_dir,
                )
            return _cmd_agenda_labels(
                db_path=args.db,
                env_file=args.env_file,
                run_id=args.run,
                provider=args.provider,
                validator_provider=args.validator_provider,
                relabel=args.relabel,
                budget=args.budget,
            )
        if args.command == "agenda-cleaning":
            return _cmd_agenda_cleaning(
                db_path=args.db,
                start=args.start,
                end=args.end,
                limit=args.limit,
                out=args.out,
            )
        if args.command == "review-web":
            return _cmd_review_web(
                db_path=args.db,
                target=args.target,
                size=args.size,
                seed=args.seed,
                out_path=args.out,
                exclude_reviewed=args.exclude_reviewed,
                partition=args.partition,
                holdout_percent=args.holdout_percent,
                enrich=args.enrich,
            )
        if args.command == "score-web":
            return _cmd_score_web(csv_path=args.csv, minimum=args.min)
        if args.command == "report-web":
            return _cmd_report_web(
                db_path=args.db,
                config_path=args.config,
                out_path=args.out,
                concordance_source=args.concordance_source,
                start=args.start,
                end=args.end,
            )
        if args.command == "concordance":
            return _cmd_concordance(
                db_path=args.db,
                config_path=args.config,
                source_id=args.source,
                start=args.start,
                end=args.end,
            )
        if args.command == "stance-web":
            return _cmd_stance_web(
                db_path=args.db,
                config_path=args.config,
                env_file=args.env_file,
                target=args.target,
                limit=args.limit,
                provider=args.provider,
                budget=args.budget,
                source_id=args.source,
            )
        if args.command == "ingest-web":
            return _cmd_ingest_web(
                db_path=args.db,
                source_id=args.source,
                limit=args.limit,
                delay=args.delay,
                sitemap=args.sitemap,
                start=args.start,
                end=args.end,
                redate=args.redate,
                bodies=args.bodies,
                bodies_limit=args.bodies_limit,
                backfill=args.backfill,
                max_requests=args.max_requests,
                cursor_dir=args.cursor_dir,
                grace_stop=args.grace_stop,
                mechanism=args.mechanism,
                refetch=args.refetch_bodies,
                daily=args.daily,
                log_dir=args.log_dir,
                archive_list=args.archive_list,
            )
        if args.command == "probe":
            return _cmd_probe(
                config_dir=args.config_dir,
                channel=args.channel,
                proxy=args.proxy,
                cookies=args.cookies,
            )
        if args.command == "validate":
            return _cmd_validate(
                db_path=args.db,
                config_path=args.config,
                env_file=args.env_file,
                target=args.target,
                primary=args.primary,
                validator=args.validator,
                limit=args.limit,
                budget=args.budget,
                status_only=args.status,
            )
        if args.command == "framing":
            return _cmd_framing(
                db_path=args.db,
                env_file=args.env_file,
                provider=args.provider,
                limit=args.limit,
                budget=args.budget,
                model=args.model,
            )
        if args.command == "frame-validate":
            return _cmd_frame_validate(
                db_path=args.db,
                env_file=args.env_file,
                run_id=args.run,
                primary=args.primary,
                validator=args.validator,
                sample=args.sample,
                budget=args.budget,
            )
        if args.command == "timeline":
            return _cmd_timeline(
                db_path=args.db,
                config_path=args.config,
                kind=args.by,
                top=args.top,
                min_per_day=args.min_per_day,
            )
        if args.command == "stance":
            return _cmd_stance(
                db_path=args.db,
                config_path=args.config,
                env_file=args.env_file,
                target=args.target,
                limit=args.limit,
                provider=args.provider,
                budget=args.budget,
                export_sample=args.export_sample,
                out_path=args.out,
                seed=args.seed,
                only_labels=args.only_labels,
            )
        if args.command == "network":
            return _cmd_network(
                db_path=args.db,
                config_path=args.config,
                min_segments=args.min,
                top=args.top,
                by=args.by,
                unit=args.unit,
            )
        if args.command == "actors":
            return _cmd_actors(
                db_path=args.db,
                config_path=args.config,
                top=args.top,
                audit=args.audit,
                spot_check=args.spot_check,
                out_path=args.out,
            )
        if args.command == "llm-check":
            return _cmd_llm_check(db_path=args.db, env_file=args.env_file, budget=args.budget)
        if args.command == "llm-benchmark":
            return _cmd_llm_benchmark(
                db_path=args.db,
                env_file=args.env_file,
                limit=args.limit,
                budget=args.budget,
                out_path=args.out,
            )
        if args.command == "label-topics":
            return _cmd_label_topics(
                db_path=args.db,
                env_file=args.env_file,
                provider=args.provider,
                budget=args.budget,
            )
        if args.command == "collect":
            return _cmd_collect(
                config_dir=args.config_dir,
                db_path=args.db,
                raw_dir=args.raw_dir,
                log_dir=args.log_dir,
                channel=args.channel,
                since=args.since,
                limit=args.limit,
                listing_limit=args.listing_limit,
                throttle=args.throttle,
                skip_existing=args.skip_existing,
                proxy=args.proxy,
                cookies=args.cookies,
            )
    except ConfigError as exc:
        for violation in exc.violations:
            print(f"  - {violation}", file=sys.stderr)
        print(f"configuration invalid: {len(exc.violations)} problem(s)", file=sys.stderr)
        return EXIT_CONFIG
    except SchemaVersionError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_SCHEMA
    except DatabaseLockedError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_LOCKED
    except DatabaseNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR
    except ClientBlockedError as exc:
        # The run row has already been marked 'blocked' in the database (SPEC-002 FR-7).
        print(f"blocked: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except InsufficientDataError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG
    except Exception as exc:  # noqa: BLE001 - top-level guard; anything else is exit 1
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_ERROR

    print(f"unknown command: {args.command}", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
