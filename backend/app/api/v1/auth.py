from typing import Optional

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.api.deps import bearer_scheme, get_current_token_payload, get_current_user
from app.core.config import settings
from app.core.exceptions import UnauthorizedException
from app.core.security import (
    TOKEN_TYPE_ACCESS,
    clear_refresh_cookie,
    decode_token,
    set_refresh_cookie,
)
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.user import (
    AuthTokenResponse,
    ChangePasswordRequest,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.services import auth_service

router = APIRouter()


def _client_metadata(request: Request) -> dict[str, Optional[str]]:
    return {
        "user_agent": request.headers.get("user-agent"),
        "ip_address": request.client.host if request.client else None,
    }


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(
    payload: UserRegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = auth_service.register_user(db, payload)
    access_token, refresh_token, expires_in = auth_service.issue_session_tokens(
        db, user, **_client_metadata(request)
    )
    set_refresh_cookie(response, refresh_token)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate user and issue JWT session",
)
def login(
    payload: UserLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = auth_service.authenticate_user(db, str(payload.email), payload.password)
    access_token, refresh_token, expires_in = auth_service.issue_session_tokens(
        db, user, **_client_metadata(request)
    )
    set_refresh_cookie(response, refresh_token)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    summary="Rotate refresh cookie and issue a new access token",
)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    refresh_cookie = request.cookies.get(settings.refresh_cookie_name)
    if not refresh_cookie:
        clear_refresh_cookie(response)
        raise UnauthorizedException("No active refresh session cookie found.")

    try:
        user, access_token, new_refresh_token, expires_in = auth_service.rotate_refresh_session(
            db, refresh_cookie, **_client_metadata(request)
        )
    except UnauthorizedException:
        clear_refresh_cookie(response)
        raise

    set_refresh_cookie(response, new_refresh_token)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke current session and clear refresh cookie",
)
def logout(
    request: Request,
    response: Response,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    access_jti: Optional[str] = None
    if credentials and credentials.credentials:
        try:
            payload = decode_token(credentials.credentials, expected_type=TOKEN_TYPE_ACCESS)
            access_jti = str(payload["jti"])
        except UnauthorizedException:
            access_jti = None

    refresh_cookie = request.cookies.get(settings.refresh_cookie_name)
    auth_service.revoke_session(db, access_jti=access_jti, refresh_token=refresh_cookie)
    clear_refresh_cookie(response)
    return MessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get the currently authenticated user",
)
def get_me(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)


@router.put(
    "/profile",
    response_model=UserResponse,
    summary="Update the currently authenticated user's profile",
)
def update_profile(
    payload: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updated_user = auth_service.update_user_profile(db, current_user, payload)
    return UserResponse.model_validate(updated_user)


@router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Change password and revoke other active sessions",
)
def change_password(
    payload: ChangePasswordRequest,
    token_payload: dict = Depends(get_current_token_payload),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    auth_service.change_user_password(
        db,
        current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        keep_access_jti=str(token_payload.get("jti") or ""),
    )
    return MessageResponse(message="Password updated successfully. Other sessions have been signed out.")
