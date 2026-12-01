"""Periodic worker (systemd timer, every minute) and boot resync. Runs as root.

tick : expire paid time, re-check pending payments, apply queued firewall changes.
boot : after firewall.sh rebuilt the rules, grant every bound device again.
"""
from __future__ import annotations

import logging
import sys

from . import db, services
from .config import Settings
from .firewall import Firewall, ScriptFirewall
from .payments import Gateway, build_gateways

log = logging.getLogger("hotspot.worker")


def tick(gateways: dict[str, Gateway], firewall: Firewall) -> dict[str, int]:
    expired = services.expire_access()
    reconciled = services.reconcile_pending(gateways)
    applied = services.drain_firewall_queue(firewall)
    return {"expired": len(expired), "reconciled": reconciled, "firewall_applied": applied}


def boot(firewall: Firewall) -> dict[str, int]:
    expired = services.expire_access()
    requeued = services.requeue_all_bound()
    applied = services.drain_firewall_queue(firewall)
    return {"expired": len(expired), "requeued": requeued, "firewall_applied": applied}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = args[0] if args else "tick"
    if command not in {"tick", "boot"}:
        print("usage: python -m app.worker [tick|boot]", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()
    db.init_pool(settings.database_url, minconn=1, maxconn=3)
    try:
        firewall = ScriptFirewall(settings.grant_script, settings.revoke_script)
        if command == "boot":
            result = boot(firewall)
        else:
            result = tick(build_gateways(settings), firewall)
        log.info("%s finished: %s", command, result)
        return 0
    finally:
        db.close_pool()


if __name__ == "__main__":
    raise SystemExit(main())
