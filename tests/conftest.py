"""Shared fixtures. Database tests run only when TEST_DATABASE_URL points at a throwaway database."""
from __future__ import annotations

import os
from types import SimpleNamespace

import psycopg2
import pytest

# app.main reads DATABASE_URL when imported; give it a harmless default for unit tests.
os.environ.setdefault("DATABASE_URL", "postgresql://unused@127.0.0.1:1/unused")

from app import db  # noqa: E402
from app.config import Settings  # noqa: E402
from tests.helpers import SCHEMA, TEST_DSN, FakeBkash, MAC, RecordingFirewall  # noqa: E402


@pytest.fixture(scope="session")
def database():
    if not TEST_DSN:
        pytest.skip("set TEST_DATABASE_URL to run database tests")
    conn = psycopg2.connect(TEST_DSN)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(SCHEMA.read_text(encoding="utf-8"))
    conn.close()
    db.init_pool(TEST_DSN, minconn=1, maxconn=5)
    yield
    db.close_pool()


@pytest.fixture()
def env(database):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with db.transaction() as cur:
        cur.execute("TRUNCATE users, sessions, orders, access, firewall_queue RESTART IDENTITY CASCADE")
    settings = Settings.from_env({"DATABASE_URL": TEST_DSN})
    current = {"mac": MAC}
    bkash = FakeBkash()
    firewall = RecordingFirewall()
    app = create_app(
        settings,
        gateways={"bkash": bkash},
        firewall=firewall,
        resolve_mac=lambda request: current["mac"],
        connect_db=False,
    )
    with TestClient(app) as client:
        yield SimpleNamespace(client=client, app=app, bkash=bkash, firewall=firewall,
                              current=current, settings=settings)
