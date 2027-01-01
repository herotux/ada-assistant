#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="ADA Dashboard"
SERVICE_TYPE="_http._tcp"
SERVICE_PORT="${ADA_DASHBOARD_PORT:-8765}"
SERVICE_FILE="/etc/avahi/services/ada-dashboard.service"

if [[ ! "$SERVICE_PORT" =~ ^[0-9]+$ ]] || (( SERVICE_PORT < 1 || SERVICE_PORT > 65535 )); then
    echo "Invalid ADA_DASHBOARD_PORT: $SERVICE_PORT" >&2
    exit 1
fi

if ! command -v avahi-daemon >/dev/null 2>&1; then
    echo "Avahi is not installed. Installing it..."
    sudo apt-get update
    sudo apt-get install -y avahi-daemon
fi

sudo install -d -m 0755 /etc/avahi/services

TMP_FILE="$(mktemp)"
trap 'rm -f "$TMP_FILE"' EXIT

cat > "$TMP_FILE" <<EOF
<?xml version="1.0" standalone="no"?>
<!DOCTYPE service-group SYSTEM "avahi-service.dtd">
<service-group>
  <name replace-wildcards="yes">${SERVICE_NAME}</name>
  <service>
    <type>${SERVICE_TYPE}</type>
    <port>${SERVICE_PORT}</port>
    <txt-record>path=/</txt-record>
    <txt-record>app=ada-dashboard</txt-record>
  </service>
</service-group>
EOF

sudo install -o root -g root -m 0644 "$TMP_FILE" "$SERVICE_FILE"
sudo systemctl enable --now avahi-daemon
sudo systemctl restart avahi-daemon

echo
echo "Published ${SERVICE_NAME} via Avahi:"
echo "  Service: ${SERVICE_TYPE}"
echo "  Port:    ${SERVICE_PORT}"
echo "  File:    ${SERVICE_FILE}"
echo
echo "Discovered services (if avahi-browse is installed):"
if command -v avahi-browse >/dev/null 2>&1; then
    avahi-browse -rt "$SERVICE_TYPE" || true
else
    echo "Install avahi-utils to inspect discovery: sudo apt-get install avahi-utils"
fi
