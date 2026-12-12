"""Web topic engine adapter (SPEC-022 §4.3).

The one module behind :class:`gtaf.application.agenda.WebTopicEngine` that imports the ML stack. It
wraps :class:`gtaf.infrastructure.topics_bertopic.BertopicEngine`, so a web fit uses the same
encoder, the same UMAP seed and the same clustering as the broadcast stage.

Two things are decided here rather than in the domain:

* ``chunk_mean`` needs the tokenizer, so the split into windows happens here. The domain renders the
  whole ``title + body`` text (§4.3) and this module cuts it into windows of at most
  ``embedding_window`` tokens, embeds each window and averages the vectors into one per publication.
* ``embedding_window`` is read from the loaded encoder rather than declared, so the run records the
  window it actually used (§4.3 step 1, E18) instead of the one we hoped for.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from gtaf.application.agenda import EmbeddingCache
from gtaf.domain.agenda import (
    MIN_TOPIC_SIZE_WEB,
    EmbeddingKey,
    StoredEmbedding,
    WebTopicAssignment,
    WebTopicSummary,
)
from gtaf.domain.topics import OUTLIER_TOPIC_ID
from gtaf.infrastructure.topics_bertopic import DEFAULT_MODEL, BertopicEngine

DEFAULT_EMBEDDING_WINDOW = 512
"""Fallback window in tokens when the encoder reports none. Written to every run, never assumed."""

CHUNKER_VERSION = 5
"""Version of the text-preparation and windowing rule in :meth:`WebTopicsEngine._mean_embeddings`.

