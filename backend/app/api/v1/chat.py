import json
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_conversation
from app.core.config import settings
from app.core.exceptions import AppException
from app.db.base import utc_now
from app.db.session import get_db
from app.models.chat_message import ChatMessage, MessageRole
from app.models.conversation import Conversation
from app.models.user import User
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ChatMessageResponse,
    ConversationDetailResponse,
)
from app.schemas.common import MessageResponse
from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationResponse,
    ConversationUpdateRequest,
)
from app.schemas.rag import RAGSourceReference
from app.services.embeddings import EmbeddingServiceError
from app.services.llm import (
    GeminiConfigError,
    GeminiGenerationError,
    GeminiRateLimitError,
    GeminiTimeoutError,
)
from app.services.rag import get_rag_pipeline
from app.services.vector_store import VectorStoreError

router = APIRouter()


def _title_from_question(question: str) -> str:
    compact = " ".join(question.strip().split())
    if len(compact) <= 56:
        return compact
    return compact[:53].rsplit(" ", 1)[0] + "..."


def _serialize_message(msg: ChatMessage) -> ChatMessageResponse:
    sources: list[RAGSourceReference] = []
    if msg.sources_json:
        try:
            raw_sources = json.loads(msg.sources_json)
            if isinstance(raw_sources, list):
                sources = [RAGSourceReference(**item) for item in raw_sources]
        except Exception:
            sources = []

    token_usage: dict = {}
    if msg.token_usage_json:
        try:
            parsed = json.loads(msg.token_usage_json)
            if isinstance(parsed, dict):
                token_usage = parsed
        except Exception:
            token_usage = {}

    return ChatMessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        sources_json=msg.sources_json,
        sources=sources,
        token_usage_json=msg.token_usage_json,
        token_usage=token_usage,
        latency_ms=msg.latency_ms,
        model_name=msg.model_name,
        created_at=msg.created_at,
    )


