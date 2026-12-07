#!/usr/bin/env bash
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive

trap 'echo "[ERROR] Ошибка обновления на строке $LINENO (код $?)." >&2' ERR

SKIP_GIT=0
SKIP_FRONTEND=0
SERVICE_NAME="locallogistic"
APP_PORT=8000

usage() {
  cat <<'EOF'
Обновление установленного сервера LocalLogistic (Ubuntu systemd).

Использование:
  sudo bash deploy/update_ubuntu.sh [опции]

Опции:
  --skip-git            Не выполнять git pull (если файлы скопированы вручную)
  --skip-frontend       Не пересобирать frontend (npm run build)
  --service-name NAME   Имя systemd-сервиса (по умолчанию: locallogistic)
  --port PORT           Порт проверки /api/v1/health (по умолчанию: 8000)
  -h, --help            Показать справку
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-git) SKIP_GIT=1; shift ;;
    --skip-frontend) SKIP_FRONTEND=1; shift ;;
    --service-name) SERVICE_NAME="${2:-locallogistic}"; shift 2 ;;
    --port) APP_PORT="${2:-8000}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[ERROR] Неизвестный параметр: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ "$(id -u)" -ne 0 ]]; then
  echo "[ERROR] Запустите скрипт от root или через sudo: sudo bash $0" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_OWNER="$(stat -c '%U' "$APP_DIR")"
SERVICE_USER="$(systemctl show -p User --value "${SERVICE_NAME}.service" 2>/dev/null || true)"
if [[ -z "$SERVICE_USER" ]]; then
  SERVICE_USER="$REPO_OWNER"
fi

if [[ -f "$APP_DIR/.env" ]]; then
  ENV_PORT="$(grep -E '^APP_PORT=' "$APP_DIR/.env" | tail -n 1 | cut -d= -f2- | tr -d '[:space:]' || true)"
  if [[ "$ENV_PORT" =~ ^[0-9]+$ ]]; then
    APP_PORT="$ENV_PORT"
  fi
fi

if [[ "$SKIP_GIT" -eq 0 && -d "$APP_DIR/.git" ]]; then
  echo "==> [1/5] Обновление кода из Git (git pull --ff-only)..."
  if [[ "$REPO_OWNER" != "root" && "$REPO_OWNER" != "UNKNOWN" ]]; then
    su -s /bin/bash "$REPO_OWNER" -c "git -C '$APP_DIR' pull --ff-only"
  else
    git -C "$APP_DIR" pull --ff-only
  fi
else
  echo "==> [1/5] Пропуск git pull."
fi

if [[ -f "$APP_DIR/backend/data/transport.db" && -x "$APP_DIR/backend/venv/bin/python" ]]; then
  echo "==> [2/5] Создание резервной копии БД перед обновлением..."
  pushd "$APP_DIR/backend" >/dev/null
  "$APP_DIR/backend/venv/bin/python" -c "from app.services.backup_service import create_database_backup; res = create_database_backup(upload_to_gdrive=False, filename_prefix='pre_update_transport_'); print(res)"
  popd >/dev/null
else
  echo "==> [2/5] Существующая БД не найдена, бэкап пропущен."
fi

echo "==> [3/5] Обновление Python-зависимостей..."
"$APP_DIR/backend/venv/bin/pip" install --no-cache-dir -r "$APP_DIR/backend/requirements.txt"

if [[ "$SKIP_FRONTEND" -eq 0 ]]; then
  echo "==> [4/5] Пересборка frontend..."
  pushd "$APP_DIR/frontend" >/dev/null
  npm ci --no-audit --no-fund
  npm run build
  popd >/dev/null
else
  echo "==> [4/5] Пропуск сборки frontend."
fi

if [[ -n "$SERVICE_USER" && "$SERVICE_USER" != "root" ]]; then
  chown -R "$SERVICE_USER:$SERVICE_USER" \
    "$APP_DIR/backend/data" \
    "$APP_DIR/Backups" \
    "$APP_DIR/backend/venv" \
    "$APP_DIR/frontend/dist" || true
fi

echo "==> [5/5] Перезапуск сервиса ${SERVICE_NAME} и проверка здоровья..."
systemctl restart "${SERVICE_NAME}.service"

HEALTH_OK=0
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${APP_PORT}/api/v1/health" >/dev/null 2>&1; then
    HEALTH_OK=1
    break
  fi
  sleep 1
done

if [[ "$HEALTH_OK" -ne 1 ]]; then
  echo "[ERROR] После обновления сервис не ответил на /api/v1/health. Логи:" >&2
  journalctl -u "${SERVICE_NAME}.service" -n 40 --no-pager >&2 || true
  exit 1
fi

echo "Обновление завершено: $(curl -fsS "http://127.0.0.1:${APP_PORT}/api/v1/health")"
