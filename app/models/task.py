"""Модель задачи и её статусы."""

import enum
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base

if TYPE_CHECKING:
    from app.models.category import Category
    from app.models.user import User


class TaskStatus(str, enum.Enum):
    """Статус задачи.

    Наследует ``str``, чтобы значение использовалось как обычная строка
    (например, ``"todo"`` в JSON).
    """

    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


def _enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    """Отдаёт значения членов ('todo'), а не их имена ('TODO'), в базу."""
    return [member.value for member in enum_cls]


class Task(Base):
    """Задача пользователя: название, статус, приоритет, срок и категория."""

    __tablename__ = "tasks"

    __table_args__ = (
        CheckConstraint(
            "status IN ('todo', 'in_progress', 'done')", name="ck_task_status"
        ),
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_task_priority"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)

    status: Mapped[TaskStatus] = mapped_column(
        SAEnum(
            TaskStatus,
            native_enum=False,
            length=16,
            values_callable=_enum_values,
        ),
        default=TaskStatus.TODO,
        server_default="todo",
    )
    priority: Mapped[int] = mapped_column(default=3, server_default="3")
    due_date: Mapped[date | None] = mapped_column(Date, default=None)

    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), default=None
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )

    reminder_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )

    category: Mapped["Category | None"] = relationship(back_populates="tasks")
    user: Mapped["User"] = relationship(back_populates="tasks")
