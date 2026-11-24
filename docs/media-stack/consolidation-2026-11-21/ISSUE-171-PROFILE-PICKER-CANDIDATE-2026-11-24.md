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

26 offline tests assert two independent browsers, stale generation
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

## 2026-11-25 — pinned Jellyfin Web transport and Bonfire adoption update

Read-only public documentation and already cached pinned OCI assets, no
download, app account, deployment or hardware change.

### Pinned Jellyfin 12.4 Web: mixed credentials, incomplete coverage

DevLaptop Podman pinned Jellyfin 12.4 OCI manifest:
sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771.
Static inspection of its shipped minified Web bundles:

- node_modules.jellyfin-apiclient.bundle.js SHA256
  e1559b790ac04421e7ccb8e35d2476d8f144daf77c9aa5ddd241f59389bcd44b:
  ordinary API uses MediaBrowser Authorization; WebSocket openWebSocket()
  puts api_key=accessToken plus deviceId in URL; download uses api_key.
  getImageUrl/getScaledImageUrl build getUrl(path,options) without
  automatically adding auth; getUrl joins current serverAddress + path
  + provided parameters only. Artwork requests need NOT carry a marker.
- node_modules.@jellyfin.sdk.bundle.js SHA256
  8988720f0430c0eeea4e2bb48c2c457bd98f0bed6ce60b7f6a127fad3171f5e5:
  MediaBrowser Authorization and separate WebSocket URL handling.
- main.jellyfin.bundle.js pinned OCI SHA256
  c14f7003a27deb4720dc76472c3147ee7d97a86d8bac0e80c23dad7a9ec40db3
  (520920 bytes): direct stream and transcoding negotiation use
  ApiKey=accessToken in query. Server-returned StreamUrl, HLS manifests
  and redirects are NOT proven generation-preserving.

The DawnHA staged distribution's two API/SDK bundle hashes match the
OCI byte-for-byte; its main.jellyfin.bundle.js is ten bytes longer
(520930 bytes), SHA256
3fe3cfe3c7688c83b137e47e07b64b240b0506b8ac3a29bb64130aa253cb0ddc.
Its first/last 4096 bytes and exact ApiKey callsites match, but complete
main bundle integrity is NOT identical across these copies.

Existing jellyfin-ingress.conf removes Cookie and Authorization from
internal nginx auth_request, then replaces all client Jellyfin credentials
with a private broker token. nginx.conf strips api_key/ApiKey/apikey/
access_token/token parameters before forwarding. Therefore merely
putting a per-generation marker in the Web compatibility AccessToken
CANNOT identify every artwork, API, media or WebSocket request.

Recommended EXPERIMENTAL alternative: per-browser nonsecret
generation-scoped URL base, e.g.
/jellyfin/_profile_route/<opaque-generation>/..., selected at browser
bootstrap. The nginx internal auth subrequest must bind that exact
canonicalised generation to the **trusted** HA subject and a separate
server-issued Secure/HttpOnly browser session cookie; the path marker
is NEVER authority by itself and NEVER forwarded to Jellyfin.
Old-tab requests containing the old generation fail closed, including
image URLs without an access token. Reject missing/duplicate/encoded
markers. Scrub path segments from logs/referrers and disallow shared
caching of private images/media. Actual URL reachability for SDK,
server-returned StreamUrl, HLS segments, absolute URLs, service workers,
redirects, WebSockets and already-forwarded streams is still UNPROVEN.
Do not wire nginx or claim two-browser isolation until disposable
real Web playback and stale-tab tests pass. In-flight WS and streams
need explicit shutdown/fencing, not just initial auth_request.

### Bonfire v2.1.1: potential existing-account reuse

Official manifest https://github.com/AHouseOfBards/Bonfire/blob/main/manifest.json
reports Bonfire v2.1.1.0 (2026-11-20 04:31:01Z), targetAbi 10.11.0.0,
archive release v2.1.1/Jellyfin.Profiles.zip, MD5-shaped checksum
90c49d622a79a25539db6c8a24ed7991 (NOT independently verified
SHA256). Its fix notes explicitly mention videos failing to play in
Jellyfin Media Player after profile switch; playback regression
acceptance must be version-specific.

Public upstream v1.7.2.1 pre-release notes (2026-11-07) explicitly
describe making an existing account into a profile and choosing
whether deleting that profile later preserves its Jellyfin account:
https://github.com/AHouseOfBards/Bonfire-JellyProfiles/releases
This is positive evidence of an adoption/convert feature, not proof
that v2.1.1 preserves *our* managed immutable IDs, history, parental
permissions and active client tokens. The public developer API documents
create/update/delete/switch but not the conversion API or its exact
semantics; verify the actual 2.1.1 package UI/code and conversion+
rollback on disposable existing users first.

