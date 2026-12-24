from typing import Any, Optional

from pydantic import BaseModel, Field


class SemanticSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=50)
    document_ids: Optional[list[str]] = None
    min_score: Optional[float] = Field(default=None, ge=-1.0, le=1.0)


class SemanticSearchHit(BaseModel):
    score: float
    vector_id: int
    user_id: str
    document_id: str
    chunk_id: str
    page_number: Optional[int] = None
    chunk_index: Optional[int] = None
    chunk_text: str
    embedding_model: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SemanticSearchResponse(BaseModel):
    query: str
    top_k: int
    count: int
    results: list[SemanticSearchHit] = Field(default_factory=list)


class IndexSyncReport(BaseModel):
    in_sync: bool
    metadata_count: int
    faiss_count: int
    missing_in_metadata: list[int] = Field(default_factory=list)
    missing_in_faiss: list[int] = Field(default_factory=list)


class IndexStatsResponse(BaseModel):
    user_id: str
    exists: bool
    vector_count: int
    document_count: int
    dimension: Optional[int] = None
    embedding_model: str
    persisted: bool
    sync: IndexSyncReport
