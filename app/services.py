"""Business rules: accounts, sessions, packages, orders, device binding and firewall sync.

Invariants:
  * A device MAC belongs to at most one account (partial unique index + _move_device).
  * Firewall state is derived from the database. Changes go through firewall_queue, so a crash or
    a failed script never loses a change: the worker retries until the firewall matches the DB.
  * Expiry and access use the database clock (now()), because a Raspberry Pi has no RTC.
"""
from __future__ import annotations

import logging
import secrets
from decimal import Decimal
from typing import Any

from . import security
from .db import transaction
from .firewall import Firewall
from .payments.base import Gateway, GatewayError, PaymentResult

log = logging.getLogger("hotspot.services")

FAILED_STATES = {"failed", "cancelled", "canceled", "declined", "expired"}


class AppError(Exception):
    """An expected business failure. The API maps it to an HTTP response."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# ---------------------------------------------------------------- accounts ----

def register_user(phone: str, password: str) -> int:
    password_hash = security.hash_password(password)  # slow, so keep it outside the transaction
    with transaction() as cur:
        cur.execute(
            "INSERT INTO users (phone, password_hash) VALUES (%s, %s) "
            "ON CONFLICT (phone) DO NOTHING RETURNING id",
            (phone, password_hash),
        )
        row = cur.fetchone()
    if row is None:
        raise AppError(409, "This number is already registered. Please log in.")
    return int(row["id"])


def authenticate(phone: str, password: str) -> int:
    with transaction() as cur:
        cur.execute("SELECT id, password_hash FROM users WHERE phone = %s", (phone,))
        row = cur.fetchone()
    if row is None or not security.verify_password(password, row["password_hash"]):
        raise AppError(401, "Wrong phone number or password")
    return int(row["id"])


def create_session(user_id: int, ttl_hours: int) -> str:
    token = security.new_token()
    with transaction() as cur:
        cur.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) "
            "VALUES (%s, %s, now() + make_interval(hours => %s))",
            (security.hash_token(token), user_id, ttl_hours),
        )
    return token


def user_for_token(token: str) -> int | None:
    with transaction() as cur:
        cur.execute(
            "SELECT user_id FROM sessions WHERE token_hash = %s AND expires_at > now()",
            (security.hash_token(token),),
        )
        row = cur.fetchone()
    return int(row["user_id"]) if row else None


def delete_session(token: str) -> None:
    with transaction() as cur:
        cur.execute("DELETE FROM sessions WHERE token_hash = %s", (security.hash_token(token),))


def get_phone(user_id: int) -> str:
    with transaction() as cur:
        cur.execute("SELECT phone FROM users WHERE id = %s", (user_id,))
        return str(cur.fetchone()["phone"])


# ---------------------------------------------------------------- packages ----

def list_packages() -> list[dict[str, Any]]:
    with transaction() as cur:
        cur.execute(
            "SELECT id, name, price_bdt, duration_minutes FROM packages "
            "WHERE is_active ORDER BY price_bdt, id"
        )
        rows = cur.fetchall()
    return [
        {
            "id": int(r["id"]),
            "name": r["name"],
            "price_bdt": float(r["price_bdt"]),
            "duration_minutes": int(r["duration_minutes"]),
        }
        for r in rows
    ]


# ------------------------------------------------------- access and devices ----

def access_status(user_id: int) -> dict[str, Any]:
    with transaction() as cur:
        cur.execute(
            "SELECT expires_at, device_mac, expires_at > now() AS active FROM access WHERE user_id = %s",
            (user_id,),
        )
        row = cur.fetchone()
    if row is None or not row["active"]:
        return {"active": False, "expires_at": None, "device_connected": False}
    return {
        "active": True,
        "expires_at": row["expires_at"].isoformat(),
        "device_connected": row["device_mac"] is not None,
    }


def _enqueue(cur: Any, mac: str) -> None:
    cur.execute(
        "INSERT INTO firewall_queue (mac) VALUES (%s) ON CONFLICT (mac) DO UPDATE SET queued_at = now()",
        (mac,),
    )


def _move_device(cur: Any, user_id: int, new_mac: str | None) -> None:
    """Bind new_mac to the account (None unbinds). Must run inside the caller's transaction."""
    cur.execute("SELECT device_mac FROM access WHERE user_id = %s FOR UPDATE", (user_id,))
    row = cur.fetchone()
    old_mac = row["device_mac"] if row else None
    if new_mac is not None:
        # One device, one account: release the MAC from whichever account holds it now.
        cur.execute(
            "UPDATE access SET device_mac = NULL, updated_at = now() WHERE device_mac = %s AND user_id <> %s",
            (new_mac, user_id),
        )
    cur.execute(
        "UPDATE access SET device_mac = %s, updated_at = now() WHERE user_id = %s",
        (new_mac, user_id),
    )
    for mac in {old_mac, new_mac}:
        if mac is not None:
            _enqueue(cur, mac)


