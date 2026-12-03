# Final 2.3 subtitles / intro / metadata handoff — 2026-11-21 AEDT

**Legacy owner:** Media Stack 2.3; existing branch `work/media-subtitles` at
`/data/workspace/haos-media-subtitles`; local Git remote
`/data/workspace/git-remotes/ha-openai-tunnel.git` (`dawnha`).
**Starting HEAD for this final handoff:**
`3747882f9111558fb23ad1e6c7c7727241faed3d`.
**Successor:** Media Stack **3.0 Release & Integration**, branch
`work/media-3.0-release`; 3.0 alone owns integration, acceptance and release
coordination. **This 2.3 branch freezes after the handoff commit**, with no
merge, force push, origin push, live HAOS/device actions, build process or
schedule change.

## Rhizome enrollment status (critical: no worker identity)

The production `/data/workspace/meta-orchestrator/docs/ENROLLMENT.md`,
`README.md`, `config/workers.json`, `python3 tools/workq.py workers` and
`jobs --ready-only` were inspected. **No exact 2.3 worker ID exists** in its
12-role registry. This session is not the registered
`media-stack-2.0-coordinator` and **must not impersonate** the successor
`media-stack-3.0-release`. The related ready issue is `ISSUE-12`, *Media
Stack: guard TheIntroDB first boot*, whose explicit Rhizome preferred owner
is `media-stack-3.0-release` on a different exclusive branch.

**No Rhizome claim attempted**; no lease/reservation created, no issue status
changed. The latest legacy outbox at
`dawnha/work/media-integration-2026-11-19:docs/media-stack/parallel-2026-11-19/COORDINATOR-OUTBOX.md`
is a **FINAL handoff + freeze** order. Relevant consolidation instructions
were reviewed from `README.md`, `RETIRING-WORKERS.md`, `HANDOFF-3.0.md` and
`RELEASE-GATES.md` under `docs/media-stack/consolidation-2026-11-21/`.
The 3.0 owner should claim/coordinate `ISSUE-12` when properly enrolled; the
current 2.3 session cannot claim it under the old role.

## Implemented and available now (exact files)

- `media_stack/experiments/subtitles/onboarding.py`: real Jellyfin 12 admin
  API code, root-only 0600 Supervisor options and separate private admin
  password; explicit CLI `--apply` and read-only default. Full preflight for
  exact library name/type, active plugin IDs, mutually consistent options,
  credential preservation and restricted provider scope before mutation.
  Uses temporary Jellyfin `MediaBrowser` Authorization session, no persistent
  admin token. This **old-branch version** explicitly logs out through
  `POST /Sessions/Logout` in `finally`, including after errors, via `Jellyfin.logout()`.
  Credentials are never printed. Rejects error HTTP statuses rather than
  reporting provider validation as success. The actual Jellyfin revocation
  effect still needs native testing. A failed logout itself makes the
  provisioning helper fail, and local token memory is cleared.
- Per-selected-library OpenSubtitles language/standard match: configure
  `SubtitleDownloadLanguages`, `RequirePerfectSubtitleMatch`,
  `SkipSubtitlesIfAudioTrackMatches`,
  `SkipSubtitlesIfEmbeddedSubtitlesPresent`,
  `SaveSubtitlesWithMedia`; no wholesale media/metadata scan. A provider
  username/password may be validated server-side via the official
  `/Jellyfin.Plugin.OpenSubtitles/ValidateLoginInfo` endpoint and is never
  rotated over a previously configured account. **No actual OpenSubtitles
  account was supplied.** Only the official plugin can retrieve its remote
  candidates; full/forced selection is not guaranteed merely by a configured
  language code.
- TheIntroDB: configured only for selected Jellyfin **library IDs** through
  `SelectedLibraryIds`, `EnableOnDemandFetch=false`,
  `EnableAnonymousUsageReporting=false`, preserving existing segment toggles,
  show filters and refresh policy (fail closed if preexisting show filters
  conflict). No scheduled Media Segment Scan is triggered here; operator
  explicitly runs it after metadata identification. Unscoped opt-in is
  rejected by argument validation, but **that does NOT guard the gap between
  plugin process startup and post-start configuration**.
- TMDb Box Sets: opt-in `AutomaticallyAddToCollection=true` only on
  explicitly named movie libraries; existing metadata provider order,
  library paths and artwork preserved, no bulk refresh. TVDB/Fanart
  included as immutable option catalog but not force-selected.
