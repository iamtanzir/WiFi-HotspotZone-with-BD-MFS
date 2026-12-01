"""Test doubles shared by the test modules."""
from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

from app.payments.base import CreatedPayment, GatewayError, PaymentResult

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "sql" / "schema.sql"
TEST_DSN = os.environ.get("TEST_DATABASE_URL", "")
MAC = "aa:bb:cc:dd:ee:01"
MAC2 = "aa:bb:cc:dd:ee:02"


class RecordingFirewall:
    """Stands in for ScriptFirewall and records every grant/revoke."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail = False

    def grant(self, mac: str) -> None:
        self._record("grant", mac)

    def revoke(self, mac: str) -> None:
        self._record("revoke", mac)

    def _record(self, action: str, mac: str) -> None:
        if self.fail:
            raise RuntimeError("simulated firewall failure")
        self.calls.append((action, mac))


class FakeBkash:
    """Stands in for BkashGateway. Tests decide what the provider reports."""

    name = "bkash"

    def __init__(self) -> None:
        self.payments: dict[str, tuple[str, Decimal]] = {}
        self.exec_result: PaymentResult | None = None
        self.query_result: PaymentResult | None = None
        self.fail_execute = False
        self.fail_query = False

    def create(self, *, invoice: str, amount: Decimal, callback_url: str, payer: str) -> CreatedPayment:
        payment_id = f"PAY{len(self.payments) + 1:04d}"
        self.payments[payment_id] = (invoice, amount)
        return CreatedPayment(payment_id=payment_id, redirect_url=f"https://sandbox.example/pay/{payment_id}")

    def completed(self, payment_id: str, *, amount: Decimal | None = None) -> PaymentResult:
        invoice, real_amount = self.payments[payment_id]
        return PaymentResult(
            payment_id=payment_id,
            status="Completed",
            trx_id=f"TRX-{payment_id}",
            amount=real_amount if amount is None else amount,
            invoice=invoice,
        )

    def failed(self, payment_id: str) -> PaymentResult:
        return PaymentResult(payment_id=payment_id, status="Cancelled", trx_id=None,
                             amount=None, invoice=None)

    def in_progress(self, payment_id: str) -> PaymentResult:
        return PaymentResult(payment_id=payment_id, status="Initiated", trx_id=None,
                             amount=None, invoice=None)

    def execute(self, payment_id: str) -> PaymentResult:
        if self.fail_execute:
            raise GatewayError("simulated execute outage")
        return self.exec_result or self.completed(payment_id)

    def query(self, payment_id: str) -> PaymentResult:
        if self.fail_query:
            raise GatewayError("simulated query outage")
        return self.query_result or self.completed(payment_id)
