# Образ веб-шлюзу: nginx роздає клієнт і проксує /api до сервісу API.
FROM nginx:stable-alpine
ENV PORT=8080 \
    API_UPSTREAM_HOST=api:8000 \
    API_SCHEME=http \
    API_HOST=api
COPY templates/ /etc/nginx/templates/
COPY static/ /usr/share/nginx/html/
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
  CMD wget -qO- "http://127.0.0.1:${PORT}/nginx-health" >/dev/null || exit 1
