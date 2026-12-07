#!/usr/bin/env bash
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive

trap 'echo "[ERROR] Ошибка установки на строке $LINENO (код $?)." >&2' ERR

APP_PORT=8000
DOMAIN="_"
USE_NGINX=1
CUSTOM_USER=""
TZ_VALUE="Asia/Almaty"
SERVICE_NAME="locallogistic"

usage() {
  cat <<'EOF'
Автоматическая установка LocalLogistic на чистый сервер Ubuntu (systemd + Nginx).

Использование:
  sudo bash deploy/install_ubuntu.sh [опции]

Опции:
  --port PORT           Внутренний порт uvicorn (по умолчанию: 8000)
  --domain DOMAIN       Домен или IP для Nginx server_name (по умолчанию: _)
  --no-nginx            Не устанавливать Nginx, открыть uvicorn напрямую на 0.0.0.0:PORT
  --user USER           Имя системного пользователя для запуска сервиса
  --tz TIMEZONE         Часовой пояс сервера (по умолчанию: Asia/Almaty)
  --service-name NAME   Имя systemd-сервиса (по умолчанию: locallogistic)
  -h, --help            Показать справку
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port)
      APP_PORT="${2:-}"
      shift 2
      ;;
    --domain)
      DOMAIN="${2:-_}"
      shift 2
      ;;
    --no-nginx)
      USE_NGINX=0
      shift
      ;;
    --user)
      CUSTOM_USER="${2:-}"
      shift 2
      ;;
    --tz)
      TZ_VALUE="${2:-Asia/Almaty}"
      shift 2
      ;;
    --service-name)
      SERVICE_NAME="${2:-locallogistic}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] Неизвестный параметр: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ "$(id -u)" -ne 0 ]]; then
  echo "[ERROR] Запустите скрипт от root или через sudo: sudo bash $0" >&2
  exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
  echo "[ERROR] Скрипт предназначен для Ubuntu/Debian (apt-get не найден)." >&2
  exit 1
fi

if ! [[ "$APP_PORT" =~ ^[0-9]+$ ]] || (( APP_PORT < 1 || APP_PORT > 65535 )); then
  echo "[ERROR] Некорректный порт: $APP_PORT" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if [[ ! -f "$APP_DIR/backend/requirements.txt" || ! -f "$APP_DIR/frontend/package.json" ]]; then
  echo "[ERROR] Не найдены файлы проекта в $APP_DIR" >&2
  exit 1
fi

echo "==> [1/7] Установка системных пакетов Ubuntu..."
apt-get update -y
BASE_PACKAGES=(
  ca-certificates
  curl
  gnupg
  git
  build-essential
  python3
  python3-venv
  python3-pip
  python3-dev
  libffi-dev
  sqlite3
  tzdata
)
if [[ "$USE_NGINX" -eq 1 ]]; then
  BASE_PACKAGES+=(nginx)
fi
apt-get install -y "${BASE_PACKAGES[@]}"

if command -v timedatectl >/dev/null 2>&1; then
  timedatectl set-timezone "$TZ_VALUE" || true
fi
if [[ -f "/usr/share/zoneinfo/$TZ_VALUE" ]]; then
  ln -snf "/usr/share/zoneinfo/$TZ_VALUE" /etc/localtime
  echo "$TZ_VALUE" > /etc/timezone
fi

echo "==> [2/7] Проверка и установка Node.js 22 LTS..."
NEED_NODE=0
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  NEED_NODE=1
else
  NODE_MAJOR="$(node -v | sed -E 's/^v([0-9]+).*/\1/')"
  if ! [[ "$NODE_MAJOR" =~ ^[0-9]+$ ]] || (( NODE_MAJOR < 22 )); then
    NEED_NODE=1
  fi
fi

if [[ "$NEED_NODE" -eq 1 ]]; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
  apt-get install -y nodejs
fi
echo "    Node.js: $(node -v), npm: $(npm -v)"