def connect_device(user_id: int, mac: str) -> dict[str, Any]:
    with transaction() as cur:
        cur.execute("SELECT expires_at > now() AS active FROM access WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
        if row is None or not row["active"]:
            raise AppError(402, "You have no active package. Please buy a package first.")
        _move_device(cur, user_id, mac)
    return access_status(user_id)


def disconnect_device(user_id: int) -> None:
    with transaction() as cur:
        _move_device(cur, user_id, None)


# ------------------------------------------------------------------ orders ----

def create_order(user_id: int, package_id: int, device_mac: str) -> dict[str, Any]:
    invoice = "HZ" + secrets.token_hex(8).upper()
    with transaction() as cur:
        cur.execute("SELECT id, name, price_bdt FROM packages WHERE id = %s AND is_active", (package_id,))
        pkg = cur.fetchone()
        if pkg is None:
            raise AppError(404, "That package is not available")
        cur.execute(
            "INSERT INTO orders (user_id, package_id, method, amount_bdt, device_mac, merchant_invoice_no) "
            "VALUES (%s, %s, 'bkash', %s, %s, %s) RETURNING id",
            (user_id, pkg["id"], pkg["price_bdt"], device_mac, invoice),
        )
        order_id = int(cur.fetchone()["id"])
    return {
        "id": order_id,
        "invoice": invoice,
        "amount": Decimal(pkg["price_bdt"]),
        "package": pkg["name"],
    }


def attach_gateway_ref(order_id: int, payment_id: str) -> None:
    with transaction() as cur:
        cur.execute("UPDATE orders SET gateway_payment_id = %s WHERE id = %s", (payment_id, order_id))


def set_order_status(order_id: int, status: str) -> None:
    """Move a still-pending order to a final failure state. Paid orders are never touched."""
    with transaction() as cur:
        cur.execute("UPDATE orders SET status = %s WHERE id = %s AND status = 'pending'", (status, order_id))


def order_status(order_id: int, user_id: int) -> dict[str, Any]:
    with transaction() as cur:
        cur.execute("SELECT status, amount_bdt FROM orders WHERE id = %s AND user_id = %s", (order_id, user_id))
        row = cur.fetchone()
    if row is None:
        raise AppError(404, "Order not found")
    return {"status": row["status"], "amount_bdt": float(row["amount_bdt"])}


def finalize_payment(order_id: int, trx_id: str | None) -> str:
    """Mark the order paid, stack the paid time onto the account and bind the buying device.

    Idempotent: a second call for a paid order changes nothing and returns 'paid'.
    """
    with transaction() as cur:
        cur.execute(
            "SELECT id, user_id, package_id, status, device_mac FROM orders WHERE id = %s FOR UPDATE",
            (order_id,),
        )
        order = cur.fetchone()
        if order is None:
            raise AppError(404, "Order not found")
        if order["status"] != "pending":
            return str(order["status"])
        cur.execute("SELECT duration_minutes FROM packages WHERE id = %s", (order["package_id"],))
        minutes = int(cur.fetchone()["duration_minutes"])
        cur.execute(
            "UPDATE orders SET status = 'paid', paid_at = now(), gateway_trx_id = %s WHERE id = %s",
            (trx_id, order_id),
        )
        # Renewals stack: new time is added to whatever is left, never thrown away.
        cur.execute(
            "INSERT INTO access (user_id, expires_at) VALUES (%s, now() + make_interval(mins => %s)) "
            "ON CONFLICT (user_id) DO UPDATE SET "
            "expires_at = GREATEST(access.expires_at, now()) + make_interval(mins => %s), updated_at = now()",
            (order["user_id"], minutes, minutes),
        )
        _move_device(cur, order["user_id"], order["device_mac"])
    return "paid"


def _apply_result(order: dict[str, Any], result: PaymentResult) -> str:
    """Turn a gateway answer into an order outcome. Invoice and amount must match exactly."""
    status = result.status.strip().lower()
    if status == "completed":
        if result.invoice != order["merchant_invoice_no"] or result.amount != Decimal(order["amount_bdt"]):
            log.error(
                "payment mismatch on order %s: gateway invoice=%s amount=%s",
                order["id"], result.invoice, result.amount,
            )
            set_order_status(order["id"], "failed")
            return "failed"
        return finalize_payment(order["id"], result.trx_id)
    if status in FAILED_STATES:
        set_order_status(order["id"], "failed")
        return "failed"
    return "pending"  # still in progress at the gateway; the worker checks again later


def handle_gateway_callback(gateway: Gateway, payment_id: str, status: str) -> str:
    """Browser return from the gateway. The query string is only a hint: the gateway is asked directly."""
    with transaction() as cur:
        cur.execute(
            "SELECT id, status, merchant_invoice_no, amount_bdt FROM orders "
            "WHERE gateway_payment_id = %s AND method = %s",
            (payment_id, gateway.name),
        )
        order = cur.fetchone()
    if order is None:
        return "unknown"
    if order["status"] != "pending":
        return str(order["status"])
    hint = status.strip().lower()
    if hint != "success":
        final = "cancelled" if hint == "cancel" else "failed"
        set_order_status(order["id"], final)
        return final
    try:
        result = gateway.execute(payment_id)
    except GatewayError as exc:
        log.warning("execute inconclusive for %s: %s", payment_id, exc)
        try:
            result = gateway.query(payment_id)
        except GatewayError as exc2:
            log.warning("query failed for %s: %s", payment_id, exc2)
            return "pending"
    return _apply_result(order, result)


def reconcile_pending(gateways: dict[str, Gateway]) -> int:
    """Re-check pending orders (covers closed browsers).

    The gateway, not the clock, decides whether money was taken: only orders the provider never
    saw (no gateway reference) are expired on age alone. An order the provider still reports as
    pending is dropped after 24 hours so it cannot be queried forever.
    """
    with transaction() as cur:
        cur.execute(
            "UPDATE orders SET status = 'failed' WHERE status = 'pending' "
            "AND gateway_payment_id IS NULL AND created_at < now() - interval '60 minutes'"
        )
        cur.execute(
            "SELECT id, method, gateway_payment_id, merchant_invoice_no, amount_bdt, "
            "created_at < now() - interval '24 hours' AS stale FROM orders "
            "WHERE status = 'pending' AND gateway_payment_id IS NOT NULL "
            "AND created_at < now() - interval '2 minutes' ORDER BY created_at LIMIT 50"
        )
        rows = cur.fetchall()
    checked = 0
    for row in rows:
        gateway = gateways.get(row["method"])
        if gateway is None:
            continue
        try:
            result = gateway.query(row["gateway_payment_id"])
        except GatewayError as exc:
            log.warning("reconcile query failed for order %s: %s", row["id"], exc)
            continue
        outcome = _apply_result(row, result)
        if outcome == "pending" and row["stale"]:
            log.warning("order %s still pending after 24 hours: closing it", row["id"])
            set_order_status(row["id"], "failed")
        checked += 1
    return checked


# ------------------------------------------------------- firewall sync / expiry ----

def _sync_mac(firewall: Firewall, mac: str) -> None:
    """Make the firewall match the database for one MAC. The advisory lock serialises API and worker."""
    with transaction() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (mac,))
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM access WHERE device_mac = %s AND expires_at > now()) AS active",
            (mac,),
        )
        active = bool(cur.fetchone()["active"])
    if active:
        firewall.grant(mac)
    else:
        firewall.revoke(mac)


