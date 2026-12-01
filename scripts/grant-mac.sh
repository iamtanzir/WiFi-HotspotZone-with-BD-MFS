#!/usr/bin/env bash
# Authorises one client MAC: bypasses the captive redirect and allows forwarding. Idempotent.
# Usage (root): grant-mac.sh aa:bb:cc:dd:ee:ff
set -Eeuo pipefail

LOCK_FILE="${HOTSPOT_LOCK:-/run/hotspot-firewall.lock}"
IPTABLES="${HOTSPOT_IPTABLES:-iptables}"

MAC="${1:-}"
if [[ ! "$MAC" =~ ^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$ ]]; then
  echo "grant-mac: invalid MAC address" >&2
  exit 2
fi
MAC="${MAC,,}"
# Reject all-zero and multicast/broadcast addresses (group bit set in the first octet).
if [[ "$MAC" == "00:00:00:00:00:00" ]] || (( (16#${MAC:0:2}) & 1 )); then
  echo "grant-mac: refusing non-unicast address" >&2
  exit 2
fi

exec 9>"$LOCK_FILE"
flock 9

# RETURN in nat skips the captive DNAT; -I puts it above the catch-all DNAT rule.
if ! "$IPTABLES" -w -t nat -C HOTSPOT_CAPTIVE -m mac --mac-source "$MAC" -j RETURN 2>/dev/null; then
  "$IPTABLES" -w -t nat -I HOTSPOT_CAPTIVE 1 -m mac --mac-source "$MAC" -j RETURN
fi
if ! "$IPTABLES" -w -C HOTSPOT_FWD -m mac --mac-source "$MAC" -j ACCEPT 2>/dev/null; then
  "$IPTABLES" -w -I HOTSPOT_FWD 1 -m mac --mac-source "$MAC" -j ACCEPT
fi
echo "grant-mac: $MAC authorised"
