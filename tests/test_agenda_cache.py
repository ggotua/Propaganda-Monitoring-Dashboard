"""The publication-level embedding cache (SPEC-022 amendment A3, approved by George 2026-12-11).

Two pilot fits died at the label call after 46 and 96 minutes of embedding work, and nothing they had
computed was reusable. The cache makes the expensive half of a fit survive a failed second half: the
vectors are keyed by publication, model, strategy and chunker version, so a re-run embeds only what is
new or was written by different code.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from gtaf.domain.agenda import EmbeddingKey, StoredEmbedding
from gtaf.infrastructure.web_topics import CHUNKER_VERSION, CachedChunkEmbedder


class FakeCache:
    """Stand-in for the embedding store, recording every load and store."""

    def __init__(self, stored: dict[str, tuple[float, ...]] | None = None) -> None:
        """Start with an optional set of already-cached vectors."""
        self._stored = dict(stored or {})
        self.loaded: list[tuple[EmbeddingKey, ...]] = []
        self.saved: list[StoredEmbedding] = []

    def load_embeddings(self, keys: Sequence[EmbeddingKey]) -> dict[str, tuple[float, ...]]:
        """Return the vectors already stored for these keys."""
        self.loaded.append(tuple(keys))
        return {
            key.publication_id: self._stored[key.publication_id]
            for key in keys
            if key.publication_id in self._stored
        }

    def store_embeddings(self, rows: Sequence[StoredEmbedding]) -> int:
        """Record newly embedded vectors."""
        self.saved.extend(rows)
        for row in rows:
            self._stored[row.key.publication_id] = row.vector
        return len(rows)


class FakeEmbedder:
    """Embedding function whose vector reveals which text it was given."""

    def __init__(self) -> None:
        """Start with no calls recorded."""
        self.calls: list[list[str]] = []

    def __call__(self, texts: Sequence[str]) -> Any:
        """Return one vector per text, derived from the text's length."""
        self.calls.append(list(texts))
        return np.array([[float(len(text)), 1.0] for text in texts], dtype="float32")


def embedder(cache: FakeCache | None, embed: FakeEmbedder) -> CachedChunkEmbedder:
    """Return the wrapper under test, as the engine wires it."""
    return CachedChunkEmbedder(
        embed,
        cache=cache,
        model_id="fake-model",
        strategy="chunk_mean",
        chunker_version=CHUNKER_VERSION,
    )


def test_the_default_key_names_the_current_chunker_version() -> None:
    """FR-A4.2/FR-A5.4/§A5.5: the text moved twice under A5, so the key must not claim compatibility."""
    cache = FakeCache()
    wrapper = embedder(cache, FakeEmbedder())
    wrapper.vectors(["p1"], ["text"])
    (keys,) = cache.loaded
    assert keys[0].chunker_version == CHUNKER_VERSION == 5


def test_a_vector_cached_under_the_old_chunker_version_is_not_returned() -> None:
    """FR-A5.4: a vector of a text that still carried GPB's section label describes another document."""

    class VersionAwareCache(FakeCache):
        """Cache that, like the real table, only answers for the key it was asked about."""

        def __init__(self, stored: dict[str, tuple[float, ...]], version: int) -> None:
            """Store the vectors and the version they were written under."""
            super().__init__(stored)
            self._version = version

        def load_embeddings(self, keys: Sequence[EmbeddingKey]) -> dict[str, tuple[float, ...]]:
            """Return a vector only when its key's chunker version matches."""
            self.loaded.append(tuple(keys))
            return {
                key.publication_id: self._stored[key.publication_id]
                for key in keys
                if key.publication_id in self._stored and key.chunker_version == self._version
            }

    stale = VersionAwareCache({"p1": (1.0, 0.0)}, version=2)
    wrapper = CachedChunkEmbedder(
        FakeEmbedder(),
        cache=stale,
        model_id="m",
        strategy="chunk_mean",
        chunker_version=CHUNKER_VERSION,
    )
    vector = wrapper.vectors(["p1"], ["text"])
    assert np.allclose(vector, np.array([[4.0, 1.0]])), "the stale vector is not reused"
    assert [row.key.chunker_version for row in stale.saved] == [5], (
        "the new vector is stored under 4"
    )


def test_a_first_fit_embeds_everything_and_stores_what_it_embedded() -> None:
    """A cold cache costs the same work as no cache, and it leaves the vectors behind."""
    cache = FakeCache()
    embed = FakeEmbedder()
    vectors = embedder(cache, embed).vectors(["p1", "p2"], ["aaa", "bbbbb"])

    assert [call for call in embed.calls] == [["aaa", "bbbbb"]], "one batch, in input order"
    assert vectors.shape == (2, 2)
    assert [row.key.publication_id for row in cache.saved] == ["p1", "p2"]
    assert cache.saved[0].key.model_id == "fake-model"
    assert cache.saved[0].key.strategy == "chunk_mean"
    assert cache.saved[0].key.chunker_version == CHUNKER_VERSION == 5
    assert cache.saved[0].vector == (3.0, 1.0), "the length-coded vector, as the embedder built it"


def test_a_warm_cache_embeds_nothing() -> None:
    """A re-run over the same corpus must not spend hours repeating the same vectors."""
    cache = FakeCache({"p1": (3.0, 1.0), "p2": (5.0, 1.0)})
    embed = FakeEmbedder()
    vectors = embedder(cache, embed).vectors(["p1", "p2"], ["aaa", "bbbbb"])

    assert embed.calls == [], "nothing was embedded"
    assert cache.saved == [], "nothing new to store"
    assert vectors.tolist() == [[3.0, 1.0], [5.0, 1.0]]


def test_only_the_new_publications_are_embedded_and_the_order_is_kept() -> None:
    """A new day's publications are the only work a warm cache buys, and rows stay in input order."""
    cache = FakeCache({"p1": (3.0, 1.0)})
    embed = FakeEmbedder()
    vectors = embedder(cache, embed).vectors(["p1", "p2", "p3"], ["aaa", "bbbbb", "c"])

    assert embed.calls == [["bbbbb", "c"]], "only the two misses, in input order"
    assert vectors.tolist() == [[3.0, 1.0], [5.0, 1.0], [1.0, 1.0]]
    assert [row.key.publication_id for row in cache.saved] == ["p2", "p3"]


def test_a_repeated_id_is_embedded_once() -> None:
    """The same publication twice in one batch must cost one vector, not two."""
    cache = FakeCache()
    embed = FakeEmbedder()
    vectors = embedder(cache, embed).vectors(["p1", "p1"], ["aaa", "aaa"])

    assert embed.calls == [["aaa"]], "deduplicated"
    assert [row.key.publication_id for row in cache.saved] == ["p1"]
    assert vectors.tolist() == [[3.0, 1.0], [3.0, 1.0]]


def test_no_cache_means_the_plain_embedding_path() -> None:
    """Without a cache the wrapper is a pass-through, so the uncached path cannot drift."""
    embed = FakeEmbedder()
    vectors = embedder(None, embed).vectors(["p1", "p2"], ["aaa", "bbbbb"])

    assert embed.calls == [["aaa", "bbbbb"]]
    assert vectors.tolist() == [[3.0, 1.0], [5.0, 1.0]]
