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
