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

## Latest continuation evidence (2026-11-19)

- `4e00ad1`: removed an unnecessary SSO marker prerequisite so old preview volumes with qBittorrent-omitted defaults can still restart; unknown/duplicate WebUI values are still rejected. `6a834b6`: added bounded idempotent retry for initial authenticated Jellyfin Viewer/Seerr helper calls in `configure.py` (without editing profiles-owned brokers) after integration PR #61 reported a 503 while Jellyfin `/System/Info/Public` was already ready. **79 local Python tests pass**.
- [Owner run 44440241213](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44440241213) showed qBittorrent's restart exit was fixed: `Running=true ExitCode=0` after restart, plugin verified before restart. Its test still timed out due to **test harness typo** `docker exec grep` (minimal Nix image has no `grep` executable). This is not evidence of a service failure. Replaced readiness check with container Python, required a newer `provisioning.json` mtime, asserted unchanged private Seerr key and qBittorrent native-port isolation after restart.
- Coordinator [PR #61](https://github.com/fowl2-bot/ha-openai-tunnel/pull/61) carries an independent qBittorrent restart repair. Posted coordination comments identifying root cause and advising a single implementation on integration. Keep origin admin token/web-plugin security hold in force.

## Final owner CI validation (2026-11-19)

- **PASS:** [Media stack run 44441702677](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44441702677) on functional commit `1cc7059` (both Nix images, complete six-service disposable Docker smoke, plugin SHA256 after startup, active Jellyfin 12.4 Playback Reporting, private Seerr key, authenticated Quick Connect, true after-restart provisioning, unchanged secret and qBittorrent peer isolation, iPhone/WebKit, independent standalone auth mode, release-image labels). **Every required job step succeeded**; publisher intentionally skipped for PR.
- **PASS:** 79 local Python unit tests; `bash -n` for smoke test and Git diff integrity checks. No live HAOS, stable app or TV actions. This commit updates **only the status document** following green functional CI.
- **Coordination:** [integration PR #61](https://github.com/fowl2-bot/ha-openai-tunnel/pull/61) already has an independent qBittorrent defaults repair. Carry forward one implementation; import `configure.py` bounded auth readiness retry, plugin runtime and current smoke fixtures, resolving concurrent profile changes intentionally. Do not directly merge conflicting smoke files without rerunning full CI.

## Remaining release/integration controls

- Owner PR #60 remains **draft** pending cross-stream integration and reviewed shared-origin/non-admin token isolation. Jellyfin Enhanced JS injection remains **off**. No release tag or HAOS installation has been attempted. A separately versioned immutable preview may be considered only after combined integration and its WebKit checks pass.
- HA shared-origin admin-token isolation blocks enabling third-party web-injecting plugins (JE, theme/JS features).
- Do not publish or install any live HAOS preview before full CI, security and integration review.
