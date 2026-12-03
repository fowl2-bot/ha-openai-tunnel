# Profiles stream — 2026-11-19

Owner branch: `work/media-profiles`; isolated worktree: `/data/workspace/haos-media-profiles`.

## Design and implementation

- Explicit **household playback profile selection** rather than automatic HA-to-Jellyfin mapping: a trusted HA administrator can pair their own, a child's, or a household TV's device. The existing **Media Stack Viewer** remains the default shared account and its existing persisted ID is not migrated or changed. No account silently switches to a new profile.
- HA identity is supplied by Supervisor's trusted ingress `X-Remote-User-Id` (documented October 2026). nginx verifies the unique Supervisor network peer, `system-admin` membership and ingress path before forwarding; the broker binds single-use, ten-minute CSRF tokens to this ID **and the action**. Selection keys are arbitrary local opaque IDs, **not** a client-provided Jellyfin userId. POST validates Origin, forwarding scheme/host, type, fields and length. The broker uses a root-only local admin login to authorize the selected *non-admin* identity on Jellyfin's native `QuickConnect/Authorize?code=...&userId=...`. The device independently redeems via `Users/AuthenticateWithQuickConnect` and receives only its playback account.
- Profile names are 1–32 restricted ASCII chars. Jellyfin display names use `Media Stack - <name>`; unmanaged name collisions and case-insensitive duplicates fail closed. Random strong passwords are **not** shown or stored in HA UI. Up to 16 managed profiles; every administrator can deliberately select any household profile. No support for user-created accounts outside the privileged HA ingress, removing/renaming accounts, or adopting pre-existing conflicting Jellyfin users.
- Root-owned state `/data/internal/jellyfin.profiles.json` is versioned at **v1**, contains only `key/name/id/created_by` and never credentials. Legacy `jellyfin.viewer-id` stays independent. File ownership, mode, regular-file type, hardlink count and symlinks are checked. POSIX lock serializes create, atomic rename and file/directory fsync prevent partially written state. Unknown schema/version or corrupt state stops pairing. If Jellyfin successfully creates a new user but a subsequent disk write fails, the orphan is intentionally **not automatically adopted**; an administrator must reconcile the account manually. The existing shared Viewer provisioning now also uses flock and atomic write.
- Revalidate actual Jellyfin `GET /Users/{id}` account ID, administrator/disabled policy and exact name on **every** Quick Connect approval. Do not treat an old locally persisted ID as sufficient permission; an administrator accidentally elevating or disabling a household account must block further pairings. Already-issued sessions must be revoked in Jellyfin if access should cease immediately.

## Tests

- Local `python3 -m unittest discover -s media_stack -p 'test_*.py' -q` — **64 passed**.
- New in-process HTTP tests cover create/select, two non-admin identities, recorded HA creator, concurrent duplicate attempts, unmanaged casefold collisions, corrupt/versioned/symlinked/hardlinked/over-permissioned state, simulated interruption on atomic replace, wrong-origin, cross-HA-admin identity/action, replay, expiry, malformed codes and disabled/admin/renamed Jellyfin policy.
- Disposable Docker smoke now includes full native Quick Connect initiation/approval/redemption for shared Viewer plus separately provisioned Alice and Bob accounts, missing/unknown profile and cross-user identity cases, and a mandatory stdlib-generated 2-second uncompressed AVI whose watched state must be *isolated by native user token* using Jellyfin 12 `/UserItems/{id}/UserData` + `/UserPlayedItems/{id}`. No actual household media, credentials, or live HAOS writes.
- Real Docker and iPhone WebKit **not run locally**: DawnHA shell has neither `docker` nor `nix`; require GitHub PR CI before integration and check experimental SSO **step outcome**, not a misleading green aggregate job.

## Security and integration cautions

- **Not production-safe Jellyfin Web SSO**: current `/jellyfin/sso-token` issues an **administrator Jellyfin bearer token** into HA-origin `localStorage`; all same-origin HA scripts could read it. This PR does not change that flow or claim household Jellyfin profiles solve it. Follow-up: use a non-admin HA-identity-bound Jellyfin web identity/session *without* leaking an administrator token, preferably serving an isolated origin; test for cross-profile token reuse, same-origin script access, stale session switching and strict session revocation. Until solved, keep SSO experimental and administrator restricted. Do not allow untrusted Jellyfin Web plugins or site scripts into this origin.
- Non-admin HA household users **cannot access** the admin-only HA app ingress; an HA admin can pair their devices instead. A future non-admin pairing UI requires a separate safe, least-privileged HA route, not a removal of this app's `system-admin` guard.
- Native Jellyfin clients need a reachable Jellyfin server address. Publishing a native port or external URL is explicitly **not** part of this branch; the current HAOS preview has ports disabled unless configured.
- No changes needed to `configure.py`/`flake.nix` for this implementation: all new profile logic lives inside already packaged root-owned broker source. Plugin-runtime and experience streams can cherry-pick the completed branch and test it in their combined preview.

## Verification pointers

