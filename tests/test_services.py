"""Бизнес-правила в чистом виде: без HTTP и без базы.

Правила status/completed_at, расчёт прогноза и время напоминания —
обычные функции над атрибутами задачи, поэтому проверяются напрямую.
"""

import time
from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.models.task import Task, TaskStatus
from app.schemas.task import TaskUpdate
from app.services.reminders import reminder_time
from app.services.tasks import apply_status_change, average_completion_minutes


def make_task(**fields) -> Task:
    """Объект задачи без сессии: правилам нужны только атрибуты."""
    defaults = {
        "id": 1,
        "user_id": 1,
        "title": "Задача",
        "status": TaskStatus.TODO,
    }
    return Task(**{**defaults, **fields})


def at(*clock: int, aware: bool = False) -> datetime:
    """Время внутри января 2026 года: at(1, 10, 30) — 1 января, 10:30.

    ``aware=True`` добавляет таймзону UTC — так даты приходят из PostgreSQL;
    без неё — как из SQLite.
    """
    value = datetime(2026, 1, *clock)
    return value.replace(tzinfo=UTC) if aware else value


def test_completing_task_sets_completed_at():
    task = make_task()
    apply_status_change(task, TaskStatus.DONE, TaskStatus.TODO)
    assert task.completed_at is not None


def test_reopening_task_clears_completed_at():
    task = make_task(completed_at=at(1, 12))
    apply_status_change(task, TaskStatus.TODO, TaskStatus.DONE)
    assert task.completed_at is None


@pytest.mark.parametrize("status", list(TaskStatus))
def test_same_status_keeps_completed_at(status):
    """Повторная установка того же статуса ничего не меняет."""
    task = make_task(completed_at=at(1, 12))
    apply_status_change(task, status, status)
    assert task.completed_at == at(1, 12)


def test_moving_between_active_statuses_keeps_completed_at_none():
    task = make_task()
    apply_status_change(task, TaskStatus.IN_PROGRESS, TaskStatus.TODO)
    assert task.completed_at is None


def test_average_without_completed_tasks_is_none():
    assert average_completion_minutes([]) is None
    assert average_completion_minutes([make_task()]) is None


def test_average_ignores_unfinished_tasks():
    done = make_task(created_at=at(1, 10), completed_at=at(1, 11))
    unfinished = make_task(created_at=at(1, 10), completed_at=None)
    assert average_completion_minutes([done, unfinished]) == 60


def test_average_of_several_tasks():
    first = make_task(created_at=at(1, 10), completed_at=at(1, 11))
    second = make_task(created_at=at(2, 10), completed_at=at(2, 12))
    assert average_completion_minutes([first, second]) == 90


def test_average_is_rounded_to_minutes():
    task = make_task(created_at=at(1, 10), completed_at=at(1, 10, 1, 30))
    assert average_completion_minutes([task]) == 2


def test_average_accepts_mixed_naive_and_aware_datetimes():
    """Смешение видов datetime не должно ронять расчёт."""
    task = make_task(created_at=at(1, 10), completed_at=at(1, 12, aware=True))
    assert average_completion_minutes([task]) == 120


def test_negative_interval_counts_as_zero():
    """Часы разошлись и задача «завершена» раньше создания — это не ошибка."""
    task = make_task(created_at=at(1, 12), completed_at=at(1, 10))
    assert average_completion_minutes([task]) == 0


@pytest.mark.parametrize("hour", [0, 9, 23])
def test_reminder_time_follows_settings(monkeypatch, hour):
    monkeypatch.setattr(settings, "REMINDER_HOUR_UTC", hour)
    expected = datetime(2026, 5, 1, hour, tzinfo=UTC).timestamp()
    assert reminder_time(date(2026, 5, 1)) == expected


def test_reminder_for_past_due_date_is_already_due(monkeypatch):
    """Просроченная задача напоминается на ближайшем обороте воркера."""
    monkeypatch.setattr(settings, "REMINDER_HOUR_UTC", 0)
    assert reminder_time(date.today()) <= time.time()


def test_update_schema_omits_absent_fields():
    """Отсутствующее поле не попадает в dump — оно не будет изменено."""
    assert TaskUpdate.model_validate({}).model_dump(exclude_unset=True) == {}


@pytest.mark.parametrize("field", ["title", "status", "priority"])
def test_update_schema_rejects_null_for_required_columns(field):
    """Колонка NOT NULL: null во входе должен отбиваться валидацией."""
    with pytest.raises(ValidationError):
        TaskUpdate.model_validate({field: None})


def test_update_schema_accepts_null_for_nullable_columns():
    """Описание, срок и категория допускают NULL — null их очищает."""
    payload = {"description": None, "due_date": None, "category_id": None}
    data = TaskUpdate.model_validate(payload)
    assert data.model_dump(exclude_unset=True) == payload
