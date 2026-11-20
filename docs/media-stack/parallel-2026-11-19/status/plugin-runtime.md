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

## 2.6 continuation: source-attested Jellyfin Enhanced + 2.3 catalog (2026-11-19)

- **Integrated reviewed JE 12.16 server-only** in the SSO preview *opt-in* plugin lock (`jellyfin-enhanced`), never the unsafe official ZIP. Pinned upstream commit `321701aeb2f27eee5d9514a8ec8ce87b90074247`, exact source patch SHA256 `e4de9f5983bf7709f9f090c88c7b9baa89e49e8a193d2c086e107392ab424be1`, patched DLL SHA256 `ecd9450457007f7463cc475ac5cbe1dd6d36a90151a83ad58daba5bc38455101` and deterministic ZIP SHA256 `91ed7d7576e84fdf9a7c4b17ec43910b6a8ddeb51864397d6c913acb2cf08836`. Includes a tracked, size-limited 5.4 MB source-attested artifact for offline Nix image construction. The package can be rebuilt **byte-for-byte** from the exact reviewed source in the new `.github/workflows/media-je-package.yml`; *no temporary CI artifact, unpinned download or boot network fetch* is required.
- **Preboot fail-closed JE seal:** `media-stack-start` selects JE only when configured in `/data/options.json`, installs the SHA256-verified locked package, then creates/verifies a Jellyfin-owned `0700` config folder and `0600` sealed XML **before runit starts**. Corrupt/duplicate/symlink/hardlink XML fails startup; Jellyfin may not restore unsafe JS defaults. Only root can apply the preview seal. The reviewed patched assembly removes both injected middleware, legacy on-disk injection, embedded HTML pages and JavaScript endpoints; JE remains strictly **server-only**, including on HA's shared origin. XML is rechecked on every restart.
- **Internal Seerr bridge:** after authenticated provisioning acquires the Seerr global key, a root-only helper uses a transient Jellyfin admin token to idempotently configure JE's internal Seerr URL and secret. The copied key is guarded by Jellyfin-owned XML and verified after save; Seerr user auto-import and UI script injection are disabled. No browser key, additional port, global request grant, persistent admin token or public API-key exposure.
- **2.3 optional catalog:** added SHA256-checked TheIntroDB `1.3.1.0`, Fanart `15.0.0.0`, and TheTVDB `24.0.0.0` alongside existing official Open Subtitles `25.0.0.0` and TMDb Box Sets `15.0.0.0`. All remain **off by default** (`plugins: []`), with identity/ABI verification, no auto-updates and rollback. Intro Skipper stays unbundled: upstream offers DLL-only without an install manifest and its CPU-heavy fingerprint scan needs a separate explicit budget/acceptance gate. No Bazarr or WhisperSubs service was added.
- **PR #61 review:** imported the coordinator's narrowly scoped root:media sticky-directory migration, allowing Jellyfin-generated plugin icon PNGs while preserving root-owned assembly hashes and rollback verification. No other shared integration files or owner branches were changed.
- **CI evidence:** source attestation [44455352156](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44455352156) **success**, including independent .NET 10 rebuild and exact ZIP comparison. Full Media Stack [44455461530](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44455461530) **success**: normal and SSO Nix builds; disposable six-service first boot, JE preboot seal/Seerr key, selected plugin integrity and post-restart reprovisioning; native Quick Connect, external isolation, iOS WebKit, standalone image and Supervisor package labels. **Final owner commit `f87ccf0` passed full CI:** [Media stack 44456534014](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44456534014) verified all four configured plugin versions report `Active`, JE script routes return 404, the public config never contains the Seerr global key, true restart/reprovisioning, user/auth separation, iOS WebKit, standalone mode and packaging. [JE source-attested 44456534030](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44456534030) and [HAOS validation 44456534007](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44456534007) also passed on the same `f87ccf0` head; `publish` remained skipped.
- Local suite currently **86 Media Stack + 33 JE integration** tests passing (includes actual JE DLL disable → rollback → reenable and corrupt DLL rejection). Live HAOS, TV and release tags remain untouched; draft PR #60 only. Integration coordinator PR #61 still needs to integrate/retest these owner changes and reconcile profiles/shared smoke tests. **JE browser features remain blocked until a truly isolated non-admin origin/session is approved.**

## 2.6 DawnHA pinned-source hardening, 2026-11-20

Coordinator STOP SHIP identified the old JE archive still carried 228 CLR HTML/JS
metadata names despite earlier route/middleware hardening. On DawnHA, a private
.NET 10.0.404 SDK with invariant globalization and single-worker build now
produced **two byte-identical hardened JE DLL builds** from exact upstream source
commit `321701aeb2f27eee5d9514a8ec8ce87b90074247` with the reviewed 2.1
patch SHA256 `35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309`.
DLL SHA256 `2ebf8acd8a78bc0455f75500513729a01143ebd5b89a18e8405fec399ad1753f`;
vendored source-attested ZIP SHA256
`08575302182128f95944897d9bd83ca087ea0cc4e606e37870f974ccba8ad660`.
Both the independent stdlib CLR metadata audit and the .NET PE resource-manifest
audit pass: no JavaScript/HTML, and JSON required by server APIs retained.
The coordinator's `release_audit.py` is adopted and strengthened, including
review-only Reco+ artifact audit. A disposable *actual DLL* JE upgrade,
downgrade and re-upgrade via 2.6's transaction manager passed with config kept.

Reco+ pinned source `88570cfa9a2184be4328b2417e4056803849cb1b`, reviewed
patch `440423dc339a2e627884e0407f009562a5beac609284e1cfd2e429dac5e7910f`,
and Jellyfin 12.4 targeting produced byte-identical plugin and engine DLLs:
`94e152bd38a18a88e874e0b1432b4add0ecebcd63bac80d50c38fe37a6e65ff8` and
`62cae7db8d3ffe3772af5524e6eb10d5a1070e2dc2829a82a5e8d8e15293d665`.
No JS/HTML CLR/PE resources. Deterministic review-only ZIP SHA256
`484b915057f2fd54252ade911ed8f329a92e20321223a79c172053670da0e7eb`
passes 2.6's actual installer, tamper, rollback, secret-independent configuration
preservation and explicit signature/metadata gates. Reco+ **still cannot be
selected** from the active Nix manifest, pending real Jellyfin, Seerr, first-boot,
restart, and multi-user performance acceptance. No container/HAOS/TV was touched.

New local validation: 93 general + 54 experience + 31 subtitle Python tests
pass; `bash media_stack/local-plugin-ci.sh` performs both hardened artifact
SHA256/CLR audit gates. Real Nix/Docker/WebKit and source-compiled native runtime
integration remain unverified; offline signature success is not a release gate.
