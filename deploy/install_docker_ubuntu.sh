#!/usr/bin/env bash
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive

trap 'echo "[ERROR] Ошибка установки Docker на строке $LINENO (код $?)." >&2' ERR

if [[ "$(id -u)" -ne 0 ]]; then
  echo "[ERROR] Запустите скрипт от root или через sudo: sudo bash $0" >&2
  exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
  echo "[ERROR] Скрипт предназначен для Ubuntu/Debian (apt-get не найден)." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

echo "==> [1/4] Проверка Docker и Docker Compose..."
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "    Установка официального Docker Engine и docker-compose-plugin..."
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg lsb-release python3
  install -m 0755 -d /etc/apt/keyrings
  . /etc/os-release
  DISTRO_ID="${ID:-ubuntu}"
  CODENAME="${VERSION_CODENAME:-noble}"
  curl -fsSL "https://download.docker.com/linux/${DISTRO_ID}/gpg" | gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/${DISTRO_ID} ${CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
else
  apt-get update -y && apt-get install -y curl python3
fi

echo "==> [2/4] Подготовка .env и директорий данных..."
mkdir -p "$APP_DIR/backend/data" "$APP_DIR/backend/data/uploads" "$APP_DIR/Backups"

ENV_FILE="$APP_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  if [[ -f "$APP_DIR/.env.example" ]]; then
    cp "$APP_DIR/.env.example" "$ENV_FILE"
  else
    touch "$ENV_FILE"
  fi
fi

GEN_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
python3 - "$ENV_FILE" "$GEN_SECRET" <<'PYEOF'
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
gen_secret = sys.argv[2]
lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
out = []
has_secret = False
for line in lines:
    stripped = line.strip()
    if stripped.startswith("#") or "=" not in line:
        out.append(line)
        continue
    k, v = line.split("=", 1)
    if k.strip() == "SECRET_KEY":
        has_secret = True
        if not v.strip():
            line = f"SECRET_KEY={gen_secret}"
    out.append(line)
if not has_secret:
    out.append(f"SECRET_KEY={gen_secret}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PYEOF
chmod 600 "$ENV_FILE"

APP_PORT="$(grep -E '^APP_PORT=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '[:space:]' || true)"
if ! [[ "$APP_PORT" =~ ^[0-9]+$ ]]; then
  APP_PORT=8000
fi

echo "==> [3/4] Сборка и запуск контейнера (docker compose up -d --build)..."
pushd "$APP_DIR" >/dev/null
docker compose up -d --build
popd >/dev/null

echo "==> [4/4] Проверка готовности контейнера..."
HEALTH_OK=0
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${APP_PORT}/api/v1/health" >/dev/null 2>&1; then
    HEALTH_OK=1
    break
  fi
  sleep 1
done

if [[ "$HEALTH_OK" -ne 1 ]]; then
  echo "[ERROR] Контейнер не ответил на /api/v1/health за 60 секунд. Логи:" >&2
  docker compose -f "$APP_DIR/docker-compose.yml" logs --tail=50 >&2 || true
  exit 1
fi

SERVER_IP="$(hostname -I | awk '{print $1}')"
echo ""
echo "======================================================================"
echo "  LocalLogistic запущен в Docker!"
echo "  URL:          http://${SERVER_IP:-<IP_сервера>}:${APP_PORT}"
echo "  Healthcheck:  $(curl -fsS "http://127.0.0.1:${APP_PORT}/api/v1/health")"
echo "  Логи:         docker compose logs -f"
echo "======================================================================"
