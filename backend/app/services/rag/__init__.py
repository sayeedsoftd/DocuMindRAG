"""Manual Retrieval-Augmented Generation (RAG) engine."""

from app.services.rag.context_builder import BuiltContext, SourceReference, build_rag_context
from app.services.rag.pipeline import (
    INSUFFICIENT_CONTEXT_ANSWER,
    RAGPipeline,
    RAGPipelineResult,
    get_rag_pipeline,
)
from app.services.rag.retriever import (
    RAGRetriever,
    RetrievalMetadataFilters,
    RetrievedChunk,
    deduplicate_and_rank_hits,
)

__all__ = [
    "BuiltContext",
    "INSUFFICIENT_CONTEXT_ANSWER",
    "RAGPipeline",
    "RAGPipelineResult",
    "RAGRetriever",
    "RetrievalMetadataFilters",
    "RetrievedChunk",
    "SourceReference",
    "build_rag_context",
    "deduplicate_and_rank_hits",
    "get_rag_pipeline",
]
