"""Центральная конфигурация приложения.

Все настройки читаются из переменных окружения и файла ``.env``
(переменные окружения имеют приоритет). Значения по умолчанию рассчитаны
на запуск через docker compose.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Параметры приложения: имена полей совпадают с переменными окружения."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    PROJECT_NAME: str = "TODO API"
    DESCRIPTION: str = "Backend for a task management application (To-Do)"
    API_V1_PREFIX: str = "/api"

    DATABASE_URL: str = "postgresql+asyncpg://todo:todo@localhost:5432/todo"

    REDIS_URL: str = "redis://localhost:6379/0"

    REMINDER_POLL_SECONDS: float = 5.0

    REMINDER_HOUR_UTC: int = 9

    NOTIFICATIONS_HISTORY_LIMIT: int = 50

    NOTIFICATIONS_HISTORY_TTL: int = 7 * 24 * 60 * 60

    SECRET_KEY: str = "dev-secret-key-change-me-to-a-long-random-string"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7


@lru_cache
def get_settings() -> Settings:
    """Возвращает настройки приложения.

    ``lru_cache`` гарантирует один экземпляр на процесс: файл ``.env``
    читается только при первом обращении.
    """
    return Settings()


settings = get_settings()
