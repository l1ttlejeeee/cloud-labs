# ЛР 1 — CloudTasks: хмарний менеджер задач

Веб-застосунок для ведення задач: реєстрація та вхід (JWT), створення, редагування,
фільтрація й видалення задач, роль адміністратора зі статистикою. Серверна частина —
**FastAPI + SQLAlchemy + PostgreSQL**, клієнт — односторінковий веб-інтерфейс на чистому
JavaScript, який роздає той самий сервер. Розгортання — **Render** (PaaS) за Blueprint `../render.yaml`.

## Можливості

| Вимога ЛР | Реалізація |
|---|---|
| Серверна частина в хмарі | FastAPI-сервіс на Render (Free web service) |
| Клієнтська частина | веб-клієнт `static/` (HTML/CSS/JS, `fetch`) |
| Отримання даних із сервера | `GET /api/tasks` з фільтром за статусом, пошуком і пагінацією |
| Надсилання даних на сервер | `POST`/`PATCH`/`DELETE /api/tasks…` |
| Постійне сховище | PostgreSQL (Render Postgres), ORM SQLAlchemy 2 + psycopg 3 |
| Автентифікація | реєстрація та вхід, паролі — scrypt із сіллю, токен JWT (HS256, 60 хв) |
| Авторизація | кожен бачить лише свої задачі; `/api/admin/*` — лише роль `admin` |
| Документація API | Swagger UI на `/docs`, OpenAPI — `/openapi.json` |

## API

| Метод і шлях | Опис | Доступ |
|---|---|---|
| `POST /api/auth/register` | реєстрація, повертає JWT | усі |
| `POST /api/auth/login` | вхід, повертає JWT | усі |
| `GET /api/auth/me` | поточний користувач | автентифіковані |
| `GET /api/tasks?status=&q=&limit=&offset=` | свої задачі | автентифіковані |
| `POST /api/tasks` | створити задачу | автентифіковані |
| `GET/PATCH/DELETE /api/tasks/{id}` | задача (чужа → 404) | власник |
| `GET /api/admin/stats`, `GET /api/admin/users` | статистика, користувачі | `admin` |
| `GET /health` | стан сервісу й БД (для health check Render) | усі |

## Локальний запуск

Потрібен Python 3.13 (підійде й 3.11+).

```bash
cd lab1
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:create_app --factory --reload
```

Відкрийте http://127.0.0.1:8000. Без змінної `DATABASE_URL` використовується файл SQLite
`cloudtasks.db`; для PostgreSQL:

```bash
export DATABASE_URL=postgresql://user:password@localhost:5432/cloudtasks
export JWT_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
export ADMIN_EMAIL=admin@example.com   # цей email отримає роль admin при реєстрації
```

### Тести

```bash
pytest                                                     # SQLite
TEST_DATABASE_URL=postgresql://user:pass@localhost/test pytest   # PostgreSQL
```

## Розгортання на Render

1. Завантажте репозиторій на GitHub.
2. Render Dashboard → **New → Blueprint** → виберіть репозиторій. Render прочитає `render.yaml`
   і створить веб-сервіс `cloudtasks` і базу `cloudtasks-db` (обидва — тариф Free, регіон Frankfurt).
3. Введіть значення `ADMIN_EMAIL` (email, який стане адміністратором) і натисніть **Deploy Blueprint**.
4. Після збирання застосунок доступний за адресою `https://cloudtasks-XXXX.onrender.com`.
   Кожен `git push` у гілку `main` розгортається автоматично.

Особливості безкоштовного тарифу: сервіс засинає після 15 хв без запитів (перший запит — до хвилини),
безкоштовна БД діє 30 днів.

| Змінна | Призначення |
|---|---|
| `DATABASE_URL` | рядок підключення PostgreSQL (у Render — з бази `cloudtasks-db`) |
| `JWT_SECRET` | ключ підпису токенів (у Render генерується автоматично) |
| `JWT_TTL_MINUTES` | строк дії токена, за замовчуванням 60 |
| `ADMIN_EMAIL` | email адміністратора |

## Структура

```
lab1/
  app/main.py          створення застосунку, /health, роздача клієнта
  app/config.py        налаштування зі змінних середовища
  app/db.py            SQLAlchemy engine, сесії
  app/models.py        User, Task
  app/schemas.py       Pydantic-схеми запитів і відповідей
  app/security.py      scrypt, JWT, залежності current_user / require_admin
  app/routers/         auth, tasks, admin
  static/              веб-клієнт
  tests/               pytest
```
