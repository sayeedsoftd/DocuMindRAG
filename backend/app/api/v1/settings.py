from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.exceptions import AppException
from app.db.session import get_db
from app.models.user import User
from app.schemas.settings import (
    SettingsOptionsMeta,
    UserSettingsResponse,
    UserSettingsUpdateRequest,
)
from app.services.settings_service import (
    AVAILABLE_EMBEDDING_MODELS,
    AVAILABLE_GEMINI_MODELS,
    AVAILABLE_RETRIEVAL_MODES,
    get_or_create_user_settings,
    update_user_settings,
)

router = APIRouter()


def _build_meta() -> SettingsOptionsMeta:
    return SettingsOptionsMeta(
        retrieval_modes=AVAILABLE_RETRIEVAL_MODES,
        embedding_models=AVAILABLE_EMBEDDING_MODELS,
        gemini_models=AVAILABLE_GEMINI_MODELS,
        gemini_api_configured=settings.is_gemini_configured,
        auth_secret_configured=settings.is_auth_secret_configured,
    )


@router.get(
    "",
    response_model=UserSettingsResponse,
    summary="Get the authenticated user's persisted RAG settings",
)
def get_settings_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    record = get_or_create_user_settings(db, current_user.id)
    return UserSettingsResponse(
        embedding_model=record.embedding_model,
        gemini_model=record.gemini_model,
        retrieval_mode=record.retrieval_mode,
        top_k=record.top_k,
        similarity_threshold=record.similarity_threshold,
        rrf_k=record.rrf_k,
        enable_reranking=record.enable_reranking,
        enable_query_rewriting=record.enable_query_rewriting,
        enable_contextual_retrieval=record.enable_contextual_retrieval,
        chunk_size=record.chunk_size,
        chunk_overlap=record.chunk_overlap,
        updated_at=record.updated_at,
        meta=_build_meta(),
    )


@router.put(
    "",
    response_model=UserSettingsResponse,
    summary="Update and persist the authenticated user's RAG settings",
)
@router.patch(
    "",
    response_model=UserSettingsResponse,
    include_in_schema=False,
)
def update_settings_endpoint(
    payload: UserSettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        record = update_user_settings(
            db, current_user.id, payload.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise AppException(
            str(exc),
            code="INVALID_SETTINGS",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc

    return UserSettingsResponse(
        embedding_model=record.embedding_model,
        gemini_model=record.gemini_model,
        retrieval_mode=record.retrieval_mode,
        top_k=record.top_k,
        similarity_threshold=record.similarity_threshold,
        rrf_k=record.rrf_k,
        enable_reranking=record.enable_reranking,
        enable_query_rewriting=record.enable_query_rewriting,
        enable_contextual_retrieval=record.enable_contextual_retrieval,
        chunk_size=record.chunk_size,
        chunk_overlap=record.chunk_overlap,
        updated_at=record.updated_at,
        meta=_build_meta(),
    )
