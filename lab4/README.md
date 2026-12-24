# ЛР 4. Інструментальні засоби керування хмарними ресурсами

Мікросервісна версія CloudTasks із ЛР 3 (auth-service, tasks-service, API-шлюз nginx, PostgreSQL)
розгортається в Kubernetes з автоматичним масштабуванням, моніторингом і оновленням без простою.

| Засіб | Для чого | Файли |
|---|---|---|
| Kubernetes (kind) | кластер, самовідновлення, rolling update | `scripts/kind.yaml` |
| Kustomize | опис застосунку, генерація ConfigMap і Secret | `k8s/app/` |
| HorizontalPodAutoscaler + metrics-server | масштабування tasks (1–6 подів) і auth (1–3) за CPU | `k8s/app/hpa.yaml` |
| Helm: kube-prometheus-stack | Prometheus Operator, Prometheus, Grafana, kube-state-metrics | `k8s/monitoring/values.yaml` |
| ServiceMonitor | збір `/metrics` сервісів (prometheus-client) | `k8s/app/servicemonitor.yaml` |
| Дашборд Grafana як код | RPS, p95, кількість подів, CPU, помилки | `k8s/monitoring/cloudtasks.json` |
| k6 | навантаження із заданим темпом запитів | `bench/load.js` |
| GitHub Actions | повний сценарій на чистій машині, результати — у гілку `lab4-results` | `.github/workflows/lab4.yml` |

## Запуск

```bash
./scripts/demo.sh        # потрібні Docker, kind, kubectl, helm, k6, python3 (playwright, matplotlib)
```

Після розгортання: застосунок — http://localhost:8080, Grafana — http://localhost:3000 (анонімний перегляд).

Сценарій: кластер → metrics-server → Helm-реліз моніторингу → образи → `kubectl apply -k` →
навантаження 20 → 100 → 200 → 20 запитів/с і журнал HPA → оновлення tasks під навантаженням і
`kubectl rollout undo` → видалення пода → запити до Prometheus → скриншоти Grafana.
