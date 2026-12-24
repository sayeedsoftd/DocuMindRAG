"""Advanced RAG retrieval engine: semantic (FAISS), keyword (BM25), hybrid (RRF),
metadata filtering, deduplication, reranking, and contextual retrieval enrichment.
"""

from dataclasses import dataclass, field
import hashlib
import re
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import Document
from app.services.rag.bm25_retriever import bm25_search_user_chunks
from app.services.rag.rrf import reciprocal_rank_fusion
from app.services.vector_store.index_manager import (
    IndexManager,
    SearchResult,
    get_index_manager,
)

_WHITESPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass
class RetrievalMetadataFilters:
    """Optional structured filters applied during user-scoped retrieval."""

    page_numbers: list[int] | None = None
    page_min: int | None = None
    page_max: int | None = None
    embedding_model: str | None = None

    @property
    def has_filters(self) -> bool:
        return bool(
            self.page_numbers
            or self.page_min is not None
            or self.page_max is not None
            or (self.embedding_model and self.embedding_model.strip())
        )


@dataclass
class RetrievedChunk:
    score: float
    vector_id: int
    user_id: str
    document_id: str
    document_name: str
    chunk_id: str
    chunk_index: int | None
    page_number: int | None
    page_start: int | None
    page_end: int | None
    chunk_text: str
    embedding_model: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def _normalize_for_dedup(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text.strip().lower())


def _text_fingerprint(text: str) -> str:
    return hashlib.sha256(_normalize_for_dedup(text).encode("utf-8")).hexdigest()


