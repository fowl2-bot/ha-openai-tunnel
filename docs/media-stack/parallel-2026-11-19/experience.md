# Stream: Jellyfin-first experience, Seerr discovery and recommendations

**Branch:** `work/media-experience` · **Worktree:** `/data/workspace/haos-media-experience` · **Owner:** this stream only

## Objective and present state

Jellyfin is the daily watch UI. HA ingress dashboard is onboarding/diagnostics; Seerr works as its own request/discovery interface, already wired to Sonarr/Radarr. We need a genuinely integrated discovery/request experience on iPhone web and, where technically supported, native clients. Current Jellyfin Web bootstrap uses HA admin SSO, and native devices use a *shared non-admin* Quick Connect viewer. PR #51 merged and blocking WebKit CI passed.

## Prior art first

- Jellyfin Enhanced: https://github.com/n00bcodr/Jellyfin-Enhanced and [Seerr requirements](https://n00bcodr.github.io/Jellyfin-Enhanced/12.16/seerr/seerr-settings/). Source supports Seerr search, recommendations, requests/issues, calendar, and Sonarr/Radarr download monitoring. Plugin builds target Jellyfin 12.x; confirm actual 12.4 compatibility and whether injection survives HA dynamic ingress rewriting.
- Home Screen Sections: https://github.com/IAmParadox27/jellyfin-plugin-home-sections (12.x changes). Reco+: https://github.com/crocodile13/jellyfin-plugin-recoplus (per-user library rankings, optional Seerr new-title cards; TV receives only in-library ranking). Jellyfin Helper: https://github.com/JellyPlugins/jellyfin-helper (12.4+, broader features, cleanup capabilities).
- Do not install all recommendation engines. Compare clean baseline, one RECO plugin, and Helper in **separate throwaway data**; test benefits, performance and security. Current shared user ruins personal recommendations; coordinate with profiles stream.

## First meaningful deliverables

1. Produce a small versioned compatibility matrix: Jellyfin 12.4, HA dynamic ingress/Safari WebKit, Jellyfin official Samsung app, and new-title vs library-title recommendations.
2. Prototype **Jellyfin Enhanced + Seerr** on a disposable image with synthetic movie/series items. Make the request/search interface actually work and observe status/completion. Confirm Seerr's own API key remains on the server side and per-user Seerr permissions are enforced; do not simply expose a global key in JS.
   **Security blocker:** the current HA shared origin holds a Jellyfin admin bearer token in localStorage; third-party web injection can read it. Treat JE as untrusted until code review, client isolation and non-admin web session controls are demonstrated; never enable on live HA under that token.
3. Compare the recommendation candidates using simulated distinct histories; measure CPU/RAM/startup, metadata request traffic, home row rendering, failures and reset/rollback. Pick at most one, explaining why. Evaluate Home Screen Sections only if it materially improves native Jellyfin UX.
4. Extend real browser automation with: search for absent title -> request -> Seerr API state; library-only browsing; unauthorized/disabled Seerr user cannot request; no secret in page source/network/localStorage; Jellyfin still works if Seerr unreachable; correct result on sidebar reset.
5. Write a small integration request/contract for `plugin-runtime`, rather than editing `media_stack/flake.nix` or release workflows directly.

## File ownership and test boundaries

Own new `media_stack/sso/experience-*` fixtures/tests or dedicated subdirectory, `docs/media-stack/parallel-2026-11-19/status/experience.md`. Existing `media_stack/sso/browser-smoke.mjs` is currently shared: coordinate/test patches rather than simultaneous edits. Plugin-runtime owns production plugin installation and secrets interface. Profiles owns viewer/Quick Connect broker.

Do **not** publish a preview with privileged Seerr global access from an ordinary Jellyfin viewer. Do not alter stable Media Stack, live HAOS, external DNS or public ports. Commit/push progress and create a draft PR with Docker/WebKit artifacts.
