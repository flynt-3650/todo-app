"""Бизнес-логика категорий.

Все операции выполняются только над категориями владельца. Чужая
категория обрабатывается так же, как несуществующая (404): это не даёт
узнать по перебору id, какие категории есть у других пользователей.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.schemas.category import CategoryCreate, CategoryUpdate
from app.services.exceptions import BadRequestError, NotFoundError
from app.services.utils import commit_or_conflict

DUPLICATE_NAME = "Category with this name already exists"


async def get_owned(
    db: AsyncSession, user_id: int, category_id: int
) -> Category:
    """Возвращает категорию пользователя или возбуждает NotFoundError."""
    category = await db.get(Category, category_id)
    if category is None or category.user_id != user_id:
        raise NotFoundError("Category not found")
    return category


async def create(
    db: AsyncSession, user_id: int, payload: CategoryCreate
) -> Category:
    """Создаёт категорию; повторное имя в рамках пользователя недопустимо."""
    category = Category(name=payload.name, user_id=user_id)
    db.add(category)
    await commit_or_conflict(db, DUPLICATE_NAME)
    await db.refresh(category)
    return category


async def list_for_user(
    db: AsyncSession, user_id: int, page: int, page_size: int
) -> tuple[list[Category], int]:
    """Возвращает страницу категорий в алфавитном порядке и их общее число."""
    base = select(Category).where(Category.user_id == user_id)
    total = await db.scalar(select(func.count()).select_from(base.subquery()))
    categories = await db.scalars(
        base.order_by(Category.name)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(categories.all()), total or 0


async def rename(
    db: AsyncSession, category: Category, payload: CategoryUpdate
) -> Category:
    """Переименовывает категорию, сохраняя уникальность имени."""
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise BadRequestError("No fields to update")
    category.name = data["name"]
    await commit_or_conflict(db, DUPLICATE_NAME)
    await db.refresh(category)
    return category


async def delete(db: AsyncSession, category: Category) -> None:
    """Удаляет категорию; задачи остаются без категории (SET NULL)."""
    await db.delete(category)
    await db.commit()
