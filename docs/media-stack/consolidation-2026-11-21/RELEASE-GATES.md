# Required feature-complete preview gates

No reduced MVP or unannounced deferral. Each item needs exact tested
Git SHA, version/host and evidence; host mocks cannot substitute for
actual Jellyfin, WebKit, iOS or TV tests.

| Required acceptance | Owner | Evidence |
| --- | --- | --- |
| Exact-head Nix/HAOS six-service startup | 3.0 | Disposable full image, initial startup, restart, rollback, persistent volume and secrets |
| TheIntroDB first-load safety | 3.0 | Deny unscoped fetch/scans BEFORE plugin process starts, including failure/restart |
| JE/Reco+ native plugins | 3.0 + 3.1 | No browser injection; JE JSON public-config; Reco+ two-profile native recommendations and restart |
| Subtitles, intro and metadata | 3.0 | Real scoped download, actual skip segment, metadata safety and temporary admin token revocation |
| Household profiles and HA Web SSO | 3.1 + 3.0 | Two users, native Quick Connect, Web unlink/logout without native token revocation, history isolation |
| Seerr rights | 3.1 | Explicit per-user rights, no browser-selected identity, no auto-grant |
| TV Tizen | deferred 3.2 | User-approved sideload, source/signing risk reviewed, Q70A playback/skip and pairing |
| BookPlayer iOS | deferred 3.2 | User-approved actual downloads, chapter/offline and read-back resume or user-accepted limitation |
| Operability | 3.0 | Backup/restore, resources, correct auth/exposure, preview/stable not concurrent |
| Release decision | User + 3.0 | All required gates verified and explicit approval |

Ebooks 2.7 excluded.

## 2026-11-22 interim evidence (3.0, not release approval)

ISSUE-12 native TheIntroDB source-hardening: **source build + 101 xUnit PASS;
real portable Jellyfin 12.4 first boot and five restart scenarios 6/6 HTTP
200 and plugin loaded; isolated network namespace guaranteed zero external
egress; source/installer/audit pins verified**. See `media_stack/plugins/THEINTRODB-SAFETY.md`
for hashes, tests and caveats. **TheIntroDB gate is not fully complete**:
real identified-media segment generation and observing attempted outbound
requests are pending. A Jellyfin portable binary outside the Nix image does
not pass six-service Nix, JE/Reco+, WebKit, Seerr rights, or device gates.
Release remains blocked until every row above has its own exact-head and
user-approved evidence. No change to required features.

Additional ISSUE-12 native negative scanner (2026-11-22): a synthetic movie
was indexed in real Jellyfin 12.4; the Media Segment Scan task was manually
started and confirmed `Completed` in **three** malformed whitelist cases,
with native TheIntroDB provider DEBUG invocation and 0 unscoped segments.
See `media_stack/plugins/THEINTRODB-SAFETY.md`. This strengthens the
first-load safety gate but does not complete valid online segment, attempted
egress observation, or full-stack release gates. **STOP-SHIP unchanged.**
