# HotspotZone: Wi-Fi captive portal with bKash payments

A free, open-source paid Wi-Fi hotspot for a Raspberry Pi. Customers connect, register with
their mobile number, buy a time package, pay with **bKash**, and get internet for the paid time.
No cryptocurrency is involved. Software cost is zero (MIT licence).

## How it works

```
  Phone (wlan0 Wi-Fi, 192.168.99.x)
     |  DHCP + DNS (dnsmasq)
     |  HTTP from an unpaid device -> DNAT -> portal :8080      (firewall.sh)
     |  Payment pages (bKash)      -> allowed by the walled garden (ipset)
     |  Paid device                -> forwarded to the internet (grant-mac.sh)
  Raspberry Pi  --eth_wan/USB (any name, auto-detected)--> Internet
```

- **Access point:** hostapd, WPA2-PSK, country BD, client isolation (`ap_isolate`).
- **Captive portal:** FastAPI served by uvicorn on the hotspot address only.
- **Payments:** bKash tokenized checkout. The gateway is asked directly (execute, then query) before
  any access is granted. The browser's callback, including a missing or cancelled status, is never
  trusted on its own and can never fail an order: only the provider's answer moves it. A payment the
  provider confirms but that does not match our invoice or amount is parked as `needs_review` instead
  of being discarded, because the customer has already paid.
- **Access control:** one device (MAC) per account at a time. The MAC is read from the kernel ARP
  table for the request's source IP, so a client cannot claim someone else's device.
- **Expiry:** a worker runs every minute. It unbinds expired devices and removes their firewall
  rules. Firewall changes go through a database outbox, so a crash never loses a change.
- **Reboots:** `firewall.sh` rebuilds the rules and the worker re-grants every paid device.

## Requirements

