"""Создание клиента Redis."""

from redis.asyncio import Redis

from app.core.config import settings


def create_redis_client() -> Redis:
    """Создаёт клиент с пулом соединений (само подключение ленивое).

    ``decode_responses=True`` позволяет работать со строками вместо bytes.
    """
    return Redis.from_url(settings.REDIS_URL, decode_responses=True)
