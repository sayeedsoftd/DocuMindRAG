"""Cross-encoder reranking module with lazy model loading and transparent fallback."""

import logging
import re
import threading
from typing import Callable, Sequence

from app.services.rag.retriever import RetrievedChunk

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-z0-9]+")
_DEFAULT_CROSS_ENCODER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


class CrossEncoderReranker:
    """Reranks retrieved chunks using a CrossEncoder (or honest lexical-overlap fallback)."""

    def __init__(
        self,
        model_name: str = _DEFAULT_CROSS_ENCODER_MODEL,
        scorer_fn: Callable[[str, list[str]], list[float]] | None = None,
        allow_model_download: bool = False,
    ) -> None:
        self.model_name = model_name
        self._scorer_fn = scorer_fn
        self.allow_model_download = allow_model_download
        self._model = None
        self._load_failed = False
        self._lock = threading.RLock()

    def _try_load_model(self):
        if self._model is not None or self._load_failed or not self.allow_model_download:
            return self._model
        with self._lock:
            if self._model is not None or self._load_failed:
                return self._model
            try:
                from sentence_transformers import CrossEncoder

                logger.info("Loading CrossEncoder reranker '%s'...", self.model_name)
                self._model = CrossEncoder(self.model_name)
                return self._model
            except Exception as exc:
                self._load_failed = True
                logger.warning("CrossEncoder unavailable, using lexical fallback: %s", exc)
                return None

    @staticmethod
    def _lexical_fallback_scores(query: str, texts: list[str]) -> list[float]:
        """Compute deterministic query-term coverage + exact-phrase boost in [0, 1]."""
        q_lower = query.lower().strip()
        q_tokens = set(_WORD_RE.findall(q_lower))
        if not q_tokens:
            return [0.0 for _ in texts]

        scores: list[float] = []
        for text in texts:
            t_lower = text.lower()
            t_tokens = set(_WORD_RE.findall(t_lower))
            overlap = len(q_tokens & t_tokens) / len(q_tokens)
            phrase_boost = 0.25 if (len(q_lower) >= 4 and q_lower in t_lower) else 0.0
            scores.append(min(1.0, overlap + phrase_boost))
        return scores

    def rerank(
        self,
        query: str,
        chunks: Sequence[RetrievedChunk],
        *,
        top_k: int | None = None,
    ) -> tuple[list[RetrievedChunk], str]:
        """Rerank candidates descending and return (reranked_chunks, method_used)."""
        if not chunks:
            return [], "none"

        texts = [c.chunk_text for c in chunks]
        method = "lexical_fallback"

        if self._scorer_fn is not None:
            raw_scores = [float(s) for s in self._scorer_fn(query, texts)]
            method = "cross_encoder"
        else:
            model = self._try_load_model()
            if model is not None:
                pairs = [[query, t] for t in texts]
                raw_scores = [float(s) for s in model.predict(pairs)]
                method = "cross_encoder"
            else:
                raw_scores = self._lexical_fallback_scores(query, texts)

        # Normalize cross-encoder logits softly while preserving ordering
        combined: list[tuple[float, RetrievedChunk]] = []
        for chunk, r_score in zip(chunks, raw_scores):
            if method == "cross_encoder":
                # Keep original similarity blended with rerank metadata
                sort_score = r_score
            else:
                # Blend lexical rerank signal with base retrieval similarity
                sort_score = (0.55 * chunk.score) + (0.45 * r_score)

            updated_meta = {
                **(chunk.metadata if isinstance(chunk.metadata, dict) else {}),
                "base_score": round(float(chunk.score), 4),
                "rerank_score": round(float(r_score), 4),
                "rerank_method": method,
            }
            combined.append(
                (
                    sort_score,
                    RetrievedChunk(
                        score=chunk.score,
                        vector_id=chunk.vector_id,
                        user_id=chunk.user_id,
                        document_id=chunk.document_id,
                        document_name=chunk.document_name,
                        chunk_id=chunk.chunk_id,
                        chunk_index=chunk.chunk_index,
                        page_number=chunk.page_number,
                        page_start=chunk.page_start,
                        page_end=chunk.page_end,
                        chunk_text=chunk.chunk_text,
                        embedding_model=chunk.embedding_model,
                        metadata=updated_meta,
                    ),
                )
            )

        combined.sort(key=lambda pair: pair[0], reverse=True)
        ranked = [pair[1] for pair in combined]
        if top_k is not None:
            ranked = ranked[: max(1, int(top_k))]
        return ranked, method


_default_reranker: CrossEncoderReranker | None = None


def get_reranker() -> CrossEncoderReranker:
    global _default_reranker
    if _default_reranker is None:
        _default_reranker = CrossEncoderReranker(allow_model_download=False)
    return _default_reranker
