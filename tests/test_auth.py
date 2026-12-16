"""Эндпоинты /api/auth и /api/users: регистрация, токены, смена пароля."""

import jwt
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, verify_password
from app.models.user import User


async def test_root_lists_links(client):
    response = await client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "project": "TODO API",
        "docs": "/docs",
        "health": "/health",
    }


async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_register_returns_user(client, user_payload):
    response = await client.post("/api/auth/register", json=user_payload)
    assert response.status_code == 201
    data = response.json()
    assert data["username"] == "ivan"
    assert data["first_name"] == "Иван"
    assert "password" not in data
    assert "hashed_password" not in data
    assert data["is_active"] is True


async def test_register_trims_names(client, user_payload):
    """Пробелы по краям имён — это опечатка, а не часть имени."""
    user_payload["first_name"] = "  Иван "
    response = await client.post("/api/auth/register", json=user_payload)
    assert response.status_code == 201
    assert response.json()["first_name"] == "Иван"


async def test_register_duplicate_username(client, user_payload):
    await client.post("/api/auth/register", json=user_payload)
    response = await client.post("/api/auth/register", json=user_payload)
    assert response.status_code == 409


async def test_register_validation_error(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "first_name": "A",
            "last_name": "B",
            "username": "ab",
            "password": "123",
        },
    )
    assert response.status_code == 422


async def test_register_rejects_unknown_field(client, user_payload):
    """Поле, которого нет в схеме, — вероятная опечатка клиента."""
    response = await client.post(
        "/api/auth/register", json={**user_payload, "is_active": False}
    )
    assert response.status_code == 422


async def test_login_ok(client, user_payload):
    await client.post("/api/auth/register", json=user_payload)
    response = await client.post(
        "/api/auth/login",
        json={"username": "ivan", "password": "Secret123!"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["access_token"] != data["refresh_token"]


async def test_login_wrong_password(client, user_payload):
    await client.post("/api/auth/register", json=user_payload)
    response = await client.post(
        "/api/auth/login",
        json={"username": "ivan", "password": "WrongPass1!"},
    )
    assert response.status_code == 401


async def test_login_unknown_user(client):
    response = await client.post(
        "/api/auth/login",
        json={"username": "ghost", "password": "Secret123!"},
    )
    assert response.status_code == 401


async def test_login_deactivated_user(client, user_payload, db):
    await client.post("/api/auth/register", json=user_payload)
    user = await db.scalar(select(User).where(User.username == "ivan"))
    user.is_active = False
    await db.commit()
    response = await client.post(
        "/api/auth/login",
        json={"username": "ivan", "password": "Secret123!"},
    )
    assert response.status_code == 403


async def test_me_requires_auth(client):
    response = await client.get("/api/users/me")
    assert response.status_code == 401


async def test_me(client, auth_headers):
    response = await client.get("/api/users/me", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["username"] == "ivan"


async def test_me_invalid_token(client):
    response = await client.get(
        "/api/users/me", headers={"Authorization": "Bearer not-a-token"}
    )
    assert response.status_code == 401


async def test_me_rejects_token_of_deactivated_user(client, auth_headers, db):
    user = await db.get(User, 1)
    user.is_active = False
    await db.commit()
    response = await client.get("/api/users/me", headers=auth_headers)
    assert response.status_code == 401


async def test_me_rejects_token_of_unknown_user(client, auth_headers):
    """Токен подписан верно, но пользователя с таким id нет."""
    response = await client.get(
        "/api/users/me",
        headers={"Authorization": f"Bearer {create_access_token('9999')}"},
    )
    assert response.status_code == 401


async def test_me_rejects_expired_token(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", -1)
    token = create_access_token("1")
    response = await client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


WRONG_KEY = "wrong-secret-wrong-secret-wrong-secret"


@pytest.mark.parametrize(
    ("key", "algorithm"),
    [(WRONG_KEY, "HS256"), (None, "none")],
    ids=["other-key", "alg-none"],
)
async def test_me_rejects_forged_token(client, auth_headers, key, algorithm):
    """Подделанный токен (чужой ключ или alg=none) не должен проходить."""
    claims = {"sub": "1", "type": "access", "exp": 4102444800}
    token = jwt.encode(claims, key, algorithm=algorithm)
    response = await client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


async def test_refresh_returns_working_tokens(client, user_payload):
    await client.post("/api/auth/register", json=user_payload)
    tokens = (
        await client.post(
            "/api/auth/login",
            json={"username": "ivan", "password": "Secret123!"},
        )
    ).json()
    response = await client.post(
        "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert response.status_code == 200
    new_tokens = response.json()
    me = await client.get(
        "/api/users/me",
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert me.status_code == 200


async def test_refresh_rejects_access_token(client, user_payload):
    await client.post("/api/auth/register", json=user_payload)
    tokens = (
        await client.post(
            "/api/auth/login",
            json={"username": "ivan", "password": "Secret123!"},
        )
    ).json()
    response = await client.post(
        "/api/auth/refresh", json={"refresh_token": tokens["access_token"]}
    )
    assert response.status_code == 401


async def test_refresh_rejects_garbage(client):
    response = await client.post(
        "/api/auth/refresh", json={"refresh_token": "garbage"}
    )
    assert response.status_code == 401


async def test_change_password_flow(client, user_payload, auth_headers):
    response = await client.post(
        "/api/auth/change-password",
        json={
            "current_password": "Secret123!",
            "new_password": "NewSecret456!",
        },
        headers=auth_headers,
    )
    assert response.status_code == 200
    new_tokens = response.json()
    me = await client.get(
        "/api/users/me",
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert me.status_code == 200

    old_login = await client.post(
        "/api/auth/login",
        json={"username": "ivan", "password": "Secret123!"},
    )
    assert old_login.status_code == 401

    new_login = await client.post(
        "/api/auth/login",
        json={"username": "ivan", "password": "NewSecret456!"},
    )
    assert new_login.status_code == 200


async def test_change_password_wrong_current(client, auth_headers):
    response = await client.post(
        "/api/auth/change-password",
        json={
            "current_password": "WrongPass9!",
            "new_password": "NewSecret456!",
        },
        headers=auth_headers,
    )
    assert response.status_code == 400


async def test_verify_password_with_corrupted_hash():
    """Повреждённый хеш в базе не должен ронять проверку пароля."""
    assert await verify_password("Secret123!", "not-a-bcrypt-hash") is False
