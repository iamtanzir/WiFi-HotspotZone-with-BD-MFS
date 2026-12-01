"""PostgreSQL connection pool plus a transaction helper (commit on success, rollback on error)."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

_pool: ThreadedConnectionPool | None = None


def init_pool(dsn: str, minconn: int = 1, maxconn: int = 20) -> None:
    global _pool
    if _pool is None:
        _pool = ThreadedConnectionPool(minconn, maxconn, dsn, connect_timeout=5)


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.closeall()
        _pool = None


@contextmanager
def transaction() -> Iterator[RealDictCursor]:
    if _pool is None:
        raise RuntimeError("database pool is not initialised")
    conn = _pool.getconn()
    broken = False
    try:
        with conn:  # psycopg2: commit on clean exit, rollback on exception
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                yield cur
    except psycopg2.OperationalError:
        broken = True
        raise
    finally:
        _pool.putconn(conn, close=broken or conn.closed != 0)
