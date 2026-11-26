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

### 2026-11-25 — reentrant native logout and session cleanup

Independent 3.0 coordination review reproduced a concrete KeyError
in 62c2f63's UNWIRED BrowserProfileSessions._prune(): after expiry,
native revoke(token,device) can synchronously call open(), which
reenters _prune under the RLock and removes the same expired entry.
The outer function then revokes twice and raises KeyError when deleting
the already-removed handle. This is robustness/availability, not a
demonstrated production bypass.

Added five adversarial regressions that failed before their fixes:
- Nested open() during ordinary expired-session pruning must not
  cause KeyError, double logout or rejection of new valid sessions.
- If native logout reports an error *after* opening a nested session,
  pruning must still preserve that new session, with the original
  invalid.
- Direct authorization of an expired session must unlink it before
  invoking revocation; otherwise its callback reenters pruning and
  logs out the same bearer twice.
- Explicit browser close/logout must unlink before the native callback.
- Creator profile revocation must unlink each matching session before
  invoking the native callback and iterate a snapshot, since native
  callbacks can create new browser sessions and mutate the registry.

All five new tests and the prior 26 focused browser-session tests pass
(31 total). All cleanup paths now remove broker authority before
invoking native logout. Revocation failure remains fail-closed at the
broker, but cannot guarantee an external Jellyfin token was killed
when Jellyfin itself is unavailable. Native per-token revocation
reconciliation remains an integration/release requirement.

The candidate is still UNWIRED. No app/ingress, HLS, WebSocket,
production account, HAOS or live Jellyfin session was changed.

### 2026-11-25 — additional reentrant capacity and whole-profile invalidation

Independent source-only 3.0 review identified two more fail-closed
invariants. The in-memory callback provider can reenter open() while
an outer open() is issuing a backend bearer, bypassing a previous
max_sessions=1 capacity check. A multi-browser revoke_profile() must
also invalidate ALL matching browsers before any native logout callback
can open or access sessions; sequential invalidation left another old
browser accessible during the callback.

Two new adversarial focused tests reproduced both issues before
correction. open() now rechecks capacity after native token issuance
and the membership postflight, revoking the unadmitted new bearer on
overflow. revoke_profile() now snapshots and unlinks ALL matching
sessions before invoking any native callbacks, while a short-lived
per-profile revoking set rejects same-profile reissue during the
revocation callback. A reentrant nested revocation is a no-op; the
set is cleared in finally. Other profiles under the same HA subject
remain eligible. Total focused UNWIRED candidate tests: 33 PASS.

Further read-only peer inspection of the cached Jellyfin 12.4 Web SDK
reported SDK basePath propagation in generated URL paths and image
getUri; however main playback paths may consume server-supplied
StreamUrl/Path verbatim, and the existing proxy's fixed $app,
proxy_redirect and sub_filter paths are currently incompatible with
generation-scoped routing. The registered service worker has a
clients.openWindow("/") navigation path. These are *source hypotheses*,
not verified real playback or WebSocket browser behaviour. Do not
wire the profile picker until canonical paths and all HLS/WS/redirect
escape cases are exercised end-to-end in a disposable browser.

### 2026-11-25 — real nginx 1.28 + Jellyfin 12.4 scoped-prefix runtime smoke

Executed genuine HTTP transport through official nginx:1.28-alpine
(manifest SHA256 0dcc88822d45581e65ae329f8be769762bf628d3b2bb7d2a077d4aa5c98b30e3)
and exact pinned Jellyfin12.4 OCI (manifest SHA256
fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771).
Both services ran in rootless Podman --network none on devLaptop WSL2,
no published ports, production accounts, media mounts or HAOS changes.

Actual results:
- Matching synthetic g1 or g2 browser-cookie and URL generation:
  HTTP 200 at /System/Info/Public. Old g1 path with g2 cookie:
  HTTP403; missing cookie HTTP403.
