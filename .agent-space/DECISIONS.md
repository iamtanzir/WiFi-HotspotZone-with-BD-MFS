# DECISIONS

Append-only: never rewrite an entry; add a new one that supersedes the old one.

## 2026-12-15 - Payment outcomes are confirmed by the provider, not the browser

- **Decision:** every callback outcome (including a missing or `cancel` status) is re-confirmed
  with bKash before an order changes; a confirmed payment whose invoice or amount does not match
  becomes `needs_review`, never `failed`.
- **Why:** a customer who paid must never lose access with no refund path; the callback is an
  unauthenticated GET that can be prefetched or dropped.
- **Rejected:** trusting the `status` hint (the original code); marking mismatches failed.

## 2026-12-15 - Session-level advisory lock around the firewall scripts

- **Decision:** `_sync_mac` holds `db.advisory_lock(mac)` while `grant-mac.sh` / `revoke-mac.sh`
  runs.
- **Why:** a transaction-level lock is released at commit, before the script runs, so an expiry
  could be undone by a stale grant.
- **Rejected:** relying on the outbox alone; it orders work but does not serialise it.

## 2026-12-21 - One global access-rows lock

- **Decision:** bind, unbind, renew and expire take
  `pg_advisory_xact_lock('hotspot:access-rows')`.
- **Why:** per-MAC locks cannot prevent the swap deadlock where two accounts exchange devices; at
  tens of devices the contention of one short lock is negligible.
- **Rejected:** per-row lock ordering (a swap still deadlocks).

## 2026-12-21 - CI on Ubuntu with a PostgreSQL service

- **Decision:** GitHub Actions runs pytest against `postgres:16`, plus `bash -n`,
  `shellcheck --severity=error` and `compileall`.
- **Why:** the shell tests need Linux (`flock`) and the API suite needs PostgreSQL; a local
  Windows run skips 11 tests.
- **Rejected:** Windows runners (no `flock`); shellcheck at every severity (noise with no verified
  baseline).

## 2026-12-21 - No binary artifact registry; the release unit is the git tag

- **Decision:** `ARTIFACTS.md` registers per-file hashes of the shipped entry points and states
  that `vX.Y.Z` tags are the release.
- **Why:** the product ships source and installs from the tree; there is no firmware or APK to name
  or attach.
- **Rejected:** inventing a versioned bundle that nothing consumes.
