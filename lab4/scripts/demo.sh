#!/usr/bin/env bash
# ЛР 4: мікросервіси з ЛР 3 у Kubernetes (kind) з автомасштабуванням (HPA),
# моніторингом (Prometheus + Grafana через Helm) і оновленням без простою.
# Потрібні: Docker, kind, kubectl, helm, k6, python3 з playwright (для скриншотів).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${OUT:-results}; mkdir -p "$OUT"
CLUSTER=${CLUSTER:-cloudtasks}
NS=cloudtasks
export BENCH_PASSWORD=${BENCH_PASSWORD:-$(openssl rand -hex 16)}   # тестовий пароль для k6
K="kubectl -n $NS"
step() { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }
ms() { date +%s%3N; }

step "Кластер kind"
kind get clusters | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" --config scripts/kind.yaml --wait 120s
kubectl get nodes -o wide | tee "$OUT/nodes.txt"

step "metrics-server (джерело метрик CPU для HPA)"
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml >/dev/null
kubectl -n kube-system patch deploy metrics-server --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' >/dev/null || true

step "Моніторинг: kube-prometheus-stack (Helm)"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null
helm repo update >/dev/null
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace \
  -f k8s/monitoring/values.yaml --set grafana.adminPassword="$(openssl rand -hex 16)" --wait --timeout 10m
kubectl apply -k k8s/monitoring
helm list -n monitoring | tee "$OUT/helm.txt"

step "Образи сервісів (код ЛР 3) і завантаження в кластер"
docker build -q -t cloudtasks-auth:3.1.0 ../lab3/services/auth
docker build -q -t cloudtasks-tasks:3.1.0 ../lab3/services/tasks
docker build -q -t cloudtasks-gateway:3.1.0 -f ../lab3/services/gateway/Dockerfile ../lab3
kind load docker-image --name "$CLUSTER" cloudtasks-auth:3.1.0 cloudtasks-tasks:3.1.0 cloudtasks-gateway:3.1.0

step "Розгортання застосунку (Kustomize)"
if [ ! -f k8s/app/secrets.env ]; then
  pg=$(openssl rand -hex 16); a=$(openssl rand -hex 16); t=$(openssl rand -hex 16)
  cat > k8s/app/secrets.env <<ENV
POSTGRES_PASSWORD=$pg
AUTH_DB_PASSWORD=$a
TASKS_DB_PASSWORD=$t
AUTH_DATABASE_URL=postgresql://auth_svc:$a@db:5432/cloudtasks
TASKS_DATABASE_URL=postgresql://tasks_svc:$t@db:5432/cloudtasks
JWT_SECRET=$(openssl rand -hex 32)
INTERNAL_TOKEN=$(openssl rand -hex 16)
ENV
fi
t0=$(ms)
kubectl apply -k k8s/app
$K rollout status statefulset/db --timeout 180s
for d in auth tasks gateway; do $K rollout status deploy/$d --timeout 180s; done
for _ in $(seq 1 60); do [ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8080/health/tasks)" = 200 ] && break; sleep 2; done
echo "deploy_seconds=$(( ($(ms) - t0) / 1000 ))" | tee "$OUT/deploy-time.txt"
$K get deploy,statefulset,svc,hpa,pods -o wide > "$OUT/k8s-objects.txt"; cat "$OUT/k8s-objects.txt"
sleep 40   # HPA отримує перші метрики CPU

step "Автомасштабування під навантаженням"
sampler() {
  echo "t_s,tasks_current,tasks_desired,tasks_cpu_pct,auth_current,tasks_ready_pods" > "$OUT/hpa-timeline.csv"
  local start; start=$(date +%s)
  while :; do
    h=$($K get hpa tasks -o jsonpath='{.status.currentReplicas},{.status.desiredReplicas},{.status.currentMetrics[0].resource.current.averageUtilization}' || true)
    a=$($K get hpa auth -o jsonpath='{.status.currentReplicas}' || true)
    r=$($K get deploy tasks -o jsonpath='{.status.readyReplicas}' || true)
    echo "$(( $(date +%s) - start )),$h,$a,${r:-0}" >> "$OUT/hpa-timeline.csv"
    sleep 5
  done
}
sampler & SAMPLER=$!
T_LOAD_FROM=$(ms)
k6 run -q -e MODE=ramp -e OUT_DIR="$OUT" bench/load.js | tee "$OUT/k6-ramp.txt" || true
sleep 60   # спостерігаємо зменшення кількості подів після навантаження
T_LOAD_TO=$(ms)
kill $SAMPLER; wait $SAMPLER 2>/dev/null || true
$K describe hpa tasks | sed -n '/Events:/,$p' | tee "$OUT/hpa-events.txt"
python3 scripts/plot_timeline.py "$OUT/hpa-timeline.csv" "$OUT/hpa-timeline.png" || true

