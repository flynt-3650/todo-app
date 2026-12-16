"""Эндпоинты задач: /api/tasks.

Роуты остаются «тонкими»: разбирают запрос, вызывают сервис и формируют
ответ. Правила бизнеса — в ``app/services/tasks.py``.
"""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_reminders
from app.models.task import Task, TaskStatus
from app.models.user import User
from app.schemas.common import MAX_ID, MAX_PAGE, Page, build_page
from app.schemas.task import (
    EstimateOut,
    TaskCreate,
    TaskOut,
    TaskStatusUpdate,
    TaskUpdate,
)
from app.services import tasks as task_service
from app.services.reminders import ReminderService

router = APIRouter(prefix="/tasks", tags=["Tasks"])


TaskId = Annotated[int, Path(ge=1, le=MAX_ID)]

SortField = Literal["created_at", "due_date", "priority", "title"]
SortOrder = Literal["asc", "desc"]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    reminders: ReminderService = Depends(get_reminders),
) -> Task:
    """Создаёт задачу. При наличии срока задача получает напоминание."""
    return await task_service.create(db, current_user.id, payload, reminders)


@router.get("", response_model=Page[TaskOut])
async def list_tasks(
    status_filter: TaskStatus | None = Query(None, alias="status"),
    category_id: int | None = Query(None, ge=1, le=MAX_ID),
    priority: int | None = Query(None, ge=1, le=5),
    due_before: date | None = None,
    due_after: date | None = None,
    sort: SortField = "created_at",
    order: SortOrder = "desc",
    page: int = Query(1, ge=1, le=MAX_PAGE),
    page_size: int = Query(10, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Page[TaskOut]:
    """Возвращает задачи пользователя с фильтрами, сортировкой и пагинацией."""
    filters = task_service.TaskFilters(
        status=status_filter,
        category_id=category_id,
        priority=priority,
        due_before=due_before,
        due_after=due_after,
        sort=sort,
        order=order,
    )
    tasks, total = await task_service.list_for_user(
        db, current_user.id, filters, page, page_size
    )
    return build_page(tasks, total, page, page_size)


@router.get("/estimate", response_model=EstimateOut)
async def estimate_completion_time(
    category_id: int | None = Query(None, ge=1, le=MAX_ID),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EstimateOut:
    """Прогноз времени выполнения задачи (минуты) по истории пользователя.

    Сначала учитываются завершённые задачи той же категории, при их
    отсутствии — все завершённые задачи пользователя.

    Маршрут объявлен раньше ``/{task_id}``: иначе FastAPI разобрал бы
    ``estimate`` как идентификатор задачи.
    """
    return await task_service.estimate(db, current_user.id, category_id)


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(
    task_id: TaskId,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Task:
    """Возвращает задачу по идентификатору."""
    return await task_service.get_owned(db, current_user.id, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: TaskId,
    payload: TaskUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    reminders: ReminderService = Depends(get_reminders),
) -> Task:
    """Частично обновляет задачу: меняются только переданные поля."""
    task = await task_service.get_owned(db, current_user.id, task_id)
    return await task_service.update(db, task, payload, reminders)


@router.patch("/{task_id}/status", response_model=TaskOut)
async def change_task_status(
    task_id: TaskId,
    payload: TaskStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    reminders: ReminderService = Depends(get_reminders),
) -> Task:
    """Меняет статус задачи; при ``done`` фиксируется дата завершения."""
    task = await task_service.get_owned(db, current_user.id, task_id)
    return await task_service.change_status(
        db, task, payload.status, reminders
    )


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: TaskId,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    reminders: ReminderService = Depends(get_reminders),
) -> None:
    """Удаляет задачу."""
    task = await task_service.get_owned(db, current_user.id, task_id)
    await task_service.delete(db, task, reminders)