Official clients documentation:
https://github.com/AHouseOfBards/Bonfire/blob/main/docs/clients.md
documents Jellyfin Web and iOS WebView full UI, Tizen requiring a
loader in a patched/re-signed client, Android TV PIN login hardware-
confirmed, Swiftfin/Roku PIN list hardware-unconfirmed, and Moonfin
home-picker beta. Developer API describes hidden native Jellyfin
accounts, policy reapplication on profile open and potential account
deletion when deleting a profile:
https://github.com/AHouseOfBards/Bonfire/blob/main/docs/developer-api.md

Decision unchanged: prefer Bonfire only for directly supported native/
Web clients after isolated identity adoption and policy tests. HA Web
must keep real Jellyfin bearer **server-only**: Bonfire client switch
returns real bearer incompatible with current HA broker security.
Investigate scoped proxy URL generation (not token-only headers);
if that experiment fails, retain one active profile per HA subject
rather than silently claiming independent browser isolation.

### Executed pinned getUrl() base-path proof (bounded; 5 PASS)

On devLaptop, extracted the actual 222-byte getUrl() function from
the pinned Jellyfin12.4 apiclient bundle SHA256 e1559b79..., with
no modifications. Evaluated that exact function in the previously
staged Seerr3.5.2 Node runtime, using rootless Podman --network none,
--read-only, no published ports, no user accounts or live services.
Set _serverAddress to a synthetic generation-scoped ingress base:
/api/hassio_ingress/fixture/jellyfin/_profile_route/generation-2

All five representative calls preserved that base prefix:
1. /Users/Me (generic authenticated API): PASS
2. Items/ABC/Images/Primary?quality=85 (artwork, no token): PASS
3. socket (legacy WebSocket URL base): PASS
4. /Videos/ABC/stream.mp4?ApiKey=nonsecret-marker: PASS
5. Items/ABC/Download?api_key=nonsecret-marker: PASS

This is actual shipped client JS execution for URL generation, unlike
a synthetic hand-written getUrl() replacement. It does NOT exercise
the entire Web client, server-returned StreamUrl, HLS relative segment
links, nginx canonicalization, response rewriting, Javascript URL
caches, native video playback, WebSocket upgrade lifetime or
the inter-tab/in-flight generation switch race. Keep the proxy
candidate UNWIRED until those end-to-end cases are proved.

### 2026-11-25 independent ISSUE171 source review correction

3.0 reproduced three failures in the UNWIRED f04d6af candidate:
expiry during a policy callback could still return a bearer; a reentrant
profile switch inside the URI guard could return the NEW user's token
to the old generation; and explicit False from the URI validator was
ignored. Candidate authorization now captures the original immutable
identity/token/generation/device, checks URI guard False as denial, and
rechecks complete session state and monotonic TTL after callbacks before
returning ONLY the captured original token. On any mismatch it fails
closed and attempts to revoke the affected browser token. Three new
adversarial tests reproduce these cases: timeout mid-callback, reentrant
old Alice to new Bob switch, and explicit False guard. 23 total candidate
tests pass. None of this solves an already forwarded native bearer,
long-running stream or WebSocket, global process I/O lock, or future
per-browser Web/nginx integration.

### 2026-11-25 — switch resurrection after profile revoke or expiry

Further adversarial testing found three additional flaws in the UNWIRED
browser-profile candidate at the start/end of switch():

1. A trusted target-profile resolution callback could synchronously
   call revoke_profile(current) (RLock is reentrant). The original
   code then continued the switch and resurrected the revoked browser.
2. The backend issue callback for the replacement Jellyfin token could
   similarly revoke the prior profile while the original session was
   deliberately inactive for rotation, and the code would reactivate
   it under the new profile.
3. Backend login could outlast the original browser TTL, yet the
   switch reset the expiry and returned a newly live session.

Reproduced all three with 3 new unit tests (all failing before fix).
Added an incrementing per-browser revision bumped on expiry, logout,
pruning and profile revocation. A switch validates its original profile,
generation, identity, revision and unexpired state after target
authorization, before logging out the old token. It then records a
transition revision and requires that the inactive entry, original
identity, revision and ORIGINAL TTL are unchanged after backend
issuance and final policy resolution; a failure revokes the newly
issued token and NEVER reactivates the original session. All 26
focused tests now pass.

This only protects the UNWIRED in-process state machine. It does NOT
solve the real HTTP proxy crossing from auth_request to streaming
upstream, stale WebSocket lifetimes, inter-process state, or real
Jellyfin Web/Bonfire identity compatibility. Release remains gated.
