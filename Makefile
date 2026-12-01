# ---------------------------------------------------------------------------
# Geliştirici kısayolları
# ---------------------------------------------------------------------------
PY ?= python3
VENV ?= .venv
BIN := $(CURDIR)/$(VENV)/bin

.PHONY: help install demo broker api gateway web-dev build test lint format up down logs psql clean

help:
	@echo "Kullanılabilir hedefler:"
	@echo "  make install   - Python sanal ortamı + bağımlılıklar + npm paketleri"
	@echo "  make demo      - Broker + API + simülatör gateway'i birlikte çalıştır"
	@echo "  make broker    - Sadece yerel MQTT broker (amqtt)"
	@echo "  make api       - Sadece FastAPI (http://localhost:8000)"
	@echo "  make gateway   - Sadece simülatör gateway"
	@echo "  make web-dev   - Vite geliştirme sunucusu (http://localhost:5173)"
	@echo "  make build     - React üretim derlemesi (backend tek porttan sunar)"
	@echo "  make test      - Backend + gateway testleri"
	@echo "  make lint      - ruff + tsc denetimi"
	@echo "  make up/down   - Docker Compose ile tam sistem"

install:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -U pip
	$(BIN)/pip install -e "backend[dev]" -e "gateway[dev]" amqtt
	cd web && npm ci

demo:
	./scripts/dev.sh

broker:
	$(BIN)/amqtt -c infra/dev/broker.amqtt.yaml

api:
	cd backend && $(BIN)/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

gateway:
	cd gateway && $(BIN)/python -m gateway run --config config.demo.yaml

web-dev:
	cd web && npm run dev

build:
	cd web && npm run build

test:
	cd backend && $(BIN)/pytest -q
	cd gateway && $(BIN)/pytest -q

lint:
	$(BIN)/ruff check backend gateway
	cd web && npx tsc -b

up:
	docker compose up -d --build
	@echo "ERP hazır: http://localhost:8000  (admin/admin123)"

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

psql:
	docker compose exec db psql -U erp -d erp

clean:
	rm -rf data/*.db data/*.sqlite3 backend/data gateway/data web/dist .dev-logs
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
