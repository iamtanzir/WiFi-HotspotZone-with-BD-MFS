#!/usr/bin/env bash
# HotspotZone installer for Raspberry Pi OS (Bookworm) and other Debian-based boards.
# Idempotent: re-run it after pulling updates. Existing secrets are kept.
#
#   sudo ./install.sh
#   sudo WIFI_SSID=MyHotspot LAN_IFACE=wlan0 COUNTRY=BD ./install.sh
set -Eeuo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR=/opt/hotspot
ENV_DIR=/etc/hotspot
ENV_FILE="$ENV_DIR/hotspot.env"
LAN_IFACE="${LAN_IFACE:-wlan0}"
WIFI_SSID="${WIFI_SSID:-HotspotZone}"
COUNTRY="${COUNTRY:-BD}"
PORTAL_IP=192.168.99.1
PORTAL_PORT=8080

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
trap 'die "installation stopped at line $LINENO"' ERR

[[ $EUID -eq 0 ]] || die "run as root: sudo ./install.sh"
command -v apt-get >/dev/null || die "this installer needs Raspberry Pi OS or another Debian-based system"
ip link show "$LAN_IFACE" >/dev/null 2>&1 || die "Wi-Fi interface '$LAN_IFACE' not found (set LAN_IFACE=...)"
[[ "$WIFI_SSID" =~ ^[A-Za-z0-9_-]{1,32}$ ]] || die "WIFI_SSID: letters, digits, _ and - only (max 32)"
[[ "$COUNTRY" =~ ^[A-Z]{2}$ ]] || die "COUNTRY must be a two-letter code such as BD"

say "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq hostapd dnsmasq iptables ipset iw rfkill postgresql \
    python3 python3-venv openssl curl ca-certificates
systemctl unmask hostapd >/dev/null 2>&1 || true

say "Preparing $LAN_IFACE (radio, NetworkManager, wpa_supplicant)"
rfkill unblock wifi 2>/dev/null || true
if command -v raspi-config >/dev/null 2>&1; then
  raspi-config nonint do_wifi_country "$COUNTRY" || true
fi
iw reg set "$COUNTRY" 2>/dev/null || true
if systemctl is-active --quiet NetworkManager; then
  # NetworkManager would fight hostapd for wlan0, so it must leave that interface alone.
  install -d /etc/NetworkManager/conf.d
  printf '[keyfile]\nunmanaged-devices=interface-name:%s\n' "$LAN_IFACE" \
    > /etc/NetworkManager/conf.d/90-hotspot-unmanaged.conf
  systemctl restart NetworkManager
fi
if [[ -f /etc/dhcpcd.conf ]] && ! grep -q "^denyinterfaces.*$LAN_IFACE" /etc/dhcpcd.conf; then
  printf '\n# HotspotZone\ndenyinterfaces %s\n' "$LAN_IFACE" >> /etc/dhcpcd.conf
fi
systemctl disable --now wpa_supplicant.service >/dev/null 2>&1 || true

id hotspot >/dev/null 2>&1 || useradd --system --home-dir "$INSTALL_DIR" --shell /usr/sbin/nologin hotspot

