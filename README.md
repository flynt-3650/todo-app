[![CI](https://github.com/flynt-3650/todo-app/actions/workflows/ci.yml/badge.svg)](https://github.com/flynt-3650/todo-app/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.14-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-asyncAPI-green)
![License](https://img.shields.io/badge/license-MIT-green)

# To-Do API

Бэкенд приложения для управления задачами — итоговый проект по дисциплине
«Язык Python для разработчиков» (тема «Приложение для управления задачами
(To-Do App)»).

## Возможности

- Регистрация, вход и смена пароля (JWT: access + refresh токены, пароли — bcrypt).
- Категории и задачи: полный CRUD, фильтры, сортировка, пагинация.
- Прогноз времени выполнения задачи по истории завершённых задач.
- Напоминания о сроках задач на Redis: отложенная очередь (таймеры), доставка
  через pub/sub, SSE-поток и история уведомлений.

## Стек

| Назначение        | Инструмент                                                       |
|-------------------|------------------------------------------------------------------|
| Язык              | Python 3.14                                                      |
| Веб-фреймворк     | FastAPI, все эндпоинты — `async def` (asyncio)                   |
| Валидация данных  | Pydantic v2, pydantic-settings                                   |
| ORM и миграции    | SQLAlchemy 2 (асинхронный), Alembic                              |
| База данных       | PostgreSQL 16 (драйвер asyncpg); в тестах — SQLite (aiosqlite)   |
| Таймеры и pub/sub | Redis 7 (клиент redis-py, `redis.asyncio`)                       |
| Тесты             | pytest, pytest-asyncio, pytest-cov, fakeredis                    |
| Качество кода     | ruff (PEP 8, длина строки 79)                                    |
| Развёртывание     | Docker, Docker Compose, uvicorn                                  |

## Быстрый старт (Docker)

```bash
docker compose up --build
```

При первом запуске Docker собирает образ API, создаёт базу PostgreSQL и
поднимает Redis — вручную ничего устанавливать не нужно. При каждом старте API
применяет миграции (`alembic upgrade head`), восстанавливает очередь
напоминаний из базы и запускает фоновый воркер.

После старта:

- Swagger UI: <http://localhost:8000/docs>
- Health-check: <http://localhost:8000/health>

Остановка: `docker compose down` (с удалением данных PostgreSQL —
`docker compose down -v`).

Для публикации проекта задайте собственный секрет подписи токенов: без него
используется значение из репозитория, которое знают все.

```bash
# Linux / macOS
SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))") docker compose up --build
```

## Локальный запуск (без Docker)

Нужны Python и Redis. Проще всего поднять один Redis командой
`docker compose up -d redis` (его порт публикуется на хост), а вместо
PostgreSQL использовать SQLite — миграции совместимы с ним.

```bash
python -m venv .venv

# Windows:
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env
# Linux / macOS:
# source .venv/bin/activate
# pip install -r requirements-dev.txt
# cp .env.example .env

# в .env укажите DATABASE_URL=sqlite+aiosqlite:///./dev.db, затем:
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload
```

## Тесты

```bash
.venv\Scripts\python -m pytest
```

135 тестов не требуют ни Docker, ни установленных PostgreSQL и Redis: база —
SQLite в памяти, Redis — поддельный (`fakeredis`). Весь набор выполняется
примерно за 5 секунд, покрытие строк кода `app/` — 100% (`pytest-cov` включён
в `pytest.ini`, отчёт печатается после каждого запуска).

| Файл                               | Что проверяет                                                      |
|------------------------------------|--------------------------------------------------------------------|
| `tests/test_auth.py`               | Регистрация, вход, refresh, смена пароля, подделка токенов         |
| `tests/test_categories.py`         | CRUD категорий, уникальность имени, изоляция пользователей         |
| `tests/test_tasks.py`              | CRUD задач, статусы, фильтры, сортировка, пагинация, прогноз       |
| `tests/test_validation.py`         | 56 случаев некорректного ввода, SQL-инъекции                        |
| `tests/test_notifications.py`      | Очередь напоминаний, доставка, SSE-поток, фоновый воркер           |
| `tests/test_services.py`           | Бизнес-правила в чистом виде: статусы, прогноз, время напоминания  |
| `tests/test_app.py`                | Жизненный цикл приложения: старт и остановка ресурсов              |
| `tests/e2e/test_full_scenario.py`  | **E2E-тест**: полный сценарий пользователя через весь стек         |
| `tests/e2e/test_docker_stack.py`   | **E2E-тест реальной сборки** (запускается отдельно, см. ниже)      |

### Сквозные тесты (E2E)

`tests/e2e/test_full_scenario.py` собирает приложение заново и ничего внутри
него не подменяет: схема базы создаётся настоящими миграциями Alembic,
работает жизненный цикл приложения с фоновым воркером, запросы идут через
настоящую зависимость `get_db`. Сценарий: регистрация → вход → категория →
задача со сроком → напоминание из воркера (история и SSE-поток) → обновление
и фильтры → смена пароля → удаление → проверка итогового состояния базы
прямым SQL-запросом. Заменена только инфраструктура: вместо PostgreSQL —
временный файл SQLite, вместо Redis — fakeredis.

Второй E2E-тест проверяет настоящую сборку: он ходит по HTTP в контейнер API,
который работает с настоящими PostgreSQL и Redis. Обычно он пропускается
(маркер `docker`), для запуска нужны Docker и свободный порт 8000:

```bash
docker compose up -d --build --wait
.venv\Scripts\python -m pytest tests/e2e/test_docker_stack.py -m docker --no-cov
```

### Линтер и форматирование

```bash
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
```

Те же проверки перед каждым коммитом выполняют git-хуки pre-commit
(`.pre-commit-config.yaml`); устанавливаются один раз в клоне:

```bash
.venv\Scripts\python -m pre_commit install
```

## CI и участие в разработке

- GitHub Actions (`.github/workflows/ci.yml`) на каждый push в `main` и каждый
  Pull Request запускает линтер, тесты с отчётом покрытия и проверку Docker:
  сборку образа, подъём стека `docker compose up --wait` и E2E-тест
  `tests/e2e/test_docker_stack.py` против настоящих PostgreSQL и Redis.
- Изменения в `main` попадают через Pull Request с прошедшим check
  **Repository checks**; force push и удаление `main` запрещены.
- Правила работы с ветками, коммитами и Pull Request — в
  [CONTRIBUTING.md](CONTRIBUTING.md).
- Dependabot раз в неделю открывает PR с обновлением GitHub Actions, зависимостей
  Python, хуков pre-commit и образов Docker.

## Структура проекта

```
todo-app/
├── app/
│   ├── main.py              # создание приложения и его жизненный цикл
│   ├── core/                # конфигурация, JWT/bcrypt, клиент Redis
│   ├── db/                  # асинхронный движок и фабрика сессий, Base
│   ├── models/              # SQLAlchemy-модели: User, Category, Task
│   ├── schemas/             # Pydantic-схемы (вход/выход, пагинация Page[T])
│   ├── services/            # бизнес-логика: auth, categories, tasks, reminders
│   └── api/
│       ├── deps.py          # get_db, get_redis, get_current_user
│       └── routes/          # auth, users, categories, tasks, notifications
├── .github/                 # CI, Dependabot, шаблоны Issue и Pull Request
├── alembic/                 # миграции (0001 — схема, 0002 — напоминания)
├── tests/                   # pytest-тесты, e2e/ — сквозные сценарии
├── .pre-commit-config.yaml  # git-хуки: ruff и проверки файлов
├── CONTRIBUTING.md          # ветки, коммиты, Pull Request
├── Dockerfile
├── docker-compose.yml       # api + db (PostgreSQL) + redis
├── LICENSE                  # MIT
├── pyproject.toml           # настройки ruff
├── pytest.ini
├── requirements.txt         # зависимости приложения
└── requirements-dev.txt     # тесты и линтер
```

Слои разделены так: **роуты** разбирают HTTP-запрос и формируют ответ,
**сервисы** содержат бизнес-логику и ничего не знают о HTTP (вместо
`HTTPException` они возбуждают доменные ошибки, а `app/main.py` превращает их
в ответы API), **модели** и **схемы** описывают данные в базе и на входе.

## Модель данных

- **users** — id, имя, фамилия, логин (уникальный), хеш пароля, is_active,
  created_at.
- **categories** — id, наименование, владелец (FK → users, `ON DELETE
  CASCADE`); имя уникально в рамках владельца.
- **tasks** — id, название, описание, статус (`todo`/`in_progress`/`done`),
  приоритет (1–5), срок (due_date), категория (FK → categories, `ON DELETE
  SET NULL`), владелец (FK → users), created_at / updated_at / completed_at,
  reminder_sent_at.

Модель приведена к третьей нормальной форме: каждая таблица описывает один
объект, все неключевые атрибуты зависят только от первичного ключа таблицы,
повторяющихся групп нет. Единственная видимая избыточность — `tasks.user_id`
рядом с `tasks.category_id`, ведь владельца задачи можно узнать через
категорию. Но категория у задачи необязательна (`NULL`), поэтому для задач без
категории владельца узнать неоткуда, и колонка остаётся. Согласованность
контролирует приложение: задачу можно прикрепить только к собственной
категории владельца.

## API

Базовый префикс — `/api`. Всё, кроме регистрации, входа, refresh, `/` и
`/health`, требует заголовок `Authorization: Bearer <access_token>`.

### Аутентификация (`/api/auth`)

| Метод | Путь               | Описание                                  |
|-------|--------------------|-------------------------------------------|
| POST  | `/register`        | Регистрация пользователя                  |
| POST  | `/login`           | Вход, выдача access + refresh токенов     |
| POST  | `/refresh`         | Обмен refresh-токена на новую пару        |
| POST  | `/change-password` | Смена пароля (нужен текущий пароль)       |

### Пользователи (`/api/users`)

| Метод | Путь  | Описание                        |
|-------|-------|---------------------------------|
| GET   | `/me` | Профиль текущего пользователя   |

### Категории (`/api/categories`)

| Метод  | Путь    | Описание                                   |
|--------|---------|--------------------------------------------|
| POST   | `/`     | Создать категорию                          |
| GET    | `/`     | Список (пагинация `page`, `page_size`)     |
| GET    | `/{id}` | Получить категорию                         |
| PATCH  | `/{id}` | Переименовать                              |
| DELETE | `/{id}` | Удалить (задачи остаются без категории)    |

### Задачи (`/api/tasks`)

| Метод  | Путь           | Описание                                                        |
|--------|----------------|-----------------------------------------------------------------|
| POST   | `/`            | Создать задачу; при наличии срока задача получает напоминание  |
| GET    | `/`            | Список: фильтры `status`, `category_id`, `priority`, `due_before`, `due_after`; сортировка `sort` (`created_at`/`due_date`/`priority`/`title`) и `order` (`asc`/`desc`); пагинация `page`, `page_size` |
| GET    | `/estimate`    | Прогноз времени выполнения (мин): по завершённым задачам той же категории, иначе по всем завершённым задачам пользователя |
| GET    | `/{id}`        | Получить задачу                                                 |
| PATCH  | `/{id}`        | Частичное обновление (меняются только переданные поля)          |
| PATCH  | `/{id}/status` | Смена статуса (при `done` фиксируется completed_at)              |
| DELETE | `/{id}`        | Удалить                                                         |

### Уведомления (`/api/notifications`)

| Метод | Путь      | Описание                                                         |
|-------|-----------|------------------------------------------------------------------|
| GET   | `/`       | История отправленных напоминаний (сначала новые), до 50 записей  |
| GET   | `/stream` | SSE-поток напоминаний в реальном времени (`text/event-stream`)   |

### Пример

```bash
curl -X POST http://localhost:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"first_name":"Иван","last_name":"Иванов","username":"ivan","password":"Secret123!"}'

curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"ivan","password":"Secret123!"}'

curl "http://localhost:8000/api/tasks?status=todo&sort=priority&order=desc&page=1&page_size=10" \
  -H "Authorization: Bearer <access_token>"
```

## Как работают напоминания (Redis)

Задача со сроком (`due_date`) получает напоминание в `REMINDER_HOUR_UTC`
часов UTC в день срока. Redis используется в двух ролях, названных в задании:

1. **Таймеры.** Напоминание — элемент отложенной очереди в sorted set
   `reminders`: время срабатывания (score) и ключ задачи (member). Фоновый
   воркер каждые `REMINDER_POLL_SECONDS` секунд забирает из очереди элементы
   с истёкшим сроком.
2. **pub/sub.** Сработавшее напоминание публикуется в канал пользователя
   `notifications:{user_id}`; каждый открытый SSE-поток подписан на свой канал
   и сразу получает событие `reminder`.

Дополнительно напоминание сохраняется в списке
`notifications:{user_id}:history` (до `NOTIFICATIONS_HISTORY_LIMIT` записей,
срок хранения — `NOTIFICATIONS_HISTORY_TTL` секунд), поэтому его можно
прочитать позже через `GET /api/notifications`.

Почему Redis: отложенная очередь на sorted set — это одна атомарная операция
`ZADD` и выборка по диапазону времени, а pub/sub доставляет событие всем
подключённым клиентам за один `PUBLISH`. На реляционной СУБД то же самое
пришлось бы делать опросом таблицы из каждого процесса. Реляционные данные
при этом остаются в PostgreSQL: в Redis лежит только производное состояние,
и его потеря ничего не значит — очередь при старте восстанавливается из базы.

Надёжность:

- Отметка «напоминание отправлено» (`tasks.reminder_sent_at`) ставится
  атомарным `UPDATE ... WHERE reminder_sent_at IS NULL`, поэтому даже при двух
  воркерах напоминание не дублируется.
- Если Redis недоступен, задачи всё равно создаются, изменяются и удаляются:
  сбой логируется, а пропущенные напоминания восстановятся при следующем
  старте.
- При смене срока напоминание перепланируется; при выполнении задачи, снятии
  срока или её удалении — снимается.
- При отключении клиента SSE-поток завершается и подписка в Redis снимается.

### Как проверить вручную

1. Зарегистрируйтесь и войдите через Swagger, нажмите **Authorize** и вставьте
   access-токен.
2. В отдельном терминале откройте поток уведомлений:
   ```bash
   curl -N -H "Authorization: Bearer <access_token>" http://localhost:8000/api/notifications/stream
   ```
3. Создайте задачу со сроком «вчера»: её напоминание уже наступило.
4. В течение нескольких секунд в терминал придёт событие `reminder`, а
   `GET /api/notifications` покажет его в истории.

## Обработка входных данных и защита

- Пароли хранятся в виде bcrypt-хешей; в ответах API пароль и хеш не отдаются.
- Аутентификация — JWT: refresh-токен не подходит для доступа к API, а access —
  для обмена на новую пару; токен с чужой подписью или `alg=none` отклоняется.
- Авторизация — по владельцу: чужие задачи и категории отвечают 404.
- **Защита от SQL-инъекций**: все значения уходят в базу параметрами запроса
  (SQLAlchemy), а поле сортировки выбирается из белого списка и не подставляется
  в SQL. Это закреплено тестами в `tests/test_validation.py`.
- Некорректный ввод отбивается валидацией Pydantic с кодом 422, а не ошибкой
  500: `null` в обязательных полях, строки из одних пробелов, значения вне
  диапазона, слишком большие идентификаторы, неизвестные поля, тело не в
  формате JSON.

## Настройки

Все настройки читаются из переменных окружения и файла `.env` (пример — в
`.env.example`); переменные окружения имеют приоритет.

| Переменная                     | По умолчанию                                         | Назначение                            |
|--------------------------------|------------------------------------------------------|---------------------------------------|
| `DATABASE_URL`                 | `postgresql+asyncpg://todo:todo@localhost:5432/todo` | Строка подключения к базе             |
| `REDIS_URL`                    | `redis://localhost:6379/0`                           | Строка подключения к Redis            |
| `SECRET_KEY`                   | значение из репозитория                              | Секрет подписи JWT                    |
| `ALGORITHM`                    | `HS256`                                              | Алгоритм подписи JWT                  |
| `ACCESS_TOKEN_EXPIRE_MINUTES`  | `30`                                                 | Срок жизни access-токена, минут       |
| `REFRESH_TOKEN_EXPIRE_DAYS`    | `7`                                                  | Срок жизни refresh-токена, дней       |
| `REMINDER_POLL_SECONDS`        | `5`                                                  | Период проверки очереди напоминаний   |
| `REMINDER_HOUR_UTC`            | `9`                                                  | Час напоминания (UTC) в день срока    |
| `NOTIFICATIONS_HISTORY_LIMIT`  | `50`                                                 | Сколько уведомлений хранить           |
| `NOTIFICATIONS_HISTORY_TTL`    | `604800`                                             | Срок хранения истории, секунд (7 дней)|
