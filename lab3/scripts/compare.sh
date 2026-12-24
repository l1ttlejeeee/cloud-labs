#!/usr/bin/env bash
# Порівняння монолітної та мікросервісної версій CloudTasks на одній машині:
# збирання, запуск, навантаження (k6), ресурси, відмовостійкість, масштабування.
# Результати: results/*.json, results/*.txt і results/summary.md.
# Потрібні: Docker з Compose, curl, python3, k6 (або Docker-образ grafana/k6).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${OUT:-results}; mkdir -p "$OUT"
VUS=${VUS:-20}; DURATION=${DURATION:-20}
MONO="docker compose -f compose.monolith.yaml"
MICRO="docker compose -f compose.micro.yaml"
MONO_URL=http://localhost:${MONO_PORT:-8081}; MICRO_URL=http://localhost:${MICRO_PORT:-8082}
[ -f .env ] && { set -a; . ./.env; set +a; }
export BENCH_PASSWORD=${BENCH_PASSWORD:-$(openssl rand -hex 16)}   # тестовий пароль для k6

step() { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
now() { date +%s.%N; }
k6run() {  # $1 — URL, $2 — мітка, далі — додаткові -e
  local url=$1 label=$2; shift 2
  if command -v k6 >/dev/null; then
    K6_NO_USAGE_REPORT=true k6 run -q -e BASE_URL="$url" -e LABEL="$label" -e VUS="$VUS" -e DURATION="$DURATION" \
      -e BENCH_PASSWORD="$BENCH_PASSWORD" -e OUT_DIR="$OUT" "$@" bench/k6.js | tee "$OUT/$label.txt" || true   # перевищені пороги k6 — це результат, а не збій скрипта
  else
    docker run --rm --network host -u "$(id -u)" -v "$PWD:/w" -w /w -e K6_NO_USAGE_REPORT=true grafana/k6:latest \
      run -q -e BASE_URL="$url" -e LABEL="$label" -e VUS="$VUS" -e DURATION="$DURATION" \
      -e BENCH_PASSWORD="$BENCH_PASSWORD" -e OUT_DIR="$OUT" "$@" bench/k6.js | tee "$OUT/$label.txt" || true
  fi
}
health_after() {  # перезапуски та OOM контейнерів проєкту $1 після навантаження
  docker ps -aq --filter "name=^$1-" | xargs docker inspect -f '{{.Name}} restarts={{.RestartCount}} oom={{.State.OOMKilled}}' | sed 's#^/##'
}
wait_ok() {  # чекає 200 від URL, друкує час очікування
  local url=$1 t0; t0=$(now)
  for _ in $(seq 1 120); do [ "$(code "$url")" = 200 ] && break; sleep 0.5; done
  python3 -c "print(round($(now)-$t0,1))"
}
stats() {  # знімок пам'яті та CPU контейнерів проєкту $1
  docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}' | grep -E "^(NAME|$1-)" || true
}

step "Обсяг коду"
python3 - "$OUT/code.json" <<'PY'
import json, pathlib, sys
def count(paths, exts=(".py",)):
    files = [f for p in paths for f in pathlib.Path(p).rglob("*") if f.suffix in exts and "tests" not in f.parts]
    return {"files": len(files), "lines": sum(1 for f in files for l in f.read_text().splitlines() if l.strip())}
deploy = lambda paths: sum(1 for p in paths for l in pathlib.Path(p).read_text().splitlines() if l.strip() and not l.lstrip().startswith("#"))
res = {
  "monolith": {"code": count(["monolith/app"]), "deploy_lines": deploy(["monolith/Dockerfile", "compose.monolith.yaml"]),
               "images": 1, "containers": 2},
  "microservices": {"code": count(["services/auth/app", "services/tasks/app"]),
                    "gateway_lines": deploy(["services/gateway/templates/default.conf.template", "services/gateway/templates/proxy.inc.template"]),
                    "deploy_lines": deploy(["services/auth/Dockerfile", "services/tasks/Dockerfile", "services/gateway/Dockerfile",
                                            "compose.micro.yaml", "db-init/10-service-roles.sh"]),
                    "images": 3, "containers": 4},
}
json.dump(res, open(sys.argv[1], "w"), indent=2); print(json.dumps(res, ensure_ascii=False))
PY

step "Збирання образів (без кешу)"
t0=$(now); $MONO build --no-cache -q; t_mono=$(python3 -c "print(round($(now)-$t0,1))")
t0=$(now); $MICRO build --no-cache -q; t_micro=$(python3 -c "print(round($(now)-$t0,1))")
docker image ls --format '{{.Repository}}:{{.Tag}}\t{{.Size}}' | grep -E '^cloudtasks-(monolith|auth|tasks|gateway):' | sort | tee "$OUT/images.txt"
echo "build_s monolith=$t_mono microservices=$t_micro" | tee "$OUT/build.txt"

# ---------------------------------------------------------------- моноліт
step "Моноліт: запуск"
t0=$(now); $MONO up -d --quiet-pull; s=$(wait_ok "$MONO_URL/health"); t=$(python3 -c "print(round($(now)-$t0,1))")
echo "startup_s monolith=$t" | tee "$OUT/startup-monolith.txt"; $MONO ps
sleep 3; stats cloudtasks-mono | tee "$OUT/stats-idle-monolith.txt"
step "Моноліт: навантаження"
( sleep $(( (DURATION + 2) * 4 + DURATION / 2 )); stats cloudtasks-mono > "$OUT/stats-load-monolith.txt" ) &
k6run "$MONO_URL" monolith; wait; health_after cloudtasks-mono | tee "$OUT/restarts-monolith.txt"
step "Моноліт: відмова процесу застосунку"
{ $MONO stop app >/dev/null 2>&1
  echo "health=$(code "$MONO_URL/health") login=$(code -X POST "$MONO_URL/api/auth/login") tasks=$(code "$MONO_URL/api/tasks")"
} | tee "$OUT/failure-monolith.txt"
$MONO down -v >/dev/null 2>&1

