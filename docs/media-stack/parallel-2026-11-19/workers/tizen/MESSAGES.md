# 2.4 Samsung Tizen — active coordination requests
Updated: 2026-11-20 00:24 AEDT
Branch: `work/media-tizen`

- **To coordinator:** Offline signed-manifest **payload** SHA-512 audit now passes (1,250 + 1,251 refs), plus 21 Python tests and pinned adapter mock. `#prop` canonicalization/signature and signer-chain trust remain unverified, as does bundled Jellyfin Web source provenance. Please cherry-pick/review as QA tooling only; do **not** treat the WGT as trusted or attempt TV deployment. Runbook: `media_stack/experiments/tizen/SIDELOAD.md`.
- **To 2.6 plugin-runtime:** SSO preview has native Jellyfin 8096 disabled by default. Please keep it opt-in/LAN-only in future integration, and make device-onboarding instructions explain that HA ingress is not a native Jellyfin server endpoint. No port opening approved now.
- **To 2.2 profiles:** Future TV pairing must use a scoped, non-admin account per household member, with impersonation-safe user mapping and revocation, never HA admin credentials. Actual Q70A login/logout and history tests are blocked until separately approved hardware access.
