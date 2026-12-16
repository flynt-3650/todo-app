"""Напоминания о сроках задач на базе Redis.

Redis используется в двух ролях:

* **таймеры** — отсортированное множество (sorted set) ``reminders`` служит
  отложенной очередью: score — момент срабатывания (unix time), member —
  ключ задачи. Фоновый воркер забирает из очереди элементы с истёкшим
  сроком;
* **pub/sub** — сработавшее напоминание публикуется в канал пользователя
  ``notifications:{user_id}``, на который подписаны открытые SSE-потоки.

История отправленных напоминаний хранится в списке
``notifications:{user_id}:history``. База данных остаётся источником
правды: при старте очередь восстанавливается из таблицы ``tasks``, поэтому
потеря данных в Redis не приводит к потере напоминаний.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, date, datetime

import anyio
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models.task import Task, TaskStatus
from app.schemas.notification import NotificationOut

logger = logging.getLogger(__name__)


REMINDERS_KEY = "reminders"

MAX_BATCH = 100


def channel_name(user_id: int) -> str:
    """Имя pub/sub-канала пользователя для доставки напоминаний."""
    return f"notifications:{user_id}"


def history_key(user_id: int) -> str:
    """Ключ списка, в котором хранится история отправленных напоминаний."""
    return f"notifications:{user_id}:history"


def _member(task_id: int, user_id: int) -> str:
    """Уникальный ключ задачи в очереди напоминаний."""
    return f"{user_id}:{task_id}"


def reminder_time(due_date: date) -> float:
    """Момент напоминания (unix time): ``REMINDER_HOUR_UTC`` UTC в день срока.

    Если этот момент уже прошёл (задача создана в день дедлайна или
    позже), напоминание сработает на ближайшем обороте воркера.
    """
    moment = datetime(
        due_date.year,
        due_date.month,
        due_date.day,
        settings.REMINDER_HOUR_UTC,
        tzinfo=UTC,
    )
    return moment.timestamp()


@asynccontextmanager
async def open_subscription(
    redis: Redis, user_id: int
) -> AsyncIterator[PubSub]:
    """Подписывается на канал пользователя и отписывается при выходе."""
    pubsub = redis.pubsub()
    channel = channel_name(user_id)
    try:
        await pubsub.subscribe(channel)

        await pubsub.get_message(ignore_subscribe_messages=True, timeout=1)
        yield pubsub
    finally:
        with suppress(RedisError), anyio.CancelScope(shield=True):
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()


class ReminderService:
    """Очередь напоминаний и доставка уведомлений.

    Экземпляр привязан к одному клиенту Redis и одной сессии БД.
    """

    def __init__(self, redis: Redis, db: AsyncSession) -> None:
        self._redis = redis
        self._db = db

    async def schedule(self, task: Task) -> None:
        """Ставит напоминание о задаче или переносит его на новый срок."""
        try:
            await self._redis.zadd(
                REMINDERS_KEY,
                {_member(task.id, task.user_id): reminder_time(task.due_date)},
            )
        except RedisError as exc:
            logger.warning(
                "Не удалось запланировать напоминание (задача %s): %s",
                task.id,
                exc,
            )

    async def cancel(self, task_id: int, user_id: int) -> None:
        """Удаляет напоминание из очереди: задача выполнена или удалена."""
        try:
            await self._redis.zrem(REMINDERS_KEY, _member(task_id, user_id))
        except RedisError as exc:
            logger.warning(
                "Не удалось отменить напоминание (задача %s): %s", task_id, exc
            )

    async def reconcile(self, task: Task) -> None:
        """Приводит очередь в соответствие с задачей после её изменения.

        Напоминание нужно, только если у задачи есть срок, она не выполнена
        и напоминание по этому сроку ещё не отправлялось.
        """
        needed = (
            task.due_date is not None
            and task.status != TaskStatus.DONE
            and task.reminder_sent_at is None
        )
        if needed:
            await self.schedule(task)
        else:
            await self.cancel(task.id, task.user_id)

    async def sync(self) -> int:
        """Восстанавливает очередь из БД; возвращает число задач в очереди."""
        tasks = await self._db.scalars(
            select(Task).where(
                Task.due_date.is_not(None),
                Task.status != TaskStatus.DONE,
                Task.reminder_sent_at.is_(None),
            )
        )
        scheduled = {
            _member(task.id, task.user_id): reminder_time(task.due_date)
            for task in tasks.all()
        }
        if scheduled:
            await self._redis.zadd(REMINDERS_KEY, scheduled)
        return len(scheduled)

    async def fire_due(
        self, now: float | None = None
    ) -> list[NotificationOut]:
        """Забирает из очереди напоминания с истёкшим сроком и отправляет.

        Возвращает список отправленных уведомлений.
        """
        now = time.time() if now is None else now
        members = await self._redis.zrangebyscore(
            REMINDERS_KEY, "-inf", now, start=0, num=MAX_BATCH
        )
        if not members:
            return []
        await self._redis.zrem(REMINDERS_KEY, *members)
        fired = []
        for member in members:
            task_id = int(member.split(":")[1])
            notification = await self._fire_task(task_id, now)
            if notification is not None:
                fired.append(notification)
        return fired

    async def _fire_task(
        self, task_id: int, now: float
    ) -> NotificationOut | None:
        """Отправляет напоминание о задаче, если оно ещё актуально."""
        task = await self._db.get(Task, task_id)
        if (
            task is None
            or task.due_date is None
            or task.status == TaskStatus.DONE
        ):
            return None
        sent_at = datetime.fromtimestamp(now, tz=UTC)

        claim = await self._db.execute(
            update(Task)
            .where(Task.id == task_id, Task.reminder_sent_at.is_(None))
            .values(reminder_sent_at=sent_at)
        )
        await self._db.commit()
        if claim.rowcount != 1:
            return None
        notification = NotificationOut(
            task_id=task.id,
            title=task.title,
            due_date=task.due_date,
            fired_at=sent_at,
        )
        payload = notification.model_dump_json()
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.publish(channel_name(task.user_id), payload)
            pipe.lpush(history_key(task.user_id), payload)
            pipe.ltrim(
                history_key(task.user_id),
                0,
                settings.NOTIFICATIONS_HISTORY_LIMIT - 1,
            )
            pipe.expire(
                history_key(task.user_id), settings.NOTIFICATIONS_HISTORY_TTL
            )
            await pipe.execute()
        logger.info(
            "Напоминание о задаче %s отправлено пользователю %s",
            task.id,
            task.user_id,
        )
        return notification

    async def history(self, user_id: int) -> list[NotificationOut]:
        """Возвращает последние уведомления пользователя (сначала новые)."""
        raw = await self._redis.lrange(history_key(user_id), 0, -1)
        return [NotificationOut.model_validate_json(item) for item in raw]

    @classmethod
    async def run_forever(
        cls,
        session_factory: async_sessionmaker[AsyncSession],
        redis: Redis,
        stop: asyncio.Event,
        poll_interval: float,
    ) -> None:
        """Корутина фонового воркера: работает, пока не взведён ``stop``.

        На каждом такте открывается короткая сессия БД, чтобы не удерживать
        соединение между проверками очереди. Ошибки связи не останавливают
        воркер — он пробует снова на следующем такте.
        """
        while not stop.is_set():
            try:
                async with session_factory() as db:
                    await cls(redis, db).fire_due()
            except (RedisError, SQLAlchemyError, OSError) as exc:
                logger.warning(
                    "Не удалось обработать очередь напоминаний: %s", exc
                )

            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=poll_interval)
