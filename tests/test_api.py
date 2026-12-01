"""End-to-end API tests against PostgreSQL. Skipped unless TEST_DATABASE_URL is set."""
from __future__ import annotations

import threading
import time
from datetime import datetime
from decimal import Decimal

import pytest

from app import db, services, worker
from app.payments.base import GatewayError
from app.rate_limit import RateLimiter
from tests.helpers import MAC, TEST_DSN

pytestmark = pytest.mark.skipif(not TEST_DSN, reason="set TEST_DATABASE_URL to run database tests")


def register(client, phone="01712345678", password="correct-horse"):
    resp = client.post("/api/auth/register", json={"phone": phone, "password": password})
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def package_id(client, name="1 Hour"):
    packages = client.get("/api/packages").json()["packages"]
    return next(p["id"] for p in packages if p["name"] == name)


def order_package(env, headers, name="1 Hour"):
    resp = env.client.post("/api/orders", json={"package_id": package_id(env.client, name), "method": "bkash"},
                           headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def latest_payment_id(env):
    return list(env.bkash.payments)[-1]


def pay(env, status="success"):
    return env.client.get("/payments/bkash/callback",
                          params={"paymentID": latest_payment_id(env), "status": status})


def buy_and_pay(env, headers, name="1 Hour"):
    order_package(env, headers, name)
    return pay(env)


def test_register_login_and_me(env):
    headers = register(env.client)
    me = env.client.get("/api/me", headers=headers).json()
    assert me["phone"] == "01712345678" and me["access"]["active"] is False
    login = env.client.post("/api/auth/login", json={"phone": "+8801712345678", "password": "correct-horse"})
    assert login.status_code == 200


def test_duplicate_registration_and_wrong_password(env):
    register(env.client)
    assert env.client.post("/api/auth/register",
                           json={"phone": "01712345678", "password": "another-pass"}).status_code == 409
    assert env.client.post("/api/auth/login",
                           json={"phone": "01712345678", "password": "nope-nope"}).status_code == 401


def test_protected_routes_require_a_valid_session(env):
    assert env.client.get("/api/me").status_code == 401
    assert env.client.get("/api/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_logout_ends_the_session(env):
    headers = register(env.client)
    assert env.client.post("/api/auth/logout", headers=headers).status_code == 204
    assert env.client.get("/api/me", headers=headers).status_code == 401


def test_purchase_activates_device_and_callback_is_idempotent(env):
    headers = register(env.client)
    order = order_package(env, headers)
    assert order["redirect_url"].startswith("https://")
    cb = pay(env)
    assert cb.status_code == 200 and "Payment successful" in cb.text
    access = env.client.get("/api/me", headers=headers).json()["access"]
    assert access["active"] and access["device_connected"]
    assert ("grant", MAC) in env.firewall.calls
    again = pay(env)
    assert "Payment successful" in again.text
    assert env.client.get("/api/me", headers=headers).json()["access"]["expires_at"] == access["expires_at"]


def test_amount_mismatch_never_grants_access_and_is_parked_for_review(env):
    headers = register(env.client)
    order = order_package(env, headers)
    pid = latest_payment_id(env)
    env.bkash.exec_result = env.bkash.completed(pid, amount=Decimal("1"))  # provider says 1 BDT, order is 10
    cb = pay(env)
    assert "needs review" in cb.text
    assert env.client.get("/api/me", headers=headers).json()["access"]["active"] is False
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "needs_review"


def test_cancelled_payment_and_unknown_reference(env):
    headers = register(env.client)
    order = order_package(env, headers)
    env.bkash.query_result = env.bkash.failed(latest_payment_id(env))
    assert "Payment not completed" in pay(env, status="cancel").text
    assert not env.firewall.calls
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "failed"
    assert "Payment not found" in env.client.get(
        "/payments/bkash/callback", params={"paymentID": "NOPE", "status": "success"}).text


def test_callback_without_a_status_asks_the_provider_instead_of_failing(env):
    headers = register(env.client)
    order = order_package(env, headers)
    cb = env.client.get("/payments/bkash/callback",
                        params={"paymentID": latest_payment_id(env)})
    assert "Payment successful" in cb.text
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "paid"


def test_cancel_hint_cannot_discard_a_payment_the_provider_confirmed(env):
    headers = register(env.client)
    order = order_package(env, headers)
    # The browser says cancel but the provider (asked directly) says the money was taken.
    cb = pay(env, status="cancel")
    assert "Payment successful" in cb.text
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "paid"
    assert env.client.get("/api/me", headers=headers).json()["access"]["active"] is True


def test_unreachable_provider_leaves_the_order_pending(env):
    headers = register(env.client)
    order = order_package(env, headers)
    env.bkash.fail_execute = True
    env.bkash.fail_query = True
    cb = pay(env, status="cancel")
    assert "Payment is being confirmed" in cb.text
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "pending"


def test_connect_needs_a_package_and_disconnect_revokes(env):
    headers = register(env.client)
    assert env.client.post("/api/connect", headers=headers).status_code == 402
    buy_and_pay(env, headers)
    env.firewall.calls.clear()
    assert env.client.post("/api/disconnect", headers=headers).status_code == 204
    assert ("revoke", MAC) in env.firewall.calls
    access = env.client.get("/api/me", headers=headers).json()["access"]
    assert access["active"] and not access["device_connected"]
    assert env.client.post("/api/connect", headers=headers).status_code == 200
    assert ("grant", MAC) in env.firewall.calls


def test_device_moves_to_the_account_that_bought_last(env):
    first = register(env.client, "01711111111")
    buy_and_pay(env, first)
    second = register(env.client, "01722222222")
    buy_and_pay(env, second)
    assert env.client.get("/api/me", headers=first).json()["access"]["device_connected"] is False
    assert env.client.get("/api/me", headers=second).json()["access"]["device_connected"] is True
    assert env.firewall.calls[-1] == ("grant", MAC)


def test_renewal_stacks_remaining_time(env):
    headers = register(env.client)
    buy_and_pay(env, headers)
    first = datetime.fromisoformat(env.client.get("/api/me", headers=headers).json()["access"]["expires_at"])
    buy_and_pay(env, headers)
    second = datetime.fromisoformat(env.client.get("/api/me", headers=headers).json()["access"]["expires_at"])
    assert (second - first).total_seconds() >= 59 * 60


def test_worker_revokes_expired_devices(env):
    headers = register(env.client)
    buy_and_pay(env, headers)
    with db.transaction() as cur:
        cur.execute("UPDATE access SET expires_at = now() - interval '1 minute'")
    env.firewall.calls.clear()
    assert worker.tick({}, env.firewall)["expired"] == 1
    assert ("revoke", MAC) in env.firewall.calls
    assert env.client.get("/api/me", headers=headers).json()["access"]["active"] is False


def test_worker_recovers_a_payment_whose_browser_never_came_back(env):
    headers = register(env.client)
    order = order_package(env, headers)
    env.bkash.query_result = env.bkash.completed(latest_payment_id(env))
    with db.transaction() as cur:
        cur.execute("UPDATE orders SET created_at = now() - interval '5 minutes'")
    assert worker.tick({"bkash": env.bkash}, env.firewall)["reconciled"] == 1
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "paid"
    assert ("grant", MAC) in env.firewall.calls


def test_worker_honours_a_paid_order_even_when_it_is_older_than_an_hour(env):
    headers = register(env.client)
    order = order_package(env, headers)
    env.bkash.query_result = env.bkash.completed(latest_payment_id(env))
    with db.transaction() as cur:
        cur.execute("UPDATE orders SET created_at = now() - interval '90 minutes'")
    assert worker.tick({"bkash": env.bkash}, env.firewall)["reconciled"] == 1
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "paid"
    assert env.client.get("/api/me", headers=headers).json()["access"]["active"] is True


def test_worker_captures_a_payment_whose_success_callback_never_ran(env):
    headers = register(env.client)
    order = order_package(env, headers)
    env.bkash.fail_execute = True  # capture fails; the provider's query still confirms the money
    env.bkash.query_result = env.bkash.completed(latest_payment_id(env))
    with db.transaction() as cur:
        cur.execute("UPDATE orders SET created_at = now() - interval '5 minutes'")
    assert worker.tick({"bkash": env.bkash}, env.firewall)["reconciled"] == 1
    assert env.client.get(f"/api/orders/{order['order_id']}", headers=headers).json()["status"] == "paid"
    assert ("grant", MAC) in env.firewall.calls


def test_firewall_failure_keeps_the_change_queued_until_it_succeeds(env):
    headers = register(env.client)
    env.firewall.fail = True
    buy_and_pay(env, headers)
    with db.transaction() as cur:
        cur.execute("SELECT count(*) AS n FROM firewall_queue")
        assert cur.fetchone()["n"] == 1
    env.firewall.fail = False
    assert worker.tick({}, env.firewall)["firewall_applied"] == 1
    assert ("grant", MAC) in env.firewall.calls


def test_device_lock_stays_held_for_the_whole_external_action(env):
    events: list[str] = []

    def second_holder() -> None:
        with db.advisory_lock(MAC):
            events.append("acquired")

    with db.advisory_lock(MAC):
        thread = threading.Thread(target=second_holder)
        thread.start()
        time.sleep(0.3)
        assert events == []  # still blocked: the lock survives the database transaction
    thread.join(timeout=5)
    assert events == ["acquired"]


def test_firewall_sync_holds_the_device_lock_while_the_helper_runs(env):
    headers = register(env.client)
    buy_and_pay(env, headers)
    probe: dict[str, bool] = {}

    class ProbeFirewall:
        def grant(self, mac: str) -> None:
            # A second session must not be able to take the same device lock mid-grant.
            with db.transaction() as cur:
                cur.execute("SELECT pg_try_advisory_lock(hashtext(%s)) AS free", (mac,))
                free = bool(cur.fetchone()["free"])
                if free:
                    cur.execute("SELECT pg_advisory_unlock(hashtext(%s))", (mac,))
            probe["free"] = free

        def revoke(self, mac: str) -> None:
            raise AssertionError("the device is active; expected a grant")

    services._sync_mac(ProbeFirewall(), MAC)
    assert probe["free"] is False


def test_captive_redirect_and_api_404(env):
    redirect = env.client.get("/generate_204", follow_redirects=False)
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "http://192.168.99.1:8080/"
    assert env.client.get("/api/does-not-exist", follow_redirects=False).status_code == 404
    assert env.client.get("/", follow_redirects=False).status_code == 200
    assert env.client.get("/healthz").json() == {"ok": True}


def test_login_rate_limit(env):
    env.app.state.limit_auth = RateLimiter(limit=2, window_seconds=300)
    for _ in range(2):
        env.client.post("/api/auth/login", json={"phone": "01712345678", "password": "wrong-pass"})
    assert env.client.post("/api/auth/login",
                           json={"phone": "01712345678", "password": "wrong-pass"}).status_code == 429


def test_unknown_package_and_unsupported_method(env):
    headers = register(env.client)
    assert env.client.post("/api/orders", json={"package_id": 999999, "method": "bkash"},
                           headers=headers).status_code == 404
    assert env.client.post("/api/orders", json={"package_id": package_id(env.client), "method": "nagad"},
                           headers=headers).status_code == 422


def test_gateway_outage_returns_502_and_marks_order_failed(env, monkeypatch):
    headers = register(env.client)

    def unavailable(**_kwargs):
        raise GatewayError("provider down")

    monkeypatch.setattr(env.bkash, "create", unavailable)
    resp = env.client.post("/api/orders", json={"package_id": package_id(env.client), "method": "bkash"},
                           headers=headers)
    assert resp.status_code == 502
    with db.transaction() as cur:
        cur.execute("SELECT status FROM orders")
        assert [row["status"] for row in cur.fetchall()] == ["failed"]
