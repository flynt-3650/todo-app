"""Сквозной тест реальной сборки: API + PostgreSQL + Redis в docker compose.

В отличие от ``test_full_scenario`` здесь ничего не подменено: запросы
идут по настоящему HTTP к контейнеру API, который работает с настоящими
PostgreSQL и Redis. Поэтому тесту нужны Docker и свободный порт 8000, и он
не входит в обычный запуск ``pytest`` (маркер ``docker``):

    docker compose up -d --build --wait
    pytest tests/e2e/test_docker_stack.py --no-cov
"""

import asyncio
import json
import uuid
from contextlib import suppress
from datetime import date, timedelta

import httpx
import pytest

BASE_URL = "http://localhost:8000"
PASSWORD = "Secret123!"

pytestmark = pytest.mark.docker


async def next_data(events: asyncio.Queue) -> str:
    """Отдаёт данные следующего SSE-события, пропуская служебные строки."""
    while True:
        line = await events.get()
        if line.startswith("data: "):
            return line[len("data: ") :]


async def test_reminder_is_delivered_through_real_stack():
    """Напоминание проходит весь путь.

    API → PostgreSQL → воркер → Redis → SSE.
    """

    username = f"user_{uuid.uuid4().hex[:12]}"
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    events: asyncio.Queue = asyncio.Queue()

    async with httpx.AsyncClient(
        base_url=BASE_URL, timeout=20, trust_env=False
    ) as client:
        assert (await client.get("/health")).json() == {"status": "ok"}

        registered = await client.post(
            "/api/auth/register",
            json={
                "first_name": "Иван",
                "last_name": "Иванов",
                "username": username,
                "password": PASSWORD,
            },
        )
        assert registered.status_code == 201, registered.text
        tokens = (
            await client.post(
                "/api/auth/login",
                json={"username": username, "password": PASSWORD},
            )
        ).json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}

        async with client.stream(
            "GET", "/api/notifications/stream", headers=headers
        ) as stream:
            assert stream.status_code == 200

            async def read_lines() -> None:
                async for line in stream.aiter_lines():
                    await events.put(line)

            reader = asyncio.create_task(read_lines())
            try:
                assert (
                    json.loads(await asyncio.wait_for(next_data(events), 10))[
                        "user_id"
                    ]
                    == registered.json()["id"]
                )

                created = await client.post(
                    "/api/tasks",
                    json={"title": "Проверка стека", "due_date": yesterday},
                    headers=headers,
                )
                assert created.status_code == 201, created.text

                reminder = json.loads(
                    await asyncio.wait_for(next_data(events), 20)
                )
                assert reminder["task_id"] == created.json()["id"]
                assert reminder["due_date"] == yesterday
            finally:
                reader.cancel()
                with suppress(asyncio.CancelledError):
                    await reader

        task = (
            await client.get(
                f"/api/tasks/{created.json()['id']}", headers=headers
            )
        ).json()
        assert task["reminder_sent_at"] is not None

        history = (
            await client.get("/api/notifications", headers=headers)
        ).json()
        assert [n["task_id"] for n in history] == [created.json()["id"]]

        invalid = await client.patch(
            f"/api/tasks/{created.json()['id']}",
            json={"title": None},
            headers=headers,
        )
        assert invalid.status_code == 422
