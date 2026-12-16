"""Напоминания о сроках задач: очередь таймеров в Redis и их доставка.

Здесь проверяется бизнес-логика напоминаний (когда задача попадает в
очередь и когда напоминание отправляется) и оба способа доставки —
история и SSE-поток.
"""

import asyncio
import json
import logging
import time
from datetime import date, timedelta

import pytest
from fakeredis.aioredis import FakeRedis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import get_redis
from app.api.routes import notifications as notifications_routes
from app.core.config import settings
from app.main import app
from app.models.task import Task
from app.services.reminders import (
    REMINDERS_KEY,
    ReminderService,
    reminder_time,
)
from tests.sse import EventStream

TODAY = date.today()
TOMORROW = TODAY + timedelta(days=1)
STREAM = "/api/notifications/stream"


async def create_task(client, auth_headers, **extra) -> dict:
    response = await client.post(
        "/api/tasks", json={"title": "Задача", **extra}, headers=auth_headers
    )
    assert response.status_code == 201, response.text
    return response.json()


async def queue(redis) -> dict[str, float]:
    """Текущее содержимое очереди напоминаний: член -> время срабатывания."""
    return dict(await redis.zrange(REMINDERS_KEY, 0, -1, withscores=True))


def due_now() -> float:
    """Момент времени, когда напоминание на сегодня уже наступило."""
    return reminder_time(TODAY) + 1


async def test_task_with_due_date_is_scheduled(client, auth_headers, redis):
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    assert await queue(redis) == {"1:1": reminder_time(TODAY)}


async def test_task_without_due_date_is_not_scheduled(
    client, auth_headers, redis
):
    await create_task(client, auth_headers)
    assert await queue(redis) == {}


async def test_task_created_done_is_not_scheduled(client, auth_headers, redis):
    await create_task(
        client, auth_headers, due_date=TODAY.isoformat(), status="done"
    )
    assert await queue(redis) == {}


async def test_completing_task_removes_reminder(client, auth_headers, redis):
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    response = await client.patch(
        "/api/tasks/1", json={"status": "done"}, headers=auth_headers
    )
    assert response.status_code == 200
    assert await queue(redis) == {}


async def test_deleting_task_removes_reminder(client, auth_headers, redis):
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    response = await client.delete("/api/tasks/1", headers=auth_headers)
    assert response.status_code == 204
    assert await queue(redis) == {}


async def test_clearing_due_date_removes_reminder(client, auth_headers, redis):
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    response = await client.patch(
        "/api/tasks/1", json={"due_date": None}, headers=auth_headers
    )
    assert response.status_code == 200
    assert await queue(redis) == {}


async def test_changing_due_date_reschedules_reminder(
    client, auth_headers, redis
):
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    response = await client.patch(
        "/api/tasks/1",
        json={"due_date": TOMORROW.isoformat()},
        headers=auth_headers,
    )
    assert response.status_code == 200

    assert await queue(redis) == {"1:1": reminder_time(TOMORROW)}


async def test_reopening_task_schedules_reminder_again(
    client, auth_headers, redis
):
    """Задачу выполнили до срока и переоткрыли — напоминание вернулось."""
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    for status in ("done", "todo"):
        response = await client.patch(
            "/api/tasks/1", json={"status": status}, headers=auth_headers
        )
        assert response.status_code == 200
    assert await queue(redis) == {"1:1": reminder_time(TODAY)}


async def test_task_is_saved_even_if_redis_is_down(
    client, auth_headers, broken_redis, caplog
):
    """Задача и её срок хранятся в БД; сбой Redis не должен их терять."""
    app.dependency_overrides[get_redis] = lambda: broken_redis
    with caplog.at_level(logging.WARNING, logger="app.services.reminders"):
        task = await create_task(
            client, auth_headers, due_date=TODAY.isoformat()
        )
    assert task["due_date"] == TODAY.isoformat()
    assert "Не удалось запланировать напоминание" in caplog.text


async def test_task_is_deleted_even_if_redis_is_down(
    client, auth_headers, broken_redis, caplog
):
    """Удаление задачи тоже не должно зависеть от доступности Redis."""
    app.dependency_overrides[get_redis] = lambda: broken_redis
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    with caplog.at_level(logging.WARNING, logger="app.services.reminders"):
        response = await client.delete("/api/tasks/1", headers=auth_headers)
    assert response.status_code == 204
    assert "Не удалось отменить напоминание" in caplog.text


async def test_fire_due_waits_until_reminder_time(
    client, auth_headers, db, redis
):
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    service = ReminderService(redis, db)

    assert await service.fire_due(now=reminder_time(TODAY) - 1) == []
    assert await queue(redis) == {"1:1": reminder_time(TODAY)}

    assert len(await service.fire_due(now=due_now())) == 1
    assert await queue(redis) == {}


