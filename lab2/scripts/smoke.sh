#!/usr/bin/env bash
# Перевірка запущеного стека CloudTasks (ЛР 2): docker compose up -d --build, потім
#   ./scripts/smoke.sh                 # з каталогу lab2
# SKIP_DOCKER=1 — пропустити кроки, що зупиняють контейнери (відмова репліки, Redis).
set -euo pipefail
BASE=${BASE:-http://localhost:8080}
ok()   { printf '  \033[32mOK\033[0m   %s\n' "$*"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$*"; exit 1; }
step() { printf '\n== %s\n' "$*"; }
json() { python3 -c "import sys,json; d=json.load(sys.stdin); print(d$1)"; }
post() { curl -s -o /tmp/body -w '%{http_code}' -X POST "$BASE$1" -H 'content-type: application/json' ${3:+-H "Authorization: Bearer $3"} -d "$2"; }

step "Очікування готовності шлюзу та API"
for _ in $(seq 1 60); do curl -fs "$BASE/health" >/dev/null 2>&1 && break; sleep 2; done
curl -fs "$BASE/health" >/dev/null || fail "/health не відповідає"
ok "$(curl -s "$BASE/health")"

step "Реєстрація адміністратора і задачі"
EMAIL="admin@cloudtasks.dev"; PASS="admin-$RANDOM-pass"
code=$(post /api/auth/register "{\"email\":\"$EMAIL\",\"password\":\"$PASS\"}")
[[ $code == 201 || $code == 409 ]] || fail "register: $code"
[[ $code == 409 ]] && { echo "  (адміністратор уже є — пропускаю кроки з ним)"; SKIP_ADMIN=1; }
if [[ -z ${SKIP_ADMIN:-} ]]; then
  TOKEN=$(json "['access_token']" </tmp/body)
  for t in "Здати ЛР 2" "Зібрати образи" "Перевірити балансування"; do
    [[ $(post /api/tasks "{\"title\":\"$t\"}" "$TOKEN") == 201 ]] || fail "create task"
  done
  ok "3 задачі створено"
  c1=$(curl -s -D - -o /dev/null "$BASE/api/admin/stats" -H "Authorization: Bearer $TOKEN" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-cache"{print $2}')
  c2=$(curl -s -D - -o /dev/null "$BASE/api/admin/stats" -H "Authorization: Bearer $TOKEN" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-cache"{print $2}')
  [[ $c1 == MISS && $c2 == HIT ]] || fail "кеш статистики: $c1 → $c2"
  ok "кеш статистики в Redis: $c1 → $c2"
fi

step "Балансування між репліками API"
declare -A seen=()
for _ in $(seq 1 12); do
  r=$(curl -s -D - -o /dev/null "$BASE/health" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-served-by"{print $2}')
  seen[$r]=$(( ${seen[$r]:-0} + 1 ))
done
for k in "${!seen[@]}"; do echo "  $k: ${seen[$k]} запитів"; done
(( ${#seen[@]} >= 2 )) || fail "усі запити обробила одна репліка"
ok "запити розподілено між ${#seen[@]} репліками"

step "Захист від підбору пароля (лічильник у Redis, спільний для реплік)"
post /api/auth/register '{"email":"victim@example.com","password":"victim-pass-123"}' >/dev/null
codes=""
for _ in $(seq 1 6); do codes+="$(post /api/auth/login '{"email":"victim@example.com","password":"wrong-pass-1"}') "; done
echo "  коди: $codes"
[[ $codes == "401 401 401 401 401 429 " ]] || fail "очікувалось 5×401, потім 429"
ok "після 5 невдалих спроб — 429"

step "Обмеження частоти в nginx (/api/auth/: 30 запитів/хв, сплеск 10)"
sleep 20   # відновити «відро» після попередніх кроків
codes=""
for i in $(seq 1 15); do codes+="$(post /api/auth/login "{\"email\":\"rl$i@example.com\",\"password\":\"whatever-123\"}") "; done
echo "  коди: $codes"
[[ $codes == *429* ]] || fail "nginx не обмежив частоту"
grep -q "429 Too Many Requests" /tmp/body || fail "останню відповідь 429 дав не nginx"
ok "nginx повертає 429 після сплеску"

if [[ -z ${SKIP_DOCKER:-} ]]; then
  step "Відмова однієї репліки API"
  victim=$(docker compose ps -q api | head -1)
  docker stop "$victim" >/dev/null
  bad=0; for _ in $(seq 1 10); do [[ $(curl -s -o /dev/null -w '%{http_code}' "$BASE/health") == 200 ]] || bad=$((bad+1)); done
  docker start "$victim" >/dev/null
  (( bad == 0 )) || fail "$bad з 10 запитів не вдалися"
  ok "10/10 запитів успішні, поки одна репліка зупинена"

  step "Недоступність Redis"
  docker compose stop redis >/dev/null
  cache=$(curl -s "$BASE/health" | json "['cache']")
  code=$(post /api/auth/login '{"email":"victim@example.com","password":"victim-pass-123"}')
  docker compose start redis >/dev/null
  [[ $cache == unavailable && $code == 200 ]] || fail "cache=$cache, login=$code"
  ok "API працює без Redis (cache=$cache, вхід — $code)"
fi

printf '\n\033[32mУсі перевірки пройдено.\033[0m\n'
