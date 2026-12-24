"""Contextual Retrieval enrichment adding document header & adjacent-chunk context."""

from sqlalchemy import or_, and_, select
from sqlalchemy.orm import Session

from app.models.document_chunk import DocumentChunk
from app.services.rag.retriever import RetrievedChunk


def _excerpt(text: str, max_len: int = 160) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rsplit(" ", 1)[0] + "..."


def enrich_chunks_with_context(
    db: Session,
    chunks: list[RetrievedChunk],
) -> list[RetrievedChunk]:
    """Prepend structured document/page context and neighboring chunk excerpts (single batched query)."""
    if not chunks:
        return []

    # Collect all (document_id, neighbor_chunk_index) pairs to avoid N+1 SQLite round-trips
    neighbor_clauses = []
    for chunk in chunks:
        if chunk.chunk_index is None:
            continue
        wanted_indices = [idx for idx in (chunk.chunk_index - 1, chunk.chunk_index + 1) if idx >= 0]
        if wanted_indices:
            neighbor_clauses.append(
                and_(
                    DocumentChunk.document_id == chunk.document_id,
                    DocumentChunk.chunk_index.in_(wanted_indices),
                )
            )

    neighbor_map: dict[tuple[str, int], str] = {}
    if neighbor_clauses:
        rows = db.execute(
            select(
                DocumentChunk.document_id,
                DocumentChunk.chunk_index,
                DocumentChunk.content,
            ).where(or_(*neighbor_clauses))
        ).all()
        for doc_id, c_idx, content in rows:
            neighbor_map[(doc_id, int(c_idx))] = _excerpt(content)

    enriched: list[RetrievedChunk] = []
    for chunk in chunks:
        prev_excerpt = (
            neighbor_map.get((chunk.document_id, chunk.chunk_index - 1))
            if chunk.chunk_index is not None
            else None
        )
        next_excerpt = (
            neighbor_map.get((chunk.document_id, chunk.chunk_index + 1))
            if chunk.chunk_index is not None
            else None
        )

        header_parts = [f"Context: From '{chunk.document_name}'"]
        if chunk.page_number is not None:
            header_parts.append(f"page {chunk.page_number}")
        if chunk.chunk_index is not None:
            header_parts.append(f"chunk #{chunk.chunk_index}")
        context_lines = [", ".join(header_parts) + "."]

        if prev_excerpt:
            context_lines.append(f"Preceding excerpt: {prev_excerpt}")
        if next_excerpt:
            context_lines.append(f"Following excerpt: {next_excerpt}")

        enriched_text = "\n".join(context_lines) + "\n\n" + chunk.chunk_text
        meta = {
            **(chunk.metadata if isinstance(chunk.metadata, dict) else {}),
            "contextual_enriched": True,
            "has_prev_context": prev_excerpt is not None,
            "has_next_context": next_excerpt is not None,
        }
        enriched.append(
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
                chunk_text=enriched_text,
                embedding_model=chunk.embedding_model,
                metadata=meta,
            )
        )

    return enriched
