"""Вспомогательные операции слоя сервисов."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.exceptions import ConflictError


async def commit_or_conflict(db: AsyncSession, message: str) -> None:
    """Фиксирует изменения, превращая нарушение ограничений БД в 409.

    Предварительная проверка uniqueness в Python не спасает от гонки двух
    одновременных запросов, поэтому окончательный арбитр — ограничение
    в базе, а его нарушение нужно обработать.
    """
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(message) from exc
