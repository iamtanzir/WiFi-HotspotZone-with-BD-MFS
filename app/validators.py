"""Input validation: Bangladeshi mobile numbers, MAC addresses and passwords."""
from __future__ import annotations

import re

_PHONE_RE = re.compile(r"01[3-9][0-9]{8}")
_MAC_RE = re.compile(r"([0-9a-f]{2}:){5}[0-9a-f]{2}")
_BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def normalize_phone(raw: str) -> str:
    """Accept 01XXXXXXXXX, +8801XXXXXXXXX, 8801XXXXXXXXX or Bengali digits. Returns 01XXXXXXXXX."""
    s = re.sub(r"[\s-]", "", raw.translate(_BENGALI_DIGITS))
    if s.startswith("+880"):
        s = "0" + s[4:]
    elif s.startswith("880") and len(s) == 13:
        s = "0" + s[3:]
    if not _PHONE_RE.fullmatch(s):
        raise ValueError("Enter a valid Bangladeshi mobile number, e.g. 017XXXXXXXX")
    return s


def normalize_mac(raw: str) -> str:
    """Return the lower-case colon form of a unicast MAC address, or raise ValueError."""
    s = raw.strip().lower().replace("-", ":")
    if not _MAC_RE.fullmatch(s):
        raise ValueError("invalid MAC address")
    if s == "00:00:00:00:00:00" or int(s[:2], 16) & 1:
        raise ValueError("MAC address must be unicast")
    return s


def validate_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    if len(password.encode("utf-8")) > 72:  # bcrypt uses at most 72 bytes
        raise ValueError("Password is too long (maximum 72 bytes)")
    return password
