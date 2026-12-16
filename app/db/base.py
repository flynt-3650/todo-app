"""Собирает модели в одном месте.

Alembic импортирует ``Base`` отсюда. Импорты моделей ниже нужны, чтобы их
таблицы попали в ``Base.metadata`` до выполнения миграций.
"""

from app.db.base_class import Base
from app.models.category import Category
from app.models.task import Task
from app.models.user import User

__all__ = ["Base", "Category", "Task", "User"]
