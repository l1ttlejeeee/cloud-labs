# Образ API CloudTasks: багатоетапне збирання.
# Етап 1 — колеса (wheels) залежностей; етап 2 — мінімальний образ лише з потрібним.
FROM python:3.13-slim AS build
WORKDIR /src
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000
WORKDIR /app
# Колеса підключаються лише на час RUN (bind mount) і не потрапляють у шари образу.
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    pip install --no-cache-dir --no-index --find-links=/wheels /wheels/* \
 && useradd --system --uid 10001 --no-create-home appuser
COPY app ./app
USER appuser
EXPOSE 8000
# Перевірка стану без curl: стандартна бібліотека Python.
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=2)"
# exec — щоб uvicorn отримував SIGTERM напряму і коректно завершувався.
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips '*'"]
