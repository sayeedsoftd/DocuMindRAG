"""Complete configurable RAG pipeline:

Optional Query Rewriting -> Retrieval (Semantic FAISS | BM25 | Hybrid RRF)
-> Optional Reranking -> Optional Contextual Retrieval -> Context Construction
-> Gemini API -> Grounded Answer -> Source Citations.
"""

from dataclasses import dataclass, field
import time
from typing import Sequence

from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.llm.gemini_client import GeminiClient, get_gemini_client
from app.services.llm.prompt_builder import RAG_SYSTEM_PROMPT, build_rag_user_prompt
from app.services.rag.context_builder import SourceReference, build_rag_context
from app.services.rag.query_rewriter import rewrite_query
from app.services.rag.retriever import RAGRetriever, RetrievalMetadataFilters
from app.services.settings_service import get_or_create_user_settings

INSUFFICIENT_CONTEXT_ANSWER = (
    "I could not find sufficient relevant information in your uploaded documents "
    "to answer this question. Try uploading relevant PDFs, rephrasing your question, "
    "or lowering the similarity threshold."
)


@dataclass
class RAGPipelineResult:
    question: str
    answer: str
    sufficient_context: bool
    model: str
    sources: list[SourceReference] = field(default_factory=list)
    retrieval_count: int = 0
    context_chars: int = 0
    token_usage: dict[str, int] = field(default_factory=dict)
    retrieval_ms: int = 0
    generation_ms: int = 0
    latency_ms: int = 0
    retrieval_mode: str = "hybrid"
    rewritten_query: str | None = None
    rewrite_method: str | None = None
    reranked: bool = False
    contextual_retrieval: bool = False
    rrf_k: int = 60


class RAGPipeline:
    """Orchestrates configurable grounded question answering without LangChain/LlamaIndex."""

    def __init__(
        self,
        *,
        retriever: RAGRetriever | None = None,
        gemini_client: GeminiClient | None = None,
    ) -> None:
        self._retriever = retriever
        self._gemini_client = gemini_client

    @property
    def retriever(self) -> RAGRetriever:
        if self._retriever is None:
            self._retriever = RAGRetriever()
        return self._retriever

    @property
    def gemini_client(self) -> GeminiClient:
        if self._gemini_client is None:
            self._gemini_client = get_gemini_client()
        return self._gemini_client

    async def run(
        self,
        db: Session,
        *,
        user_id: str,
        question: str,
        top_k: int | None = None,
        similarity_threshold: float | None = None,
        retrieval_mode: str | None = None,
        rrf_k: int | None = None,
        enable_reranking: bool | None = None,
        enable_query_rewriting: bool | None = None,
        enable_contextual_retrieval: bool | None = None,
        document_ids: Sequence[str] | None = None,
        metadata_filters: RetrievalMetadataFilters | None = None,
        max_context_chars: int | None = None,
        model: str | None = None,
    ) -> RAGPipelineResult:
        cleaned_question = (question or "").strip()
        if not cleaned_question:
            raise ValueError("Question cannot be empty.")

        # Apply user's persisted RAG settings as defaults (explicit request fields override)
        user_cfg = get_or_create_user_settings(db, user_id)
        effective_mode = (retrieval_mode or user_cfg.retrieval_mode or "hybrid").lower()
        effective_top_k = top_k if top_k is not None else user_cfg.top_k
        effective_threshold = (
            similarity_threshold
            if similarity_threshold is not None
            else user_cfg.similarity_threshold
        )
        effective_rrf_k = rrf_k if rrf_k is not None else user_cfg.rrf_k
        effective_rerank = (
            enable_reranking if enable_reranking is not None else user_cfg.enable_reranking
        )
        effective_rewrite = (
            enable_query_rewriting
            if enable_query_rewriting is not None
            else user_cfg.enable_query_rewriting
        )
        effective_contextual = (
            enable_contextual_retrieval
            if enable_contextual_retrieval is not None
            else user_cfg.enable_contextual_retrieval
        )
        target_model = (
            model or user_cfg.gemini_model or self.gemini_client.model or settings.gemini_model
        ).strip()

        pipeline_start = time.perf_counter()

        # 1. Optional query rewriting
        search_query = cleaned_question
        rewritten_text: str | None = None
        rewrite_method: str | None = None
        if effective_rewrite:
            rw = await rewrite_query(
                cleaned_question,
                use_llm=True,
                gemini_client=self.gemini_client if settings.is_gemini_configured else None,
            )
            search_query = rw.rewritten
            rewrite_method = rw.method
            if rw.changed:
                rewritten_text = rw.rewritten

        # 2. Retrieval (semantic / bm25 / hybrid RRF) + metadata filter + dedup + rerank + contextual
        retrieval_start = time.perf_counter()
        retrieved_chunks = self.retriever.retrieve(
            db,
            user_id=user_id,
            question=search_query,
            retrieval_mode=effective_mode,
            top_k=effective_top_k,
            similarity_threshold=effective_threshold,
            rrf_k=effective_rrf_k,
            document_ids=document_ids,
            metadata_filters=metadata_filters,
            enable_reranking=effective_rerank,
            enable_contextual_retrieval=effective_contextual,
        )
        retrieval_ms = round((time.perf_counter() - retrieval_start) * 1000)

        # 3. Construct bounded, citation-ready context block
        built = build_rag_context(
            retrieved_chunks,
            max_context_chars=max_context_chars,
        )

        # 4. Honest refusal when context is insufficient (prevents hallucination & saves quota)
        if not built.sources or not built.formatted_context.strip():
            total_ms = round((time.perf_counter() - pipeline_start) * 1000)
            return RAGPipelineResult(
                question=cleaned_question,
                answer=INSUFFICIENT_CONTEXT_ANSWER,
                sufficient_context=False,
                model=target_model,
                sources=[],
                retrieval_count=0,
                context_chars=0,
                token_usage={},
                retrieval_ms=retrieval_ms,
                generation_ms=0,
                latency_ms=total_ms,
                retrieval_mode=effective_mode,
                rewritten_query=rewritten_text,
                rewrite_method=rewrite_method,
                reranked=effective_rerank,
                contextual_retrieval=effective_contextual,
                rrf_k=effective_rrf_k,
            )

        # 5. Assemble hardened prompt & call Gemini asynchronously
        user_prompt = build_rag_user_prompt(cleaned_question, built.formatted_context)
        generation_start = time.perf_counter()
        llm_response = await self.gemini_client.generate(
            system_prompt=RAG_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            model=target_model,
        )
        generation_ms = round((time.perf_counter() - generation_start) * 1000)
        total_ms = round((time.perf_counter() - pipeline_start) * 1000)

        return RAGPipelineResult(
            question=cleaned_question,
            answer=llm_response.text,
            sufficient_context=True,
            model=llm_response.model,
            sources=built.sources,
            retrieval_count=len(built.sources),
            context_chars=built.total_chars,
            token_usage=llm_response.token_usage,
            retrieval_ms=retrieval_ms,
            generation_ms=generation_ms,
            latency_ms=total_ms,
            retrieval_mode=effective_mode,
            rewritten_query=rewritten_text,
            rewrite_method=rewrite_method,
            reranked=effective_rerank,
            contextual_retrieval=effective_contextual,
            rrf_k=effective_rrf_k,
        )


_default_pipeline: RAGPipeline | None = None


def get_rag_pipeline() -> RAGPipeline:
    global _default_pipeline
    if _default_pipeline is None:
        _default_pipeline = RAGPipeline()
    return _default_pipeline
