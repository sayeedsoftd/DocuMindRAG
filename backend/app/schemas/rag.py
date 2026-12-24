from typing import Optional

from pydantic import AliasChoices, BaseModel, Field, field_validator


class RAGMetadataFiltersRequest(BaseModel):
    page_numbers: Optional[list[int]] = None
    page_min: Optional[int] = Field(default=None, ge=1)
    page_max: Optional[int] = Field(default=None, ge=1)
    embedding_model: Optional[str] = Field(default=None, max_length=255)


class RAGQueryRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=2,
        max_length=4000,
        validation_alias=AliasChoices("question", "query", "message"),
    )
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    similarity_threshold: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    retrieval_mode: Optional[str] = Field(default=None, pattern="^(semantic|bm25|hybrid)$")
    rrf_k: Optional[int] = Field(default=None, ge=10, le=200)
    enable_reranking: Optional[bool] = None
    enable_query_rewriting: Optional[bool] = None
    enable_contextual_retrieval: Optional[bool] = None
    document_ids: Optional[list[str]] = None
    metadata_filters: Optional[RAGMetadataFiltersRequest] = None
    max_context_chars: Optional[int] = Field(default=None, ge=400, le=40000)
    model: Optional[str] = Field(default=None, max_length=128)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question must contain at least 2 non-whitespace characters.")
        return cleaned


class RAGSourceReference(BaseModel):
    source_number: int
    document_id: str
    document_name: str
    chunk_id: str
    chunk_index: Optional[int] = None
    vector_id: int
    page_number: Optional[int] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    similarity_score: float
    snippet: str
    chunk_text: str


class RAGQueryResponse(BaseModel):
    question: str
    answer: str
    sufficient_context: bool
    model: str
    sources: list[RAGSourceReference] = Field(default_factory=list)
    retrieval_count: int
    context_chars: int
    token_usage: dict[str, int] = Field(default_factory=dict)
    retrieval_ms: int
    generation_ms: int
    latency_ms: int
    retrieval_mode: str = "hybrid"
    rewritten_query: Optional[str] = None
    rewrite_method: Optional[str] = None
    reranked: bool = False
    contextual_retrieval: bool = False
    rrf_k: int = 60
