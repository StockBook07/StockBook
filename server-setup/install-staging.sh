#!/usr/bin/env bash
# Stockbook TEST SERVER (staging) - install on a SEPARATE, EMPTY Linux server (not the live one).
#
#   sudo bash install-staging.sh test-yourshop.duckdns.org [branch] [tally-script-version]
#
# What is different from the live server (server-setup/install.sh):
# - refuses to run on a server that has the live Stockbook (its folders or service);
# - its own folders, service, user and data: /opt/stockbook-staging, /var/lib/stockbook-staging;
# - STOCKBOOK_STAGING=1: every screen shows STAGING / TEST, emails are written to
#   /var/lib/stockbook-staging/staging-outbox.log instead of being sent, Gmail backup is off,
#   it never updates itself and hands out no phone app;
# - every screen asks for a separate gate password first (the app's own /api requests are protected by the
#   test logins and Tally keys, as on the live server), and search engines are told not to list it;
# - follows the branch you give (default commercial-readiness), moved only by running this script again.
# Nothing here reads, copies or connects to the live server.
set -euo pipefail

DOMAIN="${1:-}"
BRANCH="${2:-commercial-readiness}"
AGENT_VERSION="${3:-}"
REPO="${STOCKBOOK_REPO:-https://github.com/StockBook07/Stockbook.git}"
APP_DIR="/opt/stockbook-staging"
DATA_DIR="/var/lib/stockbook-staging"
SERVICE_USER="stockbook-staging"
SERVICE="stockbook-staging"

if [ -z "$DOMAIN" ]; then
  echo "Usage: sudo bash install-staging.sh test-yourshop.duckdns.org [branch] [tally-script-version]"
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "Please run with sudo."
  exit 1
