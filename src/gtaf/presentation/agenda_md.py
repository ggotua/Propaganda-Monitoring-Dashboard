"""Coherence-sample markdown for the G3 check (SPEC-022 §10, FR-18).

The file is the artefact George reads to decide whether the fitted topics are subjects rather than
templates. It holds no figure of its own: every number in it comes from the run it describes, and the
verdict line is fixed text because the verdict is George's to record, not the pipeline's.

Since SPEC-022 A1 a topic is sized by its **assignments in the window**, with the fit-sample count
printed beside it: a `balanced` fit clusters a sample of the window, so the cluster size the engine
reports is a fraction of the topic and must never be read as the topic's size.

Since A4 each topic shows **two representative documents** — the members closest to the topic's centre in
embedding space — and **five random headlines** drawn across the window and the outlets, plus the topic's
outlet mix: newest-first headlines hid a recurring template as a subject (D-056). A sample rebuilt from a
stored run judges with the vectors the run stored (A3); only a topic whose publications carry no stored
vector falls back to *newest*, and the file counts those topics.

Since D-057 the file also carries the **single-outlet count**: how many of the run's topics hold at least
:data:`gtaf.domain.agenda.SINGLE_OUTLET_SHARE` of their publications from one outlet, and which. It is the arithmetic the
next G3 reads beside the sample — a diagnostic, never a filter.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

from gtaf.domain.agenda import (
    COHERENCE_SAMPLE_TOPICS,
    RANDOM_HEADLINES_PER_TOPIC,
    REPRESENTATIVE_PER_TOPIC,
    SINGLE_OUTLET_SHARE,
    CoherenceEntry,
    HeadlineProvenance,
    OutletDominance,
)

NO_LABEL = "(no label — the labeller returned none; the keywords stand)"
"""What the sample prints instead of a name when labelling failed (FR-16, never a keyword guess)."""

NO_SAMPLE_SIZE = "(fit sample not recorded)"

G3_PENDING = (
    "G3 is pending: no verdict is recorded for the coherence sample, so these figures are for "
    "internal reading and no report presents them as a finding (FR-19)."
)
"""What both the coherence file and `agenda-shares` say while George has not judged a run (FR-19)."""

G3_RECORDED_NOTE = (
    "The verdict is George's, quoted from `docs/steering/decisions.md`; the agent writes the sample "
    "and the numbers, never the verdict. It applies to this run and to no other."
)
"""The note that travels with a recorded verdict, in the file and on the terminal (FR-19)."""


def g3_status_lines(verdict: str | None) -> tuple[str, ...]:
    """Return the G3 status, as the one path the markdown file and the printer both read (FR-19).

    Args:
        verdict: The verdict George recorded for the run, or None while none is.

    Returns:
        The status heading first, then the statement that belongs with it: the pending sentence, or
        the verdict verbatim followed by :data:`G3_RECORDED_NOTE`.

    Notes:
        Sharing this keeps a *recorded* pass from printing as pending on the terminal while the file
        says otherwise (D-059, D-064): ``agenda-shares`` reads the same
        :func:`gtaf.domain.agenda.recorded_g3_verdict` and the same sentences the renderer does.
    """
    if verdict is None:
        return ("G3 status: PENDING", G3_PENDING)
    return ("G3 status: RECORDED", f"Verdict: {verdict}", G3_RECORDED_NOTE)
"""What a topic prints when the run stored no sampled size; zero would be a claim (never guess)."""

NO_OUTLET_MIX = "(not counted: a rebuilt sample has no per-outlet counts)"
"""What a topic prints when the caller could not count its outlets (an A1 rebuild)."""

KIND_LABELS = {"representative": "representative", "random": "random", "newest": "newest"}
"""How each headline's ``kind`` is printed (FR-A4.6, FR-A4.7)."""


NO_DOMINANCE = (
    "_(not counted: the caller supplied no per-topic outlet counts, so no share is claimed — a rebuild "
    "from a stored run does count them)_"
)
"""What the section says when the caller passed no counts at all (``None``), never a guessed zero."""


