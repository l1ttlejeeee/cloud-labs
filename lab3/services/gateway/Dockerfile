# API-шлюз мікросервісної версії: nginx роздає веб-клієнт і маршрутизує запити
# до auth-service і tasks-service. Контекст збирання — каталог lab3/.
FROM nginx:stable-alpine
ENV PORT=8080 \
    UPSTREAM_SCHEME=http \
    AUTH_UPSTREAM=auth:8000 AUTH_HOST=auth \
    TASKS_UPSTREAM=tasks:8000 TASKS_HOST=tasks
COPY services/gateway/templates/ /etc/nginx/templates/
COPY static/ /usr/share/nginx/html/
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
  CMD wget -qO- "http://127.0.0.1:${PORT}/nginx-health" >/dev/null || exit 1
