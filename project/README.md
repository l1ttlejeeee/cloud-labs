# Навчальний проєкт: CloudTasks Teams

Спільні дошки задач для команд з оновленнями в реальному часі. Розвиток CloudTasks із ЛР 1–4.

- **Дошки й учасники**: власник створює дошку і додає учасників за email.
- **Канбан**: колонки «До виконання», «У роботі», «Виконано», перетягування карток, пріоритет, виконавець, термін.
- **Коментарі** і **журнал дій** дошки.
- **Наживо**: зміни, зроблені одним учасником, одразу з'являються в інших (WebSocket); видно, хто зараз на дошці.
- **Масштабування**: репліки не мають спільного стану в пам'яті — події між ними передає Redis pub/sub.

## Технології

FastAPI (REST + WebSocket), SQLAlchemy 2 + PostgreSQL, Redis (pub/sub, присутність), JWT,
клієнт без фреймворків, Docker, nginx, GitHub Actions, Render (Docker-сервіс, Postgres, Key Value),
метрики Prometheus (`/metrics`).

## Запуск

```bash
cp .env.example .env              # задати пароль БД і JWT_SECRET
docker compose up -d --build      # http://localhost:8090 — 2 репліки за nginx
python scripts/e2e.py http://localhost:8090   # перевірка подій між репліками (pip install websockets)
```

Без Docker: `pip install -r requirements-dev.txt && uvicorn app.main:create_app --factory` (SQLite, брокер у пам'яті).

## Тести

`pytest` — 7 тестів; з `TEST_DATABASE_URL` і `TEST_REDIS_URL` — на PostgreSQL з перевіркою доставки подій між двома екземплярами застосунку.

## Хмара

`render.yaml` — Render Blueprint (Docker-сервіс `cloudtasks-uchenyk-teams`).
