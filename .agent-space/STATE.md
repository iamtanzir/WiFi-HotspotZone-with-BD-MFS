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

## Next move

1. Push `chore/agent-harness`, open the PR and watch the CI run until green; record the run id here and in `HANDOFF.md`.
2. Merge the PR after review.

## Blockers / not testable here

- Live bKash calls, the Wi-Fi radio and dnsmasq/hostapd on real hardware - how to verify: run on a Raspberry Pi (README "Known limits").
