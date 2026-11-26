# ISSUE-171: server-rendered Who's watching? candidate

26 November 2026. Offline implementation, NOT a deployed route.

Added profile_picker_candidate.py, a small server-rendered responsive
card form and selection controller on top of BrowserProfileSessions.
No Jellyfin JS patch, native bearer or native UID appears in HTML or
redirects. The opaque browser handle is returned only as server-side
cookie-setting instructions, not serialized into HTML or URLs.
Initial selection consumes a separately injected one-use HA-bound
CSRF; subsequent selections use the current browser's generation
and session CSRF. The controller filters the canonical registry by
creator, escapes all labels, requires exact fields and a trusted
same-origin verdict, and delegates native policy and identity
revalidation to the existing session store. Its new picker_context
method returns only selected key and CSRF, no native authority.

Redirect targets are canonical ingress-qualified
/jellyfin/_profile_route/<decimal-generation>/web/index.html.
The generation is NOT an authentication credential; it must always
be paired with a validated opaque browser cookie. An adapter must
extract it from the canonical path, not trust a submitted form field.
The candidate is deliberately UNWIRED. Do not expose these redirects
through the old global HA-subject session or synthetic nginx fixture.

Eight focused tests pass: HTML escaping/owner visibility, one-use
open CSRF, same-origin and exact form validation, cross-owner cookie
and nonce refusal, independent browser generation switch, old
generation denial, removal/expiry, bad ingress and empty inventory.
Native issue/revoke callbacks are entirely synthetic.

## Required before integration

- Actual HA ingress can support non-admin panels in principle
  (peer reviewed contributor guide). The current product's admin
  gate has NOT been changed. Separate owner-only playback/picker
  authorization from admin-only device pairing/management; verify
  Supervisor peer/identity contract before relaxing any location.
- Trusted adapter must perform exact same-origin enforcement,
  duplicate cookie/field rejection, safe cookie flags and path,
  expiry and bounded one-use CSRF issuance; the callback contract
  is not an implementation of that HTTP boundary. Responses must
  be no-store, with appropriate CSP, and never serialize Selection.
  The candidate does not yet implement Add Profile directly on
  the screen; links to the existing administrator management page.
- The current cookie design isolates separate browser cookie jars,
  not independent simultaneous tabs sharing the same cookie jar.
  Old-generation tabs are intended to fail closed.
- Real Web routing, authenticated HLS and WebSocket cutoff, native
  Bonfire linked-account consent/history, actual mobile/TV rendering,
  and native Seerr rights/CSRF/logout remain unverified.
- Supervisor-accessible store versions are outdated; coordinator
  explicitly prohibits installing those candidates or deploying
  live without an approved backup and constrained trial. Use local
  DawnHA remotes, no GitHub/GHCR release workflow. Seerr stays 503.
