# Media Stack next-wave parallel streams — 2026-11-19 AEDT

Repository: https://github.com/fowl2-bot/ha-openai-tunnel
Shared documentation parent: `docs/media-stack/parallel-2026-11-19/`.
This supersedes the *implementation status* in `../handover-2026-11-19.md` (which records the earlier 401 failure), but preserves its architecture/security analysis.

## Baseline, verified at handover creation

- [PR #51](https://github.com/fowl2-bot/ha-openai-tunnel/pull/51) merged at `2e410f1`. Jellyfin 12 `Authorization: MediaBrowser … Token=…` fixed the previous `GET /Users` 401.
- [Blocking full Docker + iPhone WebKit CI](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44332579199) passed; separate Docker-only test redeemed an actual Jellyfin native Quick Connect token for the non-admin `Media Stack Viewer`, with negative CSRF/Origin/ingress checks. **Actual Samsung/iPhone native client tests are not yet done.**
- The preview is isolated in `media_stack_sso/`. Version was `0.0.4` in `origin/main` after the release workflow's automatic bump at this handover's creation. Version numbers may advance: check Git and GHCR, never assume the historical value.
- [SSO preview publisher](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44335494602) completed successfully, but actual installation on HAOS and device testing are distinct verification tasks.
- The stable `media_stack/` app must not be modified or restarted. Preview and stable have separate `/data` but **share `/media/media-stack`**. Do not run both media organizer/download stacks on the same live folder concurrently.
- Jellyfin is the **everyday UI**; HA ingress dashboard is for onboarding and diagnostics. Seerr supplies requests/discovery, Servarr and qBittorrent stay behind the scenes.
- BookPlayer on iOS is the selected audiobook **player**; do not reflexively replace it with the Audiobookshelf app.
- The current managed playback user is **one shared non-admin Viewer**. No per-person watch-history isolation yet.
- **Security hold:** embedded Jellyfin Web currently stores an **administrator** bearer token in HA shared-origin localStorage. Never ship unreviewed third-party injected web scripts/plugins with this arrangement or claim per-user web isolation. Disposable CI-only evaluation is permitted; production requires trusted code review and token/origin isolation or a deliberately reduced-privilege session.

## Parallel assignments: one owner per area

| Stream / starting branch | Read first | Exclusive ownership (first iteration) | Dependencies |
| --- | --- | --- | --- |
| `work/media-experience` | [experience.md](experience.md) | Jellyfin Enhanced / Seerr UX trial, recommendations comparison, browser integration tests | `plugin-runtime` for install/credential interfaces; `profiles` for personal ranking |
| `work/media-profiles` | [profiles.md](profiles.md) | HA-to-Jellyfin non-admin account mapping, Quick Connect selector/approval, auth tests | Current SSO viewer/broker contract |
| `work/media-subtitles` | [subtitles.md](subtitles.md) | OpenSubtitles/Bazarr evaluation, intro segments, metadata safety tests | `plugin-runtime` for plugin packaging; `experience` for UI interactions |
| `work/media-tizen` | [tizen.md](tizen.md) | Samsung model/version audit, client support matrix, side-load **only if required**, host-side tests | `profiles` Quick Connect, subtitles segments |
| `work/media-books` | [bookplayer.md](bookplayer.md) | BookPlayer/Jellyfin audiobooks path, sync and chapter tests, ABS decision | `profiles` for separate identity |
| `work/media-plugin-runtime` | [plugin-runtime.md](plugin-runtime.md) | Packaging, version checks, release-grade plugin install, scoped secrets wiring | Provides shared contracts to other streams |

[plugin-candidates.md](plugin-candidates.md) contains dated prior art with risk/compatibility labels; [credential-map.md](credential-map.md) records existing internal API-key wiring.

## Coordination contract

1. **Dedicated branches/worktrees**. Check `git status` and `git worktree list` before acting. Do not checkout another agent's worktree or force-push its branch.
2. Use `docs/media-stack/parallel-2026-11-19/status/<stream>.md` (on each stream branch) for findings, blockers, commit IDs, interface proposals and request for another stream. Push regularly. Prefer PR reviews and Git commits over mutable shared files.
3. Shared files **owned exclusively by plugin-runtime until integration**: `media_stack/flake.nix`, `media_stack_sso/config.yaml`, `.github/workflows/media-sso-preview.yml`, any new plugin manifest/installer. Other streams create tested isolated scripts/modules/fixtures and document needed integrations; cross-stream edits are cherry-picked/rebased deliberately.
4. Profiles owns `media_stack/sso/jellyfin-login.py`, `media_stack/sso/jellyfin-viewer.py`, `media_stack/sso/jellyfin-ingress.conf`. Experience owns browser-side integration experiments/tests; do not edit profile broker concurrently.
5. Subtitles owns optional Bazarr prototype, subtitle/segment and metadata fixtures; Tizen owns client-only test matrix, not host services; books owns audiobook fixtures and host-side BookPlayer contract tests.
6. All features **opt-in on preview**, safe if plugin missing/broken. Pinned sources/artifacts, hashes, compatible Jellyfin 12.4 runtime, root-owned secrets; no unsolicited public ports. Do not expose Jellyfin admin tokens, Seerr global API key or *arr keys in HTML/localStorage.
7. Run Python tests, isolated Docker smoke and iPhone WebKit (or genuine native client) appropriately; negative tests for unauthorized peers, users, CSRF and credentials. Never treat `continue-on-error` as success; inspect step *outcomes*.
8. PRs only after actual functionality and test evidence. Publish **new immutable** preview tags only after end-to-end tests and release review. Do not install/alter live HAOS, TV, secrets or tunnel without explicit deployment stage.
9. Avoid making legal/provenance assumptions about media; test with synthetic or legitimately owned samples. Network-dependent metadata providers need opt-in, rate-limit and timeout handling.

## Progression / integration order

- Plugin-runtime first defines the plugin build/rollback and secret interface. Other streams may already research, prototype and test independently.
- Experience first trial: Jellyfin Enhanced + Seerr, then compare **one** of Reco+ or Jellyfin Helper, not both simultaneously. Profiles enable genuinely personal history.
- Subtitle stream can proceed independently with OpenSubtitles fallback and optional Bazarr proof; defer heavy background intro scans on CPU-only hardware.
- Tizen stream investigates **stock Samsung store client first**. Do not assume sideloading web client plugin code is needed or safe.
- Books stream evaluates BookPlayer's existing **Jellyfin 12 + Quick Connect** path before adding Audiobookshelf.
- Release integration cherry-picks tested changes into a new preview, validates and keeps stable Media Stack unchanged.
