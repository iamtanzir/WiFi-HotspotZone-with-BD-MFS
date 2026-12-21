# ARTIFACTS

| Artifact | File | Version | Size (bytes) | SHA256 | Built by | Verified |
|---|---|---|---|---|---|---|
| Captive portal UI | `app/static/index.html` | 1.0.0 | 13276 | `A4F07EFE901DA01D1CA23C7B6F3ED2DA98FA3088DF731E38A45C01119E7A2AD6` | commit `d9ca4d7` (PR #3) | rendered 320/390/desktop; impeccable detect `[]` |
| Portal API + payment pages | `app/main.py` | 1.0.0 | 12822 | `6A7E2EB3920BE93E0C552B0DA72810EFDE133B323D7824B1E663702809BF7727` | commit `d9ca4d7` (PR #3) | pytest API suite (PostgreSQL) |
| Installer | `install.sh` | 1.0.0 | 8094 | `20017C4627BA3E8832D199069EC072D102E8C98900FF4670031F416CCD2FC0B2` | commit `d9ca4d7` | bash syntax; not run on this Windows host |
| Database schema | `sql/schema.sql` | 1.0.0 | 3085 | `C1BBC2531502C46ADC9BA4329922FFDB7C513719DD8B54505AAE0F5F702E3E13` | commit `d9ca4d7` | pytest API suite applies it to PostgreSQL |
| Firewall helper | `scripts/firewall.sh` | 1.0.0 | 3305 | `F510350ED938E14AA09494CFCE7692F2EAB99CA33958DAE9ABF6CDD199E72A33` | commit `d9ca4d7` | test_scripts (fake iptables); CI runs it with flock |

Rules: hash the exact shipped bytes yourself; new bytes = new line; never
overwrite a published version in place.

The release unit is the git tag `vX.Y.Z`: this project ships source, and
`install.sh` deploys `app/`, `scripts/`, `sql/` and `requirements.txt` to
`/opt/hotspot`. Hash the whole release with
`git archive --format=tar vX.Y.Z | sha256sum` when a tag is cut. No binary
artifacts (firmware, APK) exist yet, so there are no versioned download names.