def _serialize_conversation(
    db: Session,
    conv: Conversation,
    *,
    message_count: int | None = None,
    last_message_preview: str | None = None,
) -> ConversationResponse:
    if message_count is None:
        message_count = int(
            db.execute(
                select(func.count(ChatMessage.id)).where(ChatMessage.conversation_id == conv.id)
            ).scalar()
            or 0
        )
    if last_message_preview is None and message_count > 0:
        last_content = db.execute(
            select(ChatMessage.content)
            .where(ChatMessage.conversation_id == conv.id)
            .order_by(ChatMessage.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if last_content:
            compact = " ".join(last_content.split())
            last_message_preview = compact[:120] + ("..." if len(compact) > 120 else "")

    return ConversationResponse(
        id=conv.id,
        user_id=conv.user_id,
        title=conv.title,
        system_prompt=conv.system_prompt,
        model_name=conv.model_name,
        document_scope_json=conv.document_scope_json,
        is_archived=conv.is_archived,
        message_count=message_count,
        last_message_preview=last_message_preview,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get(
    "/conversations",
    response_model=list[ConversationResponse],
    summary="List current user's chat conversations",
)
def list_conversations(
    search: Optional[str] = Query(default=None, max_length=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Conversation).where(Conversation.user_id == current_user.id)
    if search and search.strip():
        stmt = stmt.where(Conversation.title.ilike(f"%{search.strip()}%"))
    stmt = stmt.order_by(Conversation.updated_at.desc())
    conversations = db.execute(stmt).scalars().all()
    if not conversations:
        return []

    conv_ids = [c.id for c in conversations]
    # Batched message counts (avoids N+1 queries)
    count_rows = db.execute(
        select(ChatMessage.conversation_id, func.count(ChatMessage.id))
        .where(ChatMessage.conversation_id.in_(conv_ids))
        .group_by(ChatMessage.conversation_id)
    ).all()
    count_map = {cid: int(cnt) for cid, cnt in count_rows}

    # Batched latest message preview per conversation using subquery max(created_at)
    latest_ts_subq = (
        select(
            ChatMessage.conversation_id,
            func.max(ChatMessage.created_at).label("max_ts"),
        )
        .where(ChatMessage.conversation_id.in_(conv_ids))
        .group_by(ChatMessage.conversation_id)
        .subquery()
    )
    preview_rows = db.execute(
        select(ChatMessage.conversation_id, ChatMessage.content).join(
            latest_ts_subq,
            (ChatMessage.conversation_id == latest_ts_subq.c.conversation_id)
            & (ChatMessage.created_at == latest_ts_subq.c.max_ts),
        )
    ).all()
    preview_map: dict[str, str] = {}
    for cid, content in preview_rows:
        if cid not in preview_map and content:
            compact = " ".join(content.split())
            preview_map[cid] = compact[:120] + ("..." if len(compact) > 120 else "")

    return [
        _serialize_conversation(
            db,
            conv,
            message_count=count_map.get(conv.id, 0),
            last_message_preview=preview_map.get(conv.id),
        )
        for conv in conversations
    ]


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user-scoped chat conversation",
)
def create_conversation(
    payload: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = Conversation(
        user_id=current_user.id,
        title=payload.title.strip(),
        system_prompt=payload.system_prompt,
        model_name=settings.gemini_model,
        document_scope_json=json.dumps(payload.document_ids) if payload.document_ids else None,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return _serialize_conversation(db, conversation, message_count=0, last_message_preview=None)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Get an owned conversation along with its persisted message history",
)
def get_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = get_owned_conversation(conversation_id, db, current_user)
    messages = db.execute(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.created_at.asc())
    ).scalars().all()

    base = _serialize_conversation(db, conversation, message_count=len(messages))
    return ConversationDetailResponse(
        **base.model_dump(),
        messages=[_serialize_message(m) for m in messages],
    )


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationResponse,
    summary="Rename or update an owned conversation",
)
def update_conversation(
    conversation_id: str,
    payload: ConversationUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = get_owned_conversation(conversation_id, db, current_user)

    if payload.title is not None:
        conversation.title = payload.title
    if payload.document_ids is not None:
        conversation.document_scope_json = (
            json.dumps(payload.document_ids) if payload.document_ids else None
        )
    if payload.is_archived is not None:
        conversation.is_archived = payload.is_archived

    conversation.updated_at = utc_now()
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return _serialize_conversation(db, conversation)


@router.delete(
    "/conversations/{conversation_id}",
    response_model=MessageResponse,
    summary="Delete an owned conversation and all its messages",
)
def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = get_owned_conversation(conversation_id, db, current_user)
    title = conversation.title
    db.delete(conversation)
    db.commit()
    return MessageResponse(message=f"Deleted conversation '{title}'.")


@router.post(
    "/ask",
    response_model=ChatAskResponse,
    summary="Ask a question in a persistent RAG conversation with source citations",
)
async def ask_chat(
    payload: ChatAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.conversation_id:
        conversation = get_owned_conversation(payload.conversation_id, db, current_user)
    else:
        conversation = Conversation(
            user_id=current_user.id,
            title=_title_from_question(payload.question),
            model_name=settings.gemini_model,
            document_scope_json=(
                json.dumps(payload.document_ids) if payload.document_ids else None
            ),
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    # Resolve document scope: explicit request overrides conversation default
    effective_doc_ids = payload.document_ids
    if effective_doc_ids is None and conversation.document_scope_json:
        try:
            parsed_scope = json.loads(conversation.document_scope_json)
            if isinstance(parsed_scope, list) and parsed_scope:
                effective_doc_ids = [str(d) for d in parsed_scope]
        except json.JSONDecodeError:
            effective_doc_ids = None

    # Persist the user message immediately
    user_msg = ChatMessage(
        conversation_id=conversation.id,
        role=MessageRole.USER.value,
        content=payload.question,
    )
    db.add(user_msg)
    conversation.updated_at = utc_now()
    db.commit()
    db.refresh(user_msg)

    # Execute RAG pipeline
    pipeline = get_rag_pipeline()
    try:
        rag_result = await pipeline.run(
            db,
            user_id=current_user.id,
            question=payload.question,
            top_k=payload.top_k,
            similarity_threshold=payload.similarity_threshold,
            retrieval_mode=payload.retrieval_mode,
            enable_reranking=payload.enable_reranking,
            enable_query_rewriting=payload.enable_query_rewriting,
            enable_contextual_retrieval=payload.enable_contextual_retrieval,
            document_ids=effective_doc_ids,
        )
    except ValueError as exc:
        raise AppException(str(exc), code="INVALID_QUERY", status_code=400) from exc
    except GeminiConfigError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc
    except GeminiRateLimitError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_RATE_LIMITED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        ) from exc
    except GeminiTimeoutError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_TIMEOUT",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        ) from exc
    except GeminiGenerationError as exc:
        raise AppException(
            str(exc),
            code="GEMINI_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from exc
    except (EmbeddingServiceError, VectorStoreError) as exc:
        raise AppException(
            str(exc),
            code="RETRIEVAL_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    source_refs = [
        RAGSourceReference(
            source_number=src.source_number,
            document_id=src.document_id,
            document_name=src.document_name,
            chunk_id=src.chunk_id,
            chunk_index=src.chunk_index,
            vector_id=src.vector_id,
            page_number=src.page_number,
            page_start=src.page_start,
            page_end=src.page_end,
            similarity_score=src.similarity_score,
            snippet=src.snippet,
            chunk_text=src.chunk_text,
        )
        for src in rag_result.sources
    ]

    assistant_msg = ChatMessage(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT.value,
        content=rag_result.answer,
        sources_json=json.dumps([s.model_dump() for s in source_refs]),
        token_usage_json=json.dumps(rag_result.token_usage) if rag_result.token_usage else None,
        latency_ms=rag_result.latency_ms,
        model_name=rag_result.model,
    )
    db.add(assistant_msg)
    conversation.updated_at = utc_now()
    conversation.model_name = rag_result.model
    db.commit()
    db.refresh(assistant_msg)
    db.refresh(conversation)

    return ChatAskResponse(
        conversation=_serialize_conversation(db, conversation),
        user_message=_serialize_message(user_msg),
        assistant_message=_serialize_message(assistant_msg),
        sufficient_context=rag_result.sufficient_context,
        sources=source_refs,
        retrieval_ms=rag_result.retrieval_ms,
        generation_ms=rag_result.generation_ms,
        latency_ms=rag_result.latency_ms,
        retrieval_mode=rag_result.retrieval_mode,
        rewritten_query=rag_result.rewritten_query,
        reranked=rag_result.reranked,
        contextual_retrieval=rag_result.contextual_retrieval,
    )
