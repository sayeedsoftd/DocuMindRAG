from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class UserSettingsUpdateRequest(BaseModel):
    embedding_model: Optional[str] = Field(None, min_length=3, max_length=255)
    gemini_model: Optional[str] = Field(None, min_length=3, max_length=128)
    retrieval_mode: Optional[Literal["semantic", "bm25", "hybrid"]] = None
    top_k: Optional[int] = Field(None, ge=1, le=20)
    similarity_threshold: Optional[float] = Field(None, ge=0.0, le=1.0)
    rrf_k: Optional[int] = Field(None, ge=10, le=200)
    enable_reranking: Optional[bool] = None
    enable_query_rewriting: Optional[bool] = None
    enable_contextual_retrieval: Optional[bool] = None
    chunk_size: Optional[int] = Field(None, ge=100, le=4000)
    chunk_overlap: Optional[int] = Field(None, ge=0, le=2000)


class SettingsOptionsMeta(BaseModel):
    retrieval_modes: list[dict[str, str]]
    embedding_models: list[str]
    gemini_models: list[str]
    gemini_api_configured: bool
    auth_secret_configured: bool


class UserSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    embedding_model: str
    gemini_model: str
    retrieval_mode: str
    top_k: int
    similarity_threshold: float
    rrf_k: int
    enable_reranking: bool
    enable_query_rewriting: bool
    enable_contextual_retrieval: bool
    chunk_size: int
    chunk_overlap: int
    updated_at: datetime
    meta: Optional[SettingsOptionsMeta] = None
