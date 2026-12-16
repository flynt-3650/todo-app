"""Хеширование паролей и работа с JWT.

bcrypt намеренно медленный, поэтому хеширование и проверка пароля
выполняются в отдельном потоке через ``asyncio.to_thread`` и не блокируют
цикл событий, пока обрабатываются остальные запросы.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings


def _hash(password: str) -> str:
    """Синхронное хеширование пароля со случайной солью (для потока)."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def _verify(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


async def hash_password(password: str) -> str:
    """Вычисляет bcrypt-хеш пароля, не блокируя цикл событий."""
    return await asyncio.to_thread(_hash, password)


async def verify_password(password: str, hashed: str) -> bool:
    """Сверяет пароль с хешем, не блокируя цикл событий."""
    return await asyncio.to_thread(_verify, password, hashed)


def _create_token(
    subject: str, token_type: str, expires_delta: timedelta
) -> str:
    """Подписывает JWT: ``sub`` — id пользователя, ``iat``/``exp`` — в UTC."""
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    return jwt.encode(
        payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM
    )


def create_access_token(subject: str) -> str:
    """Выдаёт короткоживущий токен для доступа к API."""
    minutes = settings.ACCESS_TOKEN_EXPIRE_MINUTES
    return _create_token(subject, "access", timedelta(minutes=minutes))


def create_refresh_token(subject: str) -> str:
    """Выдаёт долгоживущий токен для обмена на новую пару токенов."""
    days = settings.REFRESH_TOKEN_EXPIRE_DAYS
    return _create_token(subject, "refresh", timedelta(days=days))


def decode_token(token: str) -> dict:
    """Проверяет подпись и срок действия токена.

    Алгоритм задан явно, поэтому токен, подписанный другим способом
    (в том числе с ``alg=none``), не пройдёт проверку. При любой проблеме
    возбуждается ``jwt.PyJWTError``.
    """
    return jwt.decode(
        token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
    )
