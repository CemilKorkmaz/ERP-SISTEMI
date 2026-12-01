#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Docker olmadan yerel demo: MQTT broker + ERP API/Web + simülatör gateway
#
#   ./scripts/dev.sh              -> http://localhost:8000
#   ./scripts/dev.sh --no-web     -> arayüz derlemesini atla
#
# Ctrl+C ile tüm süreçler kapatılır.
# ---------------------------------------------------------------------------
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${VENV:-$ROOT/.venv}"
LOG_DIR="$ROOT/.dev-logs"
mkdir -p "$LOG_DIR" "$ROOT/backend/data" "$ROOT/gateway/data"

if [[ ! -x "$VENV/bin/python" ]]; then
  echo "Sanal ortam bulunamadı. Önce: make install" >&2
  exit 1
fi

BUILD_WEB=1
[[ "${1:-}" == "--no-web" ]] && BUILD_WEB=0

if [[ $BUILD_WEB -eq 1 && "${SKIP_WEB_BUILD:-0}" != "1" ]]; then
  if [[ ! -f "$ROOT/web/dist/index.html" || -n "$(find "$ROOT/web/src" -newer "$ROOT/web/dist/index.html" -print -quit 2>/dev/null)" ]]; then
    echo "→ Arayüz derleniyor…"
    (cd "$ROOT/web" && npm run build >/dev/null)
  fi
fi

PIDS=()
cleanup() {
  echo ""
  echo "→ Kapatılıyor…"
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# 1) MQTT broker (port 1883 doluysa zaten çalışıyor kabul et)
if (exec 3<>/dev/tcp/127.0.0.1/1883) 2>/dev/null; then
  echo "→ MQTT broker zaten çalışıyor (1883)"
else
  echo "→ MQTT broker başlatılıyor (amqtt, 1883)"
  "$VENV/bin/amqtt" -c "$ROOT/infra/dev/broker.amqtt.yaml" >"$LOG_DIR/broker.log" 2>&1 &
  PIDS+=($!)
  sleep 1
fi

# 2) Backend + arayüz
echo "→ ERP backend başlatılıyor (8000)"
(cd "$ROOT/backend" && "$VENV/bin/uvicorn" app.main:app --host 0.0.0.0 --port 8000) \
  >"$LOG_DIR/backend.log" 2>&1 &
PIDS+=($!)

for _ in $(seq 1 40); do
  if "$VENV/bin/python" - <<'PY' 2>/dev/null
import json, urllib.request
with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=1) as response:
    assert json.load(response)["database"]["ok"]
PY
  then break; fi
  sleep 0.5
done

# 3) Gateway (sanal PLC'ler)
echo "→ Gateway (3 sanal fırın) başlatılıyor"
(cd "$ROOT/gateway" && "$VENV/bin/python" -m gateway run --config config.demo.yaml) \
  >"$LOG_DIR/gateway.log" 2>&1 &
PIDS+=($!)

cat <<EOF

  ┌────────────────────────────────────────────────────────────┐
  │  Fırın ERP demo çalışıyor                                  │
  │  Arayüz : http://localhost:8000                            │
  │  API    : http://localhost:8000/docs                       │
  │  Giriş  : admin / admin123                                 │
  │  Loglar : .dev-logs/                                       │
  └────────────────────────────────────────────────────────────┘

  Durdurmak için Ctrl+C

EOF

wait
