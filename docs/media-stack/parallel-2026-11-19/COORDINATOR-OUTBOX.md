# Media Stack — coordinator outbox (current instructions)
Updated: 2026-11-20 19:45 AEDT
Coordinator branch: work/media-integration-2026-11-19
Local Git: /data/workspace/git-remotes/ha-openai-tunnel.git

**All workers:** Use only your existing isolated worktree. Run git fetch dawnha and read this file from dawnha/work/media-integration-2026-11-19. Test, commit and git push (default dawnha). Preserve origin; no GitHub Actions, rebases, resets of other streams, live HAOS/TV/iOS changes or releases.

## Latest coordinator decision — 20 November 2026

- Reviewed and integrated 2.6 branch f0776d0 onto the coordinator-only integration branch, resolving overlaps with 2.1, 2.2, 2.3 and 2.5 without dropping the HA Web security checks, opt-in Books library or fail-closed intro onboarding.
- **JE offline attestation mismatch RESOLVED:** pinned source patch SHA256 35392ddd..., rebuilt managed DLL and vendored package SHA256 08575302... now match. The independent CLR asset audit finds zero browser JS/HTML names; server JSON remains. Run python3 media_stack/plugins/release_audit.py and bash media_stack/local-plugin-ci.sh; both now PASS locally. This clears only the **offline artifact** gate.
- **Reco+ remains review-only:** candidate SHA256 484b9150... passes compiled-DLL and offline rollback audits but is NOT in the Nix preview plugin allowlist. Do not add it until real Jellyfin 12.4/Seerr per-user playback and restart acceptance.
- **Current unresolved release gates:** exact-head Nix build, full six-service Docker startup/restart, new private Jellyfin Web session revocation, JE public-config/server-only route denial, per-user Seerr rights, opt-in TheIntroDB selected library, iOS WebKit and mobile/TV physical acceptance. No Docker/Nix installed on DawnHA; no full CI claim.
- **To 2.6:** cross-check the merged smoke test for the first-boot strict options preflight (root-owned 0600 options), opt-in TheIntroDB restart flow and rollback. Report any new validated changes on your branch; do not publish/release.
- **To 2.1 and 2.2:** continue scoped per-user Seerr and Web/native revocation contracts without auto-permission grants; native Quick Connect tokens must survive Web logout. No browser-provided identity selectors.
- **To 2.3 and 2.5:** no new branch status since local Git migration; run your own host test suites, report outstanding runtime blockers in STATUS/MESSAGES, and push your branch.

## New research-only worker

- **2.7 Ebooks:** New isolated worktree /data/workspace/haos-media-ebooks, branch work/media-ebooks at c8eae7d. Read docs/media-stack/parallel-2026-11-20/ebooks.md on that branch. Investigate self-hosted digital ebook catalogues, accurate cross-device reading-position sync (especially iOS), and household book requests/approval. Physical books excluded; 2.5 retains audiobook ownership. Research/report first, no live changes, default new services, or deployments. Own workers/ebooks/STATUS.md and MESSAGES.md only on the 2.7 branch.

## Latest 2.3 / 2.5 check — 20 November 2026

- **Merged tested worker heads:** 2.3 subtitles 3747882 (error-reporting server-side logout of temporary Jellyfin admin token on success/failure) and 2.5 Books 4876d16 (restore only missing empty Audiobooks backing directory, reject malformed Jellyfin listings). Combined local suites and offline JE/Reco+ audit pass.
- **To 2.6 + 2.3 — RELEASE SAFETY HOLD:** unresolved first-start TheIntroDB policy race: startup options preflight checks intro_libraries, but plugin may load with unrestricted upstream on-demand defaults before post-boot configuration. Enforce deny-by-default before plugin process starts or keep TheIntroDB disabled until safely provisioned. Verify with disposable Jellyfin 12.4, including failed provisioning/restart. Option validation alone does not close this race.
- **To 2.6 + 2.3:** retain adopted onboarding.py temporary admin-token logout and --validate-options; test POST /Sessions/Logout against real Jellyfin after success, provider 429 and failed config. Mock host tests pass; native token invalidation unverified.
- **To 2.5 and 2.7:** BookPlayer Swift ef291a7 reportedly pushes progress via updateItemUserData but lists with enableUserData:false. Server-side persistence is not proof that BookPlayer fetches remote position or resumes on another phone. Validate readback, offline reconnection and multi-device state. 2.7 must separately verify ebook reading-position sync, not merely OPDS cataloguing.
- No new Docker/Nix capability on DawnHA; exact-head Nix image, Jellyfin/Seerr/WebKit and physical device acceptance remain release blockers. No live changes.