def _token_set(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


def _jaccard_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    union_len = len(tokens_a | tokens_b)
    return len(tokens_a & tokens_b) / union_len if union_len else 0.0


def _matches_metadata_filters(
    hit: SearchResult,
    filters: RetrievalMetadataFilters | None,
) -> bool:
    if filters is None or not filters.has_filters:
        return True

    source_pages = hit.metadata.get("source_pages") if isinstance(hit.metadata, dict) else None
    if source_pages:
        hit_pages = {int(p) for p in source_pages if p is not None}
    elif hit.page_number is not None:
        hit_pages = {int(hit.page_number)}
    else:
        hit_pages = set()

    if filters.page_numbers:
        wanted = {int(p) for p in filters.page_numbers}
        if not (hit_pages & wanted):
            return False

    if filters.page_min is not None:
        if not hit_pages or max(hit_pages) < filters.page_min:
            return False

    if filters.page_max is not None:
        if not hit_pages or min(hit_pages) > filters.page_max:
            return False

    if filters.embedding_model and filters.embedding_model.strip():
        if (hit.embedding_model or "").strip() != filters.embedding_model.strip():
            return False

    return True


def deduplicate_and_rank_hits(
    hits: Sequence[SearchResult],
    *,
    near_duplicate_threshold: float = 0.90,
) -> list[SearchResult]:
    """Sort by score descending and remove duplicate/near-duplicate chunks."""
    ranked = sorted(hits, key=lambda h: h.score, reverse=True)
    kept: list[SearchResult] = []
    seen_chunk_ids: set[str] = set()
    seen_fingerprints: set[str] = set()
    kept_token_sets: list[set[str]] = []

    for hit in ranked:
        if hit.chunk_id in seen_chunk_ids:
            continue

        fp = _text_fingerprint(hit.chunk_text)
        if fp in seen_fingerprints:
            continue

        tokens = _token_set(hit.chunk_text)
        if near_duplicate_threshold < 1.0 and tokens:
            is_near_dup = any(
                _jaccard_similarity(tokens, prev_tokens) >= near_duplicate_threshold
                for prev_tokens in kept_token_sets
            )
            if is_near_dup:
                continue

        seen_chunk_ids.add(hit.chunk_id)
        seen_fingerprints.add(fp)
        kept_token_sets.append(tokens)
        kept.append(hit)

    return kept


class RAGRetriever:
    """User-isolated retriever supporting semantic (FAISS), BM25, and hybrid (RRF) modes."""

    def __init__(self, index_manager: IndexManager | None = None) -> None:
        self._index_manager = index_manager

    @property
    def index_manager(self) -> IndexManager:
        if self._index_manager is None:
            self._index_manager = get_index_manager()
        return self._index_manager

    def retrieve(
        self,
        db: Session,
        *,
        user_id: str,
        question: str,
        retrieval_mode: str = "hybrid",
        top_k: int | None = None,
        similarity_threshold: float | None = None,
        rrf_k: int = 60,
        document_ids: Sequence[str] | None = None,
        metadata_filters: RetrievalMetadataFilters | None = None,
        enable_reranking: bool = False,
        enable_contextual_retrieval: bool = False,
        near_duplicate_threshold: float = 0.90,
        reranker=None,
    ) -> list[RetrievedChunk]:
        cleaned_question = (question or "").strip()
        if not cleaned_question:
            raise ValueError("Question cannot be empty.")

        mode = (retrieval_mode or "hybrid").strip().lower()
        if mode not in {"semantic", "bm25", "hybrid"}:
            raise ValueError(f"Unsupported retrieval_mode '{mode}'.")

        effective_top_k = max(1, int(top_k if top_k is not None else settings.top_k_results))
        effective_threshold = (
            float(similarity_threshold)
            if similarity_threshold is not None
            else settings.rag_similarity_threshold
        )

        # Over-fetch candidates so filtering, fusion & reranking have strong recall
        multiplier = 4 if (metadata_filters and metadata_filters.has_filters) or enable_reranking else 3
        fetch_k = min(200, max(effective_top_k * multiplier, 20))

        semantic_hits: list[SearchResult] = []
        bm25_hits: list[SearchResult] = []

        if mode in {"semantic", "hybrid"}:
            raw_sem = self.index_manager.search_user_vectors(
                user_id=user_id,
                query=cleaned_question,
                top_k=fetch_k,
                document_ids=document_ids,
                min_score=effective_threshold,
            )
            for hit in raw_sem:
                hit.metadata = {
                    **(hit.metadata if isinstance(hit.metadata, dict) else {}),
                    "retrieval_sources": ["semantic"],
                }
            semantic_hits = [h for h in raw_sem if _matches_metadata_filters(h, metadata_filters)]

        if mode in {"bm25", "hybrid"}:
            raw_bm25 = bm25_search_user_chunks(
                db,
                user_id=user_id,
                query=cleaned_question,
                top_k=fetch_k,
                document_ids=document_ids,
            )
            bm25_hits = [h for h in raw_bm25 if _matches_metadata_filters(h, metadata_filters)]

        if mode == "semantic":
            candidates = semantic_hits
        elif mode == "bm25":
            candidates = bm25_hits
        else:
            candidates = reciprocal_rank_fusion(
                [("semantic", semantic_hits), ("bm25", bm25_hits)],
                k=rrf_k,
                top_k=fetch_k,
            )

        deduped = deduplicate_and_rank_hits(
            candidates,
            near_duplicate_threshold=near_duplicate_threshold,
        )

        if not deduped:
            return []

        # Keep extra pool if reranking will reorder top_k
        pool = deduped[: max(effective_top_k * 3, effective_top_k) if enable_reranking else effective_top_k]

        # Hydrate human-readable document names strictly owned by user_id
        doc_ids = sorted({h.document_id for h in pool})
        rows = db.execute(
            select(Document.id, Document.original_filename).where(
                Document.user_id == user_id,
                Document.id.in_(doc_ids),
            )
        ).all()
        doc_name_map = {row[0]: row[1] for row in rows}

        results: list[RetrievedChunk] = []
        for hit in pool:
            meta = hit.metadata if isinstance(hit.metadata, dict) else {}
            results.append(
                RetrievedChunk(
                    score=float(hit.score),
                    vector_id=hit.vector_id,
                    user_id=hit.user_id,
                    document_id=hit.document_id,
                    document_name=doc_name_map.get(hit.document_id, "Unknown Document"),
                    chunk_id=hit.chunk_id,
                    chunk_index=hit.chunk_index,
                    page_number=hit.page_number,
                    page_start=meta.get("page_start", hit.page_number),
                    page_end=meta.get("page_end", hit.page_number),
                    chunk_text=hit.chunk_text,
                    embedding_model=hit.embedding_model,
                    metadata=meta,
                )
            )

        if enable_reranking:
            from app.services.rag.reranker import get_reranker

            active_reranker = reranker or get_reranker()
            results, _method = active_reranker.rerank(
                cleaned_question,
                results,
                top_k=effective_top_k,
            )
        else:
            results = results[:effective_top_k]

        if enable_contextual_retrieval:
            from app.services.rag.contextual_retrieval import enrich_chunks_with_context

            results = enrich_chunks_with_context(db, results)

        return results
