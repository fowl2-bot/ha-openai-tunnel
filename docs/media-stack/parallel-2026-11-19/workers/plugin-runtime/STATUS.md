# Media Stack 2.6 — current worker status
Updated: 2026-11-20 00:31 AEDT
Branch: work/media-plugin-runtime · Git push: dawnha (local bare repo)

**State:** Source and host-regression integration ready for coordinator review; **not** a built/released HAOS runtime.

- Reconciled coordinator outbox at dawnha/work/media-integration-2026-11-19@0053a7f and reviewed latest 2.1/2.3 branches. Existing JE 12.16 source-attested ZIP remains pinned to its **previously verified** DLL/patch SHA256; the newer 2.1 resource-removal patch is staged separately under experience/candidates and **not activated** without a new verified DLL.
- Imported 2.1's Reco+ 1.0.42.0 exact-source server-only patch, deterministic two-DLL ZIP packaging, offline ABI/runtime tests and native-history fixtures. Added mandatory SHA256 pin of its reviewed JS-removal patch. No Reco+ DLLs or reviewed ZIP exist on DawnHA; **Reco+ is deliberately not in the Nix plugin allowlist**.
- Imported 2.3's opted-in OpenSubtitles/TheIntroDB/collection onboarding. The SSO image now pre-validates private Supervisor options before applying plugins and invokes library-scoped onboarding after admin/API readiness. Added optional Supervisor schema fields and password masking; existing source/package SHA256, backend-only JE/Seerr key handling and plugin rollback remain unchanged.
- Startup smoke exercises opt-in intro enabling on restart (TheIntroDB library allowlist, no on-demand fetch/anonymous reporting), plus pinned JE/Seerr and Quick Connect. These Docker scenarios are **written but not executed** on DawnHA.
- Run: `bash media_stack/local-plugin-ci.sh` → **91 Media Stack + 46 experience + 31 subtitle tests PASS**, bash syntax, JSON/provenance and diff checks. This is mock/source evidence only, not Jellyfin/Nix/.NET/WebKit acceptance.
- Boundary: No GitHub Actions, Docker, Nix, .NET SDK or live HAOS/TV/device access; no release or staging merge. Coordinator alone merges after local review and later genuine runtime acceptance.

**Next required gate:** independently compile and source-attest Reco+ DLL+engine and JE v2, pin immutable ZIP digests, then run actual Nix/Docker first-start/restart and non-admin per-user Seerr/intro acceptance before enabling either new artifact.
