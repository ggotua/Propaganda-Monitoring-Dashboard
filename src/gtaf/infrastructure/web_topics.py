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

from collections.abc import Sequence
from typing import Any

from gtaf.domain.agenda import WebTopicAssignment, WebTopicSummary
from gtaf.domain.topics import OUTLIER_TOPIC_ID
from gtaf.infrastructure.topics_bertopic import DEFAULT_MODEL, BertopicEngine

DEFAULT_EMBEDDING_WINDOW = 512
"""Fallback window in tokens when the encoder reports none. Written to every run, never assumed."""

MIN_TOPIC_SIZE_WEB = 25
"""Smallest cluster worth calling a topic (§4.2); a smaller one is noise at this corpus size."""


class WebTopicsEngine:
    """Topic engine over web publication texts."""

    def __init__(
        self,
        *,
        model_name: str = DEFAULT_MODEL,
        min_topic_size: int = MIN_TOPIC_SIZE_WEB,
        random_state: int = 42,
        strategy: str = "title_lead",
    ) -> None:
        """Initialise the engine.

        Args:
            model_name: Sentence-transformers model id.
            min_topic_size: Smallest cluster the clusterer will form.
            random_state: Seed for UMAP so two runs on one corpus agree.
            strategy: The §4.3 text strategy; only ``chunk_mean`` changes this module's behaviour.
        """
        self.strategy = strategy
        self._engine = BertopicEngine(
            model_name, min_topic_size=min_topic_size, random_state=random_state
        )
        self._encoder: Any | None = None
        self._window: int | None = None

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

    def _mean_embeddings(self, texts: Sequence[str]) -> Any:
        """Embed each text in token windows and average the window vectors (§4.3 strategy 2).

        Args:
            texts: Publication texts.

        Returns:
            One vector per text, in input order.

        Notes:
            The window is the encoder's own ``max_seq_length``; a text shorter than it stays a single
            window, so ``chunk_mean`` degrades to plain embedding exactly where plain embedding is
            already lossless.
        """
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
                document_ids, texts, self._mean_embeddings(texts)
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
                    n_publications=summary.n_segments,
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
            topics = self._engine.assign_with_embeddings(texts, self._mean_embeddings(texts))
        else:
            topics = self._engine.assign(texts)
        return tuple(
            WebTopicAssignment(publication_id=document_id, topic_id=topic_id)
            for document_id, topic_id in zip(document_ids, topics, strict=True)
        )