say "Installing application to $INSTALL_DIR"
install -d -m 0755 "$INSTALL_DIR"
rm -rf "$INSTALL_DIR/app" "$INSTALL_DIR/scripts" "$INSTALL_DIR/sql"
cp -a "$REPO_DIR/app" "$REPO_DIR/scripts" "$REPO_DIR/sql" "$REPO_DIR/requirements.txt" "$INSTALL_DIR/"
find "$INSTALL_DIR/app" -name __pycache__ -type d -prune -exec rm -rf {} +
# Root owns the code and scripts, so the hotspot user cannot modify what sudo will run.
chown -R root:root "$INSTALL_DIR"
chmod -R a+rX "$INSTALL_DIR"
chmod 0755 "$INSTALL_DIR"/scripts/*.sh

if [[ ! -x "$INSTALL_DIR/venv/bin/python" ]]; then
  python3 -m venv "$INSTALL_DIR/venv"
fi
"$INSTALL_DIR/venv/bin/pip" install -q --upgrade pip
"$INSTALL_DIR/venv/bin/pip" install -q -r "$INSTALL_DIR/requirements.txt"

say "Configuring secrets and PostgreSQL"
install -d -m 0750 -o root -g hotspot "$ENV_DIR"
if [[ -f "$ENV_FILE" ]]; then
  DB_PASS="$(sed -n 's#^DATABASE_URL=postgresql://hotspot_app:\([0-9a-f]*\)@.*#\1#p' "$ENV_FILE")"
else
  DB_PASS="$(openssl rand -hex 24)"
  cp "$REPO_DIR/scripts/hotspot.env.example" "$ENV_FILE"
  sed -i -e "s#CHANGE_ME#$DB_PASS#" -e "s#^LAN_IFACE=.*#LAN_IFACE=$LAN_IFACE#" \
         -e "s#^PORTAL_IP=.*#PORTAL_IP=$PORTAL_IP#" "$ENV_FILE"
  chown root:hotspot "$ENV_FILE"
  chmod 0640 "$ENV_FILE"
fi
[[ -n "${DB_PASS:-}" ]] || die "cannot read the database password from $ENV_FILE"

systemctl enable --now postgresql >/dev/null
# Passwords go through psql variables, never through the shell command line.
if [[ "$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname = 'hotspot_app'")" == "1" ]]; then
  sudo -u postgres psql -q -v ON_ERROR_STOP=1 -v pw="$DB_PASS" <<'SQL'
ALTER ROLE hotspot_app WITH LOGIN PASSWORD :'pw';
SQL
else
  sudo -u postgres psql -q -v ON_ERROR_STOP=1 -v pw="$DB_PASS" <<'SQL'
CREATE ROLE hotspot_app WITH LOGIN PASSWORD :'pw';
SQL
fi
if [[ "$(sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname = 'hotspot'")" != "1" ]]; then
  sudo -u postgres createdb -O hotspot_app hotspot
fi
# The schema is applied as the application role, so the application owns its tables.
PGPASSWORD="$DB_PASS" psql -h 127.0.0.1 -U hotspot_app -d hotspot -v ON_ERROR_STOP=1 -q \
  -f "$INSTALL_DIR/sql/schema.sql"

say "Configuring the access point, DHCP and DNS"
PASSPHRASE=""
if [[ -f /etc/hostapd/hostapd.conf ]]; then
  PASSPHRASE="$(sed -n 's/^wpa_passphrase=//p' /etc/hostapd/hostapd.conf)"
fi
if [[ -z "$PASSPHRASE" ]]; then
  PASSPHRASE="$(openssl rand -hex 8)"  # 16 characters, kept across re-runs
fi
sed -e "s|@LAN_IFACE@|$LAN_IFACE|g" -e "s|@SSID@|$WIFI_SSID|g" -e "s|@COUNTRY@|$COUNTRY|g" \
    -e "s|@PASSPHRASE@|$PASSPHRASE|g" "$REPO_DIR/config/hostapd.conf.tmpl" > /etc/hostapd/hostapd.conf
chmod 0600 /etc/hostapd/hostapd.conf
if grep -q '^#\?DAEMON_CONF=' /etc/default/hostapd; then
  sed -i 's|^#\?DAEMON_CONF=.*|DAEMON_CONF="/etc/hostapd/hostapd.conf"|' /etc/default/hostapd
else
  echo 'DAEMON_CONF="/etc/hostapd/hostapd.conf"' >> /etc/default/hostapd
fi
if [[ ! -f /etc/dnsmasq.conf.hotspot-orig && -f /etc/dnsmasq.conf ]]; then
  cp /etc/dnsmasq.conf /etc/dnsmasq.conf.hotspot-orig
fi
sed -e "s|@LAN_IFACE@|$LAN_IFACE|g" -e "s|@PORTAL_IP@|$PORTAL_IP|g" \
    "$REPO_DIR/config/dnsmasq.conf.tmpl" > /etc/dnsmasq.conf
install -m 0644 "$REPO_DIR/config/sysctl-hotspot.conf" /etc/sysctl.d/99-hotspot.conf
sysctl -q -p /etc/sysctl.d/99-hotspot.conf

say "Installing the sudo rule and systemd units"
tmp_sudoers="$(mktemp)"
cp "$REPO_DIR/config/sudoers.hotspot" "$tmp_sudoers"
if ! visudo -cf "$tmp_sudoers" >/dev/null; then
  rm -f "$tmp_sudoers"
  die "sudoers file failed validation"
fi
install -m 0440 -o root -g root "$tmp_sudoers" /etc/sudoers.d/hotspot
rm -f "$tmp_sudoers"

sed "s|@LAN_IFACE@|$LAN_IFACE|g" "$REPO_DIR/config/systemd/hotspot-network.service" \
    > /etc/systemd/system/hotspot-network.service
for unit in hotspot-firewall.service hotspot-api.service hotspot-worker.service hotspot-worker.timer; do
  install -m 0644 "$REPO_DIR/config/systemd/$unit" "/etc/systemd/system/$unit"
done
install -d /etc/systemd/system/hostapd.service.d /etc/systemd/system/dnsmasq.service.d
printf '[Unit]\nRequires=hotspot-network.service\nAfter=hotspot-network.service\n' \
    > /etc/systemd/system/hostapd.service.d/hotspot.conf
printf '[Unit]\nRequires=hotspot-network.service\nAfter=hotspot-network.service hotspot-firewall.service\n' \
    > /etc/systemd/system/dnsmasq.service.d/hotspot.conf
systemctl daemon-reload

say "Starting services"
systemctl enable hotspot-network.service hotspot-firewall.service hotspot-api.service \
    hostapd.service dnsmasq.service >/dev/null
systemctl enable --now hotspot-worker.timer >/dev/null
systemctl restart hotspot-network.service
systemctl restart hotspot-firewall.service
systemctl restart dnsmasq.service
systemctl restart hostapd.service
systemctl restart hotspot-api.service

say "Checking the portal"
ok=0
for _ in $(seq 1 20); do
  if curl -fsS "http://$PORTAL_IP:$PORTAL_PORT/healthz" >/dev/null 2>&1; then
    ok=1
    break
  fi
  sleep 1
done
(( ok )) || die "the portal did not answer. Run: journalctl -u hotspot-api -n 50"

WIFI_PASS="$(sed -n 's/^wpa_passphrase=//p' /etc/hostapd/hostapd.conf)"
cat <<EOF

HotspotZone is running.
  Wi-Fi name (SSID) : $WIFI_SSID
  Wi-Fi password    : $WIFI_PASS
  Portal            : http://$PORTAL_IP:$PORTAL_PORT
  Secrets file      : $ENV_FILE
  Logs              : journalctl -u hotspot-api -f   |   journalctl -u hotspot-worker -f
  Status            : systemctl status hostapd dnsmasq hotspot-firewall hotspot-api

Next: put your bKash credentials in $ENV_FILE, set BKASH_ENABLED=true,
then run: sudo systemctl restart hotspot-api
EOF
