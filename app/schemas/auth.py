"""Схемы аутентификации: запросы с учётными данными и пара токенов."""

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Логин и пароль для входа."""

    model_config = ConfigDict(extra="forbid")

    username: str
    password: str


class RefreshRequest(BaseModel):
    """Refresh-токен, на который обменивается новая пара токенов."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str


class ChangePasswordRequest(BaseModel):
    """Смена пароля: нужен действующий пароль и новый пароль."""

    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class TokenPair(BaseModel):
    """Пара токенов, которую получает клиент после входа или обновления."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
