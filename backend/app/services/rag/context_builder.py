"""Custom RAG context builder managing length limits, redundancy, and source citations."""

from dataclasses import dataclass, field
from typing import Sequence

from app.core.config import settings
from app.services.rag.retriever import RetrievedChunk


@dataclass
class SourceReference:
    source_number: int
    document_id: str
    document_name: str
    chunk_id: str
    chunk_index: int | None
    vector_id: int
    page_number: int | None
    page_start: int | None
    page_end: int | None
    similarity_score: float
    snippet: str
    chunk_text: str


@dataclass
class BuiltContext:
    formatted_context: str
    sources: list[SourceReference] = field(default_factory=list)
    total_chars: int = 0
    dropped_for_budget: int = 0
    dropped_redundant: int = 0


def _format_page_label(page_start: int | None, page_end: int | None, page_number: int | None) -> str:
    if page_start is not None and page_end is not None and page_start != page_end:
        return f"pp. {page_start}-{page_end}"
    page = page_number if page_number is not None else page_start
    return f"p. {page}" if page is not None else "p. unknown"


def _make_snippet(text: str, max_len: int = 240) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_len:
        return cleaned
    clipped = cleaned[:max_len].rsplit(" ", 1)[0]
    return f"{clipped}..."


def _is_redundant_substring(candidate: str, selected_texts: list[str]) -> bool:
    """Skip chunks whose normalized text is already fully contained in a higher-ranked chunk."""
    norm_cand = " ".join(candidate.lower().split())
    if not norm_cand:
        return True
    for existing in selected_texts:
        norm_exist = " ".join(existing.lower().split())
        if norm_cand in norm_exist:
            return True
    return False


def build_rag_context(
    chunks: Sequence[RetrievedChunk],
    *,
    max_context_chars: int | None = None,
) -> BuiltContext:
    """Assemble retrieved chunks into a bounded, citation-indexed prompt context block."""
    budget = max(200, int(max_context_chars or settings.rag_max_context_chars))
    if not chunks:
        return BuiltContext(formatted_context="", sources=[], total_chars=0)

    blocks: list[str] = []
    sources: list[SourceReference] = []
    selected_texts: list[str] = []
    used_chars = 0
    dropped_budget = 0
    dropped_redundant = 0

    for chunk in chunks:
        if _is_redundant_substring(chunk.chunk_text, selected_texts):
            dropped_redundant += 1
            continue

        source_num = len(sources) + 1
        page_label = _format_page_label(chunk.page_start, chunk.page_end, chunk.page_number)
        chunk_label = f"#{chunk.chunk_index}" if chunk.chunk_index is not None else chunk.chunk_id[:8]

        header = (
            f"[Source {source_num}] "
            f"Document: {chunk.document_name} | "
            f"Page: {page_label} | "
            f"Chunk: {chunk_label} | "
            f"Similarity: {chunk.score:.3f}"
        )
        block = f"{header}\n{chunk.chunk_text.strip()}"
        sep_len = 2 if blocks else 0

        if used_chars + sep_len + len(block) > budget:
            # If even Source 1 exceeds budget, trim its body to fit cleanly inside budget
            if not blocks:
                available = budget - len(header) - 4
                if available > 60:
                    trimmed_body = chunk.chunk_text.strip()[:available].rsplit(" ", 1)[0] + "..."
                    block = f"{header}\n{trimmed_body}"
                else:
                    dropped_budget += 1
                    continue
            else:
                dropped_budget += 1
                continue

        blocks.append(block)
        selected_texts.append(chunk.chunk_text)
        used_chars += sep_len + len(block)

        sources.append(
            SourceReference(
                source_number=source_num,
                document_id=chunk.document_id,
                document_name=chunk.document_name,
                chunk_id=chunk.chunk_id,
                chunk_index=chunk.chunk_index,
                vector_id=chunk.vector_id,
                page_number=chunk.page_number,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                similarity_score=round(chunk.score, 4),
                snippet=_make_snippet(chunk.chunk_text),
                chunk_text=chunk.chunk_text,
            )
        )

    formatted = "\n\n".join(blocks)
    return BuiltContext(
        formatted_context=formatted,
        sources=sources,
        total_chars=len(formatted),
        dropped_for_budget=dropped_budget,
        dropped_redundant=dropped_redundant,
    )
