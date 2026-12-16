"""Валидация входных данных: некорректный запрос получает 4xx, но не 500.

Случаи ниже когда-то приводили к необработанному исключению (``null`` в
PATCH, слишком большие числа) либо пропускали мусор в базу (строки из
одних пробелов), поэтому закреплены отдельными тестами.
"""

import pytest

OVERSIZED_ID = "99999999999999999999"
JSON = {"Content-Type": "application/json"}


async def seed(client, auth_headers) -> None:
    """Создаёт по одному объекту каждого вида, чтобы было что обновлять."""
    await client.post(
        "/api/tasks", json={"title": "Задача"}, headers=auth_headers
    )
    await client.post(
        "/api/categories", json={"name": "Дом"}, headers=auth_headers
    )


async def test_invalid_requests_are_rejected(client, auth_headers):
    """Каждый запрос получает указанный код 4xx и не меняет данные."""
    await seed(client, auth_headers)
    cases = [
        (
            "PATCH task: title=null",
            "PATCH",
            "/api/tasks/1",
            {"json": {"title": None}},
            422,
        ),
        (
            "PATCH task: status=null",
            "PATCH",
            "/api/tasks/1",
            {"json": {"status": None}},
            422,
        ),
        (
            "PATCH task: priority=null",
            "PATCH",
            "/api/tasks/1",
            {"json": {"priority": None}},
            422,
        ),
        (
            "PATCH category: name=null",
            "PATCH",
            "/api/categories/1",
            {"json": {"name": None}},
            422,
        ),
        (
            "PATCH status: null",
            "PATCH",
            "/api/tasks/1/status",
            {"json": {"status": None}},
            422,
        ),
        ("PATCH task: empty body", "PATCH", "/api/tasks/1", {"json": {}}, 400),
        (
            "PATCH category: empty body",
            "PATCH",
            "/api/categories/1",
            {"json": {}},
            400,
        ),
        (
            "PATCH status: empty body",
            "PATCH",
            "/api/tasks/1/status",
            {"json": {}},
            422,
        ),
        ("POST task: empty body", "POST", "/api/tasks", {"json": {}}, 422),
        (
            "PATCH task: unknown field",
            "PATCH",
            "/api/tasks/1",
            {"json": {"owner": 2}},
            422,
        ),
        (
            "POST task: unknown field",
            "POST",
            "/api/tasks",
            {"json": {"tittle": "x"}},
            422,
        ),
        (
            "PATCH category: unknown field",
            "PATCH",
            "/api/categories/1",
            {"json": {"id": 5}},
            422,
        ),
        (
            "POST task: blank title",
            "POST",
            "/api/tasks",
            {"json": {"title": "   "}},
            422,
        ),
        (
            "PATCH task: blank title",
            "PATCH",
            "/api/tasks/1",
            {"json": {"title": " "}},
            422,
        ),
        (
            "POST category: blank name",
            "POST",
            "/api/categories",
            {"json": {"name": "  "}},
            422,
        ),
        (
            "PATCH category: blank name",
            "PATCH",
            "/api/categories/1",
            {"json": {"name": " "}},
            422,
        ),
        (
            "POST task: priority=0",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "priority": 0}},
            422,
        ),
        (
            "POST task: priority=6",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "priority": 6}},
            422,
        ),
        (
            "POST task: priority=3.5",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "priority": 3.5}},
            422,
        ),
        (
            "POST task: priority='high'",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "priority": "high"}},
            422,
        ),
        (
            "PATCH task: priority=99",
            "PATCH",
            "/api/tasks/1",
            {"json": {"priority": 99}},
            422,
        ),
        (
            "POST task: status='DONE'",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "status": "DONE"}},
            422,
        ),
        (
            "POST task: long title",
            "POST",
            "/api/tasks",
            {"json": {"title": "x" * 201}},
            422,
        ),
        (
            "POST category: long name",
            "POST",
            "/api/categories",
            {"json": {"name": "x" * 101}},
            422,
        ),
        (
            "POST task: due_date d.m.Y",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "due_date": "31.12.2026"}},
            422,
        ),
        (
            "POST task: due_date 30 Feb",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "due_date": "2026-02-30"}},
            422,
        ),
        (
            "GET tasks: due_before='soon'",
            "GET",
            "/api/tasks",
            {"params": {"due_before": "soon"}},
            422,
        ),
        (
            "POST task: oversized category_id",
            "POST",
            "/api/tasks",
            {"json": {"title": "x", "category_id": OVERSIZED_ID}},
            422,
        ),
        (
            "GET task: oversized id",
            "GET",
            f"/api/tasks/{OVERSIZED_ID}",
            {},
            422,
        ),
        (
            "GET category: oversized id",
            "GET",
            f"/api/categories/{OVERSIZED_ID}",
            {},
            422,
        ),
        (
            "GET tasks: oversized page",
            "GET",
            "/api/tasks",
            {"params": {"page": OVERSIZED_ID}},
            422,
        ),
        (
            "GET tasks: oversized category_id",
            "GET",
            "/api/tasks",
            {"params": {"category_id": OVERSIZED_ID}},
            422,
        ),
        (
            "GET estimate: oversized category_id",
            "GET",
            "/api/tasks/estimate",
            {"params": {"category_id": OVERSIZED_ID}},
            422,
        ),
        ("GET task: id='abc'", "GET", "/api/tasks/abc", {}, 422),
        ("GET task: id=0", "GET", "/api/tasks/0", {}, 422),
        ("GET task: id=-1", "GET", "/api/tasks/-1", {}, 422),
        (
            "GET tasks: page=0",
            "GET",
            "/api/tasks",
            {"params": {"page": 0}},
            422,
        ),
        (
            "GET tasks: page_size=0",
            "GET",
            "/api/tasks",
            {"params": {"page_size": 0}},
            422,
        ),
        (
            "GET tasks: page_size=101",
            "GET",
            "/api/tasks",
            {"params": {"page_size": 101}},
            422,
        ),
        (
            "GET tasks: page='first'",
            "GET",
            "/api/tasks",
            {"params": {"page": "first"}},
            422,
        ),
        (
            "GET tasks: sort='random'",
            "GET",
            "/api/tasks",
            {"params": {"sort": "random"}},
            422,
        ),
        (
            "GET tasks: order='sideways'",
            "GET",
            "/api/tasks",
            {"params": {"order": "sideways"}},
            422,
        ),
        (
            "GET tasks: status='everything'",
            "GET",
            "/api/tasks",
            {"params": {"status": "everything"}},
            422,
        ),
        (
            "GET tasks: priority=9",
            "GET",
            "/api/tasks",
            {"params": {"priority": 9}},
            422,
        ),
        (
            "GET categories: page=-5",
            "GET",
            "/api/categories",
            {"params": {"page": -5}},
            422,
        ),
        (
            "POST task: body is a list",
            "POST",
            "/api/tasks",
            {"json": [1, 2]},
            422,
        ),
        (
            "POST task: broken JSON",
            "POST",
            "/api/tasks",
            {"content": "{not json", "headers": JSON},
            422,
        ),
        (
            "POST task: title is a number",
            "POST",
            "/api/tasks",
            {"json": {"title": 42}},
            422,
        ),
        (
            "register: blank first_name",
            "POST",
            "/api/auth/register",
            {
                "json": {
                    "first_name": " ",
                    "last_name": "B",
                    "username": "u1",
                    "password": "Secret123!",
                }
            },
            422,
        ),
        (
            "register: short password",
            "POST",
            "/api/auth/register",
            {
                "json": {
                    "first_name": "A",
                    "last_name": "B",
                    "username": "u1",
                    "password": "short",
                }
            },
            422,
        ),
        (
            "register: short username",
            "POST",
            "/api/auth/register",
            {
                "json": {
                    "first_name": "A",
                    "last_name": "B",
                    "username": "u",
                    "password": "Secret123!",
                }
            },
            422,
        ),
        (
            "register: unknown field",
            "POST",
            "/api/auth/register",
            {
                "json": {
                    "first_name": "A",
                    "last_name": "B",
                    "username": "u1",
                    "password": "Secret123!",
                    "role": "admin",
                }
            },
            422,
        ),
        (
            "login: body is a list",
            "POST",
            "/api/auth/login",
            {"json": [1, 2]},
            422,
        ),
        (
            "login: password is a number",
            "POST",
            "/api/auth/login",
            {"json": {"username": "ivan", "password": 123}},
            422,
        ),
        (
            "refresh: missing token",
            "POST",
            "/api/auth/refresh",
            {"json": {}},
            422,
        ),
        (
            "change-password: short new password",
            "POST",
            "/api/auth/change-password",
            {
                "json": {
                    "current_password": "Secret123!",
                    "new_password": "short",
                }
            },
            422,
        ),
    ]
    for label, method, url, kwargs, expected in cases:
        kwargs = dict(kwargs)
        headers = {**auth_headers, **kwargs.pop("headers", {})}
        response = await client.request(method, url, headers=headers, **kwargs)
        assert response.status_code == expected, (
            f"{label}: {response.status_code} {response.text}"
        )

    tasks = await client.get("/api/tasks", headers=auth_headers)
    categories = await client.get("/api/categories", headers=auth_headers)
    assert tasks.json()["total"] == 1
    assert tasks.json()["items"][0]["title"] == "Задача"
    assert categories.json()["total"] == 1
    assert categories.json()["items"][0]["name"] == "Дом"


