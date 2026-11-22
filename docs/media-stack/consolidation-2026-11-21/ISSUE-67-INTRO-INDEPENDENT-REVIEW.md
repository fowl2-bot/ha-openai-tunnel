# ISSUE-67 — independent read-only review of 3.0 ISSUE-20 IntroDB native evidence

**Date:** 2026-11-23 AEDT.
**Review role:** media-stack-3.1-identity.
**Disposition:** **BOUNDED PASS for the specifically retained synthetic-movie
scanner/privacy fixture only; NO full release/security/native device approval.**

This review did not start Jellyfin, rerun scanners, modify 3.0's Git branch,
access saved fixture credentials/cert private keys, reach a real network,
install services or touch HAOS. It read retained synthetic fixtures and
source-only local Git material.

## Git, provenance, reproducibility

- Original reviewed implementation: 3.0 commit
  48d20c763bcd3b2b2a57619ad2f07c5ec492fa7e.
- Current read-only 3.0 checkout at review:
  f6f625bdac1edb7b096c02f96b856536560ce6b6.
- Original Git blob SHA-256, native_intro_segment_probe.py:
  3c0ec7050f8158f9ae27e2a4f1d87eb0cfdee9e77ba9bca295b6ead0e70d886a.
- Original Git blob SHA-256, native_intro_mock_proxy.py:
  d0979817043144152f4a1bda8bdefd950335e3b5fcd6dac4209759397e09f3cd.
- Current source SHA-256, those scripts respectively:
  2cfec17b2c03593ebb3c6fe6de82742c966b34187b478f74b443931b9e773141
  and a57e779e30c487e4733808ba0f6e611eb9e7dea18ce4e3564a6acef5c20b2bdd.
  The later 3.0 deb3422 commit added HTTP 429/503/restart cases. Those
  postdate the ISSUE-20 19:38–19:39 AEDT original fixture; the review
  explicitly validates both original blob provenance AND the current
  extended scripts, without conflating their coverage.
- Exact source-safety patch SHA-256:
  81add33dc1881113158bd26804bc0089a1a158546b384b4b5355aa97011e7710.
- Exact pinned TheIntroDB 1.3.1.0 ZIP SHA-256:
  b50fe4192ca63a25f3f062b4e5373cbedc3892d339c5966ff441403e5c2df369.
- Both retained native fixture TheIntroDB.dll binaries SHA-256:
  346f8063085bc1732066dc683e476bbd223af3e1c4e68ee88155bfd0003dac7a,
  equal to the source-built DLL inside that same ZIP.
- Both four-second MP4 copies SHA-256:
  63b843509861764de0f3de6fa2f5dfe69f03d40238f74fcb4aba60a044e0d933.

Read-only script:
media_stack/sso/experience/review_intro_issue67.py

Execution:
PYTHONDONTWRITEBYTECODE=1 python3
media_stack/sso/experience/review_intro_issue67.py

Result: ISSUE67_INDEPENDENT_READONLY_RETAINED_EVIDENCE_PASS.

The verifier reads exact local fixtures under
/data/workspace/.media-30-native/native-intro-issue20-final-regression and
/data/workspace/.media-30-native/native-intro-issue20-private-final-regression,
checks all pinned input hashes, the source Git blobs, the installed DLL,
redacted Jellyfin startup/provider log markers, and the observed HTTPS proxy
events. It opens the actual persisted Jellyfin SQLite database with URI
mode=ro, verifies exactly one MediaSegments row of Type=5 and ticks
0..20,000,000 in each positive fixture, attached to the BaseItems row named
Synthetic Movie. It never reads admin-password, tokens or certificate keys.

## Evidence corroborated independently

| Native Jellyfin 12.4 fixture case | Recorded TheIntroDB attempts | Native persisted outcome |
| --- | --- | --- |
| Empty explicit library GUID set, toggles enabled | No API or analytics CONNECT | No segment before later positive test |
| Malformed library GUID set, toggles enabled | No API or analytics CONNECT | No segment before later positive test |
| Mixed valid+malformed GUIDs, toggles enabled | No API or analytics CONNECT | No segment before later positive test |
| Actual fixture library GUID, toggles enabled | One API CONNECT, one TLS GET, HTTP 200; three analytics CONNECT attempts **blocked** | One INTRO 0–2000 ms |
| Actual fixture library GUID, on-demand and analytics OFF | One API CONNECT, one TLS GET, HTTP 200; **zero** analytics attempts | One INTRO 0–2000 ms |

For all five runs, preserved native Jellyfin stdout logs contain the
actual TheIntroDbSegmentProvider invocation, Loaded plugin:
TheIntroDB 1.3.1.0, and Startup complete. The three malformed-scope
logs contain no metadata API-attempt marker. The two positives each contain
one metadata API-attempt marker. Both positive proxy observations record
GET /v4/media?tmdb_id=99887766&duration_ms=4000 over a locally terminated
HTTPS tunnel and one synthetic HTTP 200. The only other observed CONNECT in
every run is Jellyfin's unrelated repo.jellyfin.org:443 update check, refused
by the local proxy. Telemetry enabled produced three attempted analytics
CONNECTs, **not successful uploads**; disabled telemetry produced none.

The original probe sets the three negative-case booleans to true and uses
a real GUID for the positive-case whitelist. The reviewed plugin patch
changes first-boot on-demand/telemetry defaults to false, blocks malformed
library lists in provider, reporting and on-demand paths, and prevents a
selected show from escaping the explicit library whitelist.

## Reviewer findings

**Bounded PASS:** The retained source, exact pinned artifact, native
Jellyfin process logs, actual SQLite MediaSegments record and sealed proxy
event logs support the claimed scoped synthetic-movie positive and
three negative library-whitelist tests, and telemetry-off negative.

**No changes requested for the already-tested ISSUE-20 synthetic scope.**
The 3.0 code was not modified or rebuilt, and the retained tests were NOT
rerun. Native SQLite alone reflects the FINAL positive state, not an
independent before/after SQLite snapshot for each negative phase; original
test source requires an empty baseline on every phase, and the retained
negative native provider logs and proxy events are consistent with it.
These observations do not prove absence of every possible hidden network
attempt independent of the scripted user/network namespace; source shows
unshare -Urn + a non-forwarding loopback proxy, not a packet capture.

**Remaining STOP-SHIP:** No public TheIntroDB API/live backend or TV
episode metadata-identity response, no native episode/per-client playback,
no UI/browser/on-demand auto-event path, no full exact-head six-service
Nix/HAOS integration, Seerr/JE/Reco+/SSO, backup/upgrade rollback, or
physical WebKit/iOS/Tizen acceptance. ISSUE-35 429/503/restart evidence is
a separate 3.0 workstream and was not independently accepted by this
ISSUE-67 review. Retain native/privacy/security release gates and no live
deploy without explicit user approval.

**Queue result:** ISSUE-67 independent retained evidence review may be
marked DONE; parent 3.0 ISSUE-20 should retain REVIEW until its other
required reviews and coordinator release gates are resolved.
