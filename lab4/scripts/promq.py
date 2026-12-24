"""Запит до Prometheus HTTP API: python3 promq.py '<PromQL>'."""
import json
import sys
import urllib.parse
import urllib.request

url = "http://localhost:9090/api/v1/query?" + urllib.parse.urlencode({"query": sys.argv[1]})
result = json.load(urllib.request.urlopen(url, timeout=10))["data"]["result"]
for item in result:
    labels = ", ".join(f"{k}={v}" for k, v in sorted(item["metric"].items()) if k in ("service", "pod", "job", "horizontalpodautoscaler"))
    print(f"  {labels or '—'}: {item['value'][1]}")
if not result:
    print("  —")