async def test_large_but_valid_id_means_not_found(client, auth_headers):
    """Число в пределах int4 — корректный запрос: объекта нет, поэтому 404."""
    response = await client.get("/api/tasks/2147483647", headers=auth_headers)
    assert response.status_code == 404


async def test_sql_injection_attempts_are_harmless(
    client, auth_headers, user_payload
):
    """Значения уходят в базу параметрами, имена полей — из белого списка.

    Поэтому SQL-фрагмент во входных данных не может изменить запрос.
    """
    await client.post("/api/auth/register", json=user_payload)
    await client.post(
        "/api/tasks", json={"title": "Задача"}, headers=auth_headers
    )

    injections = [
        "ivan' --",
        "' OR 1=1 --",
        "' OR '1'='1",
        "ivan'; DROP TABLE users; --",
    ]
    for username in injections:
        response = await client.post(
            "/api/auth/login", json={"username": username, "password": "x"}
        )
        assert response.status_code == 401, username

    response = await client.post(
        "/api/auth/register",
        json={**user_payload, "username": "admin'--"},
    )
    assert response.status_code == 422
    assert (
        await client.get(
            "/api/tasks?sort=created_at;DROP TABLE tasks--",
            headers=auth_headers,
        )
    ).status_code == 422
    assert (
        await client.get("/api/tasks/1 OR 1=1", headers=auth_headers)
    ).status_code == 422
    assert (
        await client.get("/api/categories/1%20OR%201=1", headers=auth_headers)
    ).status_code == 422

    title = "'; DELETE FROM tasks; --"
    created = await client.post(
        "/api/tasks", json={"title": title}, headers=auth_headers
    )
    assert created.status_code == 201
    listing = await client.get("/api/tasks", headers=auth_headers)
    assert listing.status_code == 200
    assert [item["title"] for item in listing.json()["items"]] == [
        title,
        "Задача",
    ]

    assert (
        await client.get("/api/users/me", headers=auth_headers)
    ).status_code == 200
    assert (
        await client.post(
            "/api/auth/login",
            json={"username": "ivan", "password": "Secret123!"},
        )
    ).status_code == 200


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/api/tasks", {"title": "x"}),
        ("/api/categories", {"name": "x"}),
        (
            "/api/auth/change-password",
            {"current_password": "Secret123!", "new_password": "Another123!"},
        ),
    ],
)
async def test_token_of_another_user_type_is_rejected(
    client, user_payload, path, payload
):
    """Refresh-токен не даёт доступа к API (и наоборот — в отдельном тесте)."""
    await client.post("/api/auth/register", json=user_payload)
    tokens = (
        await client.post(
            "/api/auth/login",
            json={"username": "ivan", "password": "Secret123!"},
        )
    ).json()
    response = await client.post(
        path,
        json=payload,
        headers={"Authorization": f"Bearer {tokens['refresh_token']}"},
    )
    assert response.status_code == 401
