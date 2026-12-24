"""Security primitives: Argon2id password hashing, JWT issuance/verification, and cookies."""

from datetime import datetime, timedelta, timezone
import hashlib
import uuid
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError, VerificationError
from fastapi import Response
import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from app.core.config import settings
from app.core.exceptions import UnauthorizedException

# OWASP-aligned Argon2id password hasher
_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,  # 64 MiB
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

# Precomputed valid Argon2id hash used to equalize timing when login email does not exist
_DUMMY_HASH = _password_hasher.hash("dummy-timing-equalizer-value-do-not-use")

TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against its stored Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_verify_password(plain_password: str) -> None:
    """Run Argon2id verification against a dummy hash to reduce email-enumeration timing leaks."""
    verify_password(plain_password, _DUMMY_HASH)


def password_needs_rehash(password_hash: str) -> bool:
    """Check whether an existing hash should be upgraded to current Argon2id parameters."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def hash_token_jti(jti: str) -> str:
    """Store only SHA-256 digests of token IDs (jti) in SQLite."""
    return hashlib.sha256(jti.encode("utf-8")).hexdigest()


def _create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    extra_claims: dict[str, Any] | None = None,
) -> tuple[str, str, datetime]:
    secret_key = settings.require_secret_key()
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    jti = str(uuid.uuid4())

    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)

    encoded = jwt.encode(payload, secret_key, algorithm=settings.jwt_algorithm)
    return encoded, jti, expires_at


def create_access_token(user_id: str, role: str) -> tuple[str, str, datetime]:
    """Create a short-lived signed JWT access token."""
    return _create_token(
        subject=user_id,
        token_type=TOKEN_TYPE_ACCESS,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
        extra_claims={"role": role},
    )


def create_refresh_token(user_id: str) -> tuple[str, str, datetime]:
    """Create a longer-lived signed JWT refresh token stored in an HttpOnly cookie."""
    return _create_token(
        subject=user_id,
        token_type=TOKEN_TYPE_REFRESH,
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    """Decode and validate a JWT signature, expiry, required claims, and token type."""
    secret_key = settings.require_secret_key()
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "type", "jti", "exp", "iat"]},
        )
    except ExpiredSignatureError as exc:
        raise UnauthorizedException("Authentication token has expired.") from exc
    except InvalidTokenError as exc:
        raise UnauthorizedException("Invalid authentication token.") from exc

    if payload.get("type") != expected_type:
        raise UnauthorizedException("Invalid authentication token type.")

    return payload


def set_refresh_cookie(response: Response, refresh_token: str) -> None:
    """Attach the refresh token inside a scoped HttpOnly cookie."""
    max_age = settings.refresh_token_expire_days * 24 * 60 * 60
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=settings.api_prefix,
    )


def clear_refresh_cookie(response: Response) -> None:
    """Remove the HttpOnly refresh token cookie on logout or failed refresh."""
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=settings.api_prefix,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )
