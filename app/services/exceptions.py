"""Доменные ошибки бизнес-логики.

Слой сервисов ничего не знает о HTTP: вместо ``HTTPException`` он
возбуждает эти исключения, а ``app/main.py`` превращает их в ответы API.
Текст исключения попадает в поле ``detail`` ответа.
"""


class ServiceError(Exception):
    """Базовый класс ошибок бизнес-логики."""


class NotFoundError(ServiceError):
    """Объект не найден или недоступен текущему пользователю (404)."""


class ConflictError(ServiceError):
    """Нарушено ограничение уникальности (409)."""


class BadRequestError(ServiceError):
    """Запрос корректен по форме, но бессмыслен по смыслу (400)."""


class AuthorizationError(ServiceError):
    """Неверные учётные данные или токен (401)."""


class ForbiddenError(ServiceError):
    """Действие запрещено этому пользователю (403)."""
