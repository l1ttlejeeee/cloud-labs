# ЛР 3. Порівняння монолітної та мікросервісної архітектури

Один застосунок — CloudTasks (менеджер задач із JWT-автентифікацією) — у двох версіях
з однаковим публічним API і спільним веб-клієнтом (`static/`).

| | Моноліт | Мікросервіси |
|---|---|---|
| Код | `monolith/` | `services/auth`, `services/tasks`, `services/gateway` |
| Процеси | один FastAPI-процес: API + клієнт | nginx-шлюз, auth-service, tasks-service |
| Дані | одна схема, зовнішній ключ `tasks.owner_id → users.id` | схема й роль БД на кожен сервіс, без доступу до чужих даних |
| Автентифікація | токен → пошук користувача в БД | auth видає JWT; tasks перевіряє підпис локально |
| Адмін-статистика | один SQL-запит | auth запитує `GET /internal/stats` у tasks |
| Docker Compose | `compose.monolith.yaml` (порт 8081) | `compose.micro.yaml` (порт 8082) |

```
мікросервіси:  браузер → gateway (nginx) ─┬─ /api/auth/*, /api/admin/* → auth-service ─→ схема auth
                                          │                                │ /internal/* (X-Internal-Token)
                                          └─ /api/tasks*              → tasks-service ←┘ → схема tasks
```

## Запуск

```bash
cp .env.example .env          # задати паролі й секрети
docker compose -f compose.monolith.yaml up -d --build   # http://localhost:8081
docker compose -f compose.micro.yaml up -d --build      # http://localhost:8082
```

## Тести

```bash
cd monolith && pip install -r requirements-dev.txt && pytest      # 11 тестів
cd services/auth && pytest                                         # 10 тестів, сервіс задач підмінено
cd services/tasks && pytest                                        # 8 тестів, токени генеруються в тесті
```

`TEST_DATABASE_URL=postgresql://…` — прогін на PostgreSQL.

## Порівняння

`scripts/compare.sh` збирає обидві версії, запускає їх по черзі з однаковим бюджетом CPU
(моноліт — 1 CPU; мікросервіси — auth 0,4 + tasks 0,4 + шлюз 0,2), навантажує k6 (`bench/k6.js`),
перевіряє відмову окремих компонентів і масштабування tasks-service. Підсумок — `results/summary.md`.
Скрипт виконується в GitHub Actions (`.github/workflows/lab3.yml`), результати — в артефакті `lab3-results`.

## Хмара (Render)

`render.yaml` — Blueprint із чотирма Docker-сервісами: `cloudtasks-uchenyk-mono` і
`cloudtasks-uchenyk-gw` → `cloudtasks-uchenyk-auth`, `cloudtasks-uchenyk-tasks`.
Обидві версії використовують PostgreSQL із ЛР 1, кожен компонент — у власній схемі (`DB_SCHEMA`).
