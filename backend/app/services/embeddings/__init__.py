"""Sentence Transformers embedding generation service."""

from app.services.embeddings.embedding_service import (
    EmbeddingService,
    EmbeddingServiceError,
    get_embedding_service,
)

__all__ = [
    "EmbeddingService",
    "EmbeddingServiceError",
    "get_embedding_service",
]