- Official HA ingress trusted-peer and user-header documentation: https://developers.home-assistant.io/docs/apps/presentation/ and https://contributors.home-assistant.io/apps/guides/ingress/
- Jellyfin 12 SDK documents admin-authorized optional userId: https://typescript-sdk.jellyfin.org/functions/generated-client.AuthenticationApiFp.html
- Jellyfin native Quick Connect reference: https://jellyfin.org/docs/general/server/quick-connect/
- Jellyfin 12 UserData API uses per-token `UserItems`/`UserPlayedItems` routes: https://pypi.org/project/jellyfin-py/12.4.1/


## CI iteration

- [Run 44412591352](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44412591352) exposed a CI umask fixture defect, fixed without weakening private-file validation.
- [Run 44412788562](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44412788562) passed both Nix builds, full real native Quick Connect checks, and two distinct native account redemptions. Its WebKit step found the shared profile name was visible only as an HTML dropdown option (not in browser body text); fixed by adding accessible explanatory text outside the selector. The runner had no ffmpeg and therefore skipped watched-state isolation; replaced with a mandatory original uncompressed AVI fixture generator using only the Python standard library. New full run required before integration.

## 2.2 continuation — linked HA Web/native identity (2026-11-19)

This section supersedes the older Web-SSO security caution above: the 2.2
branch now keeps Jellyfin access tokens **server-side only**, with a non-secret
Web compatibility marker, per-HA-user non-admin Quick Connect sessions, and
nginx `auth_request` enforcing the active Supervisor user identity.

### Opt-in binding

- Previously, HA Web auto-provisioned `Media Stack Web - <hash(HA ID)>` while
  native devices used separately-created `Media Stack - <label>` users. Those
  were different Jellyfin user IDs, so watch state did **not** follow a user.
- The existing `/jellyfin/pair` page now offers **Use this profile for my Web
  session** only for profiles whose immutable `created_by` matches the current
  *verified* HA identity. It never accepts an HA ID or Jellyfin `userId` from
  form data, and cannot choose the shared Viewer for a personal Web account.
  Another HA administrator still can explicitly **pair** a household member's
  native device (existing behaviour), but cannot self-bind that household
  member's profile into their own Web session.
- A single-use, short-lived, HA-user- and *purpose*-bound CSRF token, strict
  Origin check, owner policy, exact Jellyfin display name, disabled/admin
  policy, and a one-to-one uniqueness check gate this self-binding. Rebinding
  to another of **your own** profiles is explicit, not automatic.
- Private `jellyfin.web-links.json` v1 maps `{ha_id, profile_key}` only. State
  is owner-only, no symlinks or hardlinks, same POSIX flock/atomic fsync+rename
  pattern as existing identity state. A corrupted/version-mismatched or orphaned
  binding fails closed; it does not fall back to a possibly different account.
  No existing native profile IDs or Jellyfin passwords are migrated.
- Linking invalidates the previously cached Web token. Reopen Jellyfin Web via
  HA SSO: the root-only broker resolves the same Jellyfin ID used by the
  explicitly paired phone/TV, authenticates via private Quick Connect, and
  issues **no** reusable bearer to HA browser storage. Future Jellyfin
  watched/resume/favourite data and Jellyfin-user-based recommendation inputs
  are now shared because they are keyed to the exact same Jellyfin user ID.
- Previous Web-only history remains on its original Web-only Jellyfin account;
  merging it automatically would be destructive/ambiguous. Existing Web users
  without a binding continue unchanged. The opt-in UI explains that historical
  data is not auto-migrated.

### Limits and integration

- Only HA **administrators** can currently access the Media Stack ingress. A
  non-admin HA member cannot link their own profile through this page until a
  separately authorized, restricted non-admin enrollment surface exists.
  Being a household member does not imply the ability to self-link.
- Creation by a household administrator *for a child* does not confer the
  child's HA identity. The account creator may pair that child's devices but
  must **not** bind it as their own Web account. Transferring ownership needs
  a separate verified delegation flow; we intentionally do not allow arbitrary
  `ha_id` assignments or automatically claim based on display names.
- Jellyfin's recommendation algorithm is upstream. We validate the same user
  identity and native/Web recommendation API responses, not a particular
  personalized ranking (a tiny synthetic library may yield zero suggestions).
- Existing already-issued Jellyfin administrator tokens from experimental
  preview installs must still be explicitly revoked in Jellyfin's Devices UI.
- Work only on this isolated branch and disposable CI. No HAOS live changes,
  release or unapproved integration merge.

### Tests added

Python unit/HTTP tests cover a legacy Web session transitioning to an explicitly
linked native household user, distinct Alice/Bob accounts, owner restriction,
CSRF mismatched HA identity/action/replay/origin, policy drift, strict private
file validation, atomic failure, bad schema/duplicate link and immediate stale
Web bearer invalidation. Disposable Docker exercises two native phone/TV Quick
Connect redemptions, two separate HA Web identities, their explicit binding
and cross-account attempts, watched status, favourites, bidirectional resume
positions and Jellyfin's user-dependent recommendations API. Pinned iPhone
WebKit remains the browser compatibility gate.
