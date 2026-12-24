"""Authentication & session lifecycle service backed by SQLAlchemy and Argon2id."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import ConflictException, UnauthorizedException
from app.core.security import (
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    dummy_verify_password,
    hash_password,
    hash_token_jti,
    password_needs_rehash,
    verify_password,
)
from app.models.auth_session import AuthSession
from app.models.user import User
from app.schemas.user import UserRegisterRequest, UserUpdateRequest


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize SQLite naive datetimes returned by drivers to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    normalized = email.strip().lower()
    return db.execute(select(User).where(User.email == normalized)).scalar_one_or_none()


def register_user(db: Session, payload: UserRegisterRequest) -> User:
    """Create a new user with an Argon2id password hash; rejects duplicate emails."""
    existing = get_user_by_email(db, str(payload.email))
    if existing is not None:
        raise ConflictException("An account with this email address already exists.")

    user = User(
        full_name=payload.full_name,
        email=str(payload.email).strip().lower(),
        password_hash=hash_password(payload.password),
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    """Validate credentials with constant-time Argon2id check and active-account guard."""
    user = get_user_by_email(db, email)
    if user is None:
        dummy_verify_password(password)
        raise UnauthorizedException("Invalid email or password.")

    if not verify_password(password, user.password_hash):
        raise UnauthorizedException("Invalid email or password.")

    if not user.is_active:
        raise UnauthorizedException("This account has been deactivated.")

    # Transparently upgrade Argon2id hash if cost parameters were raised
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        db.commit()
        db.refresh(user)

    return user


def issue_session_tokens(
    db: Session,
    user: User,
    *,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> tuple[str, str, int]:
    """Mint signed access & refresh JWTs and persist hashed JTIs in SQLite."""
    access_token, access_jti, _ = create_access_token(user.id, user.role)
    refresh_token, refresh_jti, refresh_expires_at = create_refresh_token(user.id)

    session = AuthSession(
        user_id=user.id,
        refresh_jti_hash=hash_token_jti(refresh_jti),
        access_jti_hash=hash_token_jti(access_jti),
        user_agent=(user_agent or "")[:512] or None,
        ip_address=(ip_address or "")[:64] or None,
        expires_at=refresh_expires_at,
    )
    db.add(session)
    db.commit()

    expires_in = settings.access_token_expire_minutes * 60
    return access_token, refresh_token, expires_in


def rotate_refresh_session(
    db: Session,
    refresh_token: str,
    *,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> tuple[User, str, str, int]:
    """Verify refresh cookie JWT, revoke the consumed session row, and issue a rotated pair."""
    payload = decode_token(refresh_token, expected_type=TOKEN_TYPE_REFRESH)
    user_id = str(payload["sub"])
    refresh_jti_hash = hash_token_jti(str(payload["jti"]))

    session = db.execute(
        select(AuthSession).where(AuthSession.refresh_jti_hash == refresh_jti_hash)
    ).scalar_one_or_none()

    if session is None or session.revoked_at is not None:
        raise UnauthorizedException("Refresh session is invalid or has been revoked.")

    if _ensure_utc(session.expires_at) <= datetime.now(timezone.utc):
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()
        raise UnauthorizedException("Refresh session has expired. Please sign in again.")

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()
        raise UnauthorizedException("Account is unavailable or deactivated.")

    # Single-use rotation: revoke consumed refresh token immediately
    session.revoked_at = datetime.now(timezone.utc)
    db.flush()

    access_token, new_refresh_token, expires_in = issue_session_tokens(
        db, user, user_agent=user_agent, ip_address=ip_address
    )
    return user, access_token, new_refresh_token, expires_in


def is_access_jti_revoked(db: Session, access_jti: str) -> bool:
    """Return True if the session linked to this access token JTI has been revoked."""
    jti_hash = hash_token_jti(access_jti)
    session = db.execute(
        select(AuthSession).where(AuthSession.access_jti_hash == jti_hash)
    ).scalar_one_or_none()
    if session is None:
        return True
    return session.revoked_at is not None


def revoke_session(
    db: Session,
    *,
    access_jti: Optional[str] = None,
    refresh_token: Optional[str] = None,
) -> None:
    """Revoke any matching auth session(s) in SQLite."""
    now = datetime.now(timezone.utc)
    updated = False

    if access_jti:
        jti_hash = hash_token_jti(access_jti)
        sessions = db.execute(
            select(AuthSession).where(
                AuthSession.access_jti_hash == jti_hash,
                AuthSession.revoked_at.is_(None),
            )
        ).scalars().all()
        for session in sessions:
            session.revoked_at = now
            updated = True

    if refresh_token:
        try:
            payload = decode_token(refresh_token, expected_type=TOKEN_TYPE_REFRESH)
            refresh_hash = hash_token_jti(str(payload["jti"]))
            sessions = db.execute(
                select(AuthSession).where(
                    AuthSession.refresh_jti_hash == refresh_hash,
                    AuthSession.revoked_at.is_(None),
                )
            ).scalars().all()
            for session in sessions:
                session.revoked_at = now
                updated = True
        except UnauthorizedException:
            # Invalid or expired cookie can still be cleared safely on logout
            pass

    if updated:
        db.commit()


def update_user_profile(db: Session, user: User, payload: UserUpdateRequest) -> User:
    """Update only whitelisted profile attributes on the authenticated user."""
    update_data = payload.model_dump(exclude_unset=True)
    allowed_fields = {"full_name", "bio", "avatar_url", "preferred_theme"}
    for field, value in update_data.items():
        if field in allowed_fields:
            setattr(user, field, value)

    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def change_user_password(
    db: Session,
    user: User,
    *,
    current_password: str,
    new_password: str,
    keep_access_jti: Optional[str] = None,
) -> None:
    """Verify current password, store new Argon2id hash, and revoke other active sessions."""
    if not verify_password(current_password, user.password_hash):
        raise UnauthorizedException("Current password is incorrect.")
    if current_password == new_password:
        raise ConflictException("New password must be different from your current password.")

    user.password_hash = hash_password(new_password)
    db.add(user)

    # Revoke all other sessions for security while optionally keeping the active session alive
    keep_hash = hash_token_jti(keep_access_jti) if keep_access_jti else None
    sessions = db.execute(
        select(AuthSession).where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
    ).scalars().all()
    now = datetime.now(timezone.utc)
    for session in sessions:
        if keep_hash and session.access_jti_hash == keep_hash:
            continue
        session.revoked_at = now

    db.commit()
