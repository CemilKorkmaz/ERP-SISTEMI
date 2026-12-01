# Gateway ajanı (demo/simülatör konteyneri)
# Build bağlamı: ./gateway
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY gateway ./gateway
RUN pip install ".[plc]"

COPY config.docker.yaml /app/config.yaml
RUN mkdir -p /app/data

CMD ["python", "-m", "gateway", "run", "--config", "/app/config.yaml"]
