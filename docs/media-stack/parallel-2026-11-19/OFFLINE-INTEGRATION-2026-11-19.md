# Media stack offline integration handoff — 2026-11-19, 15:35 AEDT

**State:** Branch work/media-integration-2026-11-19 is an isolated local-only integration. **Do not merge, publish, install or touch live HAOS, mobile devices or Samsung TV.** Git fetch and gh returned GitHub **403 "Your account is suspended"** for fowl2-bot. The GitHub connector returned the same error. Avoid attempting to bypass the account restriction. No new combined CI result exists.

## Locally integrated

Integrated all latest committed worker heads atop prior green PR #61 integration c6ecfe5:

- 2.6 plugin-runtime c7f81bd: source-attested, opt-in server-only Jellyfin Enhanced 12.16 and pinned subtitle/metadata plugins; first-boot script injection disabled/sealed; plugin integrity and rollback tests.
- 2.2 profiles ecc2b5a: explicitly trusted HA Web to native household profile mapping, no browser-provided impersonation; two-user isolation tests.
- 2.3 subtitles a3e0fa9: opt-in provider, intro and collection onboarding and negative tests.
- 2.5 books 5640c41: opt-in audiobook Supervisor option, Books setup, BookPlayer pairing and restart/progress tests.
- 2.1 experience 6e8912b: Reco+ server-only source packaging, native scan and separate watched-state tests.
- 2.4 Tizen 18c43f9: offline sideload inspection; Australian Store absence confirmed; no TV modification.

Overlapping edits resolved while retaining existing security: preserved Alice/Bob media fixture, HA Web non-secret token marker and internal-only native plugin API assertion for four pinned plugins, full plugin integrity, restart and qBittorrent isolation, JE sealed preboot verification, plugin and audiobook opt-in Supervisor options, retry-gated provisioning and Books setup after native viewer/Seerr/JE configuration.

## Local validation: PASS, not a substitute for CI

- Core: 117 Python tests passed.
- Jellyfin Enhanced/Reco+: 45 Python tests passed; native movie library and distinct user history fixtures.
- Books: 6 tests passed.
- Subtitles: 30 tests passed.
- Tizen: 10 tests passed.
- Shell syntax: integration, subtitle and Books scripts passed.
- All 208 local tests passed; Git diff --check clean.
- DawnHA shell has neither Docker nor Nix; full image build, exact-head WebKit, startup seal and cross-service runtime tests **not** rerun.

## Release / account blockers

1. Restore GitHub access by official account review/Support; do not claim local commits were pushed.
2. After access returns, compare with actual latest remote worker heads, reconcile any divergence, push integration and rerun full Nix/Docker/WebKit CI at the exact new SHA.
3. Validate JE source attestation, script isolation, per-user Seerr, profile Web linking, opt-in Books/intro downloads and plugin rollback in same runtime image.
4. Preview stays draft and stable HAOS unchanged until explicit release/device approval. Real BookPlayer iPhone and Samsung TV still require authorized testing. Stable and preview share /media/media-stack and must not run concurrently.

Local Git commits are preserved in the isolated DawnHA worktree.
