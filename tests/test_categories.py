"""Эндпоинты /api/categories."""

from app.models.task import Task


async def create_category(client, auth_headers, name="Работа") -> dict:
    response = await client.post(
        "/api/categories", json={"name": name}, headers=auth_headers
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_category(client, auth_headers):
    data = await create_category(client, auth_headers)
    assert data["id"] > 0
    assert data["name"] == "Работа"


async def test_create_category_trims_name(client, auth_headers):
    data = await create_category(client, auth_headers, name="  Работа  ")
    assert data["name"] == "Работа"


async def test_duplicate_category_name(client, auth_headers):
    await create_category(client, auth_headers)
    response = await client.post(
        "/api/categories", json={"name": "Работа"}, headers=auth_headers
    )
    assert response.status_code == 409


async def test_same_name_allowed_for_different_users(
    client, auth_headers, second_auth_headers
):
    """Имя уникально только в рамках одного пользователя."""
    await create_category(client, auth_headers)
    assert (await create_category(client, second_auth_headers))["id"] == 2


async def test_category_requires_auth(client):
    response = await client.post("/api/categories", json={"name": "Работа"})
    assert response.status_code == 401
    assert (await client.get("/api/categories")).status_code == 401


async def test_list_categories_pagination(client, auth_headers):
    for i in range(12):
        await create_category(client, auth_headers, name=f"Категория {i:02d}")
    response = await client.get(
        "/api/categories",
        params={"page": 2, "page_size": 5},
        headers=auth_headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 12
    assert data["page"] == 2
    assert data["pages"] == 3
    assert len(data["items"]) == 5


async def test_list_categories_beyond_last_page_is_empty(client, auth_headers):
    """Страница за пределами списка — это пустой список, а не ошибка."""
    await create_category(client, auth_headers)
    response = await client.get(
        "/api/categories", params={"page": 50}, headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 1


async def test_get_category(client, auth_headers):
    created = await create_category(client, auth_headers, name="Дом")
    response = await client.get(
        f"/api/categories/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Дом"


async def test_get_category_not_found(client, auth_headers):
    response = await client.get("/api/categories/9999", headers=auth_headers)
    assert response.status_code == 404


async def test_update_category(client, auth_headers):
    created = await create_category(client, auth_headers, name="Дом")
    response = await client.patch(
        f"/api/categories/{created['id']}",
        json={"name": "Учёба"},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Учёба"


async def test_update_category_to_existing_name(client, auth_headers):
    """Переименование в имя, которое уже занято, — конфликт."""
    await create_category(client, auth_headers, name="Дом")
    created = await create_category(client, auth_headers, name="Учёба")
    response = await client.patch(
        f"/api/categories/{created['id']}",
        json={"name": "Дом"},
        headers=auth_headers,
    )
    assert response.status_code == 409


async def test_update_category_not_found(client, auth_headers):
    response = await client.patch(
        "/api/categories/9999", json={"name": "Учёба"}, headers=auth_headers
    )
    assert response.status_code == 404


async def test_delete_category(client, auth_headers):
    created = await create_category(client, auth_headers, name="Дом")
    response = await client.delete(
        f"/api/categories/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 204
    response = await client.get(
        f"/api/categories/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 404


async def test_delete_category_keeps_tasks(client, auth_headers, db):
    """Задачи не удаляются вместе с категорией — у них обнуляется ссылка."""
    created = await create_category(client, auth_headers)
    task = (
        await client.post(
            "/api/tasks",
            json={"title": "Задача", "category_id": created["id"]},
            headers=auth_headers,
        )
    ).json()
    response = await client.delete(
        f"/api/categories/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 204
    stored = await db.get(Task, task["id"])
    assert stored is not None
    assert stored.category_id is None


async def test_categories_isolated_between_users(
    client, auth_headers, second_auth_headers
):
    await create_category(client, auth_headers)
    response = await client.get("/api/categories", headers=second_auth_headers)
    assert response.status_code == 200
    assert response.json()["total"] == 0


async def test_another_users_category_is_invisible(
    client, auth_headers, second_auth_headers
):
    """Чужая категория выглядит так же, как несуществующая."""
    created = await create_category(client, auth_headers)
    url = f"/api/categories/{created['id']}"
    assert (
        await client.get(url, headers=second_auth_headers)
    ).status_code == 404
    assert (
        await client.patch(
            url, json={"name": "Чужая"}, headers=second_auth_headers
        )
    ).status_code == 404
    assert (
        await client.delete(url, headers=second_auth_headers)
    ).status_code == 404

    assert (await client.get(url, headers=auth_headers)).status_code == 200
