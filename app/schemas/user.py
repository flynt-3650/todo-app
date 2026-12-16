"""Схемы пользователя: регистрация на входе, профиль на выходе."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

PersonName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]


class UserCreate(BaseModel):
    """Данные регистрации. Пароль принимается, но наружу не отдаётся."""

    model_config = ConfigDict(extra="forbid")

    first_name: PersonName
    last_name: PersonName

    username: str = Field(
        min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$"
    )
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    """Профиль пользователя в ответах API — без хеша пароля."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    username: str
    is_active: bool
    created_at: datetime
