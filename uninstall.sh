#!/usr/bin/env bash
# Removes HotspotZone services, firewall rules and application files.
# Keeps /etc/hotspot (secrets) and the database. Set PURGE_DB=1 to drop the database too.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "run as root: sudo ./uninstall.sh" >&2; exit 1; }

systemctl disable --now hotspot-worker.timer hotspot-api.service 2>/dev/null || true
systemctl stop hotspot-worker.service 2>/dev/null || true
systemctl disable --now hotspot-firewall.service hotspot-network.service 2>/dev/null || true
systemctl disable --now hostapd.service dnsmasq.service 2>/dev/null || true
iptables -t nat -F
iptables -F
iptables -P FORWARD ACCEPT
ipset destroy hotspot_walled 2>/dev/null || true

rm -f /etc/systemd/system/hotspot-*.service /etc/systemd/system/hotspot-worker.timer
rm -f /etc/systemd/system/hostapd.service.d/hotspot.conf /etc/systemd/system/dnsmasq.service.d/hotspot.conf
rm -f /etc/sudoers.d/hotspot /etc/sysctl.d/99-hotspot.conf /etc/NetworkManager/conf.d/90-hotspot-unmanaged.conf
rm -rf /opt/hotspot
systemctl daemon-reload

if [[ "${PURGE_DB:-0}" == "1" ]]; then
  sudo -u postgres dropdb --if-exists hotspot
  sudo -u postgres dropuser --if-exists hotspot_app
  rm -rf /etc/hotspot
fi
echo "HotspotZone removed. Secrets kept in /etc/hotspot unless PURGE_DB=1. Packages were left installed."
