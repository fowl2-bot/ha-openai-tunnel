# ISSUE-110 — independent source review: Seerr cookie rotation and revoked-session TOCTOU

**2026-11-23 AEDT — CHANGES REQUESTED for the UNWIRED source contract only.**
Reviewed as the independent `media-stack-3.0-release` worker, on own branch;
3.1's worktree was **read-only** throughout. No Seerr/browser route was
activated, no real backend, HTTP ingress, Docker/Nix, GitHub, HAOS, users or
devices were touched.

## Exact inspected target and affirmative coverage

- Submitted 3.1 commit: `cba0ae0237b88930755eae814e59583b56c44332`,
  `work/media-3.1-identity`. Files:
  `media_stack/sso/experience/seerr_session_binding.py:21-109`,
  `test_seerr_session_binding.py:32-204`,
  `seerr_quickconnect_contract.py:17-123`,
  `seerr_household_policy.py` and
  `media_stack/sso/seerr-ingress.conf`. No peer diff or edits.
- Independent read-only execution of existing 3.1 `test_seerr_session_binding`,
  `test_seerr_quickconnect_contract` and `test_seerr_dedicated_policy`: **38/38
  PASS** (Rhizome `agent_session.py test` exit 0, command SHA256
  `98dcb6fe1a7af38eff133de319bdbb5f7e48b7e409e788d5e364490eda2b2057`).
- Current *distinct-cookie* path is structured correctly: `install()` holds a
  reentrant lock, checks for other HA owner/principal/cookie collisions and
  same-HA account switches and hashes cookie with per-instance keyed HMAC.
  `install()` **trusts its caller** to provide a previously verified mapping;
  it does not itself contact Jellyfin/Seerr. `authorize()` checks current
  HA→Jellyfin ID, calls backend `whoami`, requires **exact** approved role
  `176 = REQUEST32 | AUTO_APPROVE128 | MANAGE_REQUESTS16` (never extra ADMIN2,
  MANAGE_USERS8), and rechecks the snapshot under lock before forwarding
  one canonical `connect.sid`. On a genuine **different-cookie** rotation,
  `_revoke_if_current()` preserves the newer binding after an old request's
  failed HA/whoami check. The three new peer rotation tests are relevant.
- Seerr ingress currently returns **HTTP 503**; this is not wired native SSO
  and **not a release approval**.

## Finding 1: session-generation ABA (source correctness)

`install()` (lines 57-71) stores a four-field **value tuple**
`(digest, jellyfin_uid, seerr_id, monotonic_expiry)`. Both
`_revoke_if_current()` (lines 77-82) and the final `authorize()` guard
(lines 106-109) use tuple **value equality** rather than installation
identity. If a new verified installation uses the *same* valid cookie and
same monotonic clock tick, it produces a **distinct new tuple object with
identical values**. An old in-flight failed request then deletes the new
installation; an old success is likewise not recognised as displaced.

I reproduced **both** outcomes against the exact peer source with a frozen
monotonic clock and a fresh same-cookie `install()` inside the old request's
HA/whoami callback, without changing peer files: the old failure removed the
new binding, and the old success returned a cookie after replacement.
Rhizome audited source-only reproduction test
`ISSUE110-repro-same-cookie-reinstall-generation-ABA-source-only` exit 0,
stdout SHA256 `a8544307997510fee7f2a17313d784d48e9920fdf68618f7beaf41ee5076a688`.

**Caveat:** Frozen time is a deliberately adversarial equality test, not
proof of a realistic Seerr attack or a measured clock-collision rate. It
proves `install()` has no distinct-generation semantic when re-verifying an
existing cookie. Recommendation: compare a fresh object **by identity** in
both guarded sites (`is`/`is not`) or add an explicit installation sequence
nonce/epoch; add tests for same-cookie reinstall with constant time in the
old failure and old success paths. Keep the existing different-cookie tests.

## Finding 2: TTL can elapse during backend whoami

`authorize()` reads monotonic time and checks expiry **only once before** the
HA resolver/backend `whoami` callbacks (lines 87-93). It does **not** check
expiry after those calls before returning the cookie. With `ttl=1`, an
independent stateful monotonic-clock test installed at t=100 (expiry t=101),
started authorization at t=100, advanced clock permanently to t=102 *during*
`whoami`, and observed the source **return the cookie at t=102**. A second
request at the same t=102 properly rejected it. This is an actual unit-level
TTL contract breach during slow backend operations, not real native Seerr
acceptance. Rhizome reproduction
`ISSUE110-expiry-after-backend-I-O-persistent-clock-repro` exit 0, stdout
SHA256 `712dc54b03116d9ad62658bccae66a2ba9b43d64cbb3a766fa185055b904b14c`.

Fix: in the **last locked snapshot/generation comparison**, also check
`time.monotonic() < snapshot_expiry` before returning. Test
expiry during delayed HA resolution and backend whoami, and same-time reauth.
This is a bounded one-request window, not proof that the production backend
accepts it or that an elapsed local TTL revokes the upstream Seerr cookie.

## Separate release gates unaffected by this source review

- `revoke(ha_id)` only deletes a local map; it does **not** send Seerr logout
  or invalidate a cookie held directly at the backend. The Quick Connect
  post-auth error path has a distinct `seerr.logout(cookie)` candidate, but
  per-request session revocation and backend session expiry must be proven
  with a real disposable Seerr instance and no direct browser bypass.
- HA identity callback verifies the same link ID, not independently the
  **current enabled/nonadministrator Jellyfin policy** on every request;
  the upstream resolver/ingress must guarantee current authorisation and
  revoke on disable, unlink, logout or principal transfer. The binding
  module does not own that trusted source.
- No native integration yet for nginx `auth_request`/HA principal attribution,
  CSRF, cookie rotation/replay, malformed browser/HA sessions, URL canonical
  path validation, first owner/guest isolation or multi-process shared
  session state. Ensure a late HA identity change never allows in-flight
  forwarding of a stale cookie, and no shared admin key/browser session.
- Upstream transport exceptions currently fail closed by propagation but
  not every exception triggers local eviction; define error/retry/logout
  behavior in the adapter and native tests. Do not treat absence of local
  binding as backend logout.

## Disposition

**CHANGES_REQUESTED** on the bounded, UNWIRED session-binding implementation:
fix generation equality and TTL-at-return, add deterministic regressions,
then request independent source re-review. The newly added distinct-cookie
race guard is useful and existing tests pass. This review neither rejects
the owner's approved **role 176** nor grants permission to activate Seerr.
`/seerr/*` stays **503**; native Seerr/nginx, six-service ISSUE-13 and
whole feature-complete release remain **STOP-SHIP**. All review experiments
were purely in-memory on the local DawnHA source checkout, no peer edits.
