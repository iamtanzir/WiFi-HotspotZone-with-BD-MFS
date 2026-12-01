#!/usr/bin/env bash
# Rebuilds the HotspotZone netfilter state. Idempotent: every run rebuilds from scratch.
# This gateway is dedicated, so the nat and filter tables are owned by this script.
# Per-device rules are added by grant-mac.sh; the worker re-applies them after a rebuild.
set -Eeuo pipefail

ENV_FILE="${HOTSPOT_ENV_FILE:-/etc/hotspot/hotspot.env}"
LOCK_FILE="${HOTSPOT_LOCK:-/run/hotspot-firewall.lock}"
IPTABLES="${HOTSPOT_IPTABLES:-iptables}"
IPSET="${HOTSPOT_IPSET:-ipset}"
SYSCTL="${HOTSPOT_SYSCTL:-sysctl}"
WALLED_SET="hotspot_walled"   # must match config/dnsmasq.conf.tmpl

# shellcheck source=/dev/null
. "$ENV_FILE"
LAN="${LAN_IFACE:?LAN_IFACE is not set}"
PORTAL="${PORTAL_IP:?PORTAL_IP is not set}"
PPORT="${PORTAL_PORT:?PORTAL_PORT is not set}"

exec 9>"$LOCK_FILE"
flock 9

WAN="${WAN_IFACE:-auto}"
if [[ "$WAN" == "auto" ]]; then
  # awk without 'exit' reads all input, so 'ip' never gets SIGPIPE under pipefail.
  WAN="$(ip route show default | awk 'NR==1 {print $5}')"
  if [[ -z "$WAN" ]]; then
    echo "firewall: no default route found; set WAN_IFACE in $ENV_FILE" >&2
    exit 1
  fi
fi

ipt()     { "$IPTABLES" -w "$@"; }
ipt_nat() { "$IPTABLES" -w -t nat "$@"; }

"$IPSET" create "$WALLED_SET" hash:ip -exist
"$SYSCTL" -qw net.ipv4.ip_forward=1

# ---- nat table -------------------------------------------------------------
ipt_nat -F
ipt_nat -N HOTSPOT_CAPTIVE 2>/dev/null || ipt_nat -F HOTSPOT_CAPTIVE
# Per-device RETURN rules are inserted above this catch-all DNAT (see grant-mac.sh).
ipt_nat -A HOTSPOT_CAPTIVE -p tcp -j DNAT --to-destination "$PORTAL:$PPORT"
# Direct visits to the portal IP on port 80 are moved to the portal port.
ipt_nat -A PREROUTING -i "$LAN" -p tcp -d "$PORTAL" --dport 80 -j REDIRECT --to-ports "$PPORT"
# Unpaid clients' HTTP is captured; paid clients fall through and browse normally.
ipt_nat -A PREROUTING -i "$LAN" -p tcp --dport 80 -j HOTSPOT_CAPTIVE
# Force all DNS through our dnsmasq, even when a device hard-codes 8.8.8.8.
ipt_nat -A PREROUTING -i "$LAN" -p udp --dport 53 ! -d "$PORTAL" -j DNAT --to-destination "$PORTAL:53"
ipt_nat -A PREROUTING -i "$LAN" -p tcp --dport 53 ! -d "$PORTAL" -j DNAT --to-destination "$PORTAL:53"
ipt_nat -A POSTROUTING -o "$WAN" -j MASQUERADE

# ---- filter table ----------------------------------------------------------
ipt -F
ipt -N HOTSPOT_FWD 2>/dev/null || ipt -F HOTSPOT_FWD
ipt -P INPUT ACCEPT
ipt -P OUTPUT ACCEPT
ipt -P FORWARD DROP

# The hotspot LAN may only reach DHCP, DNS, ping and the portal on this Pi.
ipt -A INPUT -i lo -j ACCEPT
ipt -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
ipt -A INPUT -i "$LAN" -p icmp -j ACCEPT
ipt -A INPUT -i "$LAN" -p udp --dport 67 -j ACCEPT
ipt -A INPUT -i "$LAN" -p udp --dport 53 -j ACCEPT
ipt -A INPUT -i "$LAN" -p tcp --dport 53 -j ACCEPT
ipt -A INPUT -i "$LAN" -p tcp --dport "$PPORT" -j ACCEPT
ipt -A INPUT -i "$LAN" -j DROP

# Forwarding: client isolation, paid devices, walled garden, then return traffic.
ipt -A FORWARD -i "$LAN" -o "$LAN" -j DROP
ipt -A FORWARD -i "$LAN" -j HOTSPOT_FWD
ipt -A FORWARD -i "$LAN" -m set --match-set "$WALLED_SET" dst -j ACCEPT
ipt -A FORWARD -i "$WAN" -o "$LAN" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT

echo "firewall: rules rebuilt (lan=$LAN wan=$WAN portal=$PORTAL:$PPORT)"
