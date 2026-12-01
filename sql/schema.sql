-- HotspotZone schema. Idempotent: install.sh applies it as the hotspot_app role.
BEGIN;

CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    phone         TEXT NOT NULL UNIQUE CHECK (phone ~ '^01[3-9][0-9]{8}$'),
    password_hash TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Bearer sessions for the portal. Only SHA-256 hashes of tokens are stored.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);

CREATE TABLE IF NOT EXISTS packages (
    id               BIGSERIAL PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    price_bdt        NUMERIC(10,2) NOT NULL CHECK (price_bdt > 0),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    is_active        BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS orders (
    id                  BIGSERIAL PRIMARY KEY,
    user_id             BIGINT NOT NULL REFERENCES users(id),
    package_id          BIGINT NOT NULL REFERENCES packages(id),
    method              TEXT NOT NULL CHECK (method IN ('bkash')),
    amount_bdt          NUMERIC(10,2) NOT NULL,
    device_mac          TEXT NOT NULL CHECK (device_mac ~ '^([0-9a-f]{2}:){5}[0-9a-f]{2}$'),
    merchant_invoice_no TEXT NOT NULL UNIQUE,
    gateway_payment_id  TEXT UNIQUE,
    gateway_trx_id      TEXT,
    status              TEXT NOT NULL DEFAULT 'pending',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    paid_at             TIMESTAMPTZ
);
-- 'needs_review' is set when the provider confirms money but the amount or invoice does not match:
-- the order must not be silently failed, because the customer already paid.
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_status_check;
ALTER TABLE orders ADD CONSTRAINT orders_status_check
    CHECK (status IN ('pending','paid','failed','cancelled','needs_review'));
CREATE INDEX IF NOT EXISTS orders_pending_idx ON orders (status, created_at)
    WHERE status = 'pending';

-- One row per account: paid-until time and the single device currently allowed online.
CREATE TABLE IF NOT EXISTS access (
    user_id    BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    device_mac TEXT CHECK (device_mac IS NULL OR device_mac ~ '^([0-9a-f]{2}:){5}[0-9a-f]{2}$'),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS access_device_mac_uidx ON access (device_mac)
    WHERE device_mac IS NOT NULL;

-- Outbox: MACs whose firewall state must be re-synced by the worker (survives crashes).
CREATE TABLE IF NOT EXISTS firewall_queue (
    mac       TEXT PRIMARY KEY,
    queued_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO packages (name, price_bdt, duration_minutes) VALUES
    ('1 Hour',   10,   60),
    ('24 Hours', 50,   1440),
    ('7 Days',   250,  10080),
    ('30 Days',  900,  43200)
ON CONFLICT (name) DO NOTHING;

COMMIT;
