# CloudTasks Teams: API, WebSocket і веб-клієнт в одному образі. Контекст збирання — project/.
FROM python:3.13-slim AS build
WORKDIR /src
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

FROM python:3.13-slim
# MALLOC_MMAP_THRESHOLD_: буфери scrypt повертаються ОС одразу (висновок ЛР 3).
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 STATIC_DIR=/app/static MALLOC_MMAP_THRESHOLD_=1048576
WORKDIR /app
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    pip install --no-cache-dir --no-index --find-links=/wheels /wheels/* \
 && useradd --system --uid 10001 --no-create-home appuser
COPY app ./app
COPY static ./static
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=2)"
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips '*' --ws-ping-interval 20"]
