"""Схемы задач."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from app.models.task import TaskStatus
from app.schemas.common import MAX_ID, reject_null

TaskTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


CategoryId = Annotated[int, Field(ge=1, le=MAX_ID)]


class TaskCreate(BaseModel):
    """Данные для создания задачи; часть полей можно не передавать."""

    model_config = ConfigDict(extra="forbid")

    title: TaskTitle
    description: str | None = None
    status: TaskStatus = TaskStatus.TODO
    priority: int = Field(default=3, ge=1, le=5)
    due_date: date | None = None
    category_id: CategoryId | None = None


class TaskUpdate(BaseModel):
    """Данные для частичного обновления: передаётся любое подмножество полей.

    ``title``, ``status`` и ``priority`` не принимают ``null``: в базе эти
    колонки NOT NULL. ``description``, ``due_date`` и ``category_id``
    допускают ``null`` — он очищает значение.
    """

    model_config = ConfigDict(extra="forbid")

    title: TaskTitle | None = None
    description: str | None = None
    status: TaskStatus | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    due_date: date | None = None
    category_id: CategoryId | None = None
    _reject_null = field_validator("title", "status", "priority")(reject_null)


class TaskStatusUpdate(BaseModel):
    """Данные для отдельной смены статуса."""

    model_config = ConfigDict(extra="forbid")

    status: TaskStatus


class TaskOut(BaseModel):
    """Задача в ответах API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str | None
    status: TaskStatus
    priority: int
    due_date: date | None
    category_id: int | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    reminder_sent_at: datetime | None


class EstimateOut(BaseModel):
    """Прогноз времени выполнения задачи.

    ``source`` — на чём основан прогноз: ``category`` (задачи этой
    категории), ``overall`` (все завершённые задачи) или ``none`` (истории
    нет, прогноз недоступен).
    """

    category_id: int | None
    source: Literal["category", "overall", "none"]
    average_completion_minutes: int | None
    tasks_analyzed: int
