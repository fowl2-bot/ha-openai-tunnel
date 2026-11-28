# ISSUE-171 · Bonfire evaluation for Media 3.1

**Decision: REUSABLE-INTEGRATION for a disposable evaluation.** Use
Bonfire Linked Accounts on the direct Jellyfin path to test the startup
picker with existing non-admin users. Use the existing broker-owned
picker and **Profiles & devices** entry on the Home Assistant (HA)
path. Bonfire's switch endpoint hands the client a Jellyfin bearer, so
it cannot serve the HA picker. The HA broker remains the authority
for profile creation, ownership and Web session selection. A direct
link is optional and requires separate consent.

This is a recommendation for the next controlled test. Product rollout
is gated. If Bonfire injection cannot be kept off HA-served responses
from the shared backend, evaluate it on a separate disposable instance
and keep the stock direct client for the shared service.

## Provenance and evidence

| Item | Evidence |
| --- | --- |
| Upstream | [AHouseOfBards/Bonfire](https://github.com/AHouseOfBards/Bonfire). The [Bonfire-JellyProfiles URL](https://github.com/AHouseOfBards/Bonfire-JellyProfiles) redirects to that repository. The evaluation uses [v2.1.1](https://github.com/AHouseOfBards/Bonfire/releases/tag/v2.1.1) at commit [`ad536d51295c5f5c970dbfd0c24ee82fb87572c0`](https://github.com/AHouseOfBards/Bonfire/commit/ad536d51295c5f5c970dbfd0c24ee82fb87572c0). |
| License | [MIT at the pinned commit](https://raw.githubusercontent.com/AHouseOfBards/Bonfire/ad536d51295c5f5c970dbfd0c24ee82fb87572c0/LICENSE). Carry the copyright and permission notice if redistributing the software or substantial portions. This evaluation copies no upstream code. |
| Published ZIP | `Jellyfin.Profiles.zip`, 2,745,978 bytes, SHA-256 `77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be`, matching the publisher digest in the prior audit. CRC passed and the single DLL was 5,297,152 bytes. Tag and artifact are independently pinned. A reproducible build from the tagged source is unproven. [Prior artifact and source audit](BONFIRE-211-ACCOUNT-OWNERSHIP-AUDIT-2026-11-25.md) |
| Actual native load | Official DLL loaded as 2.1.1.0 with ABI 12.4.0.0 on `jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771` in a rootless network-none pod. Public information and script returned 200. Protected startup, list, links and status returned 401. Bonfire was off by default and the startup wizard was incomplete. Individual probes ran. The end-to-end wrapper lost its remote job. [Native evidence](BONFIRE-211-JELLYFIN-124-NATIVE-LOAD-2026-11-25.md) |
| Security | The [upstream security page](https://github.com/AHouseOfBards/Bonfire/security) advertises private reporting, fixes on current stable and beta, and showed zero published advisories when checked for this report. Treat that as disclosure metadata. The prior audit checked six exact source hashes and link/switch/conversion behavior. [Pinned account controller](https://github.com/AHouseOfBards/Bonfire/blob/ad536d51295c5f5c970dbfd0c24ee82fb87572c0/Controllers/ProfilesController.Accounts.cs), [pinned switch controller](https://github.com/AHouseOfBards/Bonfire/blob/ad536d51295c5f5c970dbfd0c24ee82fb87572c0/Controllers/ProfilesController.cs), [pinned switch authorization](https://github.com/AHouseOfBards/Bonfire/blob/ad536d51295c5f5c970dbfd0c24ee82fb87572c0/Controllers/ProfilesBaseController.cs) |

All 19 prior attempt summaries and the available ISSUE-171 comments and
notes were reviewed. The comparison starts at
`fcc4f0dc2d13bcac1d440f5e1bc5dcedfe258a6e`, which already records the
provisional Bonfire direction and defers StreamFlix pending matching
source. The existing evidence covers durable Add Profile intent and
recovery at source/host level, stock Web menu routing at nginx/HTTP
level, and the unwired picker with a per-lifetime route nonce and
generation. The most recent transport fixture printed 43/43 observer
assertions and 16/18 native assertions before timeout. The wrapper and
authenticated playback gates are open. [StreamFlix comparison](ISSUE-171-STREAMFLIX-EVALUATION-2026-11-26.md),
[Add Profile journal](ISSUE-171-IDEMPOTENT-ADD-PROFILE-2026-11-25.md),
[Web menu HTTP evidence](ISSUE-171-WEB-MENU-NGINX-NATIVE-HTTP-2026-11-25.md)

## Functionality matrix

| Capability | Stock Jellyfin 12.4 | Bonfire 2.1.1 direct clients | Existing HA Web / native 3.1 paths |
| --- | --- | --- | --- |
| Pick or switch from home | Standard user sign-in and client account switching | Upstream documents startup and manual picker, including Linked Account tiles, on server-served Web and supported wrappers | Stock Web has a **Profiles & devices** navigation candidate. The server-rendered **Who's watching?** candidate is unwired. Native clients keep their own sign-in. |
| Add and edit profiles | Admin Dashboard manages native users, portraits, libraries, parental rules and passwords | Web overlay can create/manage plugin sub-profiles, including avatars and PINs, or link an existing native account. Creating a sub-profile adds a separate account the HA registry does not own. | HA Add Profile creates a native non-admin account through the existing creator-bound journal and management page. The picker links to that page. Inline creation, avatar editing and PIN parity have no 3.1 acceptance evidence. |
| Existing identity and history | User data and policy belong to the native account | Linking preserves the existing UID, password/provider and existing sessions at link time. Switching uses the target UID and its policy. Verify history continuity and policy enforcement in enabled mode. | The trusted HA subject resolves through the private registry to a verified, creator-owned non-admin UID. Native TV/iOS continuity requires pairing to that exact UID. |
| Direct Jellyfin Web / iOS | Web and Jellyfin Mobile for iOS support native Quick Connect. iOS browser reachability was reported on the disposable setup screen. | Upstream claims full Web and Jellyfin Mobile (iPhone/iPad WebView) overlay and management. Native Swiftfin is a distinct client with sign-in-list support and saved-session PIN limitations. Actual switch, sign-out and fresh sign-in are unverified here. | HA app WebView/Safari ingress and Jellyfin Mobile direct sign-in are separate tests. HA session state must stay out of direct-client auth. |
| Samsung Tizen | Existing plan stages the pinned vanilla 12.z WGT for the Q70A offline. Actual Quick Connect and playback await hardware acceptance. | The packaged Web bundle requires a Bonfire loader in the WGT. This is a different artifact and remotely loads the server's plugin script. Upstream coverage does not validate the project build, D-pad, playback or account changes. | Keep the vanilla WGT baseline. A loader variant needs separate provenance, signing review and explicit user approval for any hardware path. |
| Other apps | Normal native accounts. Quick Connect availability depends on app/version. | Upstream lists full support for Jellyfin Android, Media Player and LG webOS 4.5+. Android TV, Roku, Swiftfin, Findroid and Wholphin have partial sign-in-list support. Aster has a native integration. Moonfin's optional beta picker omits linked accounts. | No additional native client claims. Keep optional sign-in-list/provider modes outside this evaluation. |
| Session end and rollback | Native device sessions have their own lifecycle | Switch may optionally end the caller's prior single session. Unlink deletes the relationship. The fate of sessions obtained through the link is a separate test. | HA logout, expiry and unlink must deny broker Web sessions and leave unrelated native devices valid. Seerr remains a distinct authorization path and `/seerr/*` stays 503. |

[Jellyfin user management](https://jellyfin.org/docs/general/server/users/adding-managing-users/),
[Jellyfin Quick Connect](https://jellyfin.org/docs/general/server/quick-connect/),
[Bonfire pinned client matrix](https://github.com/AHouseOfBards/Bonfire/blob/ad536d51295c5f5c970dbfd0c24ee82fb87572c0/docs/clients.md),
[Bonfire pinned Tizen and injection behavior](https://github.com/AHouseOfBards/Bonfire/blob/ad536d51295c5f5c970dbfd0c24ee82fb87572c0/docs/troubleshooting.md),
[3.1 identity handoff](HANDOFF-3.1.md),
[Tizen baseline](../parallel-2026-11-19/workers/tizen/STATUS.md)

## Threat model and required controls

| Failure | Required control and proof |
| --- | --- |
| HA profile selection impersonates another user | Verify the Supervisor peer and trust only its immutable HA subject. Resolve an opaque selector under that subject's creator-owned registry to a currently enabled non-admin UID. Apply this on creation, switch, pairing and every protected route. Validate Origin and one-use CSRF for mutations, reject ambiguous fields/cookies/paths, and keep existing HA admin checks until a playback/management permission split is independently approved. |
| Bonfire takes over Web auth or exposes a bearer | The direct switch response contains a real Jellyfin bearer. Keep plugin JS and REST flows out of HA ingress. Confirm behavior on actual forwarded HTML, static resources and redirects, since the plugin injects while serving HTML. The broker sends only its existing compatibility marker and an opaque session cookie to HA Web. Check request/response bodies, redirect and HLS URLs, WebSocket URLs, browser storage and logs for native credentials. The existing server-only Enhanced/Reco+ package contract cannot classify Bonfire as a server-only plugin. |
| Old browser tab, cache or socket survives a switch | Scope requests to trusted subject, opaque cookie, lifetime nonce and current generation. Validate at forwarding and define cutoff for active media and WS. New lifetimes and restarts invalidate prior URLs. Cookie jars must be independent. Tabs sharing a jar may switch together, with stale routes denied. Verify that relative and absolute URLs, artwork without auth markers, SDK base URLs, redirects, worker/cache behavior and streaming all keep the binding. Require fail-closed behavior across workers, logout, unlink, disabled users and backend failure. |
| Household link grants more access than intended | Link only explicit consenting non-admin test accounts. The native password proof is checked at link time and is not stored by the link record. A linked non-admin without a Bonfire PIN can be selected by anyone already authorized for that switcher. Test management and target PIN rules. Until unlink proves what happens to already-issued sessions, require a precise direct-session revocation or reject rollout. Reject administrator links in the proposed scope. |
| Competing create/link paths orphan or alter accounts | Preserve the canonical durable create journal and immutable UID binding through retry, restart and concurrent submissions. Unknown native POST outcomes require trusted recovery. Treat linking as a separate explicit step after a verified create and retry/revoke the link independently. Exclude Make Profile conversion from the plan because it changes provider/password, hides the user and revokes all native sessions. Preserve native accounts, history and policy during rollback. |
| Cross-user library, history or Seerr requests | Verify distinct policy and history with synthetic restricted libraries and shared media. Require each Quick Connect challenge to resolve to the intended verified native UID. Keep Seerr user attribution and cookies bound to validated identity and independent session authorization, with no administrator fallback. ISSUE-14 owns native Seerr acceptance. |

[Bonfire detailed source audit](BONFIRE-211-ACCOUNT-OWNERSHIP-AUDIT-2026-11-25.md),
[3.1 security gates](SECURITY-GATES-3.1.md),
[Server-only package contract](../parallel-2026-11-19/server-only-package-contract.md)

## Scoped implementation and disposable acceptance plan

1. **3.1 owner and 3.0 first review this evaluation at the published
   head.** Keep the existing broker implementation and direct client
   baseline. The first UI slice is startup selection from the existing
   owner-filtered picker and discovery of canonical Add Profile from
   the picker and Jellyfin home menu. Return to the correct HA route
   after a successful create. Keep reusing the existing journal, route
   nonce and stock menu work. Any eventual inline creation must use the
   same broker operation and permission checks.
2. **Use the ISSUE-13 runner process after operator authorization.**
   Record exact app, plugin and fixture revisions. Use disposable
   volumes, synthetic admin for setup, Alice and Bob as non-admins,
   A1/A2 separate browser contexts for Alice and B for Bob, and two
   test libraries with different rights. Use approved private access
   only. Coordinate bootstrap and teardown with 3.0. The existing
   fixture is pending operator setup/native acceptance. No fresh runner
   or device path is required for this report.
3. **Prove direct Web first.** Confirm stock baseline, then enable the
   pinned plugin in the disposable fixture. Exercise startup and manual
   selection, consent/PIN, existing UID and native sign-in continuity,
   avatar/profile display, differing library/parental rights and
   history/favourites. Check unlink and switch with and without ending
   the previous session. Prove unrelated tokens remain valid and access
   obtained by a withdrawn link can be ended. Disable the plugin and
   restart, then verify native sign-in and account/policy continuity.
4. **Prove HA Web independently.** Bind the existing candidates to an
   isolated adapter after review. Exercise creation via home and
   picker, including concurrent/retry and ambiguous native outcomes.
   Run a real Web client across A1, A2 and B with restricted items,
   artwork, playback ranges, HLS playlists/segments and WebSocket
   upgrade/closure. Test switch while streaming, stale tabs, expiry
   and restarts, Web logout and native token survival. Require
   denial before new protected bytes or socket messages are served
   after cutoff. Record sanitized evidence of no native bearer or
   Bonfire injection crossing HA.
5. **Validate clients and cleanup.** Test Safari/HA WebView and Jellyfin
   Mobile for iOS separately once approved, including background/resume,
   switch/sign-out, Quick Connect, and progress continuity. Record
   Swiftfin separately if in scope. Leave Tizen acceptance deferred
   until explicitly authorized. Test the vanilla WGT first if approved,
   with a separately reviewed loader artifact only if needed. Confirm
   direct navigation, profile identity, D-pad/back, playback/resume,
   logout and rollback. Remove the exact disposable fixture and
   temporary routes through ISSUE-13 ownership and verify teardown.

### Release gates

- **Open — authenticated Bonfire:** explicit link consent, PINs, UID/policy
  continuity and revocation demonstrated at the pinned release with a
  successful full run and cleanup. Stock sign-in remains usable after
  disable/restart.
- **Open — actual HA Web:** approved identity adapter, correct same-origin
  routing and scoped session lifecycle, real HLS/WS cutoff, negative
  cross-user/cache tests, and zero browser exposure of native tokens or
  plugin injection.
- **Open — client and Seerr:** iOS and any claimed Tizen behavior verified
  on the approved targets. ISSUE-14 verifies three independent native
  Seerr sessions, authorization, CSRF and selective logout before Seerr
  is enabled.
- **Open — promotion:** independent exact-head review, 3.1 owner and 3.0
  approval, exact artifact review, current backup and rehearsed rollback.
  Rollback must preserve native user IDs, history and permissions.
  No code or deployment changes are part of this evaluation.
