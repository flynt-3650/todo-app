"""Схемы категорий."""

from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    field_validator,
)

from app.schemas.common import reject_null

CategoryName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class CategoryCreate(BaseModel):
    """Данные для создания категории."""

    model_config = ConfigDict(extra="forbid")

    name: CategoryName


class CategoryUpdate(BaseModel):
    """Данные для переименования: ``name`` не может быть ``null``."""

    model_config = ConfigDict(extra="forbid")

    name: CategoryName | None = None
    _reject_null = field_validator("name")(reject_null)


class CategoryOut(BaseModel):
    """Категория в ответах API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime
