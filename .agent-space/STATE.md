# STATE

- **Objective:** Keep HotspotZone (paid Wi-Fi captive portal with bKash) shippable behind a green CI gate with a durable project record.
- **Phase:** verifying
- **Last checkpoint:** 2026-12-21
- **Version:** 1.0.0

## Done (verified)

- Portal UI polish (PR #3, merged `3066a2a`): every element ID, handler and API call preserved; detector clean; rendered at 320/390/desktop.
- Payment hardening (PR #2, merged `782522a`): provider-confirmed outcomes, `needs_review`, session lock held across firewall actions.
- Initial portal (PR #1, merged `6ea85a9`).
- Local suite 2026-12-21: `47 passed, 11 skipped` on Windows (no `flock`) - `evidence/pytest-2026-12-21.txt`.
- Impeccable detector: `[]` - `evidence/impeccable-detect-2026-12-21.json`.
- `bash -n` on the installer and all scripts: ok.
- CI workflow added (`.github/workflows/ci.yml`): Ubuntu + `postgres:16`, `bash -n`, `shellcheck --severity=error`, `compileall`, pytest.
- CI green: run `50746159809` (commit `634b9f6`) and run `50746460848` (commit `07e1c88`, actions/checkout@v7) - https://github.com/iamtanzir/WiFi-HotspotZone-with-BD-MFS/actions

## Next move

1. Merge PR #4 (`chore/agent-harness`).
2. Tag `v1.0.0` if a release is wanted; see `ARTIFACTS.md` for the release rule.

## Blockers / not testable here

- Live bKash calls, the Wi-Fi radio and dnsmasq/hostapd on real hardware - how to verify: run on a Raspberry Pi (README "Known limits").
