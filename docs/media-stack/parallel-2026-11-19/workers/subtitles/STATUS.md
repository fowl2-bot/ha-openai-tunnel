# Media Stack 2.3 — subtitles / intros / metadata
Updated: 2026-11-20 18:15 AEDT
Branch: work/media-subtitles (DawnHA local Git)
State: Opt-in Jellyfin 12.4 onboarding remains available; 2.6 has adopted it into the SSO preview and coordinator has integrated 2.6. Current 2.3 improvement: explicit temporary administrator session revocation on all onboarding exits.
Tests: `python3 -m unittest discover -s media_stack/experiments/subtitles -p 'test_*.py' -q` — 34 PASS; `bash -n media_stack/experiments/subtitles/docker-smoke.sh` PASS. Host-only (no Docker/Nix on DawnHA).
Evidence: previously green disposable Jellyfin CI 44457097804 predates this security change; no new GitHub Actions available.
Remaining: have 2.6 adopt cleanup without losing `--validate-options`, verify real Jellyfin logout, startup whitelist race, exact-head combined Nix/Docker/Jellyfin/WebKit. OpenSubtitles downloads need a real test account; no nonempty native media segments or Tizen/iPhone skip UX verified. No live changes.
