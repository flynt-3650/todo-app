"""Жизненный цикл приложения: запуск и корректная остановка ресурсов."""

import asyncio
import logging

import pytest
from fakeredis import FakeServer
from fakeredis.aioredis import FakeRedis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.main import create_app
from app.services.reminders import ReminderService


def make_redis() -> FakeRedis:
    """Свежий поддельный Redis: lifespan закроет его при остановке."""
    return FakeRedis(server=FakeServer(), decode_responses=True)


async def test_app_does_not_start_without_redis(session_factory, broken_redis):
    """Без Redis приложение не стартует: лучше упасть сразу, чем работать
    наполовину — docker compose перезапустит его, когда Redis появится."""
    application = create_app(
        session_factory=session_factory, redis_factory=lambda: broken_redis
    )
    with pytest.raises(RedisConnectionError):
        async with application.router.lifespan_context(application):
            pytest.fail("Приложение не должно стартовать без Redis")


async def test_app_starts_and_stops_worker(session_factory):
    """При старте запускается воркер, при остановке он завершается."""
    application = create_app(
        session_factory=session_factory, redis_factory=make_redis
    )
    async with application.router.lifespan_context(application):
        assert not application.state.reminder_worker.done()
    assert application.state.reminder_worker.done()


async def test_worker_failure_on_shutdown_is_logged(
    session_factory, monkeypatch, caplog
):
    """Ошибка воркера не должна ломать остановку приложения."""

    async def crash(cls, *args):
        raise RuntimeError("boom")

    monkeypatch.setattr(ReminderService, "run_forever", classmethod(crash))
    application = create_app(
        session_factory=session_factory, redis_factory=make_redis
    )
    with caplog.at_level(logging.ERROR, logger="app.main"):
        async with application.router.lifespan_context(application):
            await asyncio.sleep(0)
    assert "Воркер напоминаний завершился с ошибкой" in caplog.text


def test_redis_client_uses_configured_url(monkeypatch):
    """Клиент создаётся из REDIS_URL и подключается лениво."""
    from app.core.config import settings
    from app.core.redis_client import create_redis_client

    monkeypatch.setattr(settings, "REDIS_URL", "redis://cache:6380/2")
    options = create_redis_client().connection_pool.connection_kwargs
    assert (options["host"], options["port"], options["db"]) == (
        "cache",
        6380,
        2,
    )
    assert options["decode_responses"] is True


def test_all_models_are_registered_for_migrations():
    """Alembic берёт таблицы из ``Base.metadata`` — там нужны все модели."""
    from app.db import base

    assert set(base.Base.metadata.tables) == {"users", "categories", "tasks"}


async def test_redis_dependency_answers_503_without_lifespan(
    client, auth_headers
):
    """Жизненный цикл не запускался (клиента Redis нет) — честный ответ 503."""
    from app.api.deps import get_redis
    from app.main import app

    app.dependency_overrides.pop(get_redis)
    response = await client.get("/api/notifications", headers=auth_headers)
    assert response.status_code == 503
