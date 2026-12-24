from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.chat_message import ChatMessage, MessageRole
from app.models.conversation import Conversation
from app.models.document import Document, DocumentStatus
from app.models.user import User
from app.schemas.dashboard import (
    DashboardStatsResponse,
    RecentActivityItem,
    StatusBreakdownItem,
    UsageTrendPoint,
)

router = APIRouter()


def _utc_day_key(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m-%d")


@router.get(
    "/stats",
    response_model=DashboardStatsResponse,
    summary="Real SQLite analytics, usage trends, and recent activity for the current user",
)
def get_dashboard_stats(
    days: int = Query(default=14, ge=7, le=30),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # 1. Document counts & sums by status
    doc_rows = db.execute(
        select(
            Document.status,
            func.count(Document.id),
            func.coalesce(func.sum(Document.page_count), 0),
            func.coalesce(func.sum(Document.chunk_count), 0),
            func.coalesce(func.sum(Document.file_size_bytes), 0),
        )
        .where(Document.user_id == current_user.id)
        .group_by(Document.status)
    ).all()

    counts = {s.value: 0 for s in DocumentStatus}
    total_pages = 0
    total_chunks = 0
    total_storage = 0
    for status_val, cnt, pages, chunks, size_bytes in doc_rows:
        counts[status_val] = int(cnt)
        total_pages += int(pages or 0)
        total_chunks += int(chunks or 0)
        total_storage += int(size_bytes or 0)

    # 2. Conversation & message counts
    total_conversations = int(
        db.execute(
            select(func.count(Conversation.id)).where(Conversation.user_id == current_user.id)
        ).scalar()
        or 0
    )

    msg_rows = db.execute(
        select(ChatMessage.role, func.count(ChatMessage.id))
        .join(Conversation, Conversation.id == ChatMessage.conversation_id)
        .where(Conversation.user_id == current_user.id)
        .group_by(ChatMessage.role)
    ).all()
    msg_counts = {role: int(cnt) for role, cnt in msg_rows}
    total_questions = msg_counts.get(MessageRole.USER.value, 0)
    total_answers = msg_counts.get(MessageRole.ASSISTANT.value, 0)

    # 3. Daily usage trends for last N days
    today = datetime.now(timezone.utc).date()
    start_date = today - timedelta(days=days - 1)
    start_dt = datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc)

    trend_map: dict[str, dict[str, int]] = {}
    day_order: list[tuple[str, str]] = []
    for offset in range(days):
        d = start_date + timedelta(days=offset)
        key = d.strftime("%Y-%m-%d")
        label = d.strftime("%b %d")
        day_order.append((key, label))
        trend_map[key] = {"documents": 0, "questions": 0, "answers": 0}

    recent_doc_dates = db.execute(
        select(Document.created_at).where(
            Document.user_id == current_user.id,
            Document.created_at >= start_dt,
        )
    ).scalars().all()
    for ts in recent_doc_dates:
        key = _utc_day_key(ts)
        if key in trend_map:
            trend_map[key]["documents"] += 1

    recent_msgs = db.execute(
        select(ChatMessage.role, ChatMessage.created_at)
        .join(Conversation, Conversation.id == ChatMessage.conversation_id)
        .where(
            Conversation.user_id == current_user.id,
            ChatMessage.created_at >= start_dt,
        )
    ).all()
    for role, ts in recent_msgs:
        key = _utc_day_key(ts)
        if key in trend_map:
            if role == MessageRole.USER.value:
                trend_map[key]["questions"] += 1
            elif role == MessageRole.ASSISTANT.value:
                trend_map[key]["answers"] += 1

    usage_trends = [
        UsageTrendPoint(
            date=key,
            label=label,
            documents=trend_map[key]["documents"],
            questions=trend_map[key]["questions"],
            answers=trend_map[key]["answers"],
        )
        for key, label in day_order
    ]

    # 4. Status breakdown for chart
    status_breakdown = [
        StatusBreakdownItem(status="indexed", label="Indexed", count=counts[DocumentStatus.INDEXED.value]),
        StatusBreakdownItem(status="processed", label="Processed", count=counts[DocumentStatus.PROCESSED.value]),
        StatusBreakdownItem(
            status="processing",
            label="In Progress",
            count=counts[DocumentStatus.PROCESSING.value] + counts[DocumentStatus.PENDING.value],
        ),
        StatusBreakdownItem(status="failed", label="Failed", count=counts[DocumentStatus.FAILED.value]),
    ]

    # 5. Recent activity feed (latest docs + latest conversations merged chronologically)
    activities: list[RecentActivityItem] = []

    latest_docs = db.execute(
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
        .limit(6)
    ).scalars().all()
    for doc in latest_docs:
        activities.append(
            RecentActivityItem(
                id=f"doc-{doc.id}",
                kind="document",
                title=doc.original_filename,
                subtitle=f"{doc.page_count or 0} page(s) · {doc.chunk_count} chunk(s)",
                status=doc.status,
                timestamp=doc.created_at,
                link="/documents",
            )
        )

    latest_convs = db.execute(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(6)
    ).scalars().all()
    for conv in latest_convs:
        activities.append(
            RecentActivityItem(
                id=f"conv-{conv.id}",
                kind="conversation",
                title=conv.title,
                subtitle=f"Model: {conv.model_name or 'gemini'}",
                status="active",
                timestamp=conv.updated_at,
                link=f"/chat?c={conv.id}",
            )
        )

    def _sort_key(item: RecentActivityItem) -> datetime:
        ts = item.timestamp
        return ts.astimezone(timezone.utc) if ts.tzinfo else ts.replace(tzinfo=timezone.utc)

    activities.sort(key=_sort_key, reverse=True)

    return DashboardStatsResponse(
        total_documents=sum(counts.values()),
        processed_documents=counts[DocumentStatus.PROCESSED.value]
        + counts[DocumentStatus.INDEXED.value],
        indexed_documents=counts[DocumentStatus.INDEXED.value],
        processing_documents=counts[DocumentStatus.PROCESSING.value],
        pending_documents=counts[DocumentStatus.PENDING.value],
        failed_documents=counts[DocumentStatus.FAILED.value],
        total_pages=total_pages,
        total_chunks=total_chunks,
        total_storage_bytes=total_storage,
        total_conversations=total_conversations,
        total_questions=total_questions,
        total_answers=total_answers,
        status_breakdown=status_breakdown,
        usage_trends=usage_trends,
        recent_activity=activities[:10],
    )
