"""Метрики Prometheus: кількість і тривалість HTTP-запитів (ендпоінт /metrics)."""
from __future__ import annotations

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter("http_requests_total", "HTTP requests", ["service", "method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP request duration", ["service", "method", "route"],
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))


def instrument(app: FastAPI, service: str) -> None:
    @app.middleware("http")
    async def collect(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")  # шаблон маршруту, а не конкретний id
        if path not in ("/metrics", "/health"):
            LATENCY.labels(service, request.method, path).observe(time.perf_counter() - start)
            REQUESTS.labels(service, request.method, path, str(response.status_code)).inc()
        return response

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
