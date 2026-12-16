"""Точка входа приложения: создание FastAPI и его жизненный цикл.

Запуск: ``uvicorn app.main:app``. Объект ``app`` создаётся фабрикой
``create_app`` — она позволяет тестам собрать приложение с другой базой
данных и другим клиентом Redis.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes import auth, categories, notifications, tasks, users
from app.core.config import settings
from app.core.redis_client import create_redis_client
from app.db.session import AsyncSessionLocal
from app.services.exceptions import (
    AuthorizationError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceError,
)
from app.services.reminders import ReminderService

logger = logging.getLogger(__name__)

SessionFactory = async_sessionmaker[AsyncSession]


ERROR_STATUS = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    ConflictError: status.HTTP_409_CONFLICT,
    BadRequestError: status.HTTP_400_BAD_REQUEST,
    AuthorizationError: status.HTTP_401_UNAUTHORIZED,
    ForbiddenError: status.HTTP_403_FORBIDDEN,
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Ресурсы, живущие всё время работы сервера.

    При старте подключается Redis, очередь напоминаний восстанавливается
    из базы и запускается фоновый воркер. При остановке воркер корректно
    завершается и соединение с Redis закрывается.
    """
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s"
    )
    redis = app.state.redis_factory()

    await redis.ping()
    app.state.redis = redis
    stop = asyncio.Event()
    try:
        async with app.state.session_factory() as db:
            scheduled = await ReminderService(redis, db).sync()
        logger.info("Напоминаний в очереди после старта: %d", scheduled)
        app.state.reminder_worker = asyncio.create_task(
            ReminderService.run_forever(
                app.state.session_factory,
                redis,
                stop,
                settings.REMINDER_POLL_SECONDS,
            ),
            name="reminder-worker",
        )
        yield
    finally:
        stop.set()
        worker = getattr(app.state, "reminder_worker", None)
        if worker is not None:
            try:
                await worker
            except Exception:
                logger.exception("Воркер напоминаний завершился с ошибкой")
        await redis.aclose()


def create_app(
    session_factory: SessionFactory = AsyncSessionLocal,
    redis_factory: Callable[[], Redis] = create_redis_client,
) -> FastAPI:
    """Создаёт и настраивает приложение.

    ``session_factory`` и ``redis_factory`` — точки внедрения: по умолчанию
    это PostgreSQL и Redis из настроек, а в тестах — временная база
    и поддельный Redis.
    """
    app = FastAPI(
        title=settings.PROJECT_NAME,
        description=settings.DESCRIPTION,
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.session_factory = session_factory
    app.state.redis_factory = redis_factory

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ServiceError)
    async def service_error_handler(
        request: Request, exc: ServiceError
    ) -> JSONResponse:
        """Превращает доменные ошибки бизнес-логики в ответы API."""
        return JSONResponse(
            status_code=ERROR_STATUS[type(exc)], content={"detail": str(exc)}
        )

    @app.get("/", tags=["Health"])
    async def root() -> dict:
        """Возвращает имя проекта и ссылки на документацию и health-check."""
        return {
            "project": settings.PROJECT_NAME,
            "docs": "/docs",
            "health": "/health",
        }

    @app.get("/health", tags=["Health"])
    async def health() -> dict:
        """Проверка, что приложение отвечает (используется в Docker)."""
        return {"status": "ok"}

    app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
    app.include_router(users.router, prefix=settings.API_V1_PREFIX)
    app.include_router(categories.router, prefix=settings.API_V1_PREFIX)
    app.include_router(tasks.router, prefix=settings.API_V1_PREFIX)
    app.include_router(notifications.router, prefix=settings.API_V1_PREFIX)
    return app


app = create_app()