async def test_fire_due_publishes_reminder_and_remembers_it(
    client, auth_headers, db, redis
):
    task = await create_task(client, auth_headers, due_date=TODAY.isoformat())
    fired = await ReminderService(redis, db).fire_due(now=due_now())
    assert [(n.task_id, n.title, n.due_date) for n in fired] == [
        (task["id"], "Задача", TODAY)
    ]

    stored = await db.get(Task, task["id"])
    assert stored.reminder_sent_at is not None

    response = await client.get("/api/notifications", headers=auth_headers)
    assert response.status_code == 200
    notification = response.json()[0]
    assert notification["task_id"] == task["id"]
    assert notification["title"] == "Задача"
    assert notification["due_date"] == TODAY.isoformat()


async def test_reminder_is_sent_only_once(client, auth_headers, db, redis):
    """Повторная отправка исключена, даже если элемент снова в очереди."""
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    service = ReminderService(redis, db)
    assert len(await service.fire_due(now=due_now())) == 1
    await redis.zadd(REMINDERS_KEY, {"1:1": 1})
    assert await service.fire_due(now=due_now()) == []

    response = await client.get("/api/notifications", headers=auth_headers)
    assert len(response.json()) == 1


async def test_fire_due_skips_task_deleted_directly_in_db(
    client, auth_headers, db, redis
):
    """Напоминание об удалённой задаче не отправляется."""
    task = await create_task(client, auth_headers, due_date=TODAY.isoformat())
    await db.delete(await db.get(Task, task["id"]))
    await db.commit()
    assert await ReminderService(redis, db).fire_due(now=due_now()) == []
    assert await queue(redis) == {}


async def test_sent_reminder_is_not_restored_by_sync(
    client, auth_headers, db, redis
):
    """После отправки напоминание не возвращается в очередь при старте."""
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    await ReminderService(redis, db).fire_due(now=due_now())
    await redis.flushall()
    assert await ReminderService(redis, db).sync() == 0


async def test_sync_restores_queue_from_database(
    client, auth_headers, second_auth_headers, db, redis
):
    """Redis потерял данные (перезапуск) — очередь строится заново из БД."""
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    await create_task(
        client, auth_headers, due_date=TODAY.isoformat(), status="done"
    )
    await create_task(
        client, second_auth_headers, due_date=TOMORROW.isoformat()
    )
    await redis.flushall()
    assert await queue(redis) == {}

    restored = await ReminderService(redis, db).sync()
    assert restored == 2
    assert await queue(redis) == {
        "1:1": reminder_time(TODAY),
        "2:3": reminder_time(TOMORROW),
    }


async def test_notifications_require_auth(client):
    response = await client.get("/api/notifications")
    assert response.status_code == 401


async def test_notifications_history_isolated_between_users(
    client, auth_headers, second_auth_headers, db, redis
):
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    await ReminderService(redis, db).fire_due(now=due_now())
    own = await client.get("/api/notifications", headers=auth_headers)
    foreign = await client.get(
        "/api/notifications", headers=second_auth_headers
    )
    assert len(own.json()) == 1
    assert foreign.json() == []


async def test_notifications_history_is_trimmed(
    client, auth_headers, db, redis, monkeypatch
):
    """История ограничена по размеру, иначе росла бы бесконечно."""
    monkeypatch.setattr(settings, "NOTIFICATIONS_HISTORY_LIMIT", 2)
    for _ in range(3):
        await create_task(client, auth_headers, due_date=TODAY.isoformat())
    await ReminderService(redis, db).fire_due(now=due_now())

    response = await client.get("/api/notifications", headers=auth_headers)

    assert [n["task_id"] for n in response.json()] == [3, 2]


async def test_notifications_return_503_when_redis_is_down(
    client, auth_headers, broken_redis
):
    app.dependency_overrides[get_redis] = lambda: broken_redis
    response = await client.get("/api/notifications", headers=auth_headers)
    assert response.status_code == 503


async def test_stream_requires_auth(client):
    async with EventStream(app, STREAM, {}) as stream:
        assert stream.status == 401


async def test_stream_returns_503_when_redis_is_down(
    client, auth_headers, broken_redis
):
    app.dependency_overrides[get_redis] = lambda: broken_redis
    async with EventStream(app, STREAM, auth_headers) as stream:
        assert stream.status == 503


async def test_stream_delivers_reminder_to_subscriber(
    client, auth_headers, db, redis
):
    async with EventStream(app, STREAM, auth_headers) as stream:
        assert stream.status == 200
        assert stream.content_type.startswith("text/event-stream")

        connected = await stream.next_event()
        assert connected.event == "connected"
        assert json.loads(connected.data) == {"user_id": 1}

        assert stream.keep_alives == 0

        task = await create_task(
            client, auth_headers, due_date=TODAY.isoformat()
        )
        await ReminderService(redis, db).fire_due(now=due_now())

        reminder = await stream.next_event()
        assert reminder.event == "reminder"
        data = json.loads(reminder.data)
        assert data["task_id"] == task["id"]
        assert data["title"] == "Задача"
        assert data["due_date"] == TODAY.isoformat()

    assert await redis.pubsub_numsub("notifications:1") == [
        ("notifications:1", 0)
    ]


