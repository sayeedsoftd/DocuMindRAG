"""Persisted per-user RAG settings helpers."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user_settings import UserSettings

AVAILABLE_RETRIEVAL_MODES = [
    {"id": "hybrid", "label": "Hybrid (FAISS + BM25 + RRF)"},
    {"id": "semantic", "label": "Semantic (FAISS Cosine)"},
    {"id": "bm25", "label": "Keyword (Okapi BM25)"},
]

AVAILABLE_EMBEDDING_MODELS = [
    "sentence-transformers/all-MiniLM-L6-v2",
    "sentence-transformers/all-mpnet-base-v2",
    "BAAI/bge-small-en-v1.5",
]

AVAILABLE_GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
]


def get_or_create_user_settings(db: Session, user_id: str) -> UserSettings:
    """Return the user's persisted settings row, creating sensible defaults if absent."""
    existing = db.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    created = UserSettings(
        user_id=user_id,
        embedding_model=settings.embedding_model,
        gemini_model=settings.gemini_model,
        retrieval_mode="hybrid",
        top_k=settings.top_k_results,
        similarity_threshold=settings.rag_similarity_threshold,
        rrf_k=60,
        enable_reranking=False,
        enable_query_rewriting=False,
        enable_contextual_retrieval=False,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    db.add(created)
    db.commit()
    db.refresh(created)
    return created


def update_user_settings(db: Session, user_id: str, updates: dict) -> UserSettings:
    """Persist validated RAG settings changes for a user."""
    record = get_or_create_user_settings(db, user_id)

    # Validate chunk_overlap < chunk_size across merged values
    next_size = updates.get("chunk_size", record.chunk_size)
    next_overlap = updates.get("chunk_overlap", record.chunk_overlap)
    if next_overlap >= next_size:
        raise ValueError("chunk_overlap must be strictly smaller than chunk_size.")

    allowed = {
        "embedding_model",
        "gemini_model",
        "retrieval_mode",
        "top_k",
        "similarity_threshold",
        "rrf_k",
        "enable_reranking",
        "enable_query_rewriting",
        "enable_contextual_retrieval",
        "chunk_size",
        "chunk_overlap",
    }
    for key, val in updates.items():
        if key in allowed and val is not None:
            setattr(record, key, val)

    db.add(record)
    db.commit()
    db.refresh(record)
    return record
