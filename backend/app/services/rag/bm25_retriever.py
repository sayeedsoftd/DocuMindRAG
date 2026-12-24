"""Pure-Python Okapi BM25 keyword retriever scoped strictly to the authenticated user."""

from collections import Counter
import json
import math
import re
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentStatus
from app.models.document_chunk import DocumentChunk
from app.services.vector_store.index_manager import SearchResult

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "in", "is", "it", "of", "on", "or", "that", "the",
    "this", "to", "was", "what", "when", "where", "which", "who", "why", "with",
})


def tokenize_bm25(text: str, *, remove_stopwords: bool = True) -> list[str]:
    tokens = _TOKEN_RE.findall((text or "").lower())
    if not remove_stopwords:
        return tokens
    filtered = [tok for tok in tokens if tok not in _STOPWORDS]
    return filtered if filtered else tokens


def bm25_search_user_chunks(
    db: Session,
    *,
    user_id: str,
    query: str,
    top_k: int = 10,
    document_ids: Sequence[str] | None = None,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[SearchResult]:
    """Run Okapi BM25 scoring over a user's SQLite document_chunks."""
    query_tokens = tokenize_bm25(query)
    if not query_tokens or top_k <= 0:
        return []

    stmt = (
        select(DocumentChunk, Document.original_filename)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            Document.user_id == user_id,
            Document.status.in_([DocumentStatus.PROCESSED.value, DocumentStatus.INDEXED.value]),
        )
    )
    if document_ids:
        stmt = stmt.where(Document.id.in_(list(document_ids)))

    rows = db.execute(stmt).all()
    if not rows:
        return []

    num_docs = len(rows)
    doc_term_freqs: list[Counter[str]] = []
    doc_lengths: list[int] = []
    doc_freq: Counter[str] = Counter()

    for chunk, _filename in rows:
        tokens = tokenize_bm25(chunk.content)
        tf = Counter(tokens)
        doc_term_freqs.append(tf)
        doc_lengths.append(len(tokens))
        for term in tf.keys():
            doc_freq[term] += 1

    avgdl = sum(doc_lengths) / num_docs if num_docs else 1.0
    if avgdl <= 0:
        avgdl = 1.0

    unique_q_terms = set(query_tokens)
    raw_scored: list[tuple[float, int]] = []

    for idx, tf in enumerate(doc_term_freqs):
        dl = doc_lengths[idx]
        score = 0.0
        for term in unique_q_terms:
            freq = tf.get(term, 0)
            if freq <= 0:
                continue
            df = doc_freq.get(term, 0)
            # Standard BM25+ style positive IDF
            idf = math.log(((num_docs - df + 0.5) / (df + 0.5)) + 1.0)
            denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
            score += idf * ((freq * (k1 + 1.0)) / denom)
        if score > 0.0:
            raw_scored.append((score, idx))

    if not raw_scored:
        return []

    raw_scored.sort(key=lambda pair: pair[0], reverse=True)
    max_score = raw_scored[0][0] if raw_scored[0][0] > 0 else 1.0

    results: list[SearchResult] = []
    for raw_score, idx in raw_scored[:top_k]:
        chunk, _filename = rows[idx]
        meta: dict = {}
        if chunk.metadata_json:
            try:
                meta = json.loads(chunk.metadata_json)
            except json.JSONDecodeError:
                meta = {}
        meta = {
            **meta,
            "bm25_raw_score": round(raw_score, 4),
            "retrieval_sources": ["bm25"],
        }
        # Normalize into [0, 1] relative to top BM25 hit so UI similarity badges remain meaningful
        normalized_score = round(min(1.0, raw_score / max_score), 4)
        results.append(
            SearchResult(
                score=normalized_score,
                vector_id=int(chunk.faiss_vector_id or 0),
                user_id=user_id,
                document_id=chunk.document_id,
                chunk_id=chunk.id,
                page_number=chunk.page_number,
                chunk_text=chunk.content,
                chunk_index=chunk.chunk_index,
                embedding_model=chunk.embedding_model,
                metadata=meta,
            )
        )

    return results
