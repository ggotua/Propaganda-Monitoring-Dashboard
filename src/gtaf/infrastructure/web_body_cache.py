"""Article body cache (SPEC-022 §4.4, single-versioned by SPEC-023 FR-13).

D-034 §6 decided body text is *transient — a git-ignored cache, used for analysis and not redistributed*.
The database keeps the excerpt, the fingerprint and the length; the prose itself lives here, under
``data/web-body/<publication_id>.txt``, and nothing else reads it.

The file is created **exclusively** (``Path.open("x")``) for the same reason the raw caption store is: the
body a fit used is evidence, so a re-ingest or a later re-fetch must never replace it. A changed article page
does not silently change the text a published figure rests on.

SPEC-023 FR-13 adds one thing beside the body: ``<publication_id>.ver``, the extractor version that produced
the text. It exists because the teaser rule of FR-7 changed what every outlet's body looks like, and a cache
of half-old, half-new text cannot be described by either rule. A body with no sidecar is version ``unknown``
— the state of the 333 bodies cached on 2026-12-05, before the change — and is treated as stale, so
:meth:`WebBodyCache.replace` is the single, explicit path that may overwrite it.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from gtaf.domain.web import EXTRACTOR_VERSION

# Version reported for a cached body whose sidecar is absent: written before versions existed (FR-13.1).
UNKNOWN_VERSION = "unknown"
VERSION_SUFFIX = ".ver"


class WebBodyCache:
    """Directory-backed cache of article bodies, keyed by publication id."""

    def __init__(self, root: Path) -> None:
        """Initialise the cache.

        Args:
            root: Directory for body files, normally ``data/web-body``.
        """
        self._root = root

    @property
    def root(self) -> Path:
        """Return the cache directory."""
        return self._root

    def path_for(self, publication_id: str) -> Path:
        """Return the file path for one publication.

        Args:
            publication_id: Publication identity.

        Returns:
            ``<root>/<publication_id>.txt``, whether or not the file exists.
        """
        return self._root / f"{publication_id}.txt"

    def read(self, publication_id: str) -> str | None:
        """Return a cached body.

        Args:
            publication_id: Publication identity.

        Returns:
            The body text, or None when this publication was never cached.

        Notes:
            An empty file reads as an empty string, not as a miss: the cache records *what was retrieved*,
            and a page that yielded no prose is a fact the coverage figure must see (§4.4).
        """
        path = self.path_for(publication_id)
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8")

    def write_once(
        self, publication_id: str, text: str, *, version: int | str = EXTRACTOR_VERSION
    ) -> bool:
        """Create the body file if and only if it does not exist.

        Args:
            publication_id: Publication identity.
            text: Extracted article body.
            version: Extractor version that produced ``text`` (FR-13.1).

        Returns:
            True when the file was created, False when it already existed and was left untouched.

        Notes:
            The body is written first and the version beside it second, so an interrupted write leaves a body
            whose version is ``unknown`` — which is read as stale and re-fetched, rather than as current text
            that a newer extractor may not have produced.
        """
        if not text:
            # Never write an empty file: an empty body would be indistinguishable from a deliberate one, and
            # the backfill could no longer tell "not recovered" from "recovered and empty" (§4.4).
            return False
        path = self.path_for(publication_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8", newline="") as handle:
                handle.write(text)
        except FileExistsError:
            return False
        self._write_version(publication_id, version)
        return True

    def replace(
        self, publication_id: str, text: str, *, version: int | str = EXTRACTOR_VERSION
    ) -> bool:
        """Replace an existing body, and record the version that produced the new text (FR-13.2).

        Args:
            publication_id: Publication identity.
            text: Freshly extracted article body.
            version: Extractor version that produced ``text``.

        Returns:
            True when the body was replaced, False when ``text`` was empty and nothing was written.

        Notes:
            This is the **only** method allowed to overwrite a body file, and the caller is responsible for the
            one rule that justifies it: the publication must have no ``publication_topics`` row (FR-13.3). The
            write goes through a temporary file in the same directory so a half-written body cannot be read as
            an extractor's output.
        """
        if not text:
            return False
        path = self.path_for(publication_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".txt.tmp")
        temporary.write_text(text, encoding="utf-8", newline="")
        temporary.replace(path)
        self._write_version(publication_id, version)
        return True

    def version_path_for(self, publication_id: str) -> Path:
        """Return the sidecar path holding a body's extractor version.

        Args:
            publication_id: Publication identity.

        Returns:
            ``<root>/<publication_id>.ver``, whether or not the file exists.
        """
        return self._root / f"{publication_id}{VERSION_SUFFIX}"

    def read_version(self, publication_id: str) -> str:
        """Return the extractor version recorded for a cached body.

        Args:
            publication_id: Publication identity.

        Returns:
            The version as written, or :data:`UNKNOWN_VERSION` when the body has no sidecar.

        Notes:
            ``unknown`` is not a guess about which rules produced the text: it is the recorded fact that the
            cache predates versioning, and every such body is treated as stale (FR-13.1).
        """
        path = self.version_path_for(publication_id)
        if not path.is_file():
            return UNKNOWN_VERSION
        return path.read_text(encoding="utf-8").strip() or UNKNOWN_VERSION

    def is_current(self, publication_id: str, *, version: int | str = EXTRACTOR_VERSION) -> bool:
        """Return True when a cached body was produced by the current extractor.

        Args:
            publication_id: Publication identity.
            version: Version to compare against.

        Returns:
            True only for a body whose sidecar names ``version``.
        """
        return self.read_version(publication_id) == str(version)

    def versions(self) -> dict[str, int]:
        """Return how many cached bodies carry each extractor version.

        Returns:
            Mapping of version (or ``unknown``) to body count, in descending count order.

        Notes:
            The full body pass reports this distribution before it writes anything (FR-13.4): a pass over a
            mixed cache would produce a corpus half-read by one set of rules and half by another.
        """
        counts: dict[str, int] = {}
        if not self._root.is_dir():
            return counts
        for path in self._root.glob("*.txt"):
            version = self.read_version(path.stem)
            counts[version] = counts.get(version, 0) + 1
        return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))

    def _write_version(self, publication_id: str, version: int | str) -> None:
        """Write a body's version sidecar.

        Args:
            publication_id: Publication identity.
            version: Extractor version.
        """
        self.version_path_for(publication_id).write_text(f"{version}\n", encoding="utf-8")

    def missing(self, publication_ids: Iterable[str]) -> tuple[str, ...]:
        """Return the ids with no cached body, in the order given.

        Args:
            publication_ids: Identities to check.

        Returns:
            The subset with no file, so the agenda asks the cache once rather than once per publication.
        """
        return tuple(
            identifier for identifier in publication_ids if not self.path_for(identifier).is_file()
        )
