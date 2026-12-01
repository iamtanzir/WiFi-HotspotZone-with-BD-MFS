"""Map a LAN client's IP to its MAC using the kernel neighbour (ARP) table.

The client never tells us its MAC. The server looks it up from the packet's source IP,
so a client cannot authorise someone else's device.
"""
from __future__ import annotations

from .validators import normalize_mac

ARP_FILE = "/proc/net/arp"
ATF_COM = 0x2  # ARP entry is complete (resolved)


def mac_for_ip(ip: str, iface: str, arp_file: str = ARP_FILE) -> str | None:
    try:
        with open(arp_file, encoding="ascii") as fh:
            next(fh, None)  # column header
            for line in fh:
                parts = line.split()
                if len(parts) < 6:
                    continue
                addr, _hw_type, flags, mac, _mask, dev = parts[:6]
                if addr != ip or dev != iface:
                    continue
                if not (int(flags, 16) & ATF_COM):
                    continue
                try:
                    return normalize_mac(mac)
                except ValueError:
                    return None
    except OSError:
        return None
    return None
