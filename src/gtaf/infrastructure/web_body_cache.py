"""Article body cache (SPEC-022 §4.4).

D-034 §6 decided body text is *transient — a git-ignored cache, used for analysis and not redistributed*.
The database keeps the excerpt, the fingerprint and the length; the prose itself lives here, under
``data/web-body/<publication_id>.txt``, and nothing else reads it.

The file is created **exclusively** (``Path.open("x")``) for the same reason the raw caption store is: the
body a fit used is evidence, so a re-ingest or a later re-fetch must never replace it. A changed article page
does not silently change the text a published figure rests on.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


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

    def write_once(self, publication_id: str, text: str) -> bool:
        """Create the body file if and only if it does not exist.

        Args:
            publication_id: Publication identity.
            text: Extracted article body.

        Returns:
            True when the file was created, False when it already existed and was left untouched.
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
        return True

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
