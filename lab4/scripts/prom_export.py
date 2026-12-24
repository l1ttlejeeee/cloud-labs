"""Вивантаження рядів Prometheus за проміжок часу (резервні дані для графіків звіту)."""
import json
import sys
import urllib.parse
import urllib.request

out, start_ms, end_ms = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
NS = 'namespace="cloudtasks"'
QUERIES = {
    "rps": f'sum by (service) (rate(http_requests_total{{{NS}}}[30s]))',
    "p95": f'histogram_quantile(0.95, sum by (le, service) (rate(http_request_duration_seconds_bucket{{{NS}}}[30s])))',
    "replicas": f'kube_horizontalpodautoscaler_status_current_replicas{{{NS}}}',
    "rps_per_pod": f'sum by (pod) (rate(http_requests_total{{{NS},service="tasks"}}[30s]))',
    "errors": f'sum by (service) (rate(http_requests_total{{{NS},status=~"5.."}}[30s]))',
}
data = {}
for name, q in QUERIES.items():
    params = urllib.parse.urlencode({"query": q, "start": start_ms / 1000, "end": end_ms / 1000, "step": 5})
    data[name] = json.load(urllib.request.urlopen("http://localhost:9090/api/v1/query_range?" + params, timeout=30))["data"]["result"]
json.dump(data, open(out, "w"))
print({k: len(v) for k, v in data.items()})