# ---------------------------------------------------------- мікросервіси
step "Мікросервіси: запуск"
t0=$(now); $MICRO up -d --quiet-pull; s=$(wait_ok "$MICRO_URL/health"); t=$(python3 -c "print(round($(now)-$t0,1))")
echo "startup_s microservices=$t" | tee "$OUT/startup-micro.txt"; $MICRO ps
sleep 3; stats cloudtasks-micro | tee "$OUT/stats-idle-micro.txt"
step "Мікросервіси: навантаження"
( sleep $(( (DURATION + 2) * 4 + DURATION / 2 )); stats cloudtasks-micro > "$OUT/stats-load-micro.txt" ) &
k6run "$MICRO_URL" microservices; wait; health_after cloudtasks-micro | tee "$OUT/restarts-micro.txt"
$MICRO logs --tail 15 auth tasks > "$OUT/logs-micro.txt" 2>&1 || true

step "Мікросервіси: ізоляція даних між сервісами"
{ echo -n "tasks_svc читає auth.users: "
  $MICRO exec -T -e PGPASSWORD="$TASKS_DB_PASSWORD" db psql -h 127.0.0.1 -U tasks_svc -d "${POSTGRES_DB:-cloudtasks}" \
    -tAc 'select count(*) from auth.users' 2>&1 | grep -m1 ERROR || true
  echo "через шлюз /internal/stats: $(code "$MICRO_URL/internal/stats")"
} | tee "$OUT/isolation-micro.txt"

step "Мікросервіси: відмова окремих сервісів"
login() { curl -s -X POST -H 'Content-Type: application/json' -d "{\"email\":\"$1\",\"password\":\"$BENCH_PASSWORD\"}" "$MICRO_URL/api/auth/login" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])'; }
U=$(login bench-login@example.com); A=$(login "${ADMIN_EMAIL:-admin@cloudtasks.dev}")
auth_hdr() { echo "Authorization: Bearer $1"; }
{ $MICRO stop tasks >/dev/null 2>&1
  echo "tasks зупинено: login=$(code -X POST -H 'Content-Type: application/json' -d "{\"email\":\"bench-login@example.com\",\"password\":\"$BENCH_PASSWORD\"}" "$MICRO_URL/api/auth/login") me=$(code -H "$(auth_hdr "$U")" "$MICRO_URL/api/auth/me") admin/users=$(code -H "$(auth_hdr "$A")" "$MICRO_URL/api/admin/users") admin/stats=$(code -H "$(auth_hdr "$A")" "$MICRO_URL/api/admin/stats") tasks=$(code -H "$(auth_hdr "$U")" "$MICRO_URL/api/tasks")"
  $MICRO start tasks >/dev/null 2>&1; wait_ok "$MICRO_URL/health/tasks" >/dev/null
  $MICRO stop auth >/dev/null 2>&1
  echo "auth зупинено:  login=$(code -X POST -H 'Content-Type: application/json' -d '{}' "$MICRO_URL/api/auth/login") tasks(з чинним токеном)=$(code -H "$(auth_hdr "$U")" "$MICRO_URL/api/tasks") create=$(code -X POST -H "$(auth_hdr "$U")" -H 'Content-Type: application/json' -d '{"title":"offline auth"}' "$MICRO_URL/api/tasks")"
  $MICRO start auth >/dev/null 2>&1; wait_ok "$MICRO_URL/health" >/dev/null
} | tee "$OUT/failure-micro.txt"

step "Мікросервіси: перерозподіл того самого бюджету (auth 0,1 + tasks 0,7 + шлюз 0,2)"
AUTH_CPUS=0.1 TASKS_CPUS=0.7 $MICRO up -d auth tasks >/dev/null 2>&1
wait_healthy() { for _ in $(seq 1 60); do [ "$($MICRO ps "$1" --format '{{.Health}}' | grep -c healthy)" -ge "$2" ] && break; sleep 1; done; }
wait_healthy auth 1; wait_healthy tasks 1
$MICRO restart gateway >/dev/null 2>&1; wait_ok "$MICRO_URL/health" >/dev/null
docker inspect -f '{{.Name}} cpus={{.HostConfig.NanoCpus}}' $($MICRO ps -q auth tasks) | sed 's#^/##' | tee "$OUT/rebalance-cpus.txt"
k6run "$MICRO_URL" microservices-rebalanced -e SCENARIOS=list,get,create,mixed

step "Мікросервіси: масштабування лише tasks-service (×2, по 0,4 CPU)"
$MICRO up -d auth tasks >/dev/null 2>&1                      # повертаємо ліміти за замовчуванням
$MICRO up -d --no-recreate --scale tasks=2 tasks >/dev/null 2>&1
wait_healthy tasks 2
$MICRO restart gateway >/dev/null 2>&1; wait_ok "$MICRO_URL/health" >/dev/null   # nginx перечитує DNS
sleep 2
for _ in $(seq 1 8); do curl -s -D- -o /dev/null -H "$(auth_hdr "$U")" "$MICRO_URL/api/tasks" | grep -i x-served-by | tr -d '\r'; done | sort | uniq -c | tee "$OUT/scale-balance.txt"
k6run "$MICRO_URL" microservices-tasks-x2 -e SCENARIOS=list,get,create,mixed
stats cloudtasks-micro | tee "$OUT/stats-scaled-micro.txt"
$MICRO down -v >/dev/null 2>&1

step "Підсумок"
python3 scripts/summary.py "$OUT" | tee "$OUT/summary.md"
