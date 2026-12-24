from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import UserResponse, UserUpdateRequest
from app.services import auth_service

router = APIRouter()


@router.get("/me", response_model=UserResponse, summary="Get current user profile")
def get_current_user_profile(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)


@router.patch("/me", response_model=UserResponse, summary="Update current user profile")
@router.put("/me", response_model=UserResponse, include_in_schema=False)
def update_current_user_profile(
    payload: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updated = auth_service.update_user_profile(db, current_user, payload)
    return UserResponse.model_validate(updated)
