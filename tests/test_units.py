"""Pure logic: validation, password and token helpers, rate limiting, ARP parsing, bKash client."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest
import requests

from app import security
from app.config import Settings
from app.network import mac_for_ip
from app.payments import build_gateways
from app.payments.base import GatewayError
from app.payments.bkash import BkashGateway, format_amount
from app.rate_limit import RateLimiter
from app.validators import normalize_mac, normalize_phone, validate_password


@pytest.mark.parametrize("raw, expected", [
    ("01712345678", "01712345678"),
    ("+8801712345678", "01712345678"),
    ("8801712345678", "01712345678"),
    ("017 1234-5678", "01712345678"),
    ("০১৭১২৩৪৫৬৭৮", "01712345678"),
])
def test_phone_accepts_bangladeshi_formats(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw", ["0271234567", "01212345678", "1712345678", "017123456789", "abc"])
def test_phone_rejects_invalid_numbers(raw):
    with pytest.raises(ValueError):
        normalize_phone(raw)


def test_mac_is_normalised_and_non_unicast_rejected():
    assert normalize_mac("AA-BB-CC-DD-EE-0F") == "aa:bb:cc:dd:ee:0f"
    for bad in ["aa:bb:cc:dd:ee", "zz:bb:cc:dd:ee:ff", "00:00:00:00:00:00", "01:00:5e:00:00:01"]:
        with pytest.raises(ValueError):
            normalize_mac(bad)


def test_password_length_rules():
    assert validate_password("12345678") == "12345678"
    with pytest.raises(ValueError):
        validate_password("short")
    with pytest.raises(ValueError):
        validate_password("é" * 40)  # 40 characters but 80 bytes in UTF-8


def test_password_hash_roundtrip_and_garbage_hash():
    hashed = security.hash_password("correct horse")
    assert security.verify_password("correct horse", hashed)
    assert not security.verify_password("wrong", hashed)
    assert not security.verify_password("x", "not-a-bcrypt-hash")


def test_token_hash_is_deterministic_and_not_the_token():
    token = security.new_token()
    assert security.hash_token(token) == security.hash_token(token)
    assert security.hash_token(token) != token


def test_rate_limiter_sliding_window():
    now = [0.0]
    limiter = RateLimiter(limit=2, window_seconds=10, clock=lambda: now[0])
    assert limiter.allow("ip") and limiter.allow("ip")
    assert not limiter.allow("ip")
    now[0] = 11.0
    assert limiter.allow("ip")


def test_arp_lookup_uses_only_complete_entries_on_the_right_interface(tmp_path):
    arp = tmp_path / "arp"
    arp.write_text(
        "IP address       HW type     Flags       HW address            Mask     Device\n"
        "192.168.99.50    0x1         0x2         AA:BB:CC:DD:EE:01     *        wlan0\n"
        "192.168.99.51    0x1         0x0         00:00:00:00:00:00     *        wlan0\n"
        "192.168.99.52    0x1         0x2         AA:BB:CC:DD:EE:02     *        eth_wan\n"
    )
    assert mac_for_ip("192.168.99.50", "wlan0", str(arp)) == "aa:bb:cc:dd:ee:01"
    assert mac_for_ip("192.168.99.51", "wlan0", str(arp)) is None
    assert mac_for_ip("192.168.99.52", "wlan0", str(arp)) is None
    assert mac_for_ip("10.0.0.9", "wlan0", str(arp)) is None
    assert mac_for_ip("192.168.99.50", "wlan0", str(tmp_path / "missing")) is None


def test_settings_defaults_and_public_url():
    cfg = Settings.from_env({"DATABASE_URL": "postgresql://x", "PORTAL_IP": "10.0.0.1", "PORTAL_PORT": "9000"})
    assert cfg.public_base_url == "http://10.0.0.1:9000"
    assert cfg.bkash_enabled is False and cfg.nagad_enabled is False
    with pytest.raises(RuntimeError):
        Settings.from_env({})


def test_build_gateways_refuses_unfinished_providers():
    base = Settings.from_env({"DATABASE_URL": "postgresql://x"})
    assert build_gateways(base) == {}
    with pytest.raises(RuntimeError):
        build_gateways(replace(base, nagad_enabled=True))
    with pytest.raises(RuntimeError):
        build_gateways(replace(base, bkash_enabled=True))


def test_amount_formatting():
    assert format_amount(Decimal("10.00")) == "10"
    assert format_amount(Decimal("10.5")) == "10.5"
    assert format_amount(Decimal("250")) == "250"


class FakeResp:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeHttp:
    """Returns queued responses in order; records every call."""

    def __init__(self, queue):
        self.queue = list(queue)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append((url, headers or {}, json or {}))
        item = self.queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


GRANT_OK = FakeResp(200, {"statusCode": "0000", "id_token": "TOK1", "expires_in": 3600})


def make_gateway(http, clock=lambda: 0.0):
    return BkashGateway(base_url="https://sb.example/v1", username="u", password="p",
                        app_key="k", app_secret="s", http=http, clock=clock)


def test_create_caches_token_and_sends_expected_body():
    http = FakeHttp([
        GRANT_OK,
        FakeResp(200, {"statusCode": "0000", "paymentID": "PAY1", "bkashURL": "https://pay.example/PAY1"}),
        FakeResp(200, {"statusCode": "0000", "paymentID": "PAY2", "bkashURL": "https://pay.example/PAY2"}),
    ])
    gw = make_gateway(http)
    first = gw.create(invoice="HZ1", amount=Decimal("10"), callback_url="http://portal/cb", payer="01712345678")
    gw.create(invoice="HZ2", amount=Decimal("50"), callback_url="http://portal/cb", payer="01712345678")
    assert first.redirect_url == "https://pay.example/PAY1"
    assert sum(1 for url, _, _ in http.calls if url.endswith("/token/grant")) == 1
    create_url, create_headers, create_body = http.calls[1]
    assert create_url.endswith("/tokenized/checkout/create")
    assert create_headers["Authorization"] == "TOK1"
    assert create_body["amount"] == "10" and create_body["merchantInvoiceNumber"] == "HZ1"
    assert create_body["currency"] == "BDT" and create_body["intent"] == "sale"


def test_expired_token_is_refreshed_once_on_401():
    http = FakeHttp([
        GRANT_OK,
        FakeResp(401, {"statusMessage": "expired"}),
        FakeResp(200, {"statusCode": "0000", "id_token": "TOK2", "expires_in": 3600}),
        FakeResp(200, {"statusCode": "0000", "paymentID": "PAY1", "bkashURL": "https://pay.example/PAY1"}),
    ])
    created = make_gateway(http).create(invoice="HZ1", amount=Decimal("10"), callback_url="http://p/cb", payer="0")
    assert created.payment_id == "PAY1"
    assert http.calls[-1][1]["Authorization"] == "TOK2"


def test_create_error_and_network_failure_become_gateway_errors():
    http = FakeHttp([GRANT_OK, FakeResp(200, {"statusCode": "2001", "statusMessage": "bad request"})])
    with pytest.raises(GatewayError):
        make_gateway(http).create(invoice="HZ1", amount=Decimal("10"), callback_url="http://p/cb", payer="0")
    with pytest.raises(GatewayError):
        make_gateway(FakeHttp([requests.ConnectionError("boom")])).query("PAY1")
    with pytest.raises(GatewayError):
        make_gateway(FakeHttp([FakeResp(200, ValueError("not json"))])).execute("PAY1")


def test_bad_amount_in_gateway_reply_is_rejected():
    http = FakeHttp([GRANT_OK, FakeResp(200, {"statusCode": "0000", "transactionStatus": "Completed",
                                              "amount": "ten taka"})])
    with pytest.raises(GatewayError):
        make_gateway(http).execute("PAY1")