fi
case "$BRANCH" in main|release/*) echo "A test server does not follow $BRANCH. Use a development branch."; exit 1;; esac
if [ -n "$AGENT_VERSION" ] && ! [[ "$AGENT_VERSION" =~ ^[0-9]{1,3}$ ]]; then
  echo "The Tally script version must be a number, e.g. 5"; exit 1
fi

# Never on the live server
if [ -e /var/lib/stockbook ] || [ -e /opt/stockbook ] || [ -e /etc/systemd/system/stockbook.service ]; then
  echo "STOP: this server has the live Stockbook (/var/lib/stockbook, /opt/stockbook or stockbook.service)."
  echo "The test server must be a separate, empty server. Nothing was changed."
  exit 2
fi
if [ -f /etc/caddy/Caddyfile ] && ! grep -q "stockbook-staging" /etc/caddy/Caddyfile; then
  echo "STOP: this server already has a web server set up for something else (/etc/caddy/Caddyfile)."
  echo "Nothing was changed."
  exit 2
fi

echo "==> Extra memory (swap) for small servers"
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
timedatectl set-timezone Asia/Kolkata || true

echo "==> Getting Stockbook (branch $BRANCH)"
id "$SERVICE_USER" >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
if [ -d "$APP_DIR/.git" ]; then
  git config --global --get-all safe.directory | grep -qx "$APP_DIR" || git config --global --add safe.directory "$APP_DIR"
  git -C "$APP_DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$APP_DIR" reset --hard FETCH_HEAD
else
  rm -rf "$APP_DIR"
  git clone --depth 1 --branch "$BRANCH" "$REPO" "$APP_DIR"
fi
mkdir -p "$DATA_DIR"
chmod 700 "$DATA_DIR"

echo "==> Python packages"
python3 -m venv "$APP_DIR/backend/.venv"
"$APP_DIR/backend/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/backend/.venv/bin/pip" install --quiet -r "$APP_DIR/backend/requirements.txt"
chown -R "$SERVICE_USER":"$SERVICE_USER" "$APP_DIR" "$DATA_DIR"

echo "==> Test server service"
AGENT_LINE=""
[ -n "$AGENT_VERSION" ] && AGENT_LINE="Environment=STOCKBOOK_AGENT_APPROVED=$AGENT_VERSION"
cat > "/etc/systemd/system/$SERVICE.service" <<UNIT
[Unit]
Description=Stockbook TEST SERVER (staging)
After=network-online.target
Wants=network-online.target

[Service]
User=$SERVICE_USER
WorkingDirectory=$APP_DIR/backend
Environment=STOCKBOOK_DATA_DIR=$DATA_DIR
Environment=STOCKBOOK_STAGING=1
Environment=COOKIE_SECURE=true
$AGENT_LINE
ExecStart=$APP_DIR/backend/.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT

echo "==> Web server with https and a gate password (Caddy)"
if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y
  apt-get install -y caddy
fi
GATE_FILE="/etc/caddy/stockbook-staging-gate"
if [ ! -s "$GATE_FILE" ]; then
  echo
  echo "Choose a GATE password for the test site (asked by the browser before Stockbook opens)."
  echo "Use a new password, not any live Stockbook, Gmail or server password. It is not shown while you type."
  while :; do
    read -r -s -p "Gate password: " P1 < /dev/tty; echo
    read -r -s -p "Again: " P2 < /dev/tty; echo
    if [ -n "$P1" ] && [ "$P1" = "$P2" ] && [ ${#P1} -ge 10 ]; then break; fi
    echo "Not the same, or shorter than 10 characters. Try again."
  done
  HASH=$(caddy hash-password --plaintext "$P1")
  unset P1 P2
  umask 077
  echo "tester $HASH" > "$GATE_FILE"
  chown root:caddy "$GATE_FILE" 2>/dev/null || true
  chmod 640 "$GATE_FILE"
fi
GATE_LINE=$(cat "$GATE_FILE")
cat > /etc/caddy/Caddyfile <<CADDY
# stockbook-staging: TEST SERVER, not a real shop
$DOMAIN {
	encode gzip
	header X-Robots-Tag "noindex, nofollow"
	request_body {
		max_size 250MB
	}
	# Screens only: the app's own requests (/api/...) carry its login in the same header the gate would use,
	# so they are left to Stockbook's test logins (and Tally keys), like on the live server.
	@gate {
		not path /api/*
	}
	basic_auth @gate {
		$GATE_LINE
	}
	reverse_proxy 127.0.0.1:8000
}
CADDY

echo "==> Opening web ports 80 and 443 on this server"
for port in 80 443; do
  if ! iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null; then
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
systemctl enable --now "$SERVICE"
systemctl restart "$SERVICE"
caddy validate --config /etc/caddy/Caddyfile
systemctl reload caddy || systemctl restart caddy

USERS=$(sudo -u "$SERVICE_USER" env STOCKBOOK_DATA_DIR="$DATA_DIR" STOCKBOOK_STAGING=1 "$APP_DIR/backend/.venv/bin/python" -c \
  "import sys; sys.path.insert(0, '$APP_DIR/backend'); import server; server.init_db(); c = server.connect(); print(c.execute('select count(*) from users').fetchone()[0])" 2>/dev/null || echo 0)
if [ "${USERS:-0}" = "0" ]; then
  echo
  echo "==> Create the TEST admin login (a new one, not the live shop's)"
  sudo -u "$SERVICE_USER" env STOCKBOOK_DATA_DIR="$DATA_DIR" STOCKBOOK_STAGING=1 bash -c "cd '$APP_DIR/backend' && .venv/bin/python manage.py create-admin" < /dev/tty
fi

echo
echo "=============================================================="
echo " TEST SERVER is running:  https://$DOMAIN   (branch $BRANCH)"
echo " Browser asks first for the gate login: user 'tester' + your gate password."
echo " Emails are NOT sent; they are in $DATA_DIR/staging-outbox.log"
echo "   (sudo tail -50 $DATA_DIR/staging-outbox.log)"
echo " Move it to the newest $BRANCH later:  sudo bash $APP_DIR/server-setup/install-staging.sh $DOMAIN $BRANCH ${AGENT_VERSION}"
echo "=============================================================="
