"""Эндпоинты /api/tasks."""

from datetime import datetime

from sqlalchemy import select

from app.models.task import Task


async def create_task(client, auth_headers, **extra) -> dict:
    response = await client.post(
        "/api/tasks", json={"title": "Задача", **extra}, headers=auth_headers
    )
    assert response.status_code == 201, response.text
    return response.json()


async def change_status(
    client, auth_headers, task_id: int, status: str
) -> dict:
    response = await client.patch(
        f"/api/tasks/{task_id}/status",
        json={"status": status},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_tasks_require_auth(client):
    response = await client.get("/api/tasks")
    assert response.status_code == 401


async def test_create_task_defaults(client, auth_headers):
    response = await client.post(
        "/api/tasks", json={"title": "Купить хлеб"}, headers=auth_headers
    )
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Купить хлеб"
    assert data["status"] == "todo"
    assert data["priority"] == 3
    assert data["completed_at"] is None
    assert data["reminder_sent_at"] is None
    assert data["created_at"] is not None


async def test_create_task_full(client, auth_headers):
    category = (
        await client.post(
            "/api/categories", json={"name": "Дом"}, headers=auth_headers
        )
    ).json()
    response = await client.post(
        "/api/tasks",
        json={
            "title": "Помыть посуду",
            "description": "На кухне",
            "priority": 5,
            "due_date": "2026-12-01",
            "category_id": category["id"],
        },
        headers=auth_headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["priority"] == 5
    assert data["due_date"] == "2026-12-01"
    assert data["category_id"] == category["id"]


async def test_create_task_unknown_category(client, auth_headers):
    response = await client.post(
        "/api/tasks",
        json={"title": "Задача", "category_id": 9999},
        headers=auth_headers,
    )
    assert response.status_code == 404


async def test_create_task_validation(client, auth_headers):
    response = await client.post(
        "/api/tasks",
        json={"title": "Задача", "priority": 10},
        headers=auth_headers,
    )
    assert response.status_code == 422


async def test_create_task_done_sets_completed_at(client, auth_headers):
    """Задачу можно создать сразу выполненной — дата завершения ставится."""
    data = await create_task(client, auth_headers, status="done")
    assert data["status"] == "done"
    assert data["completed_at"] is not None


async def test_get_task_not_found(client, auth_headers):
    response = await client.get("/api/tasks/9999", headers=auth_headers)
    assert response.status_code == 404


async def test_get_task(client, auth_headers):
    created = await create_task(client, auth_headers, title="Задача 1")
    response = await client.get(
        f"/api/tasks/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Задача 1"


async def test_update_task_partial(client, auth_headers):
    """Меняется только то, что передано; остальные поля сохраняются."""
    created = await create_task(client, auth_headers, title="Задача 1")
    response = await client.patch(
        f"/api/tasks/{created['id']}",
        json={"title": "Новое название"},
        headers=auth_headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Новое название"
    assert data["priority"] == 3


async def test_update_task_can_clear_optional_fields(client, auth_headers):
    """``null`` допустим там, где колонка в базе допускает NULL."""
    created = await create_task(
        client, auth_headers, description="Описание", due_date="2026-12-01"
    )
    response = await client.patch(
        f"/api/tasks/{created['id']}",
        json={"description": None, "due_date": None, "category_id": None},
        headers=auth_headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["description"] is None
    assert data["due_date"] is None
    assert data["category_id"] is None


async def test_update_task_category(client, auth_headers):
    url = "/api/categories"
    first = (
        await client.post(url, json={"name": "A"}, headers=auth_headers)
    ).json()
    second = (
        await client.post(url, json={"name": "B"}, headers=auth_headers)
    ).json()
    created = await create_task(client, auth_headers, category_id=first["id"])
    response = await client.patch(
        f"/api/tasks/{created['id']}",
        json={"category_id": second["id"]},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["category_id"] == second["id"]


async def test_update_task_empty_body(client, auth_headers):
    created = await create_task(client, auth_headers)
    response = await client.patch(
        f"/api/tasks/{created['id']}", json={}, headers=auth_headers
    )
    assert response.status_code == 400


async def test_change_status_done_sets_completed_at(client, auth_headers):
    created = await create_task(client, auth_headers, title="Задача 1")
    done = (
        await client.patch(
            f"/api/tasks/{created['id']}",
            json={"status": "done"},
            headers=auth_headers,
        )
    ).json()
    assert done["completed_at"] is not None

    reopened = (
        await client.patch(
            f"/api/tasks/{created['id']}",
            json={"status": "todo"},
            headers=auth_headers,
        )
    ).json()
    assert reopened["completed_at"] is None


async def test_change_status_endpoint(client, auth_headers):
    created = await create_task(client, auth_headers, title="Задача 1")
    data = await change_status(
        client, auth_headers, created["id"], "in_progress"
    )
    assert data["status"] == "in_progress"


async def test_delete_task(client, auth_headers):
    created = await create_task(client, auth_headers, title="Задача 1")
    response = await client.delete(
        f"/api/tasks/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 204
    response = await client.get(
        f"/api/tasks/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 404


async def test_filter_by_status(client, auth_headers):
    for i in range(3):
        created = await create_task(client, auth_headers, title=f"Задача {i}")
        if i == 0:
            await change_status(client, auth_headers, created["id"], "done")

    todo = await client.get(
        "/api/tasks", params={"status": "todo"}, headers=auth_headers
    )
    done = await client.get(
        "/api/tasks", params={"status": "done"}, headers=auth_headers
    )
    assert todo.json()["total"] == 2
    assert done.json()["total"] == 1


async def test_filter_by_category(client, auth_headers):
    url = "/api/categories"
    cat_a = (
        await client.post(url, json={"name": "A"}, headers=auth_headers)
    ).json()
    cat_b = (
        await client.post(url, json={"name": "B"}, headers=auth_headers)
    ).json()
    await create_task(client, auth_headers, category_id=cat_a["id"])
    await create_task(client, auth_headers, category_id=cat_a["id"])
    await create_task(client, auth_headers, category_id=cat_b["id"])

    response = await client.get(
        "/api/tasks", params={"category_id": cat_a["id"]}, headers=auth_headers
    )
    data = response.json()
    assert data["total"] == 2
    assert all(item["category_id"] == cat_a["id"] for item in data["items"])


async def test_filter_by_priority(client, auth_headers):
    await create_task(client, auth_headers, priority=1)
    await create_task(client, auth_headers, priority=5)
    await create_task(client, auth_headers, priority=5)

    response = await client.get(
        "/api/tasks", params={"priority": 5}, headers=auth_headers
    )
    assert response.json()["total"] == 2


async def test_filter_by_due_date(client, auth_headers):
    for due_date in ("2026-01-10", "2026-01-20", "2026-01-30"):
        await create_task(client, auth_headers, due_date=due_date)

    async def total(**params) -> int:
        response = await client.get(
            "/api/tasks", params=params, headers=auth_headers
        )
        return response.json()["total"]

    assert await total(due_before="2026-01-20") == 2
    assert await total(due_after="2026-01-20") == 2
    assert await total(due_before="2026-01-20", due_after="2026-01-20") == 1
    assert await total(due_before="2026-01-01") == 0


async def test_pagination(client, auth_headers):
    for i in range(12):
        await create_task(client, auth_headers, title=f"Задача {i:02d}")
    response = await client.get(
        "/api/tasks",
        params={"page": 2, "page_size": 5},
        headers=auth_headers,
    )
    data = response.json()
    assert data["total"] == 12
    assert data["pages"] == 3
    assert len(data["items"]) == 5
    assert data["items"][0]["title"] == "Задача 06"


async def test_sort_by_priority_desc(client, auth_headers):
    await create_task(client, auth_headers, title="low", priority=1)
    await create_task(client, auth_headers, title="high", priority=5)
    await create_task(client, auth_headers, title="mid", priority=3)
    response = await client.get(
        "/api/tasks",
        params={"sort": "priority", "order": "desc"},
        headers=auth_headers,
    )
    priorities = [item["priority"] for item in response.json()["items"]]
    assert priorities == [5, 3, 1]


async def test_sort_by_title(client, auth_headers):
    for title in ("b", "c", "a"):
        await create_task(client, auth_headers, title=title)

    async def titles(order: str) -> list[str]:
        response = await client.get(
            "/api/tasks",
            params={"sort": "title", "order": order},
            headers=auth_headers,
        )
        return [item["title"] for item in response.json()["items"]]

    assert await titles("asc") == ["a", "b", "c"]
    assert await titles("desc") == ["c", "b", "a"]


async def test_sort_by_due_date(client, auth_headers):
    for index, due_date in enumerate(
        ("2026-03-01", "2026-01-01", "2026-02-01")
    ):
        await create_task(
            client, auth_headers, title=f"t{index}", due_date=due_date
        )

    async def titles(order: str) -> list[str]:
        response = await client.get(
            "/api/tasks",
            params={"sort": "due_date", "order": order},
            headers=auth_headers,
        )
        return [item["title"] for item in response.json()["items"]]

    assert await titles("asc") == ["t1", "t2", "t0"]
    assert await titles("desc") == ["t0", "t2", "t1"]


async def test_tasks_isolated_between_users(
    client, auth_headers, second_auth_headers
):
    created = await create_task(client, auth_headers, title="Моя задача")
    assert (
        await client.get(
            f"/api/tasks/{created['id']}", headers=second_auth_headers
        )
    ).status_code == 404
    other_list = await client.get("/api/tasks", headers=second_auth_headers)
    assert other_list.json()["total"] == 0


async def test_another_users_task_cannot_be_changed(
    client, auth_headers, second_auth_headers
):
    created = await create_task(client, auth_headers)
    url = f"/api/tasks/{created['id']}"
    assert (
        await client.patch(
            url, json={"title": "Чужая"}, headers=second_auth_headers
        )
    ).status_code == 404
    assert (
        await client.patch(
            f"{url}/status",
            json={"status": "done"},
            headers=second_auth_headers,
        )
    ).status_code == 404
    assert (
        await client.delete(url, headers=second_auth_headers)
    ).status_code == 404

    response = await client.get(url, headers=auth_headers)
    assert response.json()["title"] == "Задача"


async def test_task_of_another_users_category_rejected(
    client, auth_headers, second_auth_headers
):
    """Задачу нельзя прикрепить к чужой категории.

    Проверяется и создание задачи, и её обновление.
    """
    foreign = (
        await client.post(
            "/api/categories",
            json={"name": "Чужая"},
            headers=second_auth_headers,
        )
    ).json()
    response = await client.post(
        "/api/tasks",
        json={"title": "Задача", "category_id": foreign["id"]},
        headers=auth_headers,
    )
    assert response.status_code == 404

    created = await create_task(client, auth_headers)
    response = await client.patch(
        f"/api/tasks/{created['id']}",
        json={"category_id": foreign["id"]},
        headers=auth_headers,
    )
    assert response.status_code == 404


async def test_estimate_without_history(client, auth_headers):
    response = await client.get("/api/tasks/estimate", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "none"
    assert data["average_completion_minutes"] is None
    assert data["tasks_analyzed"] == 0


async def test_estimate_ignores_unfinished_tasks(client, auth_headers, db):
    """Незавершённая задача не влияет на прогноз."""
    created = await create_task(client, auth_headers, title="Задача 1")
    task = await db.get(Task, created["id"])
    task.created_at = datetime(2026, 1, 1, 10, 0, 0)
    await db.commit()
    response = await client.get("/api/tasks/estimate", headers=auth_headers)
    assert response.json()["source"] == "none"


async def test_estimate_with_history(client, auth_headers, db):
    category = (
        await client.post(
            "/api/categories", json={"name": "Работа"}, headers=auth_headers
        )
    ).json()
    await create_task(
        client, auth_headers, title="Задача 1", category_id=category["id"]
    )
    task = await db.scalar(select(Task).where(Task.title == "Задача 1"))
    task.created_at = datetime(2026, 1, 1, 10, 0, 0)
    task.completed_at = datetime(2026, 1, 1, 12, 0, 0)
    await db.commit()

    overall = await client.get("/api/tasks/estimate", headers=auth_headers)
    assert overall.json()["source"] == "overall"
    assert overall.json()["average_completion_minutes"] == 120
    assert overall.json()["tasks_analyzed"] == 1

    by_category = await client.get(
        "/api/tasks/estimate",
        params={"category_id": category["id"]},
        headers=auth_headers,
    )
    assert by_category.json()["source"] == "category"
    assert by_category.json()["average_completion_minutes"] == 120


async def test_estimate_falls_back_to_overall_when_category_empty(
    client, auth_headers, db
):
    """В запрошенной категории нет завершённых задач — берём общую историю."""
    empty = (
        await client.post(
            "/api/categories", json={"name": "Пустая"}, headers=auth_headers
        )
    ).json()
    created = await create_task(client, auth_headers, title="Задача 1")
    task = await db.get(Task, created["id"])
    task.created_at = datetime(2026, 1, 1, 10, 0, 0)
    task.completed_at = datetime(2026, 1, 1, 10, 30, 0)
    await db.commit()

    response = await client.get(
        "/api/tasks/estimate",
        params={"category_id": empty["id"]},
        headers=auth_headers,
    )
    data = response.json()
    assert data["source"] == "overall"
    assert data["category_id"] == empty["id"]
    assert data["average_completion_minutes"] == 30
    assert data["tasks_analyzed"] == 1


async def test_estimate_isolated_between_users(
    client, auth_headers, second_auth_headers, db
):
    """Чужая история не используется для прогноза."""
    created = await create_task(client, auth_headers, title="Задача 1")
    task = await db.get(Task, created["id"])
    task.created_at = datetime(2026, 1, 1, 10, 0, 0)
    task.completed_at = datetime(2026, 1, 1, 12, 0, 0)
    await db.commit()

    response = await client.get(
        "/api/tasks/estimate", headers=second_auth_headers
    )
    assert response.json()["source"] == "none"
