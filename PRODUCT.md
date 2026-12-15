# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Customer (primary):** someone on a phone who has just joined the HotspotZone Wi-Fi and wants internet access now. They are on the captive-portal page, usually in a hurry, often on a low-end Android phone in daylight. (inferred from README and the portal code)
- **Operator (secondary):** the person running the Raspberry Pi (shop, cafe, hostel). They install with `install.sh`, set packages and bKash credentials, and watch the logs. (inferred from README, `install.sh` and the systemd units)

## Product Purpose

A free, open-source paid Wi-Fi hotspot: customers connect to the Wi-Fi, register with a mobile number, buy a time package and pay with bKash, and their device gets internet for the paid time. Success means a customer pays and is online within a minute, and no payment or firewall change is ever lost.

## Positioning

Everything runs on the local Raspberry Pi with an open-source stack: no cloud provider and no per-device hardware. Access is tied to the device MAC read from the kernel ARP table, and payments are confirmed server-to-server with bKash, so the browser's word is never trusted.

## Operating Context

- The portal is served over plain HTTP on the LAN at `192.168.99.1:8080`; the bKash pages are reached through a DNS/ipset walled garden.
- The phone is the only interface. The Pi is headless and managed over SSH by the operator.
- The network can be slow or flaky, and the bKash callback may never arrive, so a worker reconciles payments.
- The Pi has no real-time clock after boot; the database clock is authoritative.

## Capabilities and Constraints

- Time-based packages (name, BDT price, duration in minutes) from the `packages` table.
- Accounts: Bangladeshi mobile number plus password (bcrypt), bearer sessions stored hashed.
- One device (MAC) per account at a time; renewals stack the remaining time.
- bKash tokenized checkout only; Nagad is refused at startup.
- No data caps or speed limits: access is time-based.
- One API worker by design (in-memory rate limiter); PostgreSQL is required.
- Firewall changes go through a transactional outbox; the portal user's only privilege is sudo on two root-owned scripts.
- No TLS in front of the portal by default (documented known limit).

## Brand Commitments

- Name: HotspotZone. MIT licensed, free and open source.
- Voice: plain, honest and friendly; no hype.
- The UI is English and prices are shown in BDT with the taka sign (৳).
- Incumbent identity to preserve: a calm green accent (`#0b6e4f`), system sans-serif and flat cards with hairline borders.

## Evidence on Hand

- `README.md` (architecture, security model, known limits), `app/`, `config/`, `scripts/`, `sql/schema.sql` and `tests/` (58 tests).
- Real payment copy in `app/main.py` (`OUTCOME_PAGES`) and the portal markup in `app/static/index.html`.
- No customer photos, testimonials or marketing assets exist; do not invent them.

## Product Principles

1. Never lose a payment or a firewall change: the database outbox and provider confirmation outrank any optimistic UI.
2. The payment provider is the source of truth; the browser is only a hint.
3. Work fully offline on the LAN: no external assets, fonts or CDNs in the portal.
4. Least privilege: the web app can do only what two validated root scripts allow.
5. One clear action per screen: sign in, connect, or buy.

## Accessibility & Inclusion

- Mobile-first: large touch targets, legible in daylight, works on low-end Android browsers.
- Keyboard focus stays visible and messages are announced (`aria-live`).
- Both light and dark system themes are supported.
