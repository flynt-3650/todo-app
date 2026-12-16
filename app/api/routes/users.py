"""Эндпоинт профиля текущего пользователя: /api/users."""

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.user import UserOut

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_current_user)) -> User:
    """Возвращает профиль текущего аутентифицированного пользователя."""
    return current_user
