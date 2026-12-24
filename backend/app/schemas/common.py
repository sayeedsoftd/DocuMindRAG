from typing import Any, Optional

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Optional[Any] = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class MessageResponse(BaseModel):
    message: str


class DatabaseStatus(BaseModel):
    connected: bool
    dialect: str
    tables: list[str] = Field(default_factory=list)


class ModuleReadiness(BaseModel):
    database: bool
    auth_secret_configured: bool
    gemini_api_configured: bool
    embedding_model: str
    llm_model: str
    chunk_size: int
    chunk_overlap: int


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    environment: str
    timestamp: str
    database: DatabaseStatus
    config: ModuleReadiness
