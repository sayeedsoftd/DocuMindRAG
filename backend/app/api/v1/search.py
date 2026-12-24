from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_document
from app.core.exceptions import AppException
from app.db.session import get_db
from app.models.user import User
from app.schemas.search import (
    IndexStatsResponse,
    SemanticSearchHit,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from app.services.embeddings import EmbeddingServiceError
from app.services.vector_store import VectorStoreError, get_index_manager

router = APIRouter()


@router.post(
    "",
    response_model=SemanticSearchResponse,
    summary="Run cosine similarity search scoped to the authenticated user's FAISS index",
)
def semantic_search(
    payload: SemanticSearchRequest,
    current_user: User = Depends(get_current_user),
):
    manager = get_index_manager()
    try:
        hits = manager.search_user_vectors(
            user_id=current_user.id,
            query=payload.query,
            top_k=payload.top_k,
            document_ids=payload.document_ids,
            min_score=payload.min_score,
        )
    except (EmbeddingServiceError, VectorStoreError) as exc:
        raise AppException(
            str(exc),
            code="VECTOR_SEARCH_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    return SemanticSearchResponse(
        query=payload.query,
        top_k=payload.top_k,
        count=len(hits),
        results=[
            SemanticSearchHit(
                score=hit.score,
                vector_id=hit.vector_id,
                user_id=hit.user_id,
                document_id=hit.document_id,
                chunk_id=hit.chunk_id,
                page_number=hit.page_number,
                chunk_index=hit.chunk_index,
                chunk_text=hit.chunk_text,
                embedding_model=hit.embedding_model,
                metadata=hit.metadata,
            )
            for hit in hits
        ],
    )


@router.get(
    "/stats",
    response_model=IndexStatsResponse,
    summary="Get FAISS index health, persistence, and sync stats for the current user",
)
def get_index_stats(current_user: User = Depends(get_current_user)):
    stats = get_index_manager().get_user_index_stats(current_user.id)
    return IndexStatsResponse(**stats)


@router.post(
    "/reindex/{document_id}",
    summary="Re-embed and update vectors for an owned document",
)
def reindex_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_owned_document(document_id, db, current_user)
    if doc.chunk_count == 0:
        raise AppException(
            "Document has no extracted chunks to index.",
            code="NO_CHUNKS",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    try:
        vector_count = get_index_manager().update_document_index(db, doc.id)
    except (EmbeddingServiceError, VectorStoreError, ValueError) as exc:
        raise AppException(
            str(exc),
            code="INDEXING_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    return {
        "document_id": doc.id,
        "status": doc.status,
        "vector_count": vector_count,
        "embedding_model": doc.embedding_model,
    }
