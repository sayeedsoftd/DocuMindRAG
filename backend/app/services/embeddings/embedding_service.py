"""Sentence Transformers embedding service with lazy thread-safe model loading."""

import logging
import threading
from typing import Callable, Sequence

import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingServiceError(Exception):
    """Raised when embedding model loading or vector encoding fails."""


class EmbeddingService:
    """Wrapper around SentenceTransformer producing L2-normalized float32 embeddings."""

    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
        batch_size: int = 32,
        encoder_fn: Callable[[list[str]], np.ndarray] | None = None,
    ) -> None:
        self.model_name = model_name or settings.embedding_model
        self.device = device
        self.batch_size = max(1, int(batch_size))
        self._encoder_fn = encoder_fn
        self._model = None
        self._dimension: int | None = None
        self._lock = threading.RLock()

    @property
    def is_loaded(self) -> bool:
        return self._encoder_fn is not None or self._model is not None

    @property
    def dimension(self) -> int:
        if self._dimension is not None:
            return self._dimension
        if self._encoder_fn is not None:
            probe = self.embed_query("dimension probe")
            return int(probe.shape[1])
        model = self._ensure_model_loaded()
        get_dim = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
        dim = get_dim()
        if not dim or dim <= 0:
            raise EmbeddingServiceError(
                f"Could not determine embedding dimension for model '{self.model_name}'."
            )
        self._dimension = int(dim)
        return self._dimension

    def _ensure_model_loaded(self):
        if self._model is not None:
            return self._model

        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import SentenceTransformer

                logger.info("Loading SentenceTransformer model '%s'...", self.model_name)
                kwargs = {"device": self.device} if self.device else {}
                model = SentenceTransformer(self.model_name, **kwargs)
                self._model = model
                get_dim = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
                dim = get_dim()
                if dim:
                    self._dimension = int(dim)
                logger.info(
                    "Loaded embedding model '%s' (dim=%s).",
                    self.model_name,
                    self._dimension,
                )
                return self._model
            except Exception as exc:
                logger.exception("Failed to load embedding model '%s'", self.model_name)
                raise EmbeddingServiceError(
                    f"Failed to load embedding model '{self.model_name}': {exc}"
                ) from exc

    @staticmethod
    def normalize_vectors(vectors: np.ndarray) -> np.ndarray:
        """L2-normalize a 2D float32 array safely (leaves zero vectors unchanged)."""
        arr = np.asarray(vectors, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        if arr.ndim != 2 or arr.shape[1] == 0:
            raise EmbeddingServiceError(f"Expected 2D embedding matrix, got shape {arr.shape}.")
        if not np.isfinite(arr).all():
            raise EmbeddingServiceError("Embeddings contain NaN or infinite values.")

        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        safe_norms = np.where(norms > 1e-12, norms, 1.0)
        return np.ascontiguousarray(arr / safe_norms, dtype=np.float32)

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        batch_size: int | None = None,
        normalize: bool = True,
    ) -> np.ndarray:
        """Generate float32 embeddings for a batch of document chunk texts."""
        cleaned = [str(t).strip() for t in texts]
        if not cleaned:
            raise EmbeddingServiceError("Cannot generate embeddings for an empty text list.")
        if any(not t for t in cleaned):
            raise EmbeddingServiceError("Cannot generate embeddings containing empty/blank text.")

        effective_batch = max(1, int(batch_size or self.batch_size))

        try:
            if self._encoder_fn is not None:
                raw_vectors = np.asarray(self._encoder_fn(cleaned), dtype=np.float32)
            else:
                model = self._ensure_model_loaded()
                raw_vectors = model.encode(
                    cleaned,
                    batch_size=effective_batch,
                    show_progress_bar=False,
                    convert_to_numpy=True,
                    normalize_embeddings=False,
                )
                raw_vectors = np.asarray(raw_vectors, dtype=np.float32)
        except EmbeddingServiceError:
            raise
        except Exception as exc:
            logger.exception("Batch embedding generation failed for %d texts", len(cleaned))
            raise EmbeddingServiceError(f"Embedding generation failed: {exc}") from exc

        if raw_vectors.ndim != 2 or raw_vectors.shape[0] != len(cleaned):
            raise EmbeddingServiceError(
                f"Expected ({len(cleaned)}, dim) embeddings, got shape {raw_vectors.shape}."
            )

        self._dimension = int(raw_vectors.shape[1])

        if normalize:
            return self.normalize_vectors(raw_vectors)
        if not np.isfinite(raw_vectors).all():
            raise EmbeddingServiceError("Embeddings contain NaN or infinite values.")
        return np.ascontiguousarray(raw_vectors, dtype=np.float32)

    def embed_query(self, query: str, *, normalize: bool = True) -> np.ndarray:
        """Generate a single (1, dim) float32 embedding for a search query."""
        cleaned = (query or "").strip()
        if not cleaned:
            raise EmbeddingServiceError("Query text cannot be empty.")
        return self.embed_texts([cleaned], batch_size=1, normalize=normalize)


# Process-wide lazy singleton (does NOT download/load weights at import time)
_default_service: EmbeddingService | None = None
_singleton_lock = threading.Lock()


def get_embedding_service() -> EmbeddingService:
    """Return the shared lazy-loaded EmbeddingService singleton."""
    global _default_service
    if _default_service is None:
        with _singleton_lock:
            if _default_service is None:
                _default_service = EmbeddingService()
    return _default_service
