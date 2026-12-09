"""§4.3 strategy measurement for the web agenda (SPEC-022).

Fits the three text strategies on one window's publications with one seed, and prints the numbers the
spec says decide `EMBED_STRATEGY` and `FIT_SAMPLE`: the length profile of the input, each strategy's
outlier rate / topic count / median topic size / wall time, the assignment stability between S1 and S2,
and — for the winning strategy — a pooled fit against a balanced one with per-outlet outlier rates.

Reads the database read-only and writes no rows. Run it before the defaults are fixed, then record the
result in `docs/WEB-TOPIC-EVAL.md` and a `decisions.md` entry (§4.3 step 6).

Usage:
    python spikes/web_topic_eval.py --start 2026-10-01 --end 2026-11-30
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parents[1] / ".hf-cache"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import duckdb

from gtaf.application.agenda_eval import (
    assignment_stability,
    length_profile,
    outlier_rate_per_outlet,
    strategy_outcome,
)
from gtaf.domain.agenda import (
    EMBED_STRATEGIES,
    TopicDocument,
    WebPublication,
    balanced_cap,
    build_topic_text,
    fit_sample,
)
from gtaf.domain.web import PUBLICATION_ACTIVE_STATUS
from gtaf.infrastructure.web_body_cache import WebBodyCache
from gtaf.infrastructure.web_topics import WebTopicsEngine

DB = "data/gtaf.duckdb"
BODY_ROOT = Path("data/web-body")


def load_documents(start: str, end: str) -> list[TopicDocument]:
    """Return the window's publications that have a cached body (§4.3 step 1's population).

    Args:
        start: First day of the window (ISO date).
        end: Last day of the window, inclusive (ISO date).

    Returns:
        One document per publication with a body, ordered by outlet and day. Publications with no cached
        body are absent: the agenda does not guess a topic from a title (§4.4).
    """
    conn = duckdb.connect(DB, read_only=True)
    try:
        rows = conn.execute(
            """
            SELECT publication_id, source_id, title, CAST(published_at AS DATE)
              FROM publications
             WHERE published_at IS NOT NULL
               AND CAST(published_at AS DATE) BETWEEN ? AND ?
               AND status = ?
             ORDER BY source_id, published_at, publication_id
            """,
            [start, end, PUBLICATION_ACTIVE_STATUS],
        ).fetchall()
    finally:
        conn.close()

    cache = WebBodyCache(BODY_ROOT)
    documents: list[TopicDocument] = []
    for publication_id, source_id, title, published_on in rows:
        body = cache.read(str(publication_id))
        if body is None:
            continue
        documents.append(
            TopicDocument(
                publication_id=str(publication_id),
                source_id=str(source_id),
                title=str(title),
                body=body,
                published_on=published_on,
            )
        )
    return documents


def token_counts(engine: WebTopicsEngine, texts: list[str]) -> list[int]:
    """Tokenize every text with the model's own tokenizer (§4.3 step 1).

    Args:
        engine: The engine holding the loaded encoder.
        texts: One text per publication, rendered by the strategy under test.

    Returns:
        Token counts, one per text.

    Notes:
        Counted by the tokenizer, not estimated from characters: the truncation share is a claim about
        the model's input window, so the count has to come from the model.
    """
    encoder = engine._encoder_model()
    return [len(encoder.tokenizer.encode(text, add_special_tokens=False)) for text in texts]


def fit(
    documents: list[TopicDocument], strategy: str, model_name: str
) -> tuple[tuple, tuple, float]:
    """Fit one strategy on the documents given.

    Args:
        documents: Publications to fit on (the fit sample).
        strategy: §4.3 text strategy.
        model_name: Sentence-transformers model id.

    Returns:
        ``(assignments, summaries, wall_seconds)``.
    """
    engine = WebTopicsEngine(model_name=model_name, strategy=strategy)
    texts = [
        build_topic_text(document.title, document.body, strategy=strategy).text
        for document in documents
    ]
    started = time.perf_counter()
    assignments, summaries = engine.fit([document.publication_id for document in documents], texts)
    return assignments, summaries, time.perf_counter() - started


def rate(value: float | None) -> str:
    """Format a share, or ``n/a`` when it was not measured."""
    return "n/a" if value is None else f"{value:.1%}"


def main() -> int:
    """Run the §4.3 measurement and print it as markdown."""
    parser = argparse.ArgumentParser(description="SPEC-022 §4.3 strategy measurement")
    parser.add_argument("--start", required=True, help="window start, ISO date")
    parser.add_argument("--end", required=True, help="window end, ISO date (inclusive)")
    parser.add_argument(
        "--model", default="sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
    )
    parser.add_argument("--skip-balanced", action="store_true", help="measure the strategies only")
    args = parser.parse_args()

    documents = load_documents(args.start, args.end)
    if not documents:
        print("no publication with a cached body here; run `gtaf ingest-web --bodies` first")
        return 1
    print(f"# SPEC-022 §4.3 measurement, {args.start}..{args.end}\n")
    print(f"{len(documents)} publication(s) with a body; model `{args.model}`\n")

    probe = WebTopicsEngine(model_name=args.model)
    lead_texts = [
        build_topic_text(document.title, document.body, strategy="title_lead").text
        for document in documents
    ]
    profile = length_profile(
        [document.body for document in documents],
        [document.title for document in documents],
        embedding_window=probe.embedding_window,
        token_counts=token_counts(probe, lead_texts),
    )
    print("## Input (§4.3 step 1)\n")
    print("| measure | value |")
    print("|---|---|")
    print(f"| embedding window (tokens) | {profile.embedding_window} |")
    print(f"| body chars, median | {profile.median_body_chars or 0:.0f} |")
    print(f"| body chars, Q1 | {profile.q1_body_chars or 0:.0f} |")
    print(f"| body chars, Q3 | {profile.q3_body_chars or 0:.0f} |")
    print(f"| title chars, median | {profile.median_title_chars or 0:.0f} |")
    print(
        f"| over the window | {profile.n_over_window} of {profile.n_with_token_count} "
        f"({rate(profile.truncation_share)}) |"
    )

    print("\n## Strategies (§4.3 step 2)\n")
    print("| strategy | topics | outliers | median topic size | wall s |")
    print("|---|---|---|---|---|")
    assignments: dict[str, tuple] = {}
    outcomes = {}
    for strategy in EMBED_STRATEGIES:
        fitted, summaries, seconds = fit(documents, strategy, args.model)
        outcome = strategy_outcome(strategy, fitted, summaries, wall_seconds=seconds)
        assignments[strategy] = fitted
        outcomes[strategy] = outcome
        print(
            f"| {strategy} | {outcome.n_topics} | {rate(outcome.outlier_rate)} | "
            f"{outcome.median_topic_size or 0:.0f} | {outcome.wall_seconds:.1f} |"
        )

    stability = assignment_stability(assignments["title_lead"], assignments["chunk_mean"])
    print(f"\nassignment stability, `title_lead` vs `chunk_mean` (§4.3 step 3): {rate(stability)}")
    print(
        "`title_only` is the control and never writes assignments (D-042): its row is evidence, "
        "not a candidate."
    )
    if args.skip_balanced:
        return 0

    print("\n## Pooled vs balanced (§4.3 step 5)\n")
    counts: dict[str, int] = {}
    for document in documents:
        counts[document.source_id] = counts.get(document.source_id, 0) + 1
    cap = balanced_cap(counts)
    sample = fit_sample(documents, fit_sample_kind="balanced")
    publications = [
        WebPublication(
            publication_id=document.publication_id,
            source_id=document.source_id,
            published_on=document.published_on,
            title=document.title,
            body_chars=len(document.body),
            body_hash=None,
        )
        for document in documents
    ]
    fitted, summaries, seconds = fit(list(sample), "title_lead", args.model)
    balanced = strategy_outcome("balanced", fitted, summaries, wall_seconds=seconds)
    print(f"balanced cap {cap}; fitting on {len(sample)} of {len(documents)} publication(s)\n")
    print("| fit sample | topics | outliers | median topic size | wall s |")
    print("|---|---|---|---|---|")
    for label, outcome in (("pooled", outcomes["title_lead"]), ("balanced", balanced)):
        print(
            f"| {label} | {outcome.n_topics} | {rate(outcome.outlier_rate)} | "
            f"{outcome.median_topic_size or 0:.0f} | {outcome.wall_seconds:.1f} |"
        )
    print(
        f"\nassignment stability, pooled vs balanced: "
        f"{rate(assignment_stability(assignments['title_lead'], fitted))}"
    )
    pooled_rates = outlier_rate_per_outlet(assignments["title_lead"], publications)
    balanced_rates = outlier_rate_per_outlet(fitted, publications)
    print("\n| outlet | pooled outliers | balanced outliers |")
    print("|---|---|---|")
    for source_id in sorted(pooled_rates):
        print(
            f"| {source_id} | {rate(pooled_rates[source_id])} | "
            f"{rate(balanced_rates.get(source_id))} |"
        )
    print(
        "\nNeither column is automatically better: a balanced fit that lifts a small outlet while "
        "moving a large outlet's assignments has moved noise (§4.3 step 5)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