- Jellyfin /web/, /web/index.html, main Web JS and actual apiclient
  bundle: HTTP200 under generation-prefixed paths. Actual index HTML
  references its script/manifest/icon files using relative paths.
- Native Jellyfin protected HLS endpoint without a real account:
  HTTP401. This does NOT prove playback or HLS segment retrieval.
- Initial naive nginx location accepted g%31 and %67%31 encoded
  generation aliases as HTTP200: nginx location matches normalized
  $uri. Fixed by comparing raw-generation derived from $request_uri
  to normalized generation capture. Encoded aliases and encoded path
  traversal now HTTP400; literal generation still HTTP200.
- Direct native Jellyfin WebSocket Upgrade handshake without a user
  returned HTTP403; matching proxy likewise403 and stale proxy403.
  This does NOT prove authenticated 101 Upgrade or socket termination.

Added reproducible native-scoped-proxy-smoke.sh and
native-scoped-proxy.nginx.conf: both explicitly TEST ONLY and not
wired to HAOS. Script requires already cached immutable OCI images,
checks rootless Podman, creates an independent disposable network-none
pod and native service containers with no host mounts, waits for THREE
consecutive HTTP200 responses on both generation bases, runs 15 real
HTTP assertions and cleans up the temporary pod in EXIT trap.
First automation attempt briefly encountered a 502 during cold
Jellyfin initialisation; after stronger readiness polling,
15/15 runtime assertions PASS, exit0; no test pod left running.

The synthetic cookie label is NOT a security control equivalent
to real Supervisor-authenticated HA identity, a broker private session,
profile generation and per-request URI permission checks. Fixture strips
browser Cookie, Authorization and X-Api-Key to the native backend.
Further native E2E work must verify server-supplied StreamUrl, redirect
rewrites, HLS playlists/segments, WebSocket101/close and in-flight
stream fencing under REAL distinct browser identities, without
copying this synthetic config into production.

### 2026-11-25 — Bonfire v2.1.1 exact tag and release binary validated

The earlier "v2.1.1 adoption API / archive checksum unverified" caveat
is now partially resolved by exact immutable source/archive inspection.
Pinned v2.1.1 Git tag resolves to
ad536d51295c5f5c970dbfd0c24ee82fb87572c0. GitHub's official
2,745,978-byte Jellyfin.Profiles.zip has SHA256
77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be;
upstream manifest MD5 90c49d622a79a25539db6c8a24ed7991 matches;
ZIP CRC valid and one 5,297,152-byte Jellyfin.Profiles.dll entry.

Two distinct features matter:
- Linked Accounts (POST accounts/links/add or admin/links) retains the
  existing Jellyfin UserId and credentials/sessions. It grants a
  household switcher tile for that account and supports explicit
  unlinking. No conversion or native user mutation in the linking
  route. Its Web Who's-watching overlay includes linked cards.
- Make Profile (POST admin/make-profile) preserves user ID/history
  but deliberately rotates password to an unknown value, revokes all
  existing sessions, hides the account and changes login provider;
  rollback requires another credential transition.

Also: separate *Moonfin beta folder-based picker* does not show linked
accounts, even though the ordinary Bonfire Web overlay does.
Linked nonadmin accounts with no PIN can be entered from the linked
household switcher without new password entry; administrators require
PINs. This is a durable cross-account authorization grant and needs
owner consent and explicit removal. Bonfire's switch endpoint returns
a real native Jellyfin bearer, which remains unsuitable to pass to
our HA Web broker's browser-facing layer.

Source audit script pins six exact tag file SHA256s plus tag commit,
verifies behavioral guard strings, and validates the published ZIP
digest and archive structure. Full findings and caveats:
BONFIRE-211-ACCOUNT-OWNERSHIP-AUDIT-2026-11-25.md.

No Bonfire plugin was installed or run, no account was converted/
linked. Real Jellyfin12.4 runtime compatibility, native UI and HA
browser generation/Seerr 2-user acceptance remain STOP-SHIP.