echo "==> [3/7] Настройка пользователя и директорий..."
REPO_OWNER="$(stat -c '%U' "$APP_DIR")"
if [[ -n "$CUSTOM_USER" ]]; then
  APP_USER="$CUSTOM_USER"
  if ! id -u "$APP_USER" >/dev/null 2>&1; then
    useradd --system --no-create-home --shell /usr/sbin/nologin "$APP_USER"
  fi
elif [[ "$APP_DIR" == /home/* && "$REPO_OWNER" != "root" && "$REPO_OWNER" != "UNKNOWN" ]]; then
  # В Ubuntu у /home/<user> права 0750: запуск от владельца папки исключает ошибку systemd CHDIR
  APP_USER="$REPO_OWNER"
else
  APP_USER="locallogistic"
  if ! id -u "$APP_USER" >/dev/null 2>&1; then
    useradd --system --no-create-home --shell /usr/sbin/nologin "$APP_USER"
  fi
fi
echo "    Пользователь сервиса: $APP_USER"
echo "    Каталог проекта:      $APP_DIR"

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
python3 - "$ENV_FILE" "$GEN_SECRET" "$APP_PORT" "$TZ_VALUE" <<'PYEOF'
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
gen_secret, app_port, tz_val = sys.argv[2], sys.argv[3], sys.argv[4]
lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []

kv = {}
out = []
for line in lines:
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in line:
        out.append(line)
        continue
    k, v = line.split("=", 1)
    key = k.strip()
    val = v.strip()
    if key == "SECRET_KEY" and not val:
        line = f"SECRET_KEY={gen_secret}"
        val = gen_secret
    elif key == "APP_PORT":
        line = f"APP_PORT={app_port}"
        val = app_port
    elif key == "TZ":
        line = f"TZ={tz_val}"
        val = tz_val
    kv[key] = val
    out.append(line)

if "SECRET_KEY" not in kv:
    out.append(f"SECRET_KEY={gen_secret}")
if "APP_PORT" not in kv:
    out.append(f"APP_PORT={app_port}")
if "TZ" not in kv:
    out.append(f"TZ={tz_val}")

env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PYEOF
chmod 600 "$ENV_FILE"

echo "==> [4/7] Создание Python virtualenv и установка backend-зависимостей..."
if [[ ! -d "$APP_DIR/backend/venv" ]]; then
  python3 -m venv "$APP_DIR/backend/venv"
fi
"$APP_DIR/backend/venv/bin/pip" install --upgrade pip setuptools wheel
"$APP_DIR/backend/venv/bin/pip" install --no-cache-dir -r "$APP_DIR/backend/requirements.txt"

echo "==> [5/7] Установка npm-зависимостей и сборка frontend..."
pushd "$APP_DIR/frontend" >/dev/null
npm ci --no-audit --no-fund
npm run build
popd >/dev/null

if [[ "$APP_USER" == "locallogistic" || "$APP_USER" == "$CUSTOM_USER" ]]; then
  chown -R "$APP_USER:$APP_USER" "$APP_DIR"
else
  chown -R "$APP_USER:$APP_USER" \
    "$APP_DIR/backend/data" \
    "$APP_DIR/Backups" \
    "$APP_DIR/backend/venv" \
    "$APP_DIR/frontend/dist" \
    "$ENV_FILE"
fi
chmod 600 "$ENV_FILE"

if ! su -s /bin/sh "$APP_USER" -c "test -r '$APP_DIR/backend/app/main.py' && test -x '$APP_DIR/backend'"; then
  echo "[ERROR] Пользователь $APP_USER не имеет доступа к $APP_DIR/backend." >&2
  echo "        Переместите проект в /opt/locallogistic или передайте --user \$USER." >&2
  exit 1
fi

echo "==> [6/7] Создание systemd-сервиса ${SERVICE_NAME}..."
if [[ "$USE_NGINX" -eq 1 ]]; then
  BIND_HOST="127.0.0.1"
  FORWARDED_IPS="127.0.0.1"
else
  BIND_HOST="0.0.0.0"
  FORWARDED_IPS="*"
fi

SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=LocalLogistic - Информационная система транспортного отдела
After=network.target

[Service]
Type=simple
User=${APP_USER}
Group=${APP_USER}
WorkingDirectory=${APP_DIR}/backend
EnvironmentFile=-${APP_DIR}/.env
Environment=PYTHONUNBUFFERED=1
Environment=TZ=${TZ_VALUE}
ExecStart=${APP_DIR}/backend/venv/bin/uvicorn app.main:app --host ${BIND_HOST} --port ${APP_PORT} --workers 1 --proxy-headers --forwarded-allow-ips=${FORWARDED_IPS}
Restart=always
RestartSec=2
TimeoutStopSec=30
LimitNOFILE=65535
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}.service"
systemctl restart "${SERVICE_NAME}.service"

if [[ "$USE_NGINX" -eq 1 ]]; then
  echo "==> [7/7] Настройка Nginx reverse proxy..."
  NGINX_AVAIL="/etc/nginx/sites-available/${SERVICE_NAME}"
  NGINX_ENABLED="/etc/nginx/sites-enabled/${SERVICE_NAME}"
  cat > "$NGINX_AVAIL" <<EOF
server {
    listen 80;
    server_name ${DOMAIN};

    client_max_body_size 210M;

    location / {
        proxy_pass http://127.0.0.1:${APP_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$http_host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 180s;
        proxy_send_timeout 180s;
    }
}
EOF
  ln -sf "$NGINX_AVAIL" "$NGINX_ENABLED"
  if [[ -L /etc/nginx/sites-enabled/default || -f /etc/nginx/sites-enabled/default ]]; then
    rm -f /etc/nginx/sites-enabled/default
  fi
  nginx -t
  systemctl enable nginx
  systemctl reload nginx
else
  echo "==> [7/7] Nginx пропущен (--no-nginx)..."
fi

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  if [[ "$USE_NGINX" -eq 1 ]]; then
    ufw allow 80/tcp >/dev/null 2>&1 || true
    ufw allow 443/tcp >/dev/null 2>&1 || true
  else
    ufw allow "${APP_PORT}/tcp" >/dev/null 2>&1 || true
  fi
fi

echo "==> Проверка готовности приложения (healthcheck)..."
HEALTH_OK=0
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${APP_PORT}/api/v1/health" >/dev/null 2>&1; then
    HEALTH_OK=1
    break
  fi
  sleep 1
done

if [[ "$HEALTH_OK" -ne 1 ]]; then
  echo "[ERROR] Приложение не ответило на /api/v1/health за 30 секунд. Последние логи:" >&2
  journalctl -u "${SERVICE_NAME}.service" -n 40 --no-pager >&2 || true
  exit 1
fi

SERVER_IP="$(hostname -I | awk '{print $1}')"
echo ""
echo "======================================================================"
echo "  LocalLogistic успешно установлен и запущен!"
echo "======================================================================"
if [[ "$USE_NGINX" -eq 1 ]]; then
  if [[ "$DOMAIN" != "_" ]]; then
    echo "  URL приложения:     http://${DOMAIN}"
  fi
  echo "  URL по IP сервера:  http://${SERVER_IP:-<IP_сервера>}"
else
  echo "  URL приложения:     http://${SERVER_IP:-<IP_сервера>}:${APP_PORT}"
fi
echo "  Healthcheck:        $(curl -fsS "http://127.0.0.1:${APP_PORT}/api/v1/health")"
echo "  Сервис systemd:     ${SERVICE_NAME}.service (пользователь: ${APP_USER})"
echo "  База данных:        ${APP_DIR}/backend/data/transport.db"
echo "  Резервные копии:    ${APP_DIR}/Backups"
echo ""
echo "  ВАЖНО: После первого входа смените стандартные пароли пользователей"
echo "         (admin, dispatcher, viewer) в разделе Пользователи!"
echo ""
echo "  Управление сервисом:"
echo "    sudo systemctl status ${SERVICE_NAME}"
echo "    sudo systemctl restart ${SERVICE_NAME}"
echo "    sudo journalctl -u ${SERVICE_NAME} -f"
echo "======================================================================"
