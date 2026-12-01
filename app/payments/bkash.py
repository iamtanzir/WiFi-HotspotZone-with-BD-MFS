"""bKash tokenized checkout client.

Flow: grant token -> create (returns bkashURL; the customer pays there) -> browser returns to our
callback -> execute (captures the money) -> query if execute is inconclusive.

Security: the callback query string is only a hint. The money is confirmed by asking bKash
server-to-server, and the amount and invoice number must match our order exactly.

UNCERTAIN: the endpoint paths below follow bKash's public tokenized-checkout documentation as
recalled. They are kept in one table so a correction touches one place. Confirm them against your
sandbox documentation before going live.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

import requests

from .base import CreatedPayment, GatewayError, PaymentResult

PATHS = {
    "grant": "/tokenized/checkout/token/grant",
    "create": "/tokenized/checkout/create",
    "execute": "/tokenized/checkout/execute",
    "query": "/tokenized/checkout/payment/status",
}
TIMEOUT_SECONDS = 20


def format_amount(amount: Decimal) -> str:
    """10 -> '10', 10.5 -> '10.5', 10.00 -> '10'."""
    text = f"{amount:.2f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _json(resp: Any) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError as exc:
        raise GatewayError(f"bKash returned non-JSON (HTTP {resp.status_code})") from exc
    if not isinstance(data, dict):
        raise GatewayError("bKash returned an unexpected payload")
    return data


def _result(payment_id: str, data: dict[str, Any]) -> PaymentResult:
    raw_amount = data.get("amount")
    try:
        amount = Decimal(str(raw_amount)) if raw_amount not in (None, "") else None
    except InvalidOperation as exc:
        raise GatewayError("bKash returned an invalid amount") from exc
    trx = data.get("trxID")
    invoice = data.get("merchantInvoiceNumber")
    return PaymentResult(
        payment_id=payment_id,
        status=str(data.get("transactionStatus") or ""),
        trx_id=str(trx) if trx else None,
        amount=amount,
        invoice=str(invoice) if invoice else None,
    )


class BkashGateway:
    name = "bkash"

    def __init__(
        self,
        *,
        base_url: str,
        username: str,
        password: str,
        app_key: str,
        app_secret: str,
        http: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._username = username
        self._password = password
        self._app_key = app_key
        self._app_secret = app_secret
        self._http = http if http is not None else requests.Session()
        self._clock = clock
        self._lock = threading.Lock()
        self._token: str | None = None
        self._token_expires_at = 0.0

    def _grant_token(self, force: bool = False) -> str:
        with self._lock:
            if not force and self._token and self._clock() < self._token_expires_at:
                return self._token
            try:
                resp = self._http.post(
                    self._base + PATHS["grant"],
                    headers={
                        "username": self._username,
                        "password": self._password,
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    json={"app_key": self._app_key, "app_secret": self._app_secret},
                    timeout=TIMEOUT_SECONDS,
                )
            except requests.RequestException as exc:
                raise GatewayError(f"bKash unreachable: {exc.__class__.__name__}") from exc
            data = _json(resp)
            token = data.get("id_token")
            if resp.status_code != 200 or data.get("statusCode") != "0000" or not token:
                detail = data.get("statusMessage", f"HTTP {resp.status_code}")
                raise GatewayError(f"bKash token grant failed: {detail}")
            ttl = int(data.get("expires_in") or 3600)
            self._token = str(token)
            self._token_expires_at = self._clock() + max(60, ttl - 120)  # refresh early
            return self._token

    def _post(self, path: str, body: dict[str, Any], retry: bool = True) -> dict[str, Any]:
        token = self._grant_token()
        headers = {
            "Authorization": token,
            "X-APP-Key": self._app_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            resp = self._http.post(self._base + path, headers=headers, json=body, timeout=TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            raise GatewayError(f"bKash unreachable: {exc.__class__.__name__}") from exc
        if resp.status_code == 401 and retry:  # token expired early: fetch a new one, retry once
            self._grant_token(force=True)
            return self._post(path, body, retry=False)
        data = _json(resp)
        if resp.status_code != 200:
            raise GatewayError(f"bKash HTTP {resp.status_code}: {data.get('statusMessage', '')}")
        return data

    def create(self, *, invoice: str, amount: Decimal, callback_url: str, payer: str) -> CreatedPayment:
        data = self._post(
            PATHS["create"],
            {
                "mode": "0011",
                "payerReference": payer,
                "callbackURL": callback_url,
                "amount": format_amount(amount),
                "currency": "BDT",
                "intent": "sale",
                "merchantInvoiceNumber": invoice,
            },
        )
        if data.get("statusCode") != "0000" or not data.get("paymentID") or not data.get("bkashURL"):
            raise GatewayError(f"bKash create failed: {data.get('statusMessage', 'unknown error')}")
        return CreatedPayment(payment_id=str(data["paymentID"]), redirect_url=str(data["bkashURL"]))

    def execute(self, payment_id: str) -> PaymentResult:
        data = self._post(PATHS["execute"], {"paymentID": payment_id})
        if data.get("statusCode") != "0000":
            raise GatewayError(f"bKash execute failed: {data.get('statusMessage', 'unknown error')}")
        return _result(payment_id, data)

    def query(self, payment_id: str) -> PaymentResult:
        data = self._post(PATHS["query"], {"paymentID": payment_id})
        if data.get("statusCode") != "0000":
            raise GatewayError(f"bKash query failed: {data.get('statusMessage', 'unknown error')}")
        return _result(payment_id, data)
