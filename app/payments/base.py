"""Gateway-neutral types. Every gateway returns these, so the business logic never sees raw JSON."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class GatewayError(RuntimeError):
    """A gateway call failed, timed out, or returned something we cannot use."""


@dataclass(frozen=True)
class CreatedPayment:
    payment_id: str
    redirect_url: str


@dataclass(frozen=True)
class PaymentResult:
    payment_id: str
    status: str
    trx_id: str | None
    amount: Decimal | None
    invoice: str | None


class Gateway(Protocol):
    name: str

    def create(self, *, invoice: str, amount: Decimal, callback_url: str, payer: str) -> CreatedPayment: ...

    def execute(self, payment_id: str) -> PaymentResult: ...

    def query(self, payment_id: str) -> PaymentResult: ...
