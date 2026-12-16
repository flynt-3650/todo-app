"""Эндпоинты категорий: /api/categories.

Все эндпоинты требуют Bearer-токен и работают только с категориями
текущего пользователя.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.category import Category
from app.models.user import User
from app.schemas.category import CategoryCreate, CategoryOut, CategoryUpdate
from app.schemas.common import MAX_ID, MAX_PAGE, Page, build_page
from app.services import categories as category_service

router = APIRouter(prefix="/categories", tags=["Categories"])

CategoryId = Annotated[int, Path(ge=1, le=MAX_ID)]


@router.post(
    "", response_model=CategoryOut, status_code=status.HTTP_201_CREATED
)
async def create_category(
    payload: CategoryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Category:
    """Создаёт категорию."""
    return await category_service.create(db, current_user.id, payload)


@router.get("", response_model=Page[CategoryOut])
async def list_categories(
    page: int = Query(1, ge=1, le=MAX_PAGE),
    page_size: int = Query(10, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Page[CategoryOut]:
    """Возвращает категории пользователя с пагинацией."""
    categories, total = await category_service.list_for_user(
        db, current_user.id, page, page_size
    )
    return build_page(categories, total, page, page_size)


@router.get("/{category_id}", response_model=CategoryOut)
async def get_category(
    category_id: CategoryId,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Category:
    """Возвращает категорию по идентификатору."""
    return await category_service.get_owned(db, current_user.id, category_id)


@router.patch("/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: CategoryId,
    payload: CategoryUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Category:
    """Переименовывает категорию."""
    category = await category_service.get_owned(
        db, current_user.id, category_id
    )
    return await category_service.rename(db, category, payload)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: CategoryId,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Удаляет категорию. Задачи остаются, но теряют категорию."""
    category = await category_service.get_owned(
        db, current_user.id, category_id
    )
    await category_service.delete(db, category)
