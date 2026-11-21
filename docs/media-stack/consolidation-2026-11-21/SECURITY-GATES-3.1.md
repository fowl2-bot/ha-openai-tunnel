# Media Stack 3.1 — Identity/rights security gates

## Offline evidence (2026-11-22)

- `bash media_stack/local-ci.sh` — 133 core + 61 experience + 6 books + 35 subtitles + 21 Tizen = **256** tests pass, and shell syntax/`git diff --check` pass. Host-only, **not** Jellyfin/Seerr runtime, HAOS, browser, iOS or TV acceptance.
- Web SSO is bound to trusted HA identity, not a browser-selected Jellyfin user. The broker rejects foreign UUID selectors, query aliases, dot-segment traversal, repeated separators, backslashes and second-stage percent-encoding. This matters because nginx authorizes `$request_uri` while forwarding a canonical `$uri`. Both direct parser tests and an actual loopback HTTP broker test cover negative cases; no native bearer is returned for rejection.
- Seerr bridge is read-only unless **both** `--apply-disposable` and `MEDIA_EXPERIENCE_DISPOSABLE=1` explicitly opt into synthetic mutation. A default REQUEST permission (32) blocks initial import. A changed default and duplicate imported identity are detected; existing nonzero rights are counted and flagged for manual review, never silently revoked.

## Explicit outstanding production gates

1. **Seerr atomicity:** API calls for checking `defaultPermissions`, importing Jellyfin accounts and verifying permissions are separate transactions. An administrator can change the default between calls; an imported account may temporarily or persistently receive unintended permissions. A subsequent run cannot infer that pre-existing grants were intentional. Post-checks/manual-review flags do **not** roll back the import. **Do not enable production automated imports** until a proven atomic zero-rights creation mechanism (or an equivalent externally enforced, exclusively held maintenance boundary) is tested against the pinned server.
2. **Runtime integration:** Request 3.0 to run the owned, disposable Jellyfin/Seerr fixture, including `media_stack/sso/experience/ci_real_api.py` and `real_seerr.py`, with two independently authenticated users, private key exposure checks, deny/request/revoke paths, and Web proxy with nginx URI normalization. The current DawnHA worker shell has no `docker` executable; no container or native Jellyfin tests were started here.
3. **Device acceptance:** Real Safari/WebKit refresh/logout/login, iOS and TV Quick Connect/revocation, resumed history and watch isolation remain unverified. Testing native playback and protected intro metadata must happen before a release gate can be passed.

No changes to live HAOS services, Seerr users, native Jellyfin accounts, public access or production secrets in this worker.
