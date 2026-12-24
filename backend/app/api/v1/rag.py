from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.exceptions import AppException
from app.db.session import get_db
from app.models.user import User
from app.schemas.rag import RAGQueryRequest, RAGQueryResponse, RAGSourceReference
from app.services.embeddings import EmbeddingServiceError
from app.services.llm import (
    GeminiConfigError,
    GeminiGenerationError,
    GeminiRateLimitError,
    GeminiTimeoutError,
)
from app.services.rag import RetrievalMetadataFilters, get_rag_pipeline
from app.services.vector_store import VectorStoreError

router = APIRouter()


@router.post(
    "/query",
    response_model=RAGQueryResponse,
    summary="Execute the full grounded RAG pipeline (retrieve -> build context -> Gemini -> cite)",
)
async def query_rag(
    payload: RAGQueryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    metadata_filters = None
    if payload.metadata_filters is not None:
        metadata_filters = RetrievalMetadataFilters(
            page_numbers=payload.metadata_filters.page_numbers,
            page_min=payload.metadata_filters.page_min,
            page_max=payload.metadata_filters.page_max,
            embedding_model=payload.metadata_filters.embedding_model,
        )

    pipeline = get_rag_pipeline()
    try:
        result = await pipeline.run(
            db,
            user_id=current_user.id,
            question=payload.question,
            top_k=payload.top_k,
            similarity_threshold=payload.similarity_threshold,
            retrieval_mode=payload.retrieval_mode,
            rrf_k=payload.rrf_k,
            enable_reranking=payload.enable_reranking,
            enable_query_rewriting=payload.enable_query_rewriting,
            enable_contextual_retrieval=payload.enable_contextual_retrieval,
            document_ids=payload.document_ids,
            metadata_filters=metadata_filters,
            max_context_chars=payload.max_context_chars,
            model=payload.model,
        )
    except ValueError as exc:
        raise AppException(str(exc), code="INVALID_QUERY", status_code=status.HTTP_400_BAD_REQUEST) from exc
    except GeminiConfigError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc
    except GeminiRateLimitError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_RATE_LIMITED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        ) from exc
    except GeminiTimeoutError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_TIMEOUT",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        ) from exc
    except GeminiGenerationError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from exc
    except (EmbeddingServiceError, VectorStoreError) as exc:
        raise AppException(
            str(exc),
            code="RETRIEVAL_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    return RAGQueryResponse(
        question=result.question,
        answer=result.answer,
        sufficient_context=result.sufficient_context,
        model=result.model,
        sources=[
            RAGSourceReference(
                source_number=src.source_number,
                document_id=src.document_id,
                document_name=src.document_name,
                chunk_id=src.chunk_id,
                chunk_index=src.chunk_index,
                vector_id=src.vector_id,
                page_number=src.page_number,
                page_start=src.page_start,
                page_end=src.page_end,
                similarity_score=src.similarity_score,
                snippet=src.snippet,
                chunk_text=src.chunk_text,
            )
            for src in result.sources
        ],
        retrieval_count=result.retrieval_count,
        context_chars=result.context_chars,
        token_usage=result.token_usage,
        retrieval_ms=result.retrieval_ms,
        generation_ms=result.generation_ms,
        latency_ms=result.latency_ms,
        retrieval_mode=result.retrieval_mode,
        rewritten_query=result.rewritten_query,
        rewrite_method=result.rewrite_method,
        reranked=result.reranked,
        contextual_retrieval=result.contextual_retrieval,
        rrf_k=result.rrf_k,
    )
