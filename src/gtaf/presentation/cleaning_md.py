"""Before/after markdown for the A4 text cleaning (SPEC-022 §22, FR-A4.1).

The file exists because a cleaning rule that nobody can see is a rule nobody can check. George asked for twenty
before/after examples when he approved A4; this renders them from the stored window, read-only, with no model and no
provider call — so the report costs nothing and describes the text a fit would actually read.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from gtaf.domain.agenda import (
    BOILERPLATE_MAX_NGRAM,
    BOILERPLATE_MAX_OTHER_SHARE,
    BOILERPLATE_MIN_NGRAM,
    BOILERPLATE_MIN_OUTLET_DOCUMENTS,
    BOILERPLATE_MIN_OUTLET_SHARE,
    CLEANING_REPORT_CHARS,
    TEXT_CLEANING_VERSION,
    CleaningExample,
    OutletBoilerplate,
)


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


def _boilerplate_section(boilerplate: Sequence[OutletBoilerplate]) -> list[str]:
    """Render the A5 phrase list per outlet, with the evidence each phrase was selected on.

    Args:
        boilerplate: One row per outlet, as the window measured it.

    Returns:
        The markdown lines of the section.

    Notes:
        The section is printed even when nothing qualified: an outlet with no phrase and an outlet not measured
        are different facts, and both are stated. An outlet below :data:`BOILERPLATE_MIN_OUTLET_DOCUMENTS` is
        named with the floor it missed, so a short list is never read as "measured and clean". Percentages are
        written with one decimal because the ceiling is one per cent — rounding it to a whole number would hide
        the margin that decided the phrase.
    """
    lines = [
        "## Boilerplate phrases measured in this window (SPEC-022 A5, FR-A5.1)",
        "",
        "A phrase is stripped from its outlet's texts before embedding and before c-TF-IDF when it appears in at",
        f"least **{BOILERPLATE_MIN_OUTLET_SHARE:.0%}** of that outlet's documents and in at most",
        f"**{BOILERPLATE_MAX_OTHER_SHARE:.0%}** of every other outlet's. Phrases are",
        f"{BOILERPLATE_MIN_NGRAM}-{BOILERPLATE_MAX_NGRAM} tokens, matched case-folded on whole tokens, longest first.",
        "",
        "A single token is never stripped by this rule: at that length `2026,` and `ხუთშაბათი` are"
        " indistinguishable, so a date stamp is removed by its own pattern instead"
        " (`უკან 11 დეკემბერი 2026, 23:09`), which works in every window (§A5.5), and so is GPB's numeric one"
        " (`10:51, 01.11.2026`, §A5.6).",
        "",
        f"An outlet below **{BOILERPLATE_MIN_OUTLET_DOCUMENTS}** documents is not measured: with a denominator that",
        "small every word of it is 100 % of that outlet, and stripping would delete the outlet's news rather than",
        "its furniture. Those outlets keep their text and are listed below as not measured.",
        "",
    ]
    if not boilerplate:
        lines += ["_No outlet had a document in this window._", ""]
        return lines
    for row in boilerplate:
        if not row.measured:
            lines += [
                f"### {row.source_id} — {row.n_documents} document(s), not measured",
                "",
                (
                    f"_Fewer than {BOILERPLATE_MIN_OUTLET_DOCUMENTS} documents, so no phrase is measured for this"
                    " outlet and none of its texts are stripped._"
                ),
                "",
            ]
            continue
        lines += [
            f"### {row.source_id} — {row.n_documents} document(s), {len(row.phrases)} phrase(s)",
            "",
        ]
        if not row.phrases:
            lines += ["_No phrase cleared the threshold in this outlet._", ""]
            continue
        lines += ["| phrase | documents | share of outlet | max other share |", "|---|---|---|---|"]
        for phrase in row.phrases:
            lines.append(
                f"| `{' '.join(phrase.tokens)}` | {phrase.n_documents} | {phrase.share:.1%} | "
                f"{phrase.other_max_share:.1%} |"
            )
        lines.append("")
    return lines


def render_cleaning_markdown(
    examples: Sequence[CleaningExample],
    *,
    window_start: date,
    window_end: date,
    generated_on: date,
    requested: int,
    boilerplate: Sequence[OutletBoilerplate] | None = None,
) -> str:
    """Render the cleaning report.

    Args:
        examples: Publications whose stored text the cleaner changed, in reader order.
        window_start: First day of the window the examples were read from.
        window_end: Last day, inclusive.
        generated_on: Date the file is written.
        requested: How many examples were asked for, so a short file is visible as a shortfall.
        boilerplate: The phrase measurement per outlet, when the caller measured it (A5). None means the file
            was written by a caller that could not measure it, and no section is printed rather than an empty one.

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
        "# WEB-TEXT-CLEANING — before/after (SPEC-022 A4/A5)",
        "",
        f"Generated {generated_on.isoformat()} by `gtaf agenda-cleaning` from stored publications, read-only: no",
        "model was loaded and no provider was called.",
        "",
        f"- Window: {window_start.isoformat()} … {window_end.isoformat()}",
        f"- Cleaning rule: `{TEXT_CLEANING_VERSION}` (outlet title suffixes, hashtags/channel tags, HTML entities,",
        "  non-breaking and zero-width characters, byline date stamps, whitespace, and the boilerplate phrases",
        "  measured below)",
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
    if boilerplate is not None:
        lines += _boilerplate_section(boilerplate)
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
