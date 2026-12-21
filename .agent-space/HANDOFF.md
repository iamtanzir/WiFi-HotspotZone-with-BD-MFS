# HANDOFF

- **Date:** 2026-12-21
- **Commit:** `chore/agent-harness` (CI run id recorded after the first green run)

## Done

- Added `.agent-space/` (STATE, ARTIFACTS, DECISIONS, HANDOFF, evidence) from repo truth.
- Added `.github/workflows/ci.yml`: tests on Ubuntu with a `postgres:16` service, `bash -n`,
  `shellcheck --severity=error`, `compileall`.
- Saved local evidence: pytest output and the Impeccable detector result.

## Verified

- `pytest` (PostgreSQL 19 local): `47 passed, 11 skipped` - `evidence/pytest-2026-12-21.txt`.
- `impeccable detect --json --changed`: `[]` - `evidence/impeccable-detect-2026-12-21.json`.
- `bash -n install.sh uninstall.sh scripts/*.sh`: ok (Git Bash).

## Not verified

- The GitHub Actions run itself - verify: watch the run on the PR and paste the run id.
- The 11 shell tests on Linux - the CI job runs them; not runnable on this Windows host.
- Live bKash, Wi-Fi hardware, dnsmasq/hostapd - verify on a Raspberry Pi.

## Next move

1. Watch CI on the PR until green; update `STATE.md` and this file with the run id.
2. Merge, then tag `v1.0.0` if a release is wanted.
