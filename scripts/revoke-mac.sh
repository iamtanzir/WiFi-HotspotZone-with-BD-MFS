#!/usr/bin/env bash
# Removes all rules for one client MAC. Idempotent: safe if the MAC has no rules.
# Usage (root): revoke-mac.sh aa:bb:cc:dd:ee:ff
set -Eeuo pipefail

LOCK_FILE="${HOTSPOT_LOCK:-/run/hotspot-firewall.lock}"
IPTABLES="${HOTSPOT_IPTABLES:-iptables}"

MAC="${1:-}"
if [[ ! "$MAC" =~ ^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$ ]]; then
  echo "revoke-mac: invalid MAC address" >&2
  exit 2
fi
MAC="${MAC,,}"

exec 9>"$LOCK_FILE"
flock 9

# Delete every copy of a rule (bounded loop; a missing chain simply ends the loop).
delete_all() {
  local table="$1" chain="$2"
  shift 2
  for _ in $(seq 1 20); do
    "$IPTABLES" -w -t "$table" -C "$chain" "$@" 2>/dev/null || return 0
    "$IPTABLES" -w -t "$table" -D "$chain" "$@"
  done
}

delete_all nat HOTSPOT_CAPTIVE -m mac --mac-source "$MAC" -j RETURN
delete_all filter HOTSPOT_FWD -m mac --mac-source "$MAC" -j ACCEPT
echo "revoke-mac: $MAC revoked"
