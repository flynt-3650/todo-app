"""Эндпоинты аутентификации: /api/auth."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RefreshRequest,
    TokenPair,
)
from app.schemas.user import UserCreate, UserOut
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/register", response_model=UserOut, status_code=status.HTTP_201_CREATED
)
async def register(
    payload: UserCreate, db: AsyncSession = Depends(get_db)
) -> User:
    """Регистрирует пользователя и возвращает его профиль."""
    return await auth_service.register(db, payload)


@router.post("/login", response_model=TokenPair)
async def login(
    payload: LoginRequest, db: AsyncSession = Depends(get_db)
) -> TokenPair:
    """Входит в систему и выдаёт пару access + refresh токенов."""
    user = await auth_service.authenticate(db, payload)
    return auth_service.issue_tokens(user)


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    payload: RefreshRequest, db: AsyncSession = Depends(get_db)
) -> TokenPair:
    """Обменивает refresh-токен на новую пару токенов."""
    user = await auth_service.user_by_token(
        db, payload.refresh_token, "refresh"
    )
    return auth_service.issue_tokens(user)


@router.post("/change-password", response_model=TokenPair)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TokenPair:
    """Меняет пароль, проверив текущий, и выдаёт новую пару токенов."""
    return await auth_service.change_password(db, current_user, payload)
