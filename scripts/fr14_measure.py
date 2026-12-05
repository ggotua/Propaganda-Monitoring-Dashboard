"""SPEC-023 FR-14: measure the extractor change on a pinned sample, before and after.

Usage (from the repository root):

    python scripts/fr14_measure.py --fetch --before-commit c14826e
    python scripts/fr14_measure.py                      # re-measure the saved HTML, no network

The script fetches the first 25 **uncached** publications per source once, saves the HTML under
``data/fr14-sample/`` (git-ignored), and then measures that same saved HTML twice: with the extractor as it
stood at ``--before-commit``, loaded from git, and with the extractor in the working tree. The "before" column
is therefore the code that actually produced the 333 cached bodies, not a re-typed copy of it (FR-14.4).

It writes nothing to the database, the cache or a report; it prints the table and the ids it used, which is
what ``docs/WEB-BODY-EXTRACT.md`` records.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from gtaf.application.body_eval import SAMPLE_SIZE, comparison_table, measure_all, pick_sample
from gtaf.domain.web import extract_body
from gtaf.infrastructure.db import connect
from gtaf.infrastructure.repository import DuckDBRepository
from gtaf.infrastructure.web_body_cache import WebBodyCache
from gtaf.infrastructure.web_fetch import BrowserFetcher

SAMPLE_ROOT = Path("data/fr14-sample")
CACHE_ROOT = Path("data/web-body")


def load_extractor(commit: str, destination: Path) -> object:
    """Load ``src/gtaf/domain/web.py`` as it stood at ``commit``.

    Args:
        commit: Git revision to read.
        destination: Where to write the extracted module source.

    Returns:
        The module object, whose ``extract_body`` is the pre-change extractor.

    Raises:
        RuntimeError: When git cannot produce the file, or the module cannot be loaded.

    Notes:
        The module is imported from its own source rather than copied into a fixture: the point of the
        "before" column is that it is the code that ran, and a copy could quietly be edited.
    """
    source = subprocess.run(
        ["git", "show", f"{commit}:src/gtaf/domain/web.py"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if source.returncode != 0:
        raise RuntimeError(f"git show failed for {commit}: {source.stderr.strip()}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(source.stdout, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("gtaf_web_before_change", destination)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load the pre-change module")
    module = importlib.util.module_from_spec(spec)
    # Registered before execution: a module using `from __future__ import annotations` with dataclasses
    # resolves its own annotations through `sys.modules`, and an unregistered module fails there.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def sample_for_source(
    rows: tuple[tuple[str, str, object], ...], cache: WebBodyCache
) -> list[tuple[str, str]]:
    """Return the first uncached publications for one source, in list order (FR-14.1)."""
    uncached = [
        (publication, url) for publication, url, _day in rows if cache.read(publication) is None
    ]
    return list(pick_sample(uncached))


def fetch_sample(
    samples: dict[str, list[tuple[str, str]]], *, delay: float
) -> dict[str, dict[str, str]]:
    """Fetch every sampled page once and save it, so both measurements read identical HTML (FR-14.2)."""
    fetcher = BrowserFetcher(delay_s=delay)
    saved: dict[str, dict[str, str]] = {}
    for source_id, entries in samples.items():
        directory = SAMPLE_ROOT / source_id
        directory.mkdir(parents=True, exist_ok=True)
        pages: dict[str, str] = {}
        for publication, url in entries:
            target = directory / f"{publication}.html"
            if target.is_file():
                pages[publication] = target.read_text(encoding="utf-8")
                continue
            if not fetcher.allowed(url):
                print(f"  {source_id}: robots.txt disallows {url} — not sampled", file=sys.stderr)
                continue
            try:
                page = fetcher.get(url)
            except Exception as error:  # noqa: BLE001 - a probe reports, it does not crash
                print(f"  {source_id}: {url} failed ({error})", file=sys.stderr)
                continue
            target.write_text(page, encoding="utf-8")
            pages[publication] = page
            print(f"  {source_id}: {publication} {len(page)} B")
        saved[source_id] = pages
    return saved


def load_saved() -> dict[str, dict[str, str]]:
    """Return the saved sample, per source, without touching the network."""
    saved: dict[str, dict[str, str]] = {}
    if not SAMPLE_ROOT.is_dir():
        return saved
    for directory in sorted(path for path in SAMPLE_ROOT.iterdir() if path.is_dir()):
        saved[directory.name] = {
            path.stem: path.read_text(encoding="utf-8") for path in sorted(directory.glob("*.html"))
        }
    return saved


def main() -> int:
    """Fetch (optionally) and measure the pinned sample; print the table and the ids used."""
    parser = argparse.ArgumentParser(description="FR-14 extractor measurement (SPEC-023)")
    parser.add_argument("--fetch", action="store_true", help="fetch and save the sample first")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between requests")
    parser.add_argument("--sample-size", type=int, default=SAMPLE_SIZE)
    parser.add_argument(
        "--before-commit",
        default="c14826e",
        help="git revision whose extractor is the 'before' column (the pre-change commit)",
    )
    parser.add_argument("--db", type=Path, default=Path("data/gtaf.duckdb"))
    arguments = parser.parse_args()

    cache = WebBodyCache(CACHE_ROOT)
    samples: dict[str, list[tuple[str, str]]] = {}
    if arguments.fetch:
        conn = connect(arguments.db, read_only=True)
        try:
            repository = DuckDBRepository(conn)
            for source in repository.list_web_sources():
                entries = sample_for_source(
                    repository.list_publication_urls(source_id=source.source_id), cache
                )
                if entries:
                    samples[source.source_id] = entries[: arguments.sample_size]
        finally:
            conn.close()
        print("sample (first uncached publications, in list_publication_urls order):")
        for source_id, entries in samples.items():
            print(f"  {source_id}: {len(entries)}")
        saved = fetch_sample(samples, delay=arguments.delay)
    else:
        saved = load_saved()
        samples = {source_id: list(pages.items()) for source_id, pages in saved.items()}

    saved = {source_id: pages for source_id, pages in saved.items() if pages}
    if not saved:
        print("no sample saved: run with --fetch first", file=sys.stderr)
        return 1

    before_module = load_extractor(arguments.before_commit, Path(".tmp/extractor_before_change.py"))
    before = measure_all(saved, before_module.extract_body)  # type: ignore[attr-defined]
    after = measure_all(saved, extract_body)

    print()
    print(
        comparison_table(
            before,
            after,
            before_version=f"at {arguments.before_commit}",
            after_version="working tree",
        )
    )
    print()
    print("ids measured:")
    for source_id, pages in saved.items():
        print(f"  {source_id}: " + ", ".join(pages))

    results = Path(".tmp/fr14-results.json")
    results.write_text(
        json.dumps(
            {
                "before_commit": arguments.before_commit,
                "before": {key: value.rate_text for key, value in before.items()},
                "after": {key: value.rate_text for key, value in after.items()},
                "pages": {key: value.pages for key, value in after.items()},
                "quartiles": {key: list(value.quartiles()) for key, value in after.items()},
                "ids": {key: list(pages) for key, pages in saved.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nwrote {results}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
