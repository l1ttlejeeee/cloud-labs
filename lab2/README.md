# ЛР 2 — CloudTasks у контейнерах

Застосунок CloudTasks з ЛР 1, розділений на контейнери: веб-шлюз **nginx**, дві репліки
**API** (FastAPI), **PostgreSQL**, **Redis** і одноразовий контейнер **migrate**.
Запуск локально — Docker Compose, у хмарі — два Docker-сервіси Render + керований Redis.

## Архітектура

| Контейнер | Образ | Призначення |
|---|---|---|
| `web` | `nginx:stable-alpine` + клієнт | роздає веб-клієнт, проксує `/api`, `/docs`, `/health` до API, балансує між репліками, обмежує частоту запитів до `/api/auth/` |
| `api` ×2 | `python:3.13-slim` + застосунок | REST API; у заголовку `X-Served-By` — ім'я репліки |
| `migrate` | той самий образ, що й `api` | створює схему БД (під advisory lock) і завершується до старту API |
| `db` | `postgres:17-alpine` | дані; том `pgdata` |
| `redis` | `redis:7-alpine` | спільні для реплік лічильник невдалих входів і кеш статистики |

Мережі: `frontend` (лише `web`, опублікований порт 8080) і внутрішня `backend` (`internal: true`) —
БД, Redis і API недоступні з хоста й не мають виходу в інтернет.

## Нове порівняно з ЛР 1

- **Захист від підбору пароля:** після 5 невдалих входів у обліковий запис — 429 на 15 хв;
  лічильник у Redis, тож діє однаково на всіх репліках. Додатково nginx обмежує `/api/auth/`
  до 30 запитів за хвилину з однієї IP-адреси.
- **Кеш статистики адміністратора** в Redis (30 с, заголовок `X-Cache: HIT|MISS`), скидається при зміні даних.
- **Стійкість:** без Redis API працює далі (`/health` → `cache: unavailable`); якщо репліка
  недоступна, nginx повторює запит на іншій (`proxy_next_upstream`).
- `/health` показує репліку, БД і кеш; футер клієнта — ті самі дані.

## Запуск

```bash
cd lab2
cp .env.example .env          # задайте POSTGRES_PASSWORD і JWT_SECRET
docker compose up -d --build
docker compose ps             # усі сервіси healthy, migrate — Exited (0)
```

Відкрийте http://localhost:8080. Email із `ADMIN_EMAIL` отримує роль admin.

Автоматична перевірка запущеного стека (балансування, кеш, захист від підбору пароля,
обмеження частоти в nginx, відмова репліки, недоступність Redis):

```bash
./scripts/smoke.sh
```

Те саме виконує GitHub Actions (`.github/workflows/lab2.yml`) на кожен push у `lab2/`:
спершу pytest із PostgreSQL і Redis, потім `docker compose up` і `smoke.sh`.

Корисні команди:

```bash
for i in 1 2 3 4; do curl -sI localhost:8080/health | grep -i x-served-by; done   # балансування
docker compose logs -f api                                                      # журнали реплік
docker compose up -d --scale api=3                                              # більше реплік
docker compose down            # зупинити (дані в томі pgdata зберігаються)
docker compose down -v         # зупинити й видалити дані
```

## Тести

```bash
cd api
pip install -r requirements-dev.txt
pytest                                                       # SQLite + сховище в пам'яті
TEST_DATABASE_URL=postgresql://… TEST_REDIS_URL=redis://localhost:6379/1 pytest
```

## Розгортання в хмарі (Render)

`lab2/render.yaml` створює `cloudtasks-uchenyk-api` і `cloudtasks-uchenyk-web` (Docker, тариф Free)
та `cloudtasks-kv` (Render Key Value). Безкоштовна Postgres у робочому просторі може бути лише одна,
тому використовується база `cloudtasks-db` з ЛР 1.

1. Render → **New → Blueprint** → репозиторій `cloud-labs`, **Blueprint Path**: `lab2/render.yaml`.
2. `DATABASE_URL` — **Internal Database URL** з картки `cloudtasks-db` (Connect → Internal);
   `ADMIN_EMAIL` — email адміністратора.
3. **Deploy Blueprint**. Застосунок: `https://cloudtasks-uchenyk-web.onrender.com`.

Безкоштовні веб-сервіси Render не приймають трафік приватної мережі, тому шлюз звертається до API
за публічною HTTPS-адресою (`API_SCHEME=https`).
