# Vite emits architecture-independent static assets; build them natively.
FROM --platform=$BUILDPLATFORM node:22-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AAE_FRONTEND_DIST=/app/frontend/dist

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY --from=frontend-builder /frontend/dist /app/frontend/dist

RUN pip install --no-cache-dir ".[api,orchestrator,viz,mcp,warehouse]" \
    && groupadd --system aae \
    && useradd --system --gid aae --no-create-home --shell /usr/sbin/nologin aae \
    && mkdir -p /var/lib/aae-config \
    && chown aae:aae /var/lib/aae-config

USER aae

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).read()"]

CMD ["uvicorn", "aae.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