def _dominance_lines(
    dominance: Sequence[OutletDominance] | None,
    labels: Mapping[int, str | None],
) -> list[str]:
    """Render the single-outlet count and the topics that carry it (D-057).

    Args:
        dominance: One row per topic, largest share first; None when the caller has no counts.
        labels: ``topic_id -> Georgian label`` for the topics the sample already names, so a listed topic can be
            read without looking its id up below.

    Returns:
        The section's lines, newline-free.

    Notes:
        The count is stated over *every* topic the run assigned, because that is the figure the next G3 compares;
        the sample below covers at most :data:`COHERENCE_SAMPLE_TOPICS` of them and would understate it.
    """
    lines = ["## One outlet's share per topic (D-057)", ""]
    if dominance is None:
        return [*lines, NO_DOMINANCE, ""]
    single = [row for row in dominance if row.single_outlet]
    if not dominance:
        return [
            *lines,
            "_No topic carries an assignment, so there is no outlet share to count._",
            "",
        ]
    lines += [
        (
            f"- **{len(single)} of {len(dominance)} topic(s) carry at least {SINGLE_OUTLET_SHARE:.0%} of their "
            "publications from one outlet.**"
        ),
        "- Counted over every topic the run assigned in the window, from the same assignments the sample below "
        "is drawn from — not only the sampled topics.",
        "",
    ]
    if not single:
        return [
            *lines,
            f"_No topic carries {SINGLE_OUTLET_SHARE:.0%} or more from one outlet._",
            "",
        ]
    lines += [
        "| topic | label | outlet | publications | share of topic |",
        "|---:|---|---|---:|---:|",
    ]
    lines += [
        f"| {row.topic_id} | {labels.get(row.topic_id) or NO_LABEL} | {row.outlet} | "
        f"{row.n_outlet:,} of {row.n_assigned:,} | {row.share:.0%} |"
        for row in single
    ]
    return [
        *lines,
        "",
        "A single-outlet topic is a *candidate* for the cleaning defect the G3 review diagnosed (D-058), not a "
        "verdict on it: an outlet can be the only one that covered a subject. The headlines below decide that, "
        "not the share.",
        "",
    ]


def _outlet_mix_line(entry: CoherenceEntry) -> str:
    """Return the topic's outlet-mix line, or the explicit gap when it was not counted (FR-A4.6)."""
    if not entry.outlet_mix:
        return f"- Outlet mix: {NO_OUTLET_MIX}"
    total = sum(count for _, count in entry.outlet_mix)
    shares = ", ".join(
        f"{source_id} {count:,} ({count / total:.0%})" if total else f"{source_id} {count:,}"
        for source_id, count in entry.outlet_mix
    )
    return f"- Outlet mix ({total:,} assigned): {shares}"


def _provenance_lines(provenance: HeadlineProvenance | None, *, rebuilt: bool) -> list[str]:
    """Render the line naming the vectors that judged the sample, or the gap when there is none (FR-A4.7).

    Args:
        provenance: The model and chunking rule the rebuild read, with its judged/unjudged topic counts;
            None when no stored generation could be attributed to the run.
        rebuilt: Whether the sample came from a stored run. A fresh fit always judged with the vectors it
            had just computed, so it says nothing here; a rebuild that found no vectors must say so.

    Returns:
        The section's lines, newline-free and empty when there is nothing honest to add.
    """
    if provenance is None:
        if not rebuilt:
            return []
        return [
            "- Representatives: **not judged** — no stored vector generation could be attributed to this run, "
            "so every headline is marked **newest**.",
            "",
        ]
    total = provenance.n_judged + provenance.n_unjudged
    source = (
        f"the run's stored vectors (`{provenance.model_id}`, chunker {provenance.chunker_version})"
    )
    if provenance.n_unjudged == 0:
        return [
            f"- Representatives: judged from {source} for all {total} sampled topic(s); no topic falls back "
            "to newest-first.",
            "",
        ]
    return [
        f"- Representatives: judged from {source} for {provenance.n_judged} of {total} sampled topic(s); "
        f"{provenance.n_unjudged} topic(s) hold no stored vector and are marked **newest**.",
        "",
    ]


