#!/usr/bin/env bash
# Stockbook - install on your own Linux server (e.g. Oracle Cloud "Always Free", Ubuntu 22.04/24.04).
#
# Run on the server:
#   curl -fsSL https://raw.githubusercontent.com/StockBook07/Stockbook/main/server-setup/install.sh -o install.sh
#   sudo bash install.sh yourshop.duckdns.org
#
# It installs Stockbook as a service that starts by itself, gets a free https certificate for
# your address (Caddy + Let's Encrypt), opens the web ports, sets India time, and makes a
# backup every day at 9 PM. Safe to run again (it updates the app and keeps your data).
set -euo pipefail

DOMAIN="${1:-}"
REPO="${STOCKBOOK_REPO:-https://github.com/StockBook07/Stockbook.git}"
APP_DIR="/opt/stockbook"
DATA_DIR="/var/lib/stockbook"
SERVICE_USER="stockbook"

if [ -z "$DOMAIN" ]; then
  echo "Usage: sudo bash install.sh yourshop.duckdns.org"
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "Please run with sudo:  sudo bash install.sh $DOMAIN"
  exit 1
fi

echo "==> Extra memory (swap) for small servers"
# Oracle's free VM.Standard.E2.1.Micro has 1 GB RAM: a 2 GB swap file keeps installs and the app comfortable.
MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$MEM_MB" -lt 2000 ] && ! swapon --show | grep -q '/swapfile'; then
  if [ ! -f /swapfile ]; then
    fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048
    chmod 600 /swapfile
    mkswap /swapfile
  fi
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git curl debian-keyring debian-archive-keyring apt-transport-https iptables-persistent

echo "==> India time (so 'today' matches the shop's day)"
timedatectl set-timezone Asia/Kolkata || true

echo "==> Getting Stockbook"
id "$SERVICE_USER" >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
if [ -d "$APP_DIR/.git" ]; then
  # The folder belongs to the stockbook user; tell git (running as root) that it is ours
  git config --global --get-all safe.directory | grep -qx "$APP_DIR" || git config --global --add safe.directory "$APP_DIR"
  git -C "$APP_DIR" fetch --depth 1 origin main
  git -C "$APP_DIR" reset --hard origin/main
else
  rm -rf "$APP_DIR"
  git clone --depth 1 "$REPO" "$APP_DIR"
fi
mkdir -p "$DATA_DIR" "$APP_DIR/backend/backups"

echo "==> Python packages"
python3 -m venv "$APP_DIR/backend/.venv"
"$APP_DIR/backend/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/backend/.venv/bin/pip" install --quiet -r "$APP_DIR/backend/requirements.txt"
chown -R "$SERVICE_USER":"$SERVICE_USER" "$APP_DIR" "$DATA_DIR"

echo "==> Stockbook service"
cat > /etc/systemd/system/stockbook.service <<UNIT
[Unit]
Description=Stockbook
After=network-online.target
Wants=network-online.target

[Service]
User=$SERVICE_USER
WorkingDirectory=$APP_DIR/backend
Environment=STOCKBOOK_DATA_DIR=$DATA_DIR
Environment=COOKIE_SECURE=true
ExecStart=$APP_DIR/backend/.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/stockbook-backup.service <<UNIT
[Unit]
Description=Stockbook daily backup

[Service]
Type=oneshot
User=$SERVICE_USER
WorkingDirectory=$APP_DIR/backend
Environment=STOCKBOOK_DATA_DIR=$DATA_DIR
ExecStart=$APP_DIR/backend/.venv/bin/python manage.py backup
UNIT

cat > /etc/systemd/system/stockbook-backup.timer <<UNIT
[Unit]
Description=Stockbook backup every day at 9 PM

[Timer]
OnCalendar=*-*-* 21:00:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT

echo "==> Web server with free https (Caddy)"
if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y
  apt-get install -y caddy
fi
cat > /etc/caddy/Caddyfile <<CADDY
$DOMAIN {
	encode gzip
	request_body {
		max_size 250MB
	}
	reverse_proxy 127.0.0.1:8000
}
CADDY

echo "==> Opening web ports 80 and 443 on this server"
for port in 80 443; do
  if ! iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null; then
    # Oracle's Ubuntu images end the INPUT chain with a REJECT rule: insert just before it
    pos=$(iptables -L INPUT --line-numbers -n | awk '$2=="REJECT" {print $1; exit}')
    if [ -n "$pos" ]; then
      iptables -I INPUT "$pos" -p tcp --dport "$port" -m state --state NEW -j ACCEPT
    else
      iptables -A INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT
    fi
  fi
done
netfilter-persistent save || true

systemctl daemon-reload
systemctl enable --now stockbook stockbook-backup.timer
systemctl restart stockbook
systemctl reload caddy || systemctl restart caddy

# First admin login (only when there are no users yet)
USERS=$(sudo -u "$SERVICE_USER" env STOCKBOOK_DATA_DIR="$DATA_DIR" "$APP_DIR/backend/.venv/bin/python" -c \
  "import sys; sys.path.insert(0, '$APP_DIR/backend'); import server; server.init_db(); c = server.connect(); print(c.execute('select count(*) from users').fetchone()[0])" 2>/dev/null || echo 0)
if [ "${USERS:-0}" = "0" ]; then
  echo
  echo "==> Create the ADMIN login"
  sudo -u "$SERVICE_USER" env STOCKBOOK_DATA_DIR="$DATA_DIR" bash -c "cd '$APP_DIR/backend' && .venv/bin/python manage.py create-admin" < /dev/tty
fi

echo
echo "=============================================================="
echo " Stockbook is running:  https://$DOMAIN"
echo " (the https certificate can take a minute the first time)"
echo
echo " If it doesn't open: in Oracle Cloud, add Ingress Rules for TCP"
echo " ports 80 and 443 (source 0.0.0.0/0) to your instance's subnet."
echo
echo " Update later (keeps your data):"
echo "   sudo bash $APP_DIR/server-setup/install.sh $DOMAIN"
echo "=============================================================="