Bump it whenever the split, the averaging **or the text the split runs on** changes: the cached vectors then stop
being valid for the new rule, and a stale cache must not be mistaken for a fit of the current method (SPEC-022 A3).
Version 2 is A4's cleaning — a vector computed from a title still carrying `| Rustavi2` is a vector of a document
this method no longer reads. Version 3 is A5's boilerplate strip — a vector of a text that still carries an
outlet's section label is a vector of the outlet's furniture (SPEC-022 A5, FR-A5.4). Version 4 is §A5.5's date-stamp
removal: the same article now embeds without the byline clock it used to carry. Version 5 adds GPB's numeric stamp
(`10:51, 01.11.2026`, `a5-v3`), so a vector of a body that still began with it describes text this rule no longer
feeds the model.
"""


class CachedChunkEmbedder:
    """Embed texts through the publication cache, so only new vectors cost model time (SPEC-022 A3).

    Two pilot fits were lost at the label call after 46 and 96 minutes of embedding. The vectors are the
    expensive half of a fit and they depend only on (publication, model, strategy, chunker), so this
    class keeps them and embeds only what is missing.
    """

    def __init__(
        self,
        embed: Callable[[Sequence[str]], Any],
        *,
        cache: EmbeddingCache | None,
        model_id: str,
        strategy: str,
        chunker_version: int = CHUNKER_VERSION,
    ) -> None:
        """Wire the embedder to the cache.

        Args:
            embed: Function that turns texts into a ``(n, dims)`` array, in input order.
            cache: Store of already-computed vectors, or None to disable caching.
            model_id: Model id recorded in every key.
            strategy: Text strategy recorded in every key.
            chunker_version: Windowing-rule version recorded in every key.
        """
        self._embed = embed
        self._cache = cache
        self._model_id = model_id
        self._strategy = strategy
        self._chunker_version = chunker_version

    def vectors(self, publication_ids: Sequence[str], texts: Sequence[str]) -> Any:
        """Return one embedding per text, in input order, embedding only the cache misses.

        Args:
            publication_ids: Publication ids, parallel to ``texts``.
            texts: Rendered texts.

        Returns:
            A ``(len(texts), dims)`` array.

        Notes:
            A repeated id inside one batch is embedded once and its vector is used for every position,
            so the row order of the output always matches the input order.
        """
        if self._cache is None:
            return self._embed(texts)

        import numpy as np

        keys = [
            EmbeddingKey(
                publication_id=publication_id,
                model_id=self._model_id,
                strategy=self._strategy,
                chunker_version=self._chunker_version,
            )
            for publication_id in publication_ids
        ]
        cached = self._cache.load_embeddings(keys)
        missing: dict[str, str] = {}
        for key, text in zip(keys, texts, strict=True):
            if key.publication_id not in cached:
                missing.setdefault(key.publication_id, text)

        if missing:
            fresh = self._embed(list(missing.values()))
            rows = [
                StoredEmbedding(
                    key=EmbeddingKey(
                        publication_id=publication_id,
                        model_id=self._model_id,
                        strategy=self._strategy,
                        chunker_version=self._chunker_version,
                    ),
                    vector=tuple(float(value) for value in vector),
                )
                for publication_id, vector in zip(missing, fresh, strict=True)
            ]
            for row in rows:
                cached[row.key.publication_id] = row.vector
            self._cache.store_embeddings(rows)

        if not keys:
            return np.empty((0, 0), dtype="float32")
        return np.vstack([np.asarray(cached[key.publication_id]) for key in keys])


class WebTopicsEngine:
    """Topic engine over web publication texts."""

    def __init__(
        self,
        *,
        model_name: str = DEFAULT_MODEL,
        min_topic_size: int = MIN_TOPIC_SIZE_WEB,
        random_state: int = 42,
        strategy: str = "title_lead",
        cache: EmbeddingCache | None = None,
    ) -> None:
        """Initialise the engine.

        Args:
            model_name: Sentence-transformers model id.
            min_topic_size: Smallest cluster the clusterer will form.
            random_state: Seed for UMAP so two runs on one corpus agree.
            strategy: The §4.3 text strategy; only ``chunk_mean`` changes this module's behaviour.
            cache: Publication-level vector cache (SPEC-022 A3); None means embed every time.
        """
        self.strategy = strategy
        self._cache = cache
        self._engine = BertopicEngine(
            model_name, min_topic_size=min_topic_size, random_state=random_state
        )
        self._encoder: Any | None = None
        self._window: int | None = None
        self._vectors: dict[str, Any] = {}

    @property
    def method_version(self) -> str:
        """Version string recorded on every assignment (D-009).

        The strategy is part of the version: two strategies produce different topic ids, so a result
        fitted with one must never be read as if the other produced it.
        """
        return f"{self._engine.method_version}+{self.strategy}"

    @property
    def embedding_window(self) -> int:
        """Return the encoder's input window in tokens (§4.3 step 1)."""
        if self._window is None:
            self._window = self._read_window()
        return self._window

    def _read_window(self) -> int:
        """Read the maximum token span from the encoder, falling back to the documented default."""
        try:
            maximum = int(self._encoder_model().max_seq_length)
        except Exception:  # noqa: BLE001 - an unloadable encoder means "no reported window", and the fallback is recorded on the run
            return DEFAULT_EMBEDDING_WINDOW
        return maximum if maximum > 0 else DEFAULT_EMBEDDING_WINDOW

    def _encoder_model(self) -> Any:
        """Load (once) the sentence-transformers model, shared by tokenising and encoding."""
        if self._encoder is None:
            from sentence_transformers import SentenceTransformer

            self._encoder = SentenceTransformer(self._engine.model_name)
        return self._encoder

    def _mean_embeddings(self, publication_ids: Sequence[str], texts: Sequence[str]) -> Any:
        """Embed each text in token windows and average the window vectors (§4.3 strategy 2, A3).

        Args:
            publication_ids: Publication ids, parallel to ``texts``; the cache key.
            texts: Publication texts.

        Returns:
            One vector per text, in input order.

        Notes:
            The window is the encoder's own ``max_seq_length``; a text shorter than it stays a single
            window, so ``chunk_mean`` degrades to plain embedding exactly where plain embedding is
            already lossless.

            Every vector is stored under (publication, model, strategy, ``CHUNKER_VERSION``), so a
            re-run of the same corpus reads them back instead of spending the same hours again.
        """
        cached = CachedChunkEmbedder(
            self._embed_texts,
            cache=self._cache,
            model_id=self._engine.model_name,
            strategy=self.strategy,
        )
        vectors = cached.vectors(publication_ids, texts)
        # Kept for :meth:`representatives`: the G3 sample asks which documents are closest to their cluster's
        # centre, and no later consumer can answer that without the vectors (SPEC-022 A4, FR-A4.6).
        for publication_id, vector in zip(publication_ids, vectors, strict=True):
            self._vectors.setdefault(publication_id, vector)
        return vectors

    def representatives(
        self, assignments: Sequence[WebTopicAssignment], *, per_topic: int = 2
    ) -> dict[int, tuple[str, ...]]:
        """Return each topic's most typical documents, most typical first (SPEC-022 A4, FR-A4.6).

        Args:
            assignments: The fit's assignments over the window; outliers are skipped.
            per_topic: How many documents to return per topic.

        Returns:
            ``topic_id -> publication ids``, ordered by descending cosine similarity to the topic's centroid.

        Notes:
            The centroid is the mean of the topic's unit vectors and the similarity is measured against it, so the
            answer is the documents that sit where the cluster actually is rather than the ones published most
            recently. Ties break on the publication id, so two runs of one corpus agree (FR-11).

            A document whose vector this engine never computed — the plain ``title_lead`` path embeds elsewhere —
            cannot be judged and is left out; the caller then samples randomly and says so (FR-A4.7).
        """
        import numpy as np

        members: dict[int, list[str]] = {}
        for assignment in assignments:
            if assignment.topic_id == OUTLIER_TOPIC_ID:
                continue
            if assignment.publication_id not in self._vectors:
                continue
            members.setdefault(assignment.topic_id, []).append(assignment.publication_id)

        chosen: dict[int, tuple[str, ...]] = {}
        for topic_id, publication_ids in members.items():
            matrix = np.vstack(
                [np.asarray(self._vectors[pid], dtype="float64") for pid in publication_ids]
            )
            norms = np.linalg.norm(matrix, axis=1)
            norms[norms == 0] = 1.0
            unit = matrix / norms[:, None]
            centroid = unit.mean(axis=0)
            centroid_norm = float(np.linalg.norm(centroid)) or 1.0
            similarity = unit @ (centroid / centroid_norm)
            order = sorted(
                range(len(publication_ids)),
                key=lambda index: (-float(similarity[index]), publication_ids[index]),
            )
            chosen[topic_id] = tuple(publication_ids[index] for index in order[:per_topic])
        return chosen

    def _embed_texts(self, texts: Sequence[str]) -> Any:
        """Embed texts in token windows and average the window vectors (the uncached path)."""
        import numpy as np

        encoder = self._encoder_model()
        window = self.embedding_window - 2  # room for the special tokens the encoder adds back
        vectors = []
        for text in texts:
            ids = encoder.tokenizer(text, truncation=False, add_special_tokens=False)["input_ids"]
            if not ids:
                vectors.append(np.zeros(self._dimension(), dtype="float32"))
                continue
            chunks = [
                encoder.tokenizer.decode(ids[start : start + window])
                for start in range(0, len(ids), window)
            ]
            vectors.append(encoder.encode(chunks, convert_to_numpy=True).mean(axis=0))
        return np.vstack(vectors)

    def _dimension(self) -> int:
        """Return the encoder's embedding dimension without encoding a document."""
        return int(self._encoder_model().get_sentence_embedding_dimension())

    def fit(
        self, document_ids: Sequence[str], texts: Sequence[str]
    ) -> tuple[tuple[WebTopicAssignment, ...], tuple[WebTopicSummary, ...]]:
        """Cluster publication texts into topics.

        Args:
            document_ids: Publication ids, parallel to ``texts``.
            texts: Publication texts, already rendered for the active strategy.

        Returns:
            One assignment per input (outliers as ``-1``) and one summary per topic, outlier bucket
            excluded because it is not a topic.
        """
        if self.strategy == "chunk_mean":
            summaries, assignments = self._engine.fit_with_embeddings(
                document_ids, texts, self._mean_embeddings(document_ids, texts)
            )
        else:
            assignments, summaries = self._engine.fit(document_ids, texts)
        return (
            tuple(
                WebTopicAssignment(
                    publication_id=assignment.segment_id,
                    topic_id=assignment.topic_id,
                    probability=assignment.probability,
                )
                for assignment in assignments
            ),
            tuple(
                WebTopicSummary(
                    topic_id=summary.topic_id,
                    keywords=tuple(summary.keywords),
                    n_fit_sample=summary.n_segments,
                )
                for summary in summaries
                if summary.topic_id != OUTLIER_TOPIC_ID
            ),
        )

    def assign(
        self, document_ids: Sequence[str], texts: Sequence[str]
    ) -> tuple[WebTopicAssignment, ...]:
        """Assign documents against the model the last :meth:`fit` produced.

        Args:
            document_ids: Publication ids, parallel to ``texts``.
            texts: Publication texts, rendered with the same strategy as the fit.

        Returns:
            One assignment per input.
        """
        if self.strategy == "chunk_mean":
            topics = self._engine.assign_with_embeddings(
                texts, self._mean_embeddings(document_ids, texts)
            )
        else:
            topics = self._engine.assign(texts)
        return tuple(
            WebTopicAssignment(publication_id=document_id, topic_id=topic_id)
            for document_id, topic_id in zip(document_ids, topics, strict=True)
        )