async def test_stream_sends_keep_alive_when_idle(
    client, auth_headers, redis, monkeypatch
):
    """Простаивающее соединение поддерживается комментариями keep-alive."""
    monkeypatch.setattr(notifications_routes, "KEEP_ALIVE_SECONDS", 0.05)
    async with EventStream(app, STREAM, auth_headers) as stream:
        await stream.next_event()
        deadline = time.monotonic() + 3
        while stream.keep_alives < 2 and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        assert stream.keep_alives >= 2


async def test_stream_delivers_only_own_reminders(
    client, auth_headers, second_auth_headers, db, redis
):
    """Каждый подписчик получает напоминания только по своим задачам."""
    async with EventStream(app, STREAM, second_auth_headers) as own_stream:
        await own_stream.next_event()
        async with EventStream(app, STREAM, auth_headers) as other_stream:
            await other_stream.next_event()

            await create_task(
                client, second_auth_headers, due_date=TODAY.isoformat()
            )
            await ReminderService(redis, db).fire_due(now=due_now())

            reminder = await own_stream.next_event()
            assert json.loads(reminder.data)["task_id"] == 1

            with pytest.raises(TimeoutError):
                await other_stream.next_event(timeout=0.3)


class DyingRedis:
    """Redis, который отвечает на ping, но теряет связь при чтении pub/sub."""

    def __init__(self, inner: FakeRedis) -> None:
        self._inner = inner

    async def ping(self) -> bool:
        return True

    def pubsub(self) -> "DyingPubSub":
        return DyingPubSub(self._inner.pubsub())


class DyingPubSub:
    """Подписка, теряющая связь с Redis на первом чтении после подключения.

    Первое чтение — подтверждение подписки — проходит нормально, чтобы
    клиент успел получить событие ``connected``.
    """

    def __init__(self, inner) -> None:
        self._inner = inner
        self._reads = 0

    async def subscribe(self, channel: str) -> None:
        await self._inner.subscribe(channel)

    async def unsubscribe(self, channel: str) -> None:
        await self._inner.unsubscribe(channel)

    async def aclose(self) -> None:
        await self._inner.aclose()

    async def get_message(self, **kwargs):
        self._reads += 1
        if self._reads > 1:
            raise RedisConnectionError("Connection lost")


async def test_stream_ends_gracefully_when_connection_is_lost(
    client, auth_headers, redis, caplog
):
    """Связь с Redis оборвалась после открытия потока: поток завершается сам,
    а не зависает и не роняет приложение."""
    app.dependency_overrides[get_redis] = lambda: DyingRedis(redis)
    with caplog.at_level(
        logging.WARNING, logger="app.api.routes.notifications"
    ):
        async with EventStream(app, STREAM, auth_headers) as stream:
            assert (await stream.next_event()).event == "connected"
            deadline = time.monotonic() + 3
            while not stream.closed and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            assert stream.closed
    assert "Поток уведомлений прерван" in caplog.text


async def test_worker_delivers_reminder_without_manual_trigger(
    client, auth_headers, redis, session_factory
):
    """Напоминание приходит само, без прямого вызова из теста."""
    await create_task(client, auth_headers, due_date=TODAY.isoformat())
    stop = asyncio.Event()
    worker = asyncio.create_task(
        ReminderService.run_forever(
            session_factory, redis, stop, poll_interval=0.01
        )
    )
    try:
        notifications: list[dict] = []
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            response = await client.get(
                "/api/notifications", headers=auth_headers
            )
            notifications = response.json()
            if notifications:
                break
            await asyncio.sleep(0.02)
        assert [n["task_id"] for n in notifications] == [1]
    finally:
        stop.set()

        await asyncio.wait_for(worker, timeout=3)


@pytest.mark.parametrize(
    "outage",
    [RedisConnectionError("Redis is down"), SQLAlchemyError("DB is down")],
    ids=["redis", "database"],
)
async def test_worker_survives_infrastructure_outage(
    redis, session_factory, monkeypatch, caplog, outage
):
    """Ошибка связи на одном такте не должна останавливать воркер."""

    async def failing_fire_due(self, now=None):
        raise outage

    monkeypatch.setattr(ReminderService, "fire_due", failing_fire_due)
    stop = asyncio.Event()
    with caplog.at_level(logging.WARNING, logger="app.services.reminders"):
        worker = asyncio.create_task(
            ReminderService.run_forever(
                session_factory, redis, stop, poll_interval=0.01
            )
        )
        await asyncio.sleep(0.05)
        stop.set()
        await asyncio.wait_for(worker, timeout=3)
    assert "Не удалось обработать очередь напоминаний" in caplog.text
