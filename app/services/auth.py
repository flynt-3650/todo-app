"""Бизнес-логика аутентификации: регистрация, вход, токены, смена пароля."""

import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import ChangePasswordRequest, LoginRequest, TokenPair
from app.schemas.user import UserCreate
from app.services.exceptions import (
    AuthorizationError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
)
from app.services.utils import commit_or_conflict

USERNAME_TAKEN = "Username already registered"


async def register(db: AsyncSession, payload: UserCreate) -> User:
    """Создаёт пользователя с уникальным логином."""
    taken = await db.scalar(
        select(User).where(User.username == payload.username)
    )
    if taken is not None:
        raise ConflictError(USERNAME_TAKEN)
    user = User(
        first_name=payload.first_name,
        last_name=payload.last_name,
        username=payload.username,
        hashed_password=await hash_password(payload.password),
    )
    db.add(user)

    await commit_or_conflict(db, USERNAME_TAKEN)
    await db.refresh(user)
    return user


def issue_tokens(user: User) -> TokenPair:
    """Выдаёт пару access + refresh токенов для пользователя."""
    return TokenPair(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
    )


async def authenticate(db: AsyncSession, payload: LoginRequest) -> User:
    """Проверяет логин и пароль.

    Неверный пароль и неизвестный логин дают одинаковый ответ, чтобы по
    реакции API нельзя было узнать, какие логины зарегистрированы.
    """
    user = await db.scalar(
        select(User).where(User.username == payload.username)
    )
    if user is None or not await verify_password(
        payload.password, user.hashed_password
    ):
        raise AuthorizationError("Incorrect username or password")
    if not user.is_active:
        raise ForbiddenError("User is deactivated")
    return user


async def user_by_token(db: AsyncSession, token: str, token_type: str) -> User:
    """Возвращает активного пользователя по JWT указанного типа.

    ``token_type`` — ``"access"`` или ``"refresh"``: refresh-токен не
    подходит для доступа к API, а access — для обмена на новую пару.
    """
    invalid = AuthorizationError("Invalid token")
    try:
        claims = decode_token(token)
        user_id = int(claims["sub"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise invalid from None
    if claims.get("type") != token_type:
        raise invalid
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise invalid
    return user


async def change_password(
    db: AsyncSession, user: User, payload: ChangePasswordRequest
) -> TokenPair:
    """Меняет пароль после проверки текущего и выдаёт новую пару токенов."""
    if not await verify_password(
        payload.current_password, user.hashed_password
    ):
        raise BadRequestError("Current password is incorrect")
    user.hashed_password = await hash_password(payload.new_password)
    await db.commit()
    return issue_tokens(user)
