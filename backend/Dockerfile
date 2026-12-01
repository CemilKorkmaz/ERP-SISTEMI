# ---------------------------------------------------------------------------
# ERP backend + React arayüzü (tek konteyner, tek port)
# Build bağlamı: depo kökü  ->  docker build -f backend/Dockerfile .
# ---------------------------------------------------------------------------

# 1) Arayüz derlemesi
FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# 2) Python çalışma ortamı
FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    WEB_DIST=/app/web

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install .

COPY --from=web /web/dist /app/web

RUN useradd --create-home --uid 10001 erp \
    && mkdir -p /app/data \
    && chown -R erp:erp /app
USER erp

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
