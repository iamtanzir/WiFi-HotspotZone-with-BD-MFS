"""Payment gateways. bKash is live in this build. Nagad is refused at startup (see README)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .base import CreatedPayment, Gateway, GatewayError, PaymentResult
from .bkash import BkashGateway

if TYPE_CHECKING:
    from ..config import Settings

__all__ = ["BkashGateway", "CreatedPayment", "Gateway", "GatewayError", "PaymentResult", "build_gateways"]


def build_gateways(settings: "Settings") -> dict[str, Gateway]:
    if settings.nagad_enabled:
        raise RuntimeError("NAGAD_ENABLED=true is not supported in this build (see README, 'Nagad')")
    gateways: dict[str, Gateway] = {}
    if settings.bkash_enabled:
        required = {
            "BKASH_USERNAME": settings.bkash_username,
            "BKASH_PASSWORD": settings.bkash_password,
            "BKASH_APP_KEY": settings.bkash_app_key,
            "BKASH_APP_SECRET": settings.bkash_app_secret,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise RuntimeError("BKASH_ENABLED=true but missing: " + ", ".join(missing))
        gateways["bkash"] = BkashGateway(
            base_url=settings.bkash_base_url,
            username=settings.bkash_username,
            password=settings.bkash_password,
            app_key=settings.bkash_app_key,
            app_secret=settings.bkash_app_secret,
        )
    return gateways