- Raspberry Pi 3B+/4/5 (or any Debian-based board) with Raspberry Pi OS Bookworm
- A Wi-Fi interface that supports AP mode (`wlan0`; the Pi's built-in Wi-Fi works)
- A WAN connection on Ethernet (a USB Gigabit adapter such as RTL8153 is fine)
- Internet access during installation

## Install (one command)

```bash
git clone https://github.com/iamtanzir/WiFi-HotspotZone-with-BD-MFS.git
cd WiFi-HotspotZone-with-BD-MFS
sudo ./install.sh
# optional: sudo WIFI_SSID=MyHotspot COUNTRY=BD ./install.sh
```

The installer is idempotent: run it again after updates. It keeps existing secrets and
the Wi-Fi password. At the end it prints the SSID, the Wi-Fi password, and the portal address.

## Configuration

Settings live in `/etc/hotspot/hotspot.env` (mode 0640, owned by root). Edit it, then run
`sudo systemctl restart hotspot-api`.

| Setting | Purpose |
|---|---|
| `BKASH_ENABLED` | `true` turns on bKash checkout |
| `BKASH_BASE_URL` | Sandbox or live base URL from bKash |
| `BKASH_USERNAME`, `BKASH_PASSWORD`, `BKASH_APP_KEY`, `BKASH_APP_SECRET` | bKash merchant API credentials |
| `PUBLIC_BASE_URL` | Address bKash redirects the customer back to (default `http://192.168.99.1:8080`) |
| `WAN_IFACE` | `auto` (default) detects the interface with the default route |
| `NAGAD_ENABLED` | Keep `false`. Nagad is not implemented in this build (see below) |

Packages (name, price in BDT, duration in minutes) are rows in the `packages` table:

```bash
sudo -u postgres psql hotspot -c "INSERT INTO packages (name, price_bdt, duration_minutes)
  VALUES ('3 Hours', 25, 180);"
```

## Operations

Payments the provider confirmed but that did not match an order are parked for a human:

```bash
sudo -u postgres psql hotspot -c \
  "SELECT id, user_id, merchant_invoice_no, gateway_payment_id, gateway_trx_id, amount_bdt
     FROM orders WHERE status = 'needs_review';"
```

Check the bKash transaction, then either refund it or grant access with
`INSERT INTO access ... ON CONFLICT (user_id) DO UPDATE ...` and queue the MAC in `firewall_queue`.

```bash
systemctl status hostapd dnsmasq hotspot-firewall hotspot-api hotspot-worker.timer
journalctl -u hotspot-api -f          # portal and payment log
journalctl -u hotspot-worker -f       # expiry and firewall sync log
sudo /opt/hotspot/venv/bin/python -m app.worker boot   # re-grant all paid devices by hand
```

Remove everything: `sudo ./uninstall.sh` (set `PURGE_DB=1` to also drop the database).

## Security model

- Passwords: bcrypt. Session tokens: random 256-bit values, stored only as SHA-256 hashes.
- Login and order endpoints are rate-limited per client IP.
- The web app runs as the unprivileged `hotspot` user. Its only privilege is `sudo` on two
  root-owned scripts, which validate the MAC address and refuse multicast and broadcast values.
- The Pi accepts only DHCP, DNS, ping, and the portal from the Wi-Fi side. SSH and everything
  else on the Pi is closed to clients.
- Paid devices are isolated from each other (`ap_isolate` and a FORWARD drop rule).
- All DNS from clients goes to the Pi, so devices cannot bypass the portal with 8.8.8.8.
- Secrets never appear in the repository. `.gitignore` excludes `hotspot.env`.

## Known limits (read before selling service)

- **Nagad is not implemented.** Nagad's merchant API uses RSA-encrypted, RSA-signed payloads in
  a multi-step flow. This build refuses `NAGAD_ENABLED=true` rather than guess at it.
- **bKash endpoint paths are unverified here.** They follow bKash's public tokenized-checkout
  documentation as recalled. They sit in one table in `app/payments/bkash.py`. Test them in your
  sandbox before enabling live payments.
- **The callback URL must be reachable from the customer's phone.** `PUBLIC_BASE_URL` defaults to a
  private address over plain HTTP; bKash may refuse a private or non-HTTPS callback. Before going
  live, expose the portal on a public HTTPS address (or confirm in the sandbox that bKash accepts
  yours), otherwise the customer pays but the browser never returns and only the worker's
  reconciliation can finish the order.
- **The callback is a GET because that is what the gateway redirects to.** It looks like a normal
  link and has no authentication, so anyone who learns a `paymentID` can hit it. This is safe only
  because it never changes an order by itself: every outcome is re-confirmed with bKash.
- **Walled-garden domains** (`bka.sh`, `bkash.com`) are a best guess. Check the hosts your
  browser contacts on the bKash page and add any missing ones to `config/dnsmasq.conf.tmpl`.
- **Data caps and speed limits are not enforced.** Access is time-based only.
- **Private Wi-Fi addresses:** phones may randomise their MAC address. If a device changes its MAC,
  the customer taps "Connect this device" after reconnecting.
- **Private DNS / DNS-over-HTTPS** on a phone can bypass the DNS redirect. If the payment page
  does not load, turn off "Private DNS" in the phone's Wi-Fi settings.
- **The portal is plain HTTP on the LAN.** The password and bearer token travel over the air, so
  anyone who knows the Wi-Fi password and can sniff traffic could steal a session. Client isolation,
  the short-lived hotspot and the session TTL reduce the window, but there is no TLS in front of the
  portal by default. Put it behind HTTPS if that matters for your deployment.
- **Clock:** a Raspberry Pi has no real-time clock. Keep `systemd-timesyncd` working (it is on by
  default in Raspberry Pi OS) because expiry depends on the time.
- **Scale:** designed for tens of concurrent devices on one Pi. The rate limiter is in-process,
  so run one API worker.

## Development and tests

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest                                    # unit and script tests (no database needed)
TEST_DATABASE_URL=postgresql://user:pass@127.0.0.1:5432/scratch pytest   # full suite
```

Use a throwaway database for `TEST_DATABASE_URL`: the tests truncate its tables.

Verified in this repository: 58 automated tests (validators, bKash client with fake HTTP,
the grant/revoke/firewall scripts with fake iptables, and the full API against PostgreSQL).
The firewall scripts were also run against real iptables and ipset inside a network namespace
(captive redirect, default deny, walled garden, grant, revoke, and Pi lockdown).
Not verified here: live bKash calls, the Wi-Fi radio itself, and dnsmasq/hostapd on real hardware.

## Licence

MIT. See `LICENSE`.
