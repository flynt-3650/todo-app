"""Схемы уведомлений о напоминаниях."""

from datetime import date, datetime

from pydantic import BaseModel


class NotificationOut(BaseModel):
    """Напоминание о задаче, отправленное пользователю."""

    task_id: int
    title: str
    due_date: date
    fired_at: datetime
