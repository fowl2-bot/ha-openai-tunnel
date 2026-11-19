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

## Restart investigation and fix (2026-11-19)

- [Run 44438932516](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44438932516) added pre-restart `media-stack-plugins verify` and safe exit diagnostics. The pinned plugin passed verification **after Jellyfin 12.4 fully loaded and served it**, before restart; the container then exited with `RuntimeError: Unexpected native WebUI configuration; refusing insecure SSO` from the **qBittorrent SSO setup**, ExitCode=1, OOMKilled=false. This is **not a plugin integrity failure**.
- Updated `media_stack/sso/qbittorrent-local.py`: native qBittorrent may normalize `WebUI\Address` to `*` or omit default keys when saving on shutdown. The new restart-safe parser explicitly restores loopback `127.0.0.1:8081` and CSRF, host validation and ingress-only local auth, while preserving password hashes/unrelated settings. Missing keys are restored even for older preview volumes that predate an SSO marker; unknown/duplicate values still fail closed. Invalid, duplicate or unrecognised values still fail closed; no external ports or credentials exposed. Added offline restart/idempotence/security tests; full Docker/WebKit gate must pass before merge.

## Blockers/validation

- Re-run required Docker restart, full native client, iPhone WebKit and image validation on this fix; **do not mark ready before passing the actual job**.
- HA shared-origin admin-token isolation blocks enabling third-party web-injecting plugins (JE, theme/JS features).
- Do not publish or install any live HAOS preview before full CI, security and integration review.