- `media_stack/experiments/subtitles/catalog.json`, `verify.py`, `plan.py`,
  `probe.py`: pinned archive verification, deterministic policy plan,
  negative network/provider contracts, archive identity/ABI/path safety.
- `media_stack/experiments/subtitles/docker-smoke.sh`: disposable **official
  Jellyfin 12.4** ephemeral Docker fixture with generated unlicensed synthetic
  video, distinct full English and forced English subtitle sidecars,
  SHA256/persistence checks, plugin Active validation, real backend
  configuration and idempotence, authenticated and denied API checks, and
  complete restart. Docker may reassign the ephemeral host loopback port;
  script re-reads it. **Do not mount actual home media.**
- `media_stack/experiments/subtitles/test_experiment.py` and
  `test_onboarding.py`: local fixture tests including 429, auth, malformed
  config, typos, ZIP poisoning, existing credentials, idempotence,
  temporary admin session revocation (mock). `README.md` and
  `docs/media-stack/parallel-2026-11-19/status/subtitles.md` record
  implementation decisions, interfaces and prior-art links.

## Cross-stream integration and divergences

- 2.6 already introduced matching plugin catalog in its canonical
  `media_stack/plugins/manifest.json`, startup Nix wrapper, optional
  Supervisor options (`media_stack_sso/config.yaml`), and a
  **`--validate-options` preboot mode** in its copy of
  `onboarding.py`; the old 2.3 branch should **not** be merged verbatim over
  that file. The 3.0 successor branch contains that configuration validation
  mode but **at inspection time lacked our latest `Jellyfin.logout()` and
  `main()` `finally` cleanup**. Apply just that validated delta, preserving
  `--validate-options` and user-profile safeguards. Verify native logout
  actually invalidates the token on success and failure/429.
- The 2.6 `configure.py` calls the opt-in onboarding helper **after Jellyfin
  has already started**. Preboot `--validate-options` validates selection
  but does not initialize TheIntroDB configuration. Upstream plugin 1.3.1.0
  defaults to `SelectedLibraryIds=''`, `EnableOnDemandFetch=true` and other
  unrestricted settings. A first library scan or playback between plugin load
  and whitelist application can contact TheIntroDB without scope. This is a
  **stop-ship** issue, now assigned to 3.0 Rhizome `ISSUE-12`.
- The 3.0 successor branch is `work/media-3.0-release`; do **not** edit its
  worktree or merge there from this retired worker. In the handoff inspected,
  its base SHA was `b914469e0dab7b87abef6edb5840b20db76ef24f` and
  its 251 host checks/JE audit passed on that snapshot; **those are not native
  Jellyfin/Nix/HAOS tests**. Re-fetch and check latest HEAD before changes.

## Exact package pins and upstream source

All from 2.3 `catalog.json` (hashes independently verified in prior CI).
Runtime authoritative source is **3.0/2.6's canonical manifest**; do not
replace it or add nonopt-in plugins by copying this catalog.

| Artifact | Version | SHA256 |
|---|---|---|
| Open Subtitles | 25.0.0.0 | `8f2251ee42067b8ff32a4b3bd373879f3603bf5ebf72ccb4756cee23a51b18b0` |
| TheIntroDB | 1.3.1.0 | `db9d6b4e9ccfe8fb5a3fcc9c0ad29648366d9ab7e4e5c4f94cab7623674f78cb` |
| TMDb Box Sets | 15.0.0.0 | `a0a847f3a62f67b745539aa6e2697adfbb0cfbe6a902a30cbaf7462a39eea297` |
| Fanart | 15.0.0.0 | `7b51a3525bf9b6c67b7d43c753a80e4443b23d6c5e4e84055b02b72a59e1938d` |
| TheTVDB | 24.0.0.0 | `6302fba3857bdde8d186dd099fac09ca43247041f531a528a2c788add70a5319` |
| Intro Skipper (not shipped) | 12.0.6.0 | `28cb2b92ed51f0e6029c46295cd201be02fd50cba98d18f14defe6d52aa36352` |

Plugin GUIDs:
Open Subtitles `4b9ed42f-5185-48b5-9803-6ff2989014c4`;
TheIntroDB `c9e41b95-63e4-45e2-9db6-b83df21ae5e7`;
TMDb Box Sets `bc4aad2e-d3d0-4725-a5e2-fd07949e5b42`.
Intro Skipper archive is **DLL-only** and needs separate manifest; it was
not enabled, both due packaging and CPU/Chromaprint scan budget. Upstream
TheIntroDB plugin: `https://github.com/TheIntroDB/jellyfin-plugin`,
Jellyfin 12 `/MediaSegments`, and Open Subtitles plugin:
`https://github.com/jellyfin/jellyfin-plugin-opensubtitles`.
For exact artifact download URLs/licenses/source, read `catalog.json`.

