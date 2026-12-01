"""Runtime settings. In production they come from /etc/hotspot/hotspot.env through systemd."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


def _flag(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    portal_ip: str
    portal_port: int
    public_base_url: str
    lan_iface: str
    grant_script: str
    revoke_script: str
    session_ttl_hours: int
    bkash_enabled: bool
    bkash_base_url: str
    bkash_username: str
    bkash_password: str
    bkash_app_key: str
    bkash_app_secret: str
    nagad_enabled: bool

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        e = dict(os.environ if env is None else env)
        database_url = e.get("DATABASE_URL", "")
        if not database_url:
            raise RuntimeError("DATABASE_URL is not set")
        portal_ip = e.get("PORTAL_IP", "192.168.99.1")
        portal_port = int(e.get("PORTAL_PORT", "8080"))
        return cls(
            database_url=database_url,
            portal_ip=portal_ip,
            portal_port=portal_port,
            public_base_url=e.get("PUBLIC_BASE_URL", f"http://{portal_ip}:{portal_port}").rstrip("/"),
            lan_iface=e.get("LAN_IFACE", "wlan0"),
            grant_script=e.get("GRANT_SCRIPT", "/opt/hotspot/scripts/grant-mac.sh"),
            revoke_script=e.get("REVOKE_SCRIPT", "/opt/hotspot/scripts/revoke-mac.sh"),
            session_ttl_hours=int(e.get("SESSION_TTL_HOURS", "168")),
            bkash_enabled=_flag(e.get("BKASH_ENABLED", "false")),
            bkash_base_url=e.get("BKASH_BASE_URL", "https://tokenized.sandbox.bka.sh/v1.2.0-beta"),
            bkash_username=e.get("BKASH_USERNAME", ""),
            bkash_password=e.get("BKASH_PASSWORD", ""),
            bkash_app_key=e.get("BKASH_APP_KEY", ""),
            bkash_app_secret=e.get("BKASH_APP_SECRET", ""),
            nagad_enabled=_flag(e.get("NAGAD_ENABLED", "false")),
        )
