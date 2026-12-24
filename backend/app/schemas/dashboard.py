from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class UsageTrendPoint(BaseModel):
    date: str
    label: str
    documents: int
    questions: int
    answers: int


class StatusBreakdownItem(BaseModel):
    status: str
    label: str
    count: int


class RecentActivityItem(BaseModel):
    id: str
    kind: str  # "document" | "conversation" | "question"
    title: str
    subtitle: str
    status: Optional[str] = None
    timestamp: datetime
    link: str


class DashboardStatsResponse(BaseModel):
    total_documents: int
    processed_documents: int
    indexed_documents: int
    processing_documents: int
    pending_documents: int
    failed_documents: int
    total_pages: int
    total_chunks: int
    total_storage_bytes: int
    total_conversations: int
    total_questions: int
    total_answers: int
    status_breakdown: list[StatusBreakdownItem] = Field(default_factory=list)
    usage_trends: list[UsageTrendPoint] = Field(default_factory=list)
    recent_activity: list[RecentActivityItem] = Field(default_factory=list)
