"""FastAPI application: captive portal, accounts, packages, bKash checkout and callbacks.

uvicorn serves this on the hotspot LAN address only, never on the WAN side.
Unpaid clients' HTTP is redirected here by the firewall (see scripts/firewall.sh).
"""
from __future__ import annotations

import html
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import db, services
from .config import Settings
from .firewall import Firewall, ScriptFirewall
from .network import mac_for_ip
from .payments import Gateway, GatewayError, build_gateways
from .rate_limit import RateLimiter
from .validators import normalize_phone, validate_password

STATIC_DIR = Path(__file__).resolve().parent / "static"
log = logging.getLogger("hotspot.api")

OUTCOME_PAGES: dict[str, tuple[str, str, str]] = {
    "paid": ("Payment successful",
             "Your package is active and this device is connected. Enjoy the internet.", "ok"),
    "pending": ("Payment is being confirmed",
                "The provider is still confirming this payment. Access starts automatically once it is "
                "confirmed, usually within a few minutes.", "warn"),
    "failed": ("Payment not completed",
               "The payment did not go through. Go back to the portal to try again.", "bad"),
    "cancelled": ("Payment cancelled",
                  "You cancelled the payment. Go back to the portal to try again.", "bad"),
    "unknown": ("Payment not found",
                "We could not find this payment. Go back to the portal and start again.", "bad"),
    "needs_review": ("Payment received, needs review",
                    "The provider confirmed a payment we could not match to this order automatically. "
                    "Your access will start once the hotspot operator checks it. Keep your bKash "
                    "transaction ID.", "warn"),
}
TONE_COLOUR = {"ok": "#2e7d32", "warn": "#8d6e00", "bad": "#c62828"}
TONE_ICON = {
    "ok": '<path d="M20 6 9 17l-5-5"/>',
    "warn": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "bad": '<path d="M18 6 6 18M6 6l12 12"/>',
}
RESULT_CSS = """
:root { color-scheme: light dark; --accent: #0b6e4f; --on-accent: #ffffff; --ink: #10231c;
        --muted: #4c5f57; --canvas: #f5f8f6; --surface: #ffffff; --line: #dbe5df; }
@media (prefers-color-scheme: dark) {
  :root { --accent: #5fd0a6; --on-accent: #062018; --ink: #e9f2ee; --muted: #a7b8b1;
          --canvas: #0c1512; --surface: #14201c; --line: #2a3a34; }
}
* { box-sizing: border-box; }
body { font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; margin: 0;
       min-height: 100vh; display: grid; place-items: center; padding: 24px;
       background: var(--canvas); color: var(--ink); line-height: 1.5; }
main { width: 100%; max-width: 420px; background: var(--surface); border: 1px solid var(--line);
       border-radius: 14px; padding: 32px 24px; text-align: center; }
.icon { width: 56px; height: 56px; margin: 0 auto 16px; border: 2px solid currentColor;
        border-radius: 50%; display: grid; place-items: center; }
h1 { font-size: 1.25rem; line-height: 1.3; margin: 0 0 8px; }
p { margin: 0; color: var(--muted); }
a { display: inline-block; margin-top: 24px; padding: 12px 20px; border-radius: 10px;
    background: var(--accent); color: var(--on-accent); text-decoration: none; font-weight: 600; }
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
"""


class Credentials(BaseModel):
    phone: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=1, max_length=200)


class OrderIn(BaseModel):
    package_id: int = Field(gt=0)
    method: Literal["bkash"] = "bkash"


def result_page(outcome: str) -> HTMLResponse:
    title, message, tone = OUTCOME_PAGES.get(outcome, OUTCOME_PAGES["unknown"])
    body = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(title)}</title>"
        f"<style>{RESULT_CSS}</style></head><body><main>"
        f'<div class="icon" style="color:{TONE_COLOUR[tone]}" aria-hidden="true">'
        '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{TONE_ICON[tone]}</svg>'
        "</div>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>"
        '<a href="/">Back to HotspotZone</a></main></body></html>'
    )
    # A payment outcome must never be cached or prefetched by a browser or proxy.
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _client_mac(request: Request) -> str | None:
    settings: Settings = request.app.state.settings
    return mac_for_ip(_client_ip(request), settings.lan_iface)


def _rate_limited(limiter: RateLimiter, request: Request) -> None:
    if not limiter.allow(_client_ip(request)):
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")


def bearer_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Please log in first")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(401, "Please log in first")
    return token


def current_user(token: str = Depends(bearer_token)) -> int:
    user_id = services.user_for_token(token)
    if user_id is None:
        raise HTTPException(401, "Your session has expired. Please log in again.")
    return user_id