## Evidence and how to reproduce

**Previous native disposable CI, completed before GitHub suspension:**

- `https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44457097804`
  — two dedicated jobs PASS, full upstream checksums plus real official
  Jellyfin 12.4 Docker, Open Subtitles + TheIntroDB + Box Sets loaded;
  correct library ID used for whitelist, no unauthorized API access,
  idempotent setting updates, indexable full/forced external English
  subtitle tracks, persisted after full Jellyfin restart; original
  synthetic files unchanged.
- That run **does not cover** the later 2.3 logout cleanup `3747882`,
  2.6's Nix image, new JE/Reco+/Seerr security, or actual provider
  downloads/segment scanning/client UI.
- Real external TheIntroDB API v4 returned HTTP 200 and nonempty intro and
  credits times for TVDB `81189` S1E1 and equivalent TMDb `1396` S1E1.
  **Only read-only source lookup**, no actual identified video/segment API
  or skip button was exercised.

**Current DawnHA host-only checks, reproduced for this final handoff:**

```bash
python3 -m unittest discover -s media_stack/experiments/subtitles -p 'test_*.py' -q
# Ran 34 tests; OK (around 9 seconds on DawnHA)
bash -n media_stack/experiments/subtitles/docker-smoke.sh
# PASS (syntax only; Docker not installed on DawnHA)
```

No Nix, Docker, GPU, hardware/TV/iOS or real account in this worktree. Never
claim current-head real Jellyfin or genuine provider tests on the strength
of host mocks or prior archived CI.

## Blockers, risks and concrete next tasks for 3.0

1. **P0 first boot:** inspect TheIntroDB 1.3.1.0 startup hooks, Media
   Segment Scan scheduler and on-demand HTTP client; **preseed** exact
   owner-only configuration/whitelist *before plugin assembly starts*, or
   disable plugin load on first boot until safe state exists. Include bad
   option, plugin-missing, existing upgrade and restart paths. Negative tests
   must prove zero external unscoped fetches. No library scan default.
2. Merge or selectively port session logout `3747882` with 2.6's preboot
   validation and add real Jellyfin 12.4 `POST /Sessions/Logout` checks;
   error/429/logout refusal must not silently leave an active admin token.
3. Test real OpenSubtitles API with **temporary consented credentials**
   configured only through root/Supervisor mask. Verify actual on-disk
   subtitle download, forced/SDH candidates versus normal, provider
   invalid account/429/503, persistence, media integrity, retry limits;
   do not infer success from sidecar indexing alone. No account supplied.
4. Verify real media segment generation on an identified, authorized test
   episode (TVDB preferred; TMDb/IMDb fallback), selected-library whitelist,
   `MediaSegments` nonempty ranges, failed lookup/429, restart and client
   behaviour. TheIntroDB's `EnableOnDemandFetch=false` requires controlled
   Media Segment Scan when safe; iOS/Tizen display belongs to deferred 3.2.
5. Confirm metadata provider priority remains stable; Box Sets only opted
   movies, Fanart/TVDB no blanket refresh. No destructive metadata writes
   or introduction of CPU-expensive Intro Skipper without resource budget.
6. Build/test **exact successor SHA** on an isolated trusted runner: Nix
   image closure, original six-app SSO, first boot/restart, web routes/HA
   ingress, plugin integrity/rollback, JE/Reco+ and per-user Seerr/SSO,
   cross-client rights and backup. WSL is a possible disposable runner;
   do not bypass hardware, shared processes or Git ownership rules.
7. Before any public or live deployment: all
   `docs/media-stack/consolidation-2026-11-21/RELEASE-GATES.md` acceptance
   items, actual physical client permissions and user release approval.

## Process and provenance details

- Worktree was clean at `3747882` before this handoff; no running
  subprocesses initiated by this worker. Checks are short-lived.
- Existing GitHub `origin` is retained, but all current commits use local
  `dawnha` only; GitHub Actions are unavailable during suspension.
- No Rhizome task is claimed for 2.3 because this legacy worker ID is
  **absent** and its successor's job is exclusively owned by 3.0.
- Current chat is not a new agent/session, and no automations/schedules were
  added or modified. Post-handoff, `work/media-subtitles` freezes.