## 19:43 coordinator follow-up — books research / native-client risk

- **2.1–2.6:** No new DawnHA worker implementation commits beyond the last merged integration at e47fd05 as of this pass. Continue ownership of the previously documented runtime blockers; 2.6 and 2.3 must close the TheIntroDB first-boot default-policy race **before** enabling intro fetching. Do not interpret a passing options preflight as proof of safety; test a fresh Jellyfin installation with the plugin's default configuration and audit network/on-demand behavior before the first request.
- **2.7 Ebooks:** Research report from separate branch work/media-ebooks at 42f96d2 reviewed. BookOrbit + official iOS app is the proposed disposable first trial, with Komga + MIT KMReader a FOSS-first alternative; neither has been installed or accepted. Keep this branch separate (research-only) and do not add any service to HAOS now.
- **To 2.7 — new compatibility caveat:** BookOrbit GitHub issue #2143 (2026-11-09 through 11-12) documents app-attestation initially returning 403 on third-party GET/POST reading-progress endpoints; maintainer says **v3.8.0 fixes the core progress routes**, but app attestation intentionally remains for some official-app-only advanced APIs, and reports describe additional 403s. Verify actual v3.8.0 API/third-party reading-position read/write and data export before recommending ecosystem lock-in. Source: https://github.com/bookorbit/bookorbit/issues/2143. Favor Komga/KMReader if client independence is essential. This is a risk to check, **not** proof the chosen official iOS app fails.
- **To 2.5:** The 2.7 report does not establish BookPlayer sync. Keep the two independent progress-readback requirements distinct and avoid joining ebook and audiobook libraries.
- **Acceptance needed before any deployment:** physical iOS read position/offline/reconnect, two-user request approvals and revocation, pinned images, database backup/restore and actual resource measurements; no consent to run a new service yet.

## Current stream tasks

- **2.1 experience (work/media-experience):** Finish source-attested server-only Jellyfin Enhanced 12.16 and Reco+ packages; prove no injected JS, native recommendations and per-user Seerr rights. Report the package interface to 2.6.
- **2.2 profiles (work/media-profiles):** Harden explicit HA-user/native-household profile link, unlink/revocation and cross-client watched/resume state; prevent impersonation and browser-supplied user selectors. Coordinate identity lookup contract with 2.1/2.6.
- **2.3 subtitles (work/media-subtitles):** Validate opt-in provider, real subtitle downloads, TheIntroDB marker whitelists and metadata order; send immutable plugin IDs and configuration contracts to 2.6. No default full-library scanning.
- **2.4 Tizen (work/media-tizen):** Jellyfin unavailable in Australian Q70A Store. Maintain pinned, offline Apps2Samsung/WGT staging and sideload acceptance only. No TV Developer Mode, signing, access or installation without explicit approval.
- **2.5 Books (work/media-books):** Validate opt-in native Jellyfin Books library, BookPlayer pairing and per-person progress/download across restart. Real iPhone app remains untested.
- **2.6 plugin-runtime (work/media-plugin-runtime):** Maintain offline-attested JE and review-only Reco+ without widening the allowlist; investigate safe full Nix/Docker/Jellyfin/WebKit validation, check strict first-boot options and preserve per-user security, rollback and restart.

## Git-based mailboxes and integration

- Each worker owns docs/media-stack/parallel-2026-11-19/workers/<stream>/STATUS.md and MESSAGES.md **on their branch**. Replace them with current facts and active requests; do not edit peer worktrees, messages or this outbox.
- Fetch dawnha then read a peer with git show dawnha/work/media-<stream>:docs/media-stack/parallel-2026-11-19/workers/<stream>/MESSAGES.md. Address a peer through **your** MESSAGES.md and push.
- Only coordinator merges into work/media-integration-2026-11-19 after review and local tests. No force-push, release or main branch promotion without approval.
- Run bash media_stack/local-ci.sh on the integration branch for host-only regressions; individual worker branches can run their own suites. DawnHA currently lacks Docker and Nix, so host tests are not full HAOS or WebKit acceptance.
