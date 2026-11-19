# Plugin runtime stream — 2026-11-19

Branch: `work/media-plugin-runtime` (exclusive worktree `/data/workspace/haos-media-plugin-runtime`).

## Implemented

- Official Jellyfin 12.4-compatible plugin lock with three preverified SHA256 archives; Nix image embeds them only in isolated SSO preview.
- Opt-in Supervisor `plugins: []`; fail-closed integrity, ownership, ABI and ZIP extraction; persistent atomic installs with recovery journal; migration/disable + downgrade tests; `/bin/media-stack-plugins` plan/apply/verify.
- Root-only Seerr global key provision via supported authenticated settings API, without browser disclosure or private-database scraping; idempotent with rotation rejection.
- Local unit suite and Docker/Jellyfin native plugin status/restart tests added to required CI. Existing Quick Connect/WebKit/auth smoke preserved.
- Detailed interface: [`plugin-runtime-contract.md`](../plugin-runtime-contract.md).

## Handover / integration request

- Experience: **do not merge Jellyfin Enhanced JS injection** into the preview until HA shared-origin Jellyfin admin bearer-token threat is resolved. Investigate safe server-to-server integration and identities separately.
- Subtitles: `open-subtitles` is a verified source archive and opt-in server plugin; investigate provider account setup. Bazarr's /data/internal access cannot be granted directly to its service.
- Profiles: provisioning code stays under your ownership. Seerr global key is admin privilege, not a user token.
- Stable HAOS remains unmodified. Real Docker/Nix available in GitHub Actions, not DawnHA shell; integration must be verified there before preview release.

## Latest verified CI state (2026-11-19 12:39 AEDT)

- PR [#60](https://github.com/fowl2-bot/ha-openai-tunnel/pull/60) is still draft; branch tip `f430299` before this status update. All **74 local Python tests** passed.
- [HAOS validation run 44417315556](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44417315556): **success**; no stable deploy performed.
- [Media test run 44417315580](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44417315580): **failure** in Docker restart persistence test. Both Nix image builds succeeded, offline plugin verification passed, six-service provisioning succeeded, Seerr `/settings/main` credential was retrieved and authenticated, and Jellyfin 12.4 `/Plugins` API reported pinned Playback Reporting **Active**. The smoke test then invoked `docker restart`, waited for readiness and eventually reported `Error response from daemon: container … is not running`. Need capture startup/exit logs and distinguish metadata integrity from container launch/permissions errors; restart and WebKit **not yet verified**.
- Earlier failures resolved by `f430299`: Jellyfin needs traverse permission on root-staged plugin folders; Seerr generates Base64 (`=` padding) keys; Jellyfin defaults plugin `autoUpdate` to true unless explicitly pinned false.

## Blockers/validation

- Reproduce and fix the **container exit after restart**. Smoke currently loses startup evidence during cleanup; improve diagnostics and assert service restart before enabling release.
- HA shared-origin admin-token isolation blocks enabling third-party web-injecting plugins (JE, theme/JS features).
- Do not publish or install any live HAOS preview before full CI, security and integration review.
