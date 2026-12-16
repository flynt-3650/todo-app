"""Общие части схем: границы числовых полей и постраничный ответ."""

import math
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationInfo

MAX_ID = 2**31 - 1

MAX_PAGE = 1_000_000

T = TypeVar("T")


def reject_null(value: object, info: ValidationInfo) -> object:
    """Валидатор полей для PATCH: ``null`` запрещён, отсутствие поля — нет.

    В моделях частичного обновления поля имеют значение по умолчанию, иначе
    их пришлось бы передавать в каждом запросе. Явный ``null`` при этом
    прошёл бы валидацию типа и упал бы на NOT NULL ограничении базы.
    """
    if value is None:
        raise ValueError(
            f"{info.field_name} must not be null, omit it instead"
        )
    return value


class Page(BaseModel, Generic[T]):
    """Страница списка с метаданными пагинации."""

    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


def build_page(items: list, total: int, page: int, page_size: int) -> Page:
    """Собирает страницу: ``items`` — одна страница, ``total`` — все записи."""
    return Page(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size) if total else 0,
    )