step "Оновлення без простою (rolling update) і відкат"
docker tag cloudtasks-tasks:3.1.0 cloudtasks-tasks:3.1.1
kind load docker-image --name "$CLUSTER" cloudtasks-tasks:3.1.1
T_ROLL_FROM=$(ms)
k6 run -q -e MODE=steady -e DURATION=100s -e OUT_DIR="$OUT" bench/load.js > "$OUT/k6-steady.txt" 2>&1 &
K6=$!
sleep 15
{ echo "$(date +%T) set image tasks=cloudtasks-tasks:3.1.1"
  $K set image deploy/tasks tasks=cloudtasks-tasks:3.1.1
  $K annotate deploy/tasks kubernetes.io/change-cause="tasks 3.1.1" --overwrite
  $K rollout status deploy/tasks --timeout 180s
  sleep 15
  echo "$(date +%T) rollout undo"
  $K rollout undo deploy/tasks
  $K rollout status deploy/tasks --timeout 180s
  $K annotate deploy/tasks kubernetes.io/change-cause="rollback to tasks 3.1.0" --overwrite
  echo "$(date +%T) done"
} 2>&1 | tee "$OUT/rollout.txt"
wait $K6 || true
T_ROLL_TO=$(ms)
cat "$OUT/k6-steady.txt"
$K rollout history deploy/tasks | tee "$OUT/rollout-history.txt"

step "Самовідновлення: видалення пода"
pod=$($K get pods -l app=auth -o jsonpath='{.items[0].metadata.name}')
t0=$(ms); $K delete pod "$pod" --wait=false
new_ready() {  # з'явився інший под auth у стані Ready
  $K get pods -l app=auth -o jsonpath='{range .items[*]}{.metadata.name} {.status.conditions[?(@.type=="Ready")].status}{"\n"}{end}' \
    | awk -v old="$pod" '$1 != old && $2 == "True"' | grep -q .
}
for _ in $(seq 1 240); do new_ready && break; sleep 0.5; done
echo "deleted=$pod recovered_seconds=$(( ($(ms) - t0) / 1000 ))" | tee "$OUT/self-healing.txt"

step "Дані Prometheus"
psvc=$(kubectl -n monitoring get svc -l app=kube-prometheus-stack-prometheus -o jsonpath='{.items[0].metadata.name}')
kubectl -n monitoring port-forward "svc/$psvc" 9090:9090 >/dev/null 2>&1 & PF=$!
sleep 3
q() { python3 scripts/promq.py "$1" || true; }
{ echo "Цілі збору метрик (up):"; q "up{namespace=\"$NS\"}"
  echo "Запитів за останні 20 хв за сервісом:"; q "sum by (service) (increase(http_requests_total{namespace=\"$NS\"}[20m]))"
  echo "Максимум подів tasks за 20 хв:"; q "max_over_time(kube_horizontalpodautoscaler_status_current_replicas{namespace=\"$NS\",horizontalpodautoscaler=\"tasks\"}[20m])"
} | tee "$OUT/prometheus.txt"
python3 scripts/prom_export.py "$OUT/prom-load.json" "$T_LOAD_FROM" "$T_LOAD_TO" || true
python3 scripts/prom_export.py "$OUT/prom-rollout.json" "$T_ROLL_FROM" "$T_ROLL_TO" || true
kill $PF 2>/dev/null || true

step "Скриншоти Grafana"
python3 scripts/screenshot.py "$OUT" "$T_LOAD_FROM" "$T_LOAD_TO" "$T_ROLL_FROM" "$T_ROLL_TO" || true
ls -la "$OUT"