def render_coherence_markdown(
    entries: Sequence[CoherenceEntry],
    *,
    run_id: str,
    method_version: str,
    window_start: date,
    window_end: date,
    n_topics: int,
    generated_on: date,
    verdict: str | None = None,
    dominance: Sequence[OutletDominance] | None = None,
    provenance: HeadlineProvenance | None = None,
    rebuilt: bool = False,
) -> str:
    """Render the coherence sample as the markdown file FR-18 requires.

    Args:
        entries: The sample, largest topic first.
        run_id: The run the sample belongs to.
        method_version: Method and strategy the run recorded (G-6).
        window_start: First day of the fitted window.
        window_end: Last day, inclusive.
        n_topics: Topics the run discovered, so a short sample is visible as a shortfall.
        generated_on: Date the file is written.
        verdict: The G3 verdict George recorded for this run, quoted from
            :func:`gtaf.domain.agenda.recorded_g3_verdict`; None while none is recorded, which the file states as
            pending rather than implying a pass (FR-19).
        dominance: Each topic's largest outlet and its share, for the single-outlet count the G3 review reads
            (D-057), or None for a caller that cannot count it.
        provenance: The stored vectors that judged a rebuilt sample's representatives, with how many sampled
            topics fell back to *newest*; None when the caller has no stored generation to name (FR-A4.7).
        rebuilt: Whether this sample was rebuilt from a stored run rather than written by a fit. It changes
            only the header and the provenance line, never a figure.

    Returns:
        The document text, newline-terminated.

    Notes:
        A run with fewer topics than :data:`COHERENCE_SAMPLE_TOPICS` produces a shorter sample and says so;
        the file is never padded with a topic the fit did not find (E28).
    """
    covered = len(entries)
    shortfall = covered < COHERENCE_SAMPLE_TOPICS
    lines = [
        "# WEB-TOPIC-COHERENCE — G3 sample (SPEC-022 §10)",
        "",
        (
            f"Generated {generated_on.isoformat()} by `gtaf agenda-coherence`. Regenerated from the stored run "
            "with no fit and no label call; do not edit it."
            if rebuilt
            else f"Generated {generated_on.isoformat()} by `gtaf agenda`; regenerated by every fit, so do not "
            "edit it."
        ),
        "",
        f"- Run: `{run_id}`",
        f"- Method: `{method_version}`",
        f"- Window: {window_start.isoformat()} … {window_end.isoformat()}",
        f"- Topics discovered: {n_topics}",
        (
            f"- Sample: {covered} of {n_topics} topic(s) — **short of the "
            f"{COHERENCE_SAMPLE_TOPICS}-topic sample because the run found fewer topics**"
            if shortfall
            else f"- Sample: {covered} topic(s), largest first (target {COHERENCE_SAMPLE_TOPICS})"
        ),
        "",
        "Sizes: the first count is what the topic holds across the window; the second is how many of those",
        "publications the clustering itself saw. A topic can be far larger than the part that was clustered,",
        "so a figure that counts only the sample understates the topic it names.",
        "",
        (
            f"Per topic: {REPRESENTATIVE_PER_TOPIC} **representative** documents (closest to the topic's centre), "
            f"{RANDOM_HEADLINES_PER_TOPIC} **random** headlines drawn across the window and the outlets, and the "
            "topic's outlet mix."
        ),
        "A headline marked **newest** means the sample could not judge that topic: its publications carry no",
        "stored vector for this run's text rule. The pipeline never presents a newest-first list as representative.",
        "",
        *_provenance_lines(provenance, rebuilt=rebuilt),
    ]
    status = g3_status_lines(verdict)
    lines.append(f"## {status[0]}")
    lines.append("")
    if verdict is None:
        lines.append(status[1])
    else:
        lines.extend([f"- {status[1]}", "", status[2]])
    lines.append("")
    lines += [
        "Per topic, the verdict is one of *coherent subject*, *template/mixed*, *incoherent*. For the whole",
        "run it is **G3 pass** (the subject-looking majority carries the figures), **G3 conditional** (named",
        "topics excluded, the rest usable) or **G3 fail** (no figure published).",
        "",
        "A topic whose top terms are greetings, thanks or a programme name is the format-cluster failure",
        "`TOPIC-EVAL.md` §3 describes, not a subject — it is *template/mixed* even if its headlines look",
        "plausible.",
        "",
    ]
    lines += _dominance_lines(dominance, {entry.topic_id: entry.label for entry in entries})
    if not entries:
        lines += ["_No topic survived the size floor, so there is nothing to check._", ""]
        return "\n".join(lines)

    for index, entry in enumerate(entries, start=1):
        name = entry.label or NO_LABEL
        sample_size = (
            NO_SAMPLE_SIZE
            if entry.n_fit_sample is None
            else f"{entry.n_fit_sample:,} in the fit sample"
        )
        lines += [
            f"## {index}. {name}",
            "",
            f"- Topic id: {entry.topic_id}",
            f"- Publications: {entry.n_assignments:,} assigned in the window · {sample_size}",
            _outlet_mix_line(entry),
            f"- Top terms: {', '.join(entry.keywords) if entry.keywords else '(none)'}",
            "",
            (
                f"Example headlines (up to {entry.headline_cap}: {REPRESENTATIVE_PER_TOPIC} representative, "
                f"{RANDOM_HEADLINES_PER_TOPIC} random):"
            ),
            "",
        ]
        if entry.headlines:
            lines += [
                f"- [{KIND_LABELS.get(headline.kind, headline.kind)}] "
                f"{headline.published_on.isoformat()} · {headline.source_id} · {headline.title}"
                for headline in entry.headlines
            ]
        else:
            lines.append("- (no headline: the topic's publications carried no stored title)")
        lines.append("")
    return "\n".join(lines)
