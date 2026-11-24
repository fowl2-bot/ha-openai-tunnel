# ISSUE-171: Netflix-style profiles, HA browser identity and Bonfire integration

Date: 2026-11-24 AEDT. Scope: isolated/offline identity investigation and
UNWIRED candidate. Do not publish this implementation as working UI.

## Decision

**Use a broker-owned profile picker for HA-ingress Jellyfin Web; investigate
Bonfire for direct native clients separately.** Do not install Bonfire or
give its client-visible Jellyfin bearer to HA's existing proxy. This is a
compatibility recommendation, not a claim that Bonfire itself is insecure.

The existing broker (media_stack/sso/jellyfin-login.py):
- Persists creator-owned Jellyfin profiles as immutable real Jellyfin
  accounts so playback/favourites/history remain separate.
- Keys WEB_SESSIONS by trusted HA subject *alone*. A second browser of
  the same HA user replaces the first browser's token.
- Returns a constant, nonsecret compatibility AccessToken to Jellyfin
  Web, with the real nonadmin Jellyfin token private to the broker.
- Uses nginx auth_request to authorize generic Jellyfin paths from
  trusted HA subject. Browser Cookie/Authorization is currently stripped
  at the auth boundary. Thus a profile switch cannot distinguish
  independently selected browsers, and old tabs can silently operate
  under the newly selected profile after a switch.

This is compatible with a **single global Web identity per HA subject**,
not independent Netflix-style profiles on phones/tablets/browsers.

## Prior art / source verification state

- Public Bonfire manifest was previously examined by the project:
  AHouseOfBards/Bonfire v2.1.1.0, dated 2026-11-20, published package
  Jellyfin.Profiles.zip, targetAbi 10.11.0.0. Reported manifest checksum
  90c49d622a79a25539db6c8a24ed7991 is NOT a verified SHA256.
- Previously examined plugin docs describe creating/editing profiles,
  avatar/PIN support, optional Who-is-watching screen, and a switch API
  that returns a **real Jellyfin profile token** to the client.
- Read-only prior analysis found Web and Jellyfin iOS WebView support;
  Samsung Tizen requires a patched/re-signed WGT loader, and Swiftfin
  native support is a distinct sign-in path. Moonfin now has upstream
  integration reports, but no tested device version here.
- Independent pin of the exact v2.1.1 source commit, archive digest,
  artifact signature, adoption of *existing* Jellyfin users, Jellyfin
  12.4 compatibility, PIN controls and profile delete lifecycle has
  **NOT** been completed. Do not infer an existing-user adoption
  endpoint from a general create-profile description.
- Never blindly create/delete Bonfire-managed Jellyfin accounts:
  current immutable per-household user IDs/history are already owned
  by the HA creator and may have independent TV/iOS native sessions.

| Feature | Bonfire/direct clients | HA Web broker path |
|---|---|---|
| Who-is-watching and in-home switch | Candidate, verify client build | Design as trusted HA picker |
| Add/edit profile and avatar/PIN | Candidate, verify adoption/lifecycle | Creator-authorized broker; no arbitrary Jellyfin UID |
| Separate media history and resume | Native accounts, verify rights | Retain existing stable Jellyfin IDs |
| Tizen home picker | Patched/re-signed client required | Not solved by HA Web proxy |
| Jellyfin iOS WebView | Prior docs report compatible | Needs HA ingress cookie transport validation |
| Swiftfin/native | Independent native login/profile list | Never revoke native device tokens |
| Session bearer | Plugin may return real bearer to browser | Server-only native token, browser sees opaque compatibility marker |
| Multiple browsers, same HA subject | Native session support to test | Existing implementation fails; new per-browser handle required |

## Candidate source, not connected to nginx/HAOS

media_stack/sso/experience/browser_profile_session_candidate.py
contains a self-contained server-side per-browser session registry:
- Browser handle: CSPRNG-generated opaque random identifier, intended
  to be set **only** as secure, HttpOnly, appropriately scoped cookie
  by future trusted HA ingress. It must not be supplied as Jellyfin
  bearer. Subject is ALWAYS from Supervisor-trusted ingress.
