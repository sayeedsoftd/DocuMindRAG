from datetime import datetime
from typing import Any, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.schemas.conversation import ConversationResponse
from app.schemas.rag import RAGSourceReference


class ChatAskRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=10000,
        validation_alias=AliasChoices("question", "message", "query"),
    )
    conversation_id: Optional[str] = None
    document_ids: Optional[list[str]] = None
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    similarity_threshold: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    retrieval_mode: Optional[str] = Field(default=None, pattern="^(semantic|bm25|hybrid)$")
    enable_reranking: Optional[bool] = None
    enable_query_rewriting: Optional[bool] = None
    enable_contextual_retrieval: Optional[bool] = None

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty.")
        return cleaned


class ChatMessageCreateRequest(BaseModel):
    conversation_id: Optional[str] = None
    message: str = Field(..., min_length=1, max_length=10000)
    document_ids: Optional[list[str]] = None
    top_k: int = Field(default=5, ge=1, le=20)


class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    role: str
    content: str
    sources_json: Optional[str] = None
    sources: list[RAGSourceReference] = Field(default_factory=list)
    token_usage_json: Optional[str] = None
    token_usage: dict[str, Any] = Field(default_factory=dict)
    latency_ms: Optional[int] = None
    model_name: Optional[str] = None
    created_at: datetime


class ConversationDetailResponse(ConversationResponse):
    messages: list[ChatMessageResponse] = Field(default_factory=list)


class ChatAskResponse(BaseModel):
    conversation: ConversationResponse
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse
    sufficient_context: bool
    sources: list[RAGSourceReference] = Field(default_factory=list)
    retrieval_ms: int = 0
    generation_ms: int = 0
    latency_ms: int = 0
    retrieval_mode: str = "hybrid"
    rewritten_query: Optional[str] = None
    reranked: bool = False
    contextual_retrieval: bool = False
