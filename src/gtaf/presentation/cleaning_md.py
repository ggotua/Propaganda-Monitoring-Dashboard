"""Before/after markdown for the A4 text cleaning (SPEC-022 §22, FR-A4.1).

The file exists because a cleaning rule that nobody can see is a rule nobody can check. George asked for twenty
before/after examples when he approved A4; this renders them from the stored window, read-only, with no model and no
provider call — so the report costs nothing and describes the text a fit would actually read.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from gtaf.domain.agenda import CLEANING_REPORT_CHARS, TEXT_CLEANING_VERSION, CleaningExample


def _quote(text: str) -> str:
    """Return ``text`` capped to the length the report quotes.

    The cap lives here, not in the record: the record's change flags must describe the whole document, and a body
    shortened before the flags were computed is exactly the defect that once printed "Body changed: no" for a body
    that had changed.

    Args:
        text: The body to quote.

    Returns:
        At most :data:`CLEANING_REPORT_CHARS` characters.
    """
    return text[:CLEANING_REPORT_CHARS]


def render_cleaning_markdown(
    examples: Sequence[CleaningExample],
    *,
    window_start: date,
    window_end: date,
    generated_on: date,
    requested: int,
) -> str:
    """Render the cleaning report.

    Args:
        examples: Publications whose stored text the cleaner changed, in reader order.
        window_start: First day of the window the examples were read from.
        window_end: Last day, inclusive.
        generated_on: Date the file is written.
        requested: How many examples were asked for, so a short file is visible as a shortfall.

    Returns:
        The document text, newline-terminated.

    Notes:
        Bodies are quoted to :data:`CLEANING_REPORT_CHARS` characters. The "changed" flags beside them describe the
        whole document, so a change past the quote reads "yes" with an identical-looking pair — the alternative was
        a file that selects a pair and then denies the change it was selected for. A pair is printed only where
        something changed, and the changed parts are named, so the file can be audited line by line rather than
        trusted.
    """
    lines = [
        "# WEB-TEXT-CLEANING — before/after (SPEC-022 A4, FR-A4.1)",
        "",
        f"Generated {generated_on.isoformat()} by `gtaf agenda-cleaning` from stored publications, read-only: no",
        "model was loaded and no provider was called.",
        "",
        f"- Window: {window_start.isoformat()} … {window_end.isoformat()}",
        f"- Cleaning rule: `{TEXT_CLEANING_VERSION}` (outlet title suffixes, hashtags/channel tags, HTML entities,",
        "  non-breaking and zero-width characters, whitespace)",
        (
            f"- Examples: {len(examples)} of {requested} requested — **fewer, because fewer publications in this"
            " window changed**"
            if len(examples) < requested
            else f"- Examples: {len(examples)}"
        ),
        "",
        "The cleaner runs inside `build_topic_text`, so the embedded text and the text c-TF-IDF counts its terms",
        "over are the same string. A title that would become empty keeps its stored text: an empty headline would",
        "be a claim that the publication is untitled.",
        "",
    ]
    if not examples:
        lines += ["_No publication in this window changed under the cleaner._", ""]
        return "\n".join(lines)

    for index, example in enumerate(examples, start=1):
        lines += [
            f"## {index}. {example.source_id} · {example.published_on.isoformat()} · `{example.publication_id}`",
            "",
            f"- Removed: {', '.join(f'`{item}`' for item in example.removed) if example.removed else '(nothing named — only entities or spacing changed)'}",
            f"- Title changed: {'yes' if example.title_changed else 'no'} · "
            f"Body changed: {'yes' if example.body_changed else 'no'}",
            "",
            "**Title, before**",
            "",
            f"> {example.before_title}",
            "",
            "**Title, after**",
            "",
            f"> {example.after_title}",
            "",
            f"**Body, before** (first {CLEANING_REPORT_CHARS} characters)",
            "",
            f"> {_quote(example.before_body)}",
            "",
            f"**Body, after** (first {CLEANING_REPORT_CHARS} characters)",
            "",
            f"> {_quote(example.after_body)}",
            "",
        ]
    return "\n".join(lines)