def create_app(
    settings: Settings | None = None,
    *,
    gateways: dict[str, Gateway] | None = None,
    firewall: Firewall | None = None,
    resolve_mac: Callable[[Request], str | None] | None = None,
    connect_db: bool = True,
) -> FastAPI:
    settings = settings or Settings.from_env()
    gateways = build_gateways(settings) if gateways is None else gateways
    firewall = firewall or ScriptFirewall(settings.grant_script, settings.revoke_script)
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if connect_db:
            db.init_pool(settings.database_url)
        yield

    app = FastAPI(title="HotspotZone", version="1.0.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.gateways = gateways
    app.state.firewall = firewall
    app.state.limit_auth = RateLimiter(limit=10, window_seconds=300)
    app.state.limit_orders = RateLimiter(limit=20, window_seconds=300)
    app.state.resolve_mac = resolve_mac or _client_mac

    @app.exception_handler(services.AppError)
    async def _app_error(_request: Request, exc: services.AppError) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    def device_mac(request: Request) -> str:
        mac = request.app.state.resolve_mac(request)
        if not mac:
            raise HTTPException(400, "We could not identify your device. Reconnect to the "
                                     "HotspotZone Wi-Fi and reload this page.")
        return mac

    @app.get("/healthz")
    def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/", include_in_schema=False)
    def portal() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.post("/api/auth/register", status_code=201)
    def register(body: Credentials, request: Request) -> dict[str, Any]:
        _rate_limited(app.state.limit_auth, request)
        try:
            phone = normalize_phone(body.phone)
            validate_password(body.password)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        user_id = services.register_user(phone, body.password)
        return {"token": services.create_session(user_id, settings.session_ttl_hours), "phone": phone}

    @app.post("/api/auth/login")
    def login(body: Credentials, request: Request) -> dict[str, Any]:
        _rate_limited(app.state.limit_auth, request)
        try:
            phone = normalize_phone(body.phone)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        user_id = services.authenticate(phone, body.password)
        return {"token": services.create_session(user_id, settings.session_ttl_hours), "phone": phone}

    @app.post("/api/auth/logout", status_code=204)
    def logout(token: str = Depends(bearer_token)) -> Response:
        services.delete_session(token)
        return Response(status_code=204)

    @app.get("/api/me")
    def me(user_id: int = Depends(current_user)) -> dict[str, Any]:
        return {"phone": services.get_phone(user_id), "access": services.access_status(user_id)}

    @app.get("/api/packages")
    def packages() -> dict[str, Any]:
        return {"packages": services.list_packages(), "payment_methods": sorted(gateways)}

    @app.post("/api/connect")
    def connect(user_id: int = Depends(current_user), mac: str = Depends(device_mac)) -> dict[str, Any]:
        access = services.connect_device(user_id, mac)
        services.drain_firewall_queue(firewall)
        return {"access": access}

    @app.post("/api/disconnect", status_code=204)
    def disconnect(user_id: int = Depends(current_user)) -> Response:
        services.disconnect_device(user_id)
        services.drain_firewall_queue(firewall)
        return Response(status_code=204)

    @app.post("/api/orders", status_code=201)
    def create_order(body: OrderIn, request: Request, user_id: int = Depends(current_user),
                     mac: str = Depends(device_mac)) -> dict[str, Any]:
        _rate_limited(app.state.limit_orders, request)
        gateway = gateways.get(body.method)
        if gateway is None:
            raise HTTPException(400, "This payment method is not available")
        order = services.create_order(user_id, body.package_id, mac)
        callback = f"{settings.public_base_url}/payments/{body.method}/callback"
        try:
            created = gateway.create(invoice=order["invoice"], amount=order["amount"],
                                     callback_url=callback, payer=services.get_phone(user_id))
        except GatewayError as exc:
            log.warning("payment create failed for order %s: %s", order["id"], exc)
            services.set_order_status(order["id"], "failed")
            raise HTTPException(502, "The payment provider is not responding. Please try again.") from exc
        services.attach_gateway_ref(order["id"], created.payment_id)
        return {"order_id": order["id"], "redirect_url": created.redirect_url}

    @app.get("/api/orders/{order_id}")
    def order(order_id: int, user_id: int = Depends(current_user)) -> dict[str, Any]:
        return services.order_status(order_id, user_id)

    @app.get("/payments/{method}/callback", response_class=HTMLResponse)
    def gateway_callback(
        method: str,
        payment_id: str = Query("", alias="paymentID", max_length=128),
        status: str = Query("", max_length=32),
    ) -> HTMLResponse:
        gateway = gateways.get(method)
        if gateway is None or not payment_id:
            return result_page("unknown")
        outcome = services.handle_gateway_callback(gateway, payment_id, status)
        services.drain_firewall_queue(firewall)
        return result_page(outcome)

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def captive_redirect(full_path: str) -> Response:
        # Any other page requested by an unpaid device goes to the portal (captive-portal probes
        # from Android, iOS and Windows then show the sign-in prompt).
        if full_path.startswith(("api/", "payments/")):
            raise HTTPException(404, "Not found")
        return RedirectResponse(url=f"{settings.public_base_url}/", status_code=302)

    return app


# Used by uvicorn: app.main:app (DATABASE_URL comes from the systemd EnvironmentFile).
# Build it eagerly so a missing setting fails loudly at start-up instead of serving "None".
app = create_app()