- Browser session: (trusted HA subject, creator/explicitly delegated
  profile key, *verified* stable Jellyfin user ID/name, private
  Jellyfin bearer, generation, expiry, CSRF token).
- Profile switch: requires current subject + handle + generation +
  anti-CSRF token; revalidates profile ownership/policy, first
  invalidates/attempts to revoke only the old browser token, then
  issues and postvalidates the new private token. On a logout, login
  or postflight membership failure, this browser remains denied.
- Backend authorization: requires exact subject, handle AND
  generation; revalidates creator/account policy and per-request
  Jellyfin user URI, rejecting stale tabs and changed identities.
- Existing native sessions and other same-HA browser handles are
  untouched. The native Jellyfin device identifier is separately CSPRNG-derived
  from the broker session handle, never from a browser deviceId label.
  Closed/expired browser bindings are reclaimed and stale bearer tokens
  revocation-attempted under the broker lock.
- A durable default HA identity link remains a default,
  not a global assignment silently changed by the picker.
- This candidate accepts callback implementations for trusted
  membership, Jellyfin QuickConnect token issue and native logout.
  They must remain server-only. It is NOT a production broker and
  currently holds remote calls under a process-wide lock.

20 offline tests assert two independent browsers, stale generation
denial (including generic /Users/Me, media and WebSocket-like paths),
cross-HA handle mismatch, denied unowned profile and wrong CSRF,
backend logout/login failures, postflight policy revocation, expiry,
targeted logout and no cross-browser/global revocation.

## Must prove before wiring ANY route

1. **Web transport**: Show a reliable generation proof is attached to
   every authenticated request originating from Jellyfin Web, including
   /Users/Me, media images, PlaybackInfo, HLS/playback byte ranges,
   WebSockets, artwork downloads and background fetches. A header/
   URL marker that is stripped, omitted, cached or leaked is not a
   stable security boundary. Opaque marker must never reach Jellyfin
   or logs/referrers; missing/duplicate/encoded markers fail closed.
2. **Tabs**: Same-origin tabs share cookies/storage. Session cookies
   alone CANNOT fence stale tabs; generation-aware client requests or
   strict forced reload/connection teardown are mandatory. In-flight
   streams and WebSocket upgrades require explicit termination/recheck
   semantics; the candidate does NOT solve already-forwarded requests.
3. **CSRF and cookie policy**: Trusted HA user identity is always
   revalidated by nginx/Supervisor; use secure HttpOnly SameSite cookie
   with scoped path over HTTPS. Implement and prove single-use/rotating
   CSRF on switch and create actions; do not use browser deviceId
   or untrusted profile IDs as authority.
4. **Membership and parental policy**: No create/delete/switch to
   another HA user's account without an explicit reviewed delegation.
   Check real Jellyfin account Policy.IsDisabled/IsAdministrator and
   managed immutable name on issuance AND authorization. PIN cannot
   substitute for parent/admin policy. Never silently delete history.
5. **Seerr**: Bind CSRF-enabled *real* Seerr session to the selected
   Jellyfin profile with the same per-browser generation; revoke old
   Seerr binding on switch before allowing new requests. ISSUE-14
   native two-user role176 tests are separately STOP-SHIP.
6. **Recovery and performance**: Multi-process workers require a
   shared atomic store rather than per-process in-memory maps;
   cancellation/race handling for native logout, reconnect, expiries,
   browser crash, restart and session cap must be proven. No token
   persistence or exposure to browser/javascript.
7. **Client capability matrix**: Test actual Jellyfin Web version and
   Bonfire2.1.1 source+archive separately; do not ship a patched
   Samsung/Tizen WGT without a distinct device approval.

### Recommended smallest release sequence

(1) Pin Bonfire2.1.1 source and independently prove existing-user
adoption without creating/deleting or changing current owner rights.
(2) Verify full Jellyfin Web transport marker propagation in a
disposable native browser/proxy, including HLS, images and WebSockets.
(3) Only if that proof succeeds, wire broker-owned per-browser cookies,
switch UI, profile creation and Seerr generation revocation behind
an OFF-by-default option. (4) Independently review two browsers/tabs,
child PIN/permissions, history separation, Tizen/iOS, then release.
Do not ship this session-store candidate by merely copying code.
