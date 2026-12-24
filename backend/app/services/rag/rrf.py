"""Reciprocal Rank Fusion (RRF) combining semantic FAISS and keyword BM25 rankings."""

from typing import Sequence

from app.services.vector_store.index_manager import SearchResult


def reciprocal_rank_fusion(
    ranked_lists: Sequence[tuple[str, Sequence[SearchResult]]],
    *,
    k: int = 60,
    top_k: int | None = None,
) -> list[SearchResult]:
    """Fuse multiple ranked candidate lists using RRF: score(d) = sum(1 / (k + rank_i(d)))."""
    rrf_k = max(1, int(k))
    fused_scores: dict[str, float] = {}
    best_item: dict[str, SearchResult] = {}
    origin_tags: dict[str, set[str]] = {}
    origin_scores: dict[str, dict[str, float]] = {}

    for source_name, hits in ranked_lists:
        for rank, hit in enumerate(hits, start=1):
            cid = hit.chunk_id
            fused_scores[cid] = fused_scores.get(cid, 0.0) + (1.0 / (rrf_k + rank))
            origin_tags.setdefault(cid, set()).add(source_name)
            origin_scores.setdefault(cid, {})[source_name] = round(float(hit.score), 4)

            if cid not in best_item or hit.vector_id > best_item[cid].vector_id:
                best_item[cid] = hit

    if not fused_scores:
        return []

    ordered_ids = sorted(fused_scores.keys(), key=lambda cid: fused_scores[cid], reverse=True)
    if top_k is not None:
        ordered_ids = ordered_ids[: max(1, int(top_k))]

    # Normalize against theoretical single-document max across provided non-empty lists
    active_lists = sum(1 for _, hits in ranked_lists if hits)
    max_possible = (active_lists / (rrf_k + 1.0)) if active_lists else 1.0

    results: list[SearchResult] = []
    for cid in ordered_ids:
        item = best_item[cid]
        raw_rrf = fused_scores[cid]
        norm_score = min(1.0, raw_rrf / max_possible) if max_possible > 0 else 0.0
        merged_meta = {
            **(item.metadata if isinstance(item.metadata, dict) else {}),
            "retrieval_sources": sorted(origin_tags[cid]),
            "component_scores": origin_scores[cid],
            "rrf_score": round(raw_rrf, 6),
            "rrf_k": rrf_k,
        }
        results.append(
            SearchResult(
                score=float(norm_score),
                vector_id=item.vector_id,
                user_id=item.user_id,
                document_id=item.document_id,
                chunk_id=item.chunk_id,
                page_number=item.page_number,
                chunk_text=item.chunk_text,
                chunk_index=item.chunk_index,
                embedding_model=item.embedding_model,
                metadata=merged_meta,
            )
        )

    return results