def drain_firewall_queue(firewall: Firewall, limit: int = 200) -> int:
    """Apply queued changes. An entry leaves the queue only after its script succeeds."""
    with transaction() as cur:
        cur.execute("SELECT mac, queued_at FROM firewall_queue ORDER BY queued_at LIMIT %s", (limit,))
        items = cur.fetchall()
    applied = 0
    for item in items:
        try:
            _sync_mac(firewall, item["mac"])
        except Exception:  # keep it queued; the next worker tick retries it
            log.exception("firewall sync failed for %s", item["mac"])
            continue
        with transaction() as cur:
            cur.execute(
                "DELETE FROM firewall_queue WHERE mac = %s AND queued_at = %s",
                (item["mac"], item["queued_at"]),
            )
        applied += 1
    return applied


def expire_access() -> list[str]:
    """Unbind devices whose paid time has run out and queue their firewall rules for removal.

    Read the MACs first, under a row lock. UPDATE ... RETURNING would return the new value (NULL),
    so the old MAC must be selected before it is cleared.
    """
    with transaction() as cur:
        cur.execute(
            "SELECT user_id, device_mac FROM access "
            "WHERE device_mac IS NOT NULL AND expires_at <= now() FOR UPDATE"
        )
        rows = cur.fetchall()
        if not rows:
            return []
        cur.execute(
            "UPDATE access SET device_mac = NULL, updated_at = now() WHERE user_id = ANY(%s)",
            ([r["user_id"] for r in rows],),
        )
        macs = [str(r["device_mac"]) for r in rows]
        for mac in macs:
            _enqueue(cur, mac)
    return macs


def requeue_all_bound() -> int:
    """After a firewall rebuild (boot), every bound device must be granted again."""
    with transaction() as cur:
        cur.execute(
            "INSERT INTO firewall_queue (mac) SELECT device_mac FROM access WHERE device_mac IS NOT NULL "
            "ON CONFLICT (mac) DO UPDATE SET queued_at = now()"
        )
        return int(cur.rowcount)
