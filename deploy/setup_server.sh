#!/usr/bin/env bash
# Set up the clinic system on an Ubuntu server with HTTPS. Run from the unzipped folder:
#   sudo bash deploy/setup_server.sh clinic.yourdomain.com
# Safe to run again to update: your settings and database are kept.
set -euo pipefail

DOMAIN="${1:-}"
[[ $EUID -eq 0 ]] || { echo "Run with sudo."; exit 1; }
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || { echo "Usage: sudo bash deploy/setup_server.sh clinic.yourdomain.com"; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP=/opt/clinic

apt-get update
apt-get install -y python3 tzdata curl gnupg debian-keyring debian-archive-keyring apt-transport-https
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update
  apt-get install -y caddy
fi

id clinic >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin clinic
mkdir -p "$APP" /var/backups/clinic
cp -r "$SRC/clinic" "$SRC/docs" "$SRC/run.py" "$SRC/import_patients.py" "$APP/"
[[ -f "$APP/.env" ]] || cp "$SRC/.env" "$APP/.env" 2>/dev/null || cp "$SRC/.env.example" "$APP/.env"
[[ -f "$APP/patients.csv" ]] || cp "$SRC/patients.csv" "$APP/patients.csv" 2>/dev/null || cp "$SRC/patients.example.csv" "$APP/patients.csv"

set_if_empty() {  # key value
  if grep -q "^$1=.\+" "$APP/.env"; then return; fi
  sed -i "/^$1=/d" "$APP/.env"
  echo "$1=$2" >> "$APP/.env"
}
sed -i 's/\r$//' "$APP/.env"
set_if_empty ADMIN_TOKEN "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
set_if_empty PUBLIC_URL "https://$DOMAIN"
chown -R clinic:clinic "$APP"
chmod 700 "$APP" /var/backups/clinic
chmod 600 "$APP/.env"

cat > /etc/systemd/system/clinic.service <<UNIT
[Unit]
Description=Clinic AI agents
After=network-online.target
Wants=network-online.target

[Service]
User=clinic
WorkingDirectory=$APP
ExecStart=/usr/bin/python3 $APP/run.py
Restart=always
RestartSec=5
UMask=0077
StandardOutput=null
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$APP

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/cron.daily/clinic-backup <<'CRON'
#!/bin/sh
python3 - <<'PY'
import os, sqlite3, time
for name in ("clinic_live.db",):
    src = "/opt/clinic/" + name
    if os.path.exists(src):
        out = f"/var/backups/clinic/{time.strftime('%a')}-{name}"  # keeps 7 days
        a, b = sqlite3.connect(src), sqlite3.connect(out)
        a.backup(b)
        b.close(); a.close()
        os.chmod(out, 0o600)
PY
CRON
chmod 755 /etc/cron.daily/clinic-backup

[[ -f /etc/caddy/Caddyfile ]] && cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.before-clinic.$(date +%s)"
printf '%s {\n    reverse_proxy 127.0.0.1:8000\n}\n' "$DOMAIN" > /etc/caddy/Caddyfile

systemctl daemon-reload
systemctl enable --now clinic
systemctl restart clinic caddy

TOKEN="$(grep '^ADMIN_TOKEN=' "$APP/.env" | cut -d= -f2-)"
echo
echo "Done. Website: https://$DOMAIN/"
echo "Staff dashboard (keep this link private): https://$DOMAIN/staff#$TOKEN"
echo "Settings: sudo nano $APP/.env   then: sudo systemctl restart clinic"
