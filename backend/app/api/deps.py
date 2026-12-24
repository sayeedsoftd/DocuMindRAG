"""FastAPI authentication and user-scoped resource ownership dependencies."""

from typing import Optional

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenException, NotFoundException, UnauthorizedException
from app.core.security import TOKEN_TYPE_ACCESS, decode_token
from app.db.session import get_db
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.user import User
from app.services.auth_service import is_access_jti_revoked

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_token_payload(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    """Extract and validate Bearer JWT access token from the Authorization header."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedException("Missing or invalid Authorization header.")
    return decode_token(credentials.credentials, expected_type=TOKEN_TYPE_ACCESS)


def get_current_user(
    payload: dict = Depends(get_current_token_payload),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the active, non-revoked authenticated User from SQLite."""
    access_jti = str(payload["jti"])
    if is_access_jti_revoked(db, access_jti):
        raise UnauthorizedException("Session has been logged out or revoked.")

    user_id = str(payload["sub"])
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedException("User account does not exist or is inactive.")
    return user


def require_owner(resource_user_id: str, current_user: User) -> None:
    """Explicit ownership guard for resources fetched outside a scoped query."""
    if resource_user_id != current_user.id:
        raise ForbiddenException("You do not have permission to access this resource.")


def get_owned_document(
    document_id: str,
    db: Session,
    current_user: User,
) -> Document:
    """Fetch a Document strictly scoped to current_user (returns 404 if missing or foreign)."""
    document = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundException("Document not found.")
    return document


def get_owned_conversation(
    conversation_id: str,
    db: Session,
    current_user: User,
) -> Conversation:
    """Fetch a Conversation strictly scoped to current_user (returns 404 if missing or foreign)."""
    conversation = db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if conversation is None:
        raise NotFoundException("Conversation not found.")
    return conversation
