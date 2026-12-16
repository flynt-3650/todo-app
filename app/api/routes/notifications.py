"""Уведомления о напоминаниях: /api/notifications.

Напоминания доставляются двумя способами: история отправленных приходит
обычным GET, а новые — потоком server-sent events (SSE), который читает
сообщения из pub/sub-канала пользователя в Redis.
"""

import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_redis
from app.models.user import User
from app.schemas.notification import NotificationOut
from app.services.reminders import ReminderService, open_subscription

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/notifications", tags=["Notifications"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}

KEEP_ALIVE_SECONDS = 15.0


def _sse(event: str, data: str) -> str:
    """Форматирует одно server-sent событие."""
    return f"event: {event}\ndata: {data}\n\n"


async def _events(pubsub: PubSub, user_id: int) -> AsyncIterator[str]:
    """Бесконечный генератор SSE-событий для одного подписчика.

    ``get_message`` ждёт сообщение не дольше ``KEEP_ALIVE_SECONDS``: если
    ничего не пришло, отправляется комментарий keep-alive, и соединение
    не простаивает без данных.
    """
    yield _sse("connected", json.dumps({"user_id": user_id}))
    while True:
        message = await pubsub.get_message(
            ignore_subscribe_messages=True, timeout=KEEP_ALIVE_SECONDS
        )
        if message is None:
            yield ": keep-alive\n\n"
        else:
            yield _sse("reminder", message["data"])


async def _ensure_redis(redis: Redis) -> None:
    """Проверяет связь с Redis до начала работы и отвечает 503 при сбое."""
    try:
        await redis.ping()
    except RedisError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Notifications are unavailable",
        ) from exc


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> list[NotificationOut]:
    """Возвращает историю отправленных напоминаний (сначала новые)."""
    await _ensure_redis(redis)
    return await ReminderService(redis, db).history(current_user.id)


@router.get("/stream")
async def stream_notifications(
    current_user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
) -> StreamingResponse:
    """Поток напоминаний в реальном времени (server-sent events).

    Соединение остаётся открытым, пока клиент не отключится. Сначала
    приходит событие ``connected``, затем события ``reminder`` с JSON-данными
    уведомления.
    """

    await _ensure_redis(redis)

    async def stream() -> AsyncIterator[str]:
        try:
            async with open_subscription(redis, current_user.id) as pubsub:
                async for event in _events(pubsub, current_user.id):
                    yield event
        except RedisError as exc:
            logger.warning("Поток уведомлений прерван: %s", exc)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
