from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class DocumentChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    chunk_index: int
    content: str
    token_count: Optional[int] = None
    char_count: int
    page_number: Optional[int] = None
    faiss_vector_id: Optional[int] = None
    embedding_model: Optional[str] = None
    metadata_json: Optional[str] = None
    created_at: datetime


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    filename: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    file_hash: str
    status: str
    error_message: Optional[str] = None
    page_count: Optional[int] = None
    chunk_count: int
    embedding_model: Optional[str] = None
    metadata_json: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DocumentDetailResponse(DocumentResponse):
    metadata: Optional[dict[str, Any]] = None
    chunks: list[DocumentChunkResponse] = Field(default_factory=list)
    total_chunks: int = 0
    chunk_offset: int = 0
    chunk_limit: int = 50


class DocumentStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    original_filename: str
    status: str
    page_count: Optional[int] = None
    chunk_count: int
    error_message: Optional[str] = None
    updated_at: datetime


class DocumentStatsResponse(BaseModel):
    total_documents: int
    pending_documents: int
    processing_documents: int
    processed_documents: int
    indexed_documents: int
    failed_documents: int
    total_pages: int
    total_chunks: int
    total_size_bytes: int


class UploadFileIssue(BaseModel):
    filename: str
    reason: str
    code: str
    existing_document_id: Optional[str] = None


class DocumentUploadResponse(BaseModel):
    uploaded: list[DocumentResponse] = Field(default_factory=list)
    duplicates: list[UploadFileIssue] = Field(default_factory=list)
    rejected: list[UploadFileIssue] = Field(default_factory=list)
    message: str
