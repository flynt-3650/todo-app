"""Декларативный базовый класс для всех моделей SQLAlchemy."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Общий Base: через него ``metadata`` собирает все таблицы приложения."""
