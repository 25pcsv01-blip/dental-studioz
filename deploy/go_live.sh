#!/usr/bin/env bash
# Update an installed clinic server to the latest code and clinic details, and switch it to live mode.
#   curl -fsSL https://raw.githubusercontent.com/25pcsv01-blip/dental-studioz/main/deploy/go_live.sh | sudo bash
set -euo pipefail

main() {
  [[ $EUID -eq 0 ]] || { echo "Run with sudo."; exit 1; }
  ENV=/opt/clinic/.env
  [[ -f $ENV ]] || { echo "No clinic install found at /opt/clinic."; exit 1; }
  DOMAIN="$(sed -n 's#^PUBLIC_URL=https://\([^/[:space:]]*\).*#\1#p' "$ENV" | head -1)"
  [[ -n $DOMAIN ]] || { echo "PUBLIC_URL is missing from $ENV."; exit 1; }

  command -v git >/dev/null || { apt-get update; apt-get install -y git; }
  TMP="$(mktemp -d)"
  git clone -q --depth 1 https://github.com/25pcsv01-blip/dental-studioz "$TMP/src"

  cp "$ENV" "$ENV.before-live.$(date +%s)"
  set_env() { sed -i "/^$1=/d" "$ENV"; printf '%s=%s\n' "$1" "$2" >> "$ENV"; }
  sed -i 's/\r$//; $a\' "$ENV"
  set_env MODE live
  set_env CLINIC_PHONE 9039369215
  set_env CLINIC_ADDRESS "Jai Shrikrishna Tower, near Hi-Tech MRI, Wright Town, Jabalpur 482002"
  set_env SERVICES "Dentures, dental implants, children's dentistry and general dental care"
  set_env OPEN_HOUR 10
  set_env CLOSE_HOUR 22
  set_env CLOSED_DAYS Sunday

  bash "$TMP/src/deploy/setup_server.sh" "$DOMAIN"
  rm -rf "$TMP"
  sleep 3
  systemctl is-active clinic caddy
  grep '^MODE=' "$ENV"
}
main "$@"
