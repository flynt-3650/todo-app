"""Сквозной тест: полный сценарий пользователя через весь стек.

Что здесь «по-настоящему»:

* схема базы создаётся миграциями Alembic (запускается настоящий
  ``alembic upgrade head``), а не ``create_all`` по моделям;
* запускается жизненный цикл приложения — включая фоновый воркер
  напоминаний, который сам находит срочные задачи;
* запросы идут через настоящую зависимость ``get_db`` без подмен.

Заменена только инфраструктура: вместо PostgreSQL — временный файл SQLite,
вместо Redis — fakeredis. Поэтому тест работает без Docker.
"""

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from collections.abc import AsyncGenerator
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from fakeredis import FakeServer
from fakeredis.aioredis import FakeRedis
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.main import create_app
from tests.sse import EventStream

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "Secret123!"
STREAM = "/api/notifications/stream"


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    """Создаёт базу в файле настоящими миграциями Alembic."""
    url = f"sqlite+aiosqlite:///{(tmp_path / 'e2e.db').as_posix()}"
    env = {**os.environ, "DATABASE_URL": url, "PYTHONUTF8": "1"}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=PROJECT_ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return url


@pytest_asyncio.fixture
async def e2e_app(database_url, monkeypatch) -> AsyncGenerator[FastAPI, None]:
    """Приложение в боевой сборке: реальные миграции, воркер и ``get_db``."""

    monkeypatch.setattr(settings, "REMINDER_HOUR_UTC", 0)
    monkeypatch.setattr(settings, "REMINDER_POLL_SECONDS", 0.05)
    engine = create_async_engine(database_url)
    server = FakeServer()
    application = create_app(
        session_factory=async_sessionmaker(
            engine, autoflush=False, autocommit=False, expire_on_commit=False
        ),
        redis_factory=lambda: FakeRedis(server=server, decode_responses=True),
    )
    async with application.router.lifespan_context(application):
        yield application
    await engine.dispose()


async def wait_for_history(client: AsyncClient, headers: dict) -> list[dict]:
    """Ждёт, пока фоновый воркер отправит хотя бы одно напоминание."""
    for _ in range(200):
        history = (
            await client.get("/api/notifications", headers=headers)
        ).json()
        if history:
            return history
        await asyncio.sleep(0.05)
    raise AssertionError("Напоминание не пришло за 10 секунд")


async def test_full_user_scenario(e2e_app, database_url):
    today = date.today()
    tomorrow = (today + timedelta(days=1)).isoformat()
    transport = ASGITransport(app=e2e_app)
    async with AsyncClient(
        transport=transport, base_url="http://e2e"
    ) as client:
        assert e2e_app.dependency_overrides == {}

        health = await client.get("/health")
        assert health.status_code == 200
        assert (await client.get("/api/tasks")).status_code == 401

        creds = {
            "first_name": "Иван",
            "last_name": "Иванов",
            "username": "ivan",
            "password": PASSWORD,
        }
        assert (
            await client.post("/api/auth/register", json=creds)
        ).status_code == 201
        tokens = (
            await client.post(
                "/api/auth/login",
                json={"username": "ivan", "password": PASSWORD},
            )
        ).json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        assert (await client.get("/api/users/me", headers=headers)).json()[
            "username"
        ] == "ivan"

        category = (
            await client.post(
                "/api/categories", json={"name": "Работа"}, headers=headers
            )
        ).json()
        overdue = (
            await client.post(
                "/api/tasks",
                json={
                    "title": "Сдать итоговый проект",
                    "priority": 5,
                    "due_date": today.isoformat(),
                    "category_id": category["id"],
                },
                headers=headers,
            )
        ).json()
        history = await wait_for_history(client, headers)
        assert [n["task_id"] for n in history] == [overdue["id"]]

        async with EventStream(e2e_app, STREAM, headers) as stream:
            connected = await stream.next_event()
            assert connected.event == "connected"
            live = (
                await client.post(
                    "/api/tasks",
                    json={
                        "title": "Позвонить заказчику",
                        "due_date": today.isoformat(),
                    },
                    headers=headers,
                )
            ).json()
            reminder = await stream.next_event(timeout=10)
            assert reminder.event == "reminder"
            assert json.loads(reminder.data)["task_id"] == live["id"]

        updated = await client.patch(
            f"/api/tasks/{live['id']}",
            json={"title": "Позвонить завтра", "due_date": tomorrow},
            headers=headers,
        )
        assert updated.json()["title"] == "Позвонить завтра"
        assert updated.json()["priority"] == 3
        done = await client.patch(
            f"/api/tasks/{live['id']}/status",
            json={"status": "done"},
            headers=headers,
        )
        assert done.json()["completed_at"] is not None

        listing = await client.get(
            "/api/tasks", params={"status": "done"}, headers=headers
        )
        assert [t["id"] for t in listing.json()["items"]] == [live["id"]]

        estimate = await client.get("/api/tasks/estimate", headers=headers)
        assert estimate.json()["source"] == "overall"
        assert estimate.json()["tasks_analyzed"] == 1

        changed = await client.post(
            "/api/auth/change-password",
            json={
                "current_password": PASSWORD,
                "new_password": "NewSecret456!",
            },
            headers=headers,
        )
        assert changed.status_code == 200
        new_headers = {
            "Authorization": f"Bearer {changed.json()['access_token']}"
        }
        assert (
            await client.get("/api/users/me", headers=new_headers)
        ).status_code == 200
        old_login = await client.post(
            "/api/auth/login", json={"username": "ivan", "password": PASSWORD}
        )
        assert old_login.status_code == 401

        assert (
            await client.delete(
                f"/api/tasks/{overdue['id']}", headers=new_headers
            )
        ).status_code == 204
        assert (
            await client.get(
                f"/api/tasks/{overdue['id']}", headers=new_headers
            )
        ).status_code == 404

    path = database_url.rsplit(":///", 1)[1]

    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "select version_num from alembic_version"
        ).fetchone() == ("0002",)
        assert db.execute("select count(*) from users").fetchone() == (1,)

        rows = db.execute(
            "select title, status, completed_at is not null from tasks"
        ).fetchall()
        assert rows == [("Позвонить завтра", "done", 1)]
        assert db.execute("select count(*) from categories").fetchone() == (1,)
