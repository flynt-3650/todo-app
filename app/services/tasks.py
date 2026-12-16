"""Бизнес-логика задач.

Правила смены статуса, выборка с фильтрами и сортировкой, прогноз времени
выполнения.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.task import Task, TaskStatus
from app.schemas.task import EstimateOut, TaskCreate, TaskUpdate
from app.services.exceptions import BadRequestError, NotFoundError
from app.services.reminders import ReminderService

SortField = Literal["created_at", "due_date", "priority", "title"]
SortOrder = Literal["asc", "desc"]


SORT_COLUMNS = {
    "created_at": Task.created_at,
    "due_date": Task.due_date,
    "priority": Task.priority,
    "title": Task.title,
}


@dataclass(frozen=True, slots=True)
class TaskFilters:
    """Фильтры и сортировка списка задач; ``None`` — «не фильтровать»."""

    status: TaskStatus | None = None
    category_id: int | None = None
    priority: int | None = None
    due_before: date | None = None
    due_after: date | None = None
    sort: SortField = "created_at"
    order: SortOrder = "desc"


def apply_status_change(
    task: Task, new_status: TaskStatus, old_status: TaskStatus
) -> None:
    """Согласует ``completed_at`` со статусом задачи.

    Дата завершения ставится при переходе в статус ``done`` и снимается,
    если задачу переоткрыли. Повторная установка того же статуса ничего
    не меняет.
    """
    if new_status == TaskStatus.DONE and old_status != TaskStatus.DONE:
        task.completed_at = datetime.now(UTC)
    elif new_status != TaskStatus.DONE and old_status == TaskStatus.DONE:
        task.completed_at = None


def _as_utc(value: datetime) -> datetime:
    """Приводит время к UTC с таймзоной.

    SQLite хранит даты без таймзоны (они в UTC), PostgreSQL возвращает
    aware-datetime; единый вид нужен для корректной разности.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def average_completion_minutes(tasks: Iterable[Task]) -> int | None:
    """Среднее время от создания до завершения задачи (минуты, округление).

    Возвращает ``None``, если завершённых задач нет. Отрицательные
    интервалы (часы на сервере разошлись) считаются нулевыми.
    """
    durations = [
        max(
            0.0,
            (_as_utc(t.completed_at) - _as_utc(t.created_at)).total_seconds(),
        )
        for t in tasks
        if t.created_at is not None and t.completed_at is not None
    ]
    if not durations:
        return None
    return round(sum(durations) / len(durations) / 60)


async def get_owned(db: AsyncSession, user_id: int, task_id: int) -> Task:
    """Возвращает задачу пользователя или возбуждает NotFoundError."""
    task = await db.get(Task, task_id)
    if task is None or task.user_id != user_id:
        raise NotFoundError("Task not found")
    return task


async def ensure_own_category(
    db: AsyncSession, user_id: int, category_id: int
) -> None:
    """Проверяет, что категория существует и принадлежит пользователю."""
    category = await db.get(Category, category_id)
    if category is None or category.user_id != user_id:
        raise NotFoundError("Category not found")


async def create(
    db: AsyncSession,
    user_id: int,
    payload: TaskCreate,
    reminders: ReminderService,
) -> Task:
    """Создаёт задачу и при наличии срока ставит напоминание."""
    if payload.category_id is not None:
        await ensure_own_category(db, user_id, payload.category_id)
    task = Task(**payload.model_dump(), user_id=user_id)

    apply_status_change(task, task.status, TaskStatus.TODO)
    db.add(task)
    await db.commit()
    await db.refresh(task)
    await reminders.reconcile(task)
    return task


async def list_for_user(
    db: AsyncSession,
    user_id: int,
    filters: TaskFilters,
    page: int,
    page_size: int,
) -> tuple[list[Task], int]:
    """Возвращает страницу задач пользователя и их общее число."""
    conditions = [Task.user_id == user_id]
    if filters.status is not None:
        conditions.append(Task.status == filters.status)
    if filters.category_id is not None:
        conditions.append(Task.category_id == filters.category_id)
    if filters.priority is not None:
        conditions.append(Task.priority == filters.priority)
    if filters.due_before is not None:
        conditions.append(Task.due_date <= filters.due_before)
    if filters.due_after is not None:
        conditions.append(Task.due_date >= filters.due_after)

    base = select(Task).where(*conditions)
    total = await db.scalar(select(func.count()).select_from(base.subquery()))
    column = SORT_COLUMNS[filters.sort]
    direction = column.desc() if filters.order == "desc" else column.asc()

    query = (
        base.order_by(direction, Task.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    tasks = await db.scalars(query)
    return list(tasks.all()), total or 0


async def update(
    db: AsyncSession,
    task: Task,
    payload: TaskUpdate,
    reminders: ReminderService,
) -> Task:
    """Частично обновляет задачу: меняются только переданные поля."""
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise BadRequestError("No fields to update")
    if data.get("category_id") is not None:
        await ensure_own_category(db, task.user_id, data["category_id"])
    old_status = task.status
    due_date_changed = "due_date" in data and data["due_date"] != task.due_date
    for field, value in data.items():
        setattr(task, field, value)
    if "status" in data:
        apply_status_change(task, task.status, old_status)
    if due_date_changed:
        task.reminder_sent_at = None
    await db.commit()
    await db.refresh(task)
    await reminders.reconcile(task)
    return task


async def change_status(
    db: AsyncSession,
    task: Task,
    new_status: TaskStatus,
    reminders: ReminderService,
) -> Task:
    """Меняет статус задачи и согласует дату завершения и напоминание."""
    old_status = task.status
    task.status = new_status
    apply_status_change(task, new_status, old_status)
    await db.commit()
    await db.refresh(task)
    await reminders.reconcile(task)
    return task


async def delete(
    db: AsyncSession, task: Task, reminders: ReminderService
) -> None:
    """Удаляет задачу и снимает её напоминание."""
    task_id, user_id = task.id, task.user_id
    await db.delete(task)
    await db.commit()
    await reminders.cancel(task_id, user_id)


async def estimate(
    db: AsyncSession, user_id: int, category_id: int | None
) -> EstimateOut:
    """Прогнозирует время выполнения задачи по истории пользователя.

    Берутся завершённые задачи с известным временем создания и завершения.
    Если указана категория и в ней есть такая история, прогноз строится по
    ней; иначе — по всем завершённым задачам пользователя.
    """
    completed = await db.scalars(
        select(Task).where(
            Task.user_id == user_id, Task.completed_at.is_not(None)
        )
    )
    tasks = completed.all()
    if category_id is not None:
        in_category = [t for t in tasks if t.category_id == category_id]
        category_avg = average_completion_minutes(in_category)
        if category_avg is not None:
            return EstimateOut(
                category_id=category_id,
                source="category",
                average_completion_minutes=category_avg,
                tasks_analyzed=len(in_category),
            )
    overall_avg = average_completion_minutes(tasks)
    if overall_avg is not None:
        return EstimateOut(
            category_id=category_id,
            source="overall",
            average_completion_minutes=overall_avg,
            tasks_analyzed=len(tasks),
        )
    return EstimateOut(
        category_id=category_id,
        source="none",
        average_completion_minutes=None,
        tasks_analyzed=0,
    )