### 2026-11-25 — observing-upstream token-boundary red-team (native nginx)

Coordinated peer source review after 72d0c6d found that the original
synthetic test-only nginx route forwarded raw query arguments and all
unspecified browser headers, so its comment that credentials were
stripped was incomplete. This is a concrete vulnerability in
the *test fixture*, not evidence of leaking real production accounts.

Reproduced with actual official nginx1.28 inside rootless Podman
--network none, using an ordinary Node HTTP observing backend
(staged cached Seerr3.5.2 OCI; no real user accounts): a
synthetic ApiKey=synthetic-secret reached the backend in its URL and
X-Emby-Token: alternate-test-value reached the backend as a
forwarded header. The synthetic Authorization and Cookie were
successfully stripped.

Changed only native-scoped-proxy.nginx.conf (still TEST ONLY):
- proxy_pass_request_headers off rejects wholesale propagation of
  unreviewed alternate authentication headers, with a narrow
  explicit allowlist of Host, Accept, Range, If-Range,
  Content-Type/Length, and required WebSocket Upgrade/Key/Version.
- Vanilla nginx core cannot safely remove unknown credential query
  values while preserving arbitrary Jellyfin query parameters. This
  fixture now fails closed HTTP400 on case-insensitive common native
  bearer query keys (ApiKey, api_key, apikey, access_token,
  token, Authorization, X-Emby-Token, etc.) and percent-encoded
  parameter NAMES. Harmless percent-encoded query VALUES remain
  supported. This deliberately makes real Jellyfin Web requests
  carrying even placeholder ApiKey fail: a future production broker
  must replace these credentials safely, not copy this test-only rule.
- Early server-level guard rejects any percent-encoded raw PATH
  byte before nginx's normalised location selection; encoded
  traversal escaped the scoped location and returned HTTP404 in an
  earlier candidate test before this guard, now HTTP400.
  This is restrictive and may also reject legitimate encoded image
  paths; it is a test boundary, not production URL policy.
- Retains separate exact generation validation against raw
  request_uri and a synthetic cookie, but the cookie is NOT HA SSO
  authority, so user impersonation, duplicate cookies, cross-origin
  CSRF and real browser rights remain untested.

Added a repeatable optional native test runner:
native-scoped-proxy-observer.sh and
native-scoped-proxy-observer.js. It uses a prestaged pinned
nginx1.28 OCI plus prestaged pinned Seerr3.5.2 OCI as a synthetic
Node HTTP backend inside a fresh network-none rootless Podman pod.
The backend observes its actual URL and header values; the script
performs 25 real nginx HTTP assertions, including:
- harmless query value preserved; synthetic credential headers
  NEVER observed downstream, while Range/Accept remain usable;
- 11 sensitive/encoded query-name variations rejected HTTP400;
- stale/missing browser generation HTTP403, unscoped HTTP404;
- encoded generation/path/traversal HTTP400;
- backend 302 Location rewritten to generation-scoped path;
- synthetic HLS manifest relative segment HTTP200, byte-range
  segment HTTP206 with Content-Range;
- synthetic WebSocket upgrade HTTP101 with proper handshake,
  old generation HTTP403.

Initial test detected a path-normalisation edge (encoded traversal
escaped the scoped location into HTTP404) and was hardened; final
25/25 PASS. Replayed original 15/15 real nginx->pinned
Jellyfin12.4 unauthenticated HTTP tests, also PASS after changes.
Both scripts validate no published pod ports/no external network and
clean up their disposable pods. Source CI checks shell syntax; native
HTTP tests remain opt-in on an approved Podman test worker.

