"""Общие зависимости FastAPI.

Здесь собирается всё, что нужно эндпоинтам: сессия БД, клиент Redis,
сервис напоминаний и текущий пользователь по Bearer-токену.
"""

from collections.abc import AsyncGenerator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.services import auth as auth_service
from app.services.exceptions import AuthorizationError
from app.services.reminders import ReminderService

bearer_scheme = HTTPBearer(auto_error=False)


async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Открывает сессию БД на время запроса и гарантированно закрывает её.

    ``session_factory`` приложения можно подменить (см. ``create_app``),
    поэтому один и тот же код работает и с PostgreSQL, и с тестовой базой.
    """
    async with request.app.state.session_factory() as session:
        yield session


def get_redis(request: Request) -> Redis:
    """Возвращает общий клиент Redis, созданный при старте приложения."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Notifications are unavailable",
        )
    return redis


def get_reminders(
    db: AsyncSession = Depends(get_db), redis: Redis = Depends(get_redis)
) -> ReminderService:
    """Сервис напоминаний, привязанный к сессии и Redis текущего запроса."""
    return ReminderService(redis, db)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Разбирает Bearer-токен и возвращает активного пользователя.

    Любая проблема с токеном (подпись, срок действия, тип) и неактивный
    пользователь дают одинаковый ответ 401 — причина отказа наружу
    не отдаётся.
    """
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        return await auth_service.user_by_token(
            db, credentials.credentials, "access"
        )
    except AuthorizationError:
        raise unauthorized from None
