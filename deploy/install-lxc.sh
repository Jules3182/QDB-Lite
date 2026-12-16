#!/usr/bin/env bash
set -Eeuo pipefail

APP_NAME="qdb-lite"
APP_DIR="/opt/qdb-lite"
DATA_DIR="/var/lib/qdb-lite"
CONFIG_DIR="/etc/qdb-lite"
CONFIG_FILE="$CONFIG_DIR/config.json"
ENV_FILE="$CONFIG_DIR/qdb-lite.env"
UNIT_FILE="/etc/systemd/system/qdb-lite.service"
SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
GENERATED_TOKEN=""

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this installer as root inside the LXC (for example: sudo ./deploy/install-lxc.sh)." >&2
  exit 1
fi

if [[ ! -f "$SOURCE_DIR/app.py" || ! -d "$SOURCE_DIR/static" || ! -f "$SOURCE_DIR/config.json" ]]; then
  echo "Run this script from a complete QDB-Lite source checkout." >&2
  exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
  echo "This installer supports Debian and Ubuntu LXC containers with apt-get." >&2
  exit 1
fi

if ! command -v systemctl >/dev/null 2>&1 || [[ ! -d /run/systemd/system ]]; then
  echo "systemd must be running as PID 1 in this LXC." >&2
  exit 1
fi

echo "Installing Python and CA certificates..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3 ca-certificates

if ! id "$APP_NAME" >/dev/null 2>&1; then
  useradd --system --user-group --home-dir "$DATA_DIR" --no-create-home --shell /usr/sbin/nologin "$APP_NAME"
fi

install -d -o root -g root -m 0755 "$APP_DIR" "$APP_DIR/static"
install -d -o "$APP_NAME" -g "$APP_NAME" -m 0750 "$DATA_DIR"
install -d -o root -g "$APP_NAME" -m 0750 "$CONFIG_DIR"

install -o root -g root -m 0644 "$SOURCE_DIR/app.py" "$APP_DIR/app.py"
cp -a "$SOURCE_DIR/static/." "$APP_DIR/static/"
find "$APP_DIR" -type d -exec chmod 0755 {} +
find "$APP_DIR" -type f -exec chmod 0644 {} +

if [[ ! -f "$CONFIG_FILE" ]]; then
  install -o root -g "$APP_NAME" -m 0640 "$SOURCE_DIR/config.json" "$CONFIG_FILE"
fi

if [[ ! -f "$ENV_FILE" ]]; then
  API_TOKEN="${QDB_API_TOKEN:-}"
  if [[ -z "$API_TOKEN" ]]; then
    API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
    GENERATED_TOKEN="$API_TOKEN"
  fi
  if [[ ! "$API_TOKEN" =~ ^[A-Za-z0-9._~-]+$ ]]; then
    echo "QDB_API_TOKEN may contain only letters, numbers, dot, underscore, tilde, and hyphen." >&2
    exit 1
  fi
  umask 077
  cat > "$ENV_FILE" <<EOF
QDB_HOST=0.0.0.0
QDB_PORT=8080
QDB_DATA_DIR=$DATA_DIR
QDB_CONFIG_FILE=$CONFIG_FILE
QDB_API_TOKEN=$API_TOKEN
EOF
fi
chown root:root "$ENV_FILE"
chmod 0600 "$ENV_FILE"

cat > "$UNIT_FILE" <<EOF
[Unit]
Description=QDB-Lite quote database API
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$APP_NAME
Group=$APP_NAME
WorkingDirectory=$APP_DIR
EnvironmentFile=$ENV_FILE
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $APP_DIR/app.py
Restart=on-failure
RestartSec=3
UMask=0027
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$DATA_DIR
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6

[Install]
WantedBy=multi-user.target
EOF
chmod 0644 "$UNIT_FILE"

systemctl daemon-reload
systemctl enable --now qdb-lite.service
systemctl restart qdb-lite.service
systemctl --no-pager --full status qdb-lite.service

echo
echo "QDB-Lite is listening on port 8080. Open http://<LXC-IP>:8080"
echo "Service logs: journalctl -u qdb-lite -f"
if [[ -n "$GENERATED_TOKEN" ]]; then
  echo "Management API token (save it now): $GENERATED_TOKEN"
  echo "It is also stored in $ENV_FILE (root-readable only)."
fi
