"""Общие фикстуры тестов.

Каждый тест получает «чистый мир»: свою базу в памяти (SQLite через
aiosqlite, схема создаётся по моделям) и свой поддельный Redis. Поэтому
``pytest`` запускается без PostgreSQL, Redis и Docker.
"""

import functools
from collections.abc import AsyncGenerator

import bcrypt
import pytest
import pytest_asyncio
from fakeredis import FakeServer
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db, get_redis
from app.db.base_class import Base
from app.main import app

SessionFactory = async_sessionmaker[AsyncSession]


@pytest.fixture(autouse=True)
def fast_bcrypt(monkeypatch):
    """Снижает стоимость bcrypt на время теста.

    Полная стоимость (12 раундов) — около 0,25 с на хеш, на сотню тестов
    это минуты. Алгоритм не меняется, меняется только число раундов, так
    что проверки паролей остаются осмысленными.
    """
    monkeypatch.setattr(
        bcrypt, "gensalt", functools.partial(bcrypt.gensalt, rounds=4)
    )


@pytest_asyncio.fixture
async def session_factory() -> AsyncGenerator[SessionFactory, None]:
    """Фабрика сессий поверх пустой базы в памяти."""
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(
        engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    await engine.dispose()


@pytest_asyncio.fixture
async def db(
    session_factory: SessionFactory,
) -> AsyncGenerator[AsyncSession, None]:
    """Сессия, через которую тест читает и правит базу напрямую."""
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def redis() -> AsyncGenerator[FakeRedis, None]:
    """Поддельный Redis: тот же интерфейс, что у настоящего клиента."""
    client = FakeRedis(server=FakeServer(), decode_responses=True)
    yield client
    await client.flushall()
    await client.aclose()


@pytest_asyncio.fixture
async def client(
    db: AsyncSession, redis: FakeRedis
) -> AsyncGenerator[AsyncClient, None]:
    """HTTP-клиент, который обращается к приложению напрямую, без сети."""

    async def override_get_db():

        yield db

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = lambda: redis
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport, base_url="http://test"
        ) as http:
            yield http
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def user_payload() -> dict:
    """Корректные данные регистрации."""
    return {
        "first_name": "Иван",
        "last_name": "Иванов",
        "username": "ivan",
        "password": "Secret123!",
    }


async def register_and_login(
    client: AsyncClient, username: str
) -> dict[str, str]:
    """Регистрирует пользователя и возвращает заголовок с Bearer-токеном."""
    await client.post(
        "/api/auth/register",
        json={
            "first_name": "Тест",
            "last_name": "Тестов",
            "username": username,
            "password": "Secret123!",
        },
    )
    response = await client.post(
        "/api/auth/login",
        json={"username": username, "password": "Secret123!"},
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient) -> dict[str, str]:
    """Заголовки первого пользователя (ivan)."""
    return await register_and_login(client, "ivan")


@pytest_asyncio.fixture
async def second_auth_headers(client: AsyncClient) -> dict[str, str]:
    """Заголовки второго пользователя (petr) — для проверки изоляции данных."""
    return await register_and_login(client, "petr")


@pytest.fixture
def broken_redis() -> object:
    """Заглушка вместо Redis: каждое обращение падает, как при обрыве связи."""

    class BrokenRedis:
        def __getattr__(self, name):
            async def fail(*args, **kwargs):
                raise RedisConnectionError(f"Redis is down ({name})")

            return fail

    return BrokenRedis()