40 actual nginx HTTP assertions, still NOT authentication
acceptance. In particular, the HLS/WS 206/101 checks use a
synthetic observer; the real Jellyfin HLS route still returned
unauthenticated HTTP401 and its unauthenticated WebSocket returned
HTTP403. The generated route remains incompatible with actual Web
ApiKey without a secure replacement mechanism. More work required
for real server-issued StreamUrl, browser multi-tabs and in-flight
video/WebSocket cancellation on profile switch, and for Bonfire
Linked Accounts identity validation with real synthetic sessions.
Do NOT wire the fixture into HAOS or enable /seerr/*.

### 2026-11-25 — Add Profile lifecycle is distinct from Linked Accounts

Independent 3.1 reviewer correctly noted that the original product goal
is a Netflix-like *Add Profile* action from the home/switcher screen
that yields the SAME stable Jellyfin user/history on every authorized
client, not just linking or switching among pre-existing users.

Existing HA broker create_profile(label, creator) in
media_stack/sso/jellyfin-login.py:
- Under its POSIX registry lock, validates HA creator and label,
  rejects collisions in its private (key, name, id, created_by)
  registry and refuses a same-name user found in native Jellyfin
  unless already registered.
- Creates a native Jellyfin user with an opaque random password,
  checks its non-admin policy, then writes an immutable local
  profile registry record. It never exposes the native user password
  to an HA browser and never silently adopts unmanaged accounts.
- If Jellyfin POST /Users/New succeeded but the verification or
  private registry save subsequently fails, a native user can remain
  outside the canonical registry. Retry by name refuses to adopt it.
  This is currently *fail-closed* but not automatically recoverable:
  a trusted operator must reconcile the verified orphaned user ID,
  without deleting unknown accounts or bypassing ownership rules.

Bonfire native Add Profile creates its own accounts, not our broker
registry entries. Linked Accounts can grant a switcher tile for a
broker-managed ordinary Jellyfin account but does not automatically
import/create the broker's matching registry entry, nor make Bonfire
a trusted HA identity authority. An owner-approved canonical
cross-client creation flow is therefore still UNIMPLEMENTED.

Required acceptance before claiming true Add Profile:
1. Pick one source of identity creation. Prefer broker creates the
   native Jellyfin account and durable (opaque key, UID, HA creator)
   mapping. Only then a separately authorized Bonfire admin-link for
   direct/native clients; never auto-import by display name, scan
   users or use Make Profile credential-reset conversion.
2. Make provisioning idempotent with a durable prepare/commit/reconcile
   record or explicit recovery for partial native create, policy
   verification, registry save and Bonfire link failure. Repeated
   Add Profile must not create duplicates or silently seize a user.
3. The authorized HA Web picker and supported native Jellyfin/Bonfire
   switchers must display the same exact UID and preserve resume,
   watched items and per-user permissions. Revoking a Bonfire link
   must block future switches and have an explicit, tested policy
   for previously issued linked-session native tokens without
   revoking unrelated legitimate native devices.
4. Reject profile creation/delegation by another HA identity and
   enforce explicit parental policy, admin/PIN safeguards and quota.
   Product UI must say whether the profile is Web-only, native-only
   or shared pending supported-client acceptance.

No Add Profile or Bonfire link API was changed in this turn.

### 2026-11-25 — verified actual Bonfire 2.1.1 plugin startup

Bonfire v2.1.1 official released DLL (published SHA256 verified)
was installed only in a rootless, network-none, disposable Jellyfin
12.4 container. Jellyfin logs explicitly confirmed plugin loaded
and Bonfire bootstrap completed under .NET10.0.14, plus sign-in
listener registration; generated plugin metadata Active/ABI12.4.
Real unauthenticated API probes: public Jellyfin and Bonfire info,
and Bonfire's 1 MB Web script HTTP200; protected startup/list/
linked-accounts/status API each HTTP401. Fresh Bonfire remains OFF
by default with RequireMainPin enabled, as tagged source specifies.
No accounts, PINs, persistent volumes or HAOS settings touched.
The individual runtime probes passed. Optional source-controlled
standalone smoke runner has shell-syntax PASS only; devLaptop remote
job execution repeatedly returned lost without a completion record.
The temporary native test pod and downloaded ZIP were removed.
Details: BONFIRE-211-JELLYFIN-124-NATIVE-LOAD-2026-11-25.md.

Binary loading and unauthenticated API validation do not establish
Bonfire's *enabled* profile-linking, Web bearer containment, native
client UI, playback/HLS/WebSocket or cross-client Add Profile behavior.
Those remain STOP-SHIP.

### 2026-11-26 — route lifetime isolation

Independent 2.2 collaborator reproduced a generation collision: an old
tab's generation-1 URL was identical to a newly opened session's URL.
A replacement browser cookie could authorize the new profile for an old
tab's generic media request. The failing-first picker regression confirmed it.

The unwired candidate now emits
`/_profile_route/<32 lowercase hex public nonce>/<generation>/...`.
Each new session gets a random independent 128-bit route nonce; switches
retain it and increment the generation. Every bound operation (including
authorization postflight, picker, switch and close) requires exact nonce,
generation, trusted HA identity and private cookie equality. Neither the
route nonce nor the independently generated native device ID contains the
cookie secret. A route nonce is NOT authentication. Stale/missing/foreign
routes fail before calling the native URI guard; invalid routes do not
revoke the new valid session.

The older native generation-only nginx fixture is historical evidence,
NOT acceptance of this revised URL contract. A future adapter must parse
the raw canonical nonce and generation, reject malformed/encoded aliases
and duplicate cookies, and prove propagation through assets, HLS,
WebSocket, cache and in-flight requests. Browser restart, same-cookie tabs,
and native stream cutoff remain runtime gates. StreamFlix source audit
remains blocked; no UI expansion or live wiring.

### 2026-11-26 — revised nonce + generation native transport fixture

Updated the **test-only** nginx fixture and both smoke runners for the
new lifetime nonce / generation path. Synthetic marker a1 and a2
represent two generations of the same lifetime; b1 represents a new
session at generation 1. The route is distinct from its cookie marker.
Reject literal path traversal, doubled separators, noncanonical
generation/nonce, encoded paths and ambiguous repeated cookie keys.
Redirects preserve both route components. The static cookie map accepts
only one fixture marker (nginx string map keys are case-insensitive);
it is NOT a production cookie parser or security authority. Node's
Cookie array can coalesce headers; this is repeated-key coverage, not
proof of every possible duplicate-header representation.

Executed on the cached rootless devLaptop WSL Podman runner, using
pinned nginx 1.28, Node from cached Seerr 3.5.2 OCI and Jellyfin 12.4
images; network-none, no published ports, no downloads or real accounts.

* Observer: nginx -t succeeded; all 43 actual HTTP assertions printed
  PASS including stale lifetime across generic API, HLS and socket paths,
  repeated cookie keys, raw aliases, redirect, range and synthetic 101.
  Shell tool timed out during teardown after assertions; own pod removed
  explicitly and verified gone.
* Real Jellyfin: 16 of 18 assertions printed PASS, including Web assets,
  401 on unauthenticated HLS, both directions of lifetime mismatch,
  matching fresh lifetime and encoded generation/nonce rejection.
  Tool timed out before remaining two traversal probes; wrapper exit
  not a pass. Earlier observer raw traversal probes passed. No residual
  test pod or containers. Existing unrelated exited pod untouched.
* Fixture SHA256 nginx 7a30276c65916700305b729c5f469487dedef4f0fb977f95542685a1587c31e8;
  observer JS 9c4ddca16d7205982d44a438765a0803e2f906af69f1709ac812e9a83aea77df;
  native smoke shell ff7a8d2f8200c1342eb46f0b9f0ea9e47438c5747c5ae7e7c006ba4a36048c1d.
  WSL logical session s_a9dfa5f06ef225475bd11177, observer call
  32d37940f2c8426381a892db83933a4b, smoke call
  8ecb63bf612742e4afca4db24666b9b2.

No proof of real authentication, HLS/WS cutoff, canonical native
client URL propagation, or production readiness. No production changes.
The StreamFlix exact source decision remains open.
