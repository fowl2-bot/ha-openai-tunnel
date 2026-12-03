# Bonfire v2.1.1 — existing-user identity compatibility audit

Date: 2026-11-25 AEDT. ISSUE-171. **Source and published-binary
integrity verification ONLY.** Nothing installed on Jellyfin/HAOS,
no user accounts touched, no production or disposable login session
created. HA browser proxy remains unchanged.

## Immutable provenance

- Public repo: https://github.com/AHouseOfBards/Bonfire
- Git tag v2.1.1; annotated tag resolves to:
  ad536d51295c5f5c970dbfd0c24ee82fb87572c0
  (commit 2026-11-20T04:22:09Z, source project Version 2.1.1).
- Official GitHub release asset Jellyfin.Profiles.zip, published
  2026-11-20T04:31:00Z, 2,745,978 bytes.
- SHA256 77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be:
  matches GitHub Release API reported digest.
- MD5 90c49d622a79a25539db6c8a24ed7991: matches upstream
  plugin repository manifest checksum (MD5 is an identity check here,
  NOT a modern authenticity guarantee by itself).
- ZIP testzip() CRC PASS; exactly one
  Jellyfin.Profiles.dll entry, 5,297,152 bytes uncompressed.
- Target source project builds net9.0 and net10.0, with separate
  Jellyfin API targets. This does NOT establish actual installed
  plugin/runtime compatibility with our Jellyfin 12.4.
- Source and ZIP were downloaded read-only to a temporary DawnHA
  audit directory and NOT installed or extracted into media services.
  Archive integrity does NOT prove binary was reproducibly built
  from the tagged source.

Reproducible read-only source and artifact audit:

    git clone --depth=1 --single-branch --branch v2.1.1 \
      https://github.com/AHouseOfBards/Bonfire.git <disposable-dir>
    python3 media_stack/sso/experience/bonfire_211_source_audit.py \
      <disposable-dir> <official-Jellyfin.Profiles.zip>

The script enforces the exact tag, SHA256 on six source files,
verified public release ZIP SHA256/manifest MD5, archive contents
and source-level identity/security invariants. No remote credentials
or native server are needed.

## Two different ways to reuse an existing Jellyfin user

### A. Linked Accounts — preferred non-disruptive evaluation

At this exact tag:

- POST /plugins/profiles/accounts/links/add is a household action.
  It requires the other account's Jellyfin password as proof of
  consent once (not stored), plus the household management PIN
  when applicable. Wrong guesses are rate-limited.
- POST /plugins/profiles/admin/links is the administrator-controlled
  alternative, especially for SSO/LDAP accounts that cannot supply
  a Jellyfin local password.
- Both routes save only a LinkedAccount record containing the
  existing HouseholdId and UserId. They do NOT call native user
  creation, password rotation, policy rewrite, session-wide revoke,
  or native AuthenticateDirect at linking time. They do not alter
  existing Jellyfin user IDs or library history ownership.
- POST /plugins/profiles/accounts/links/remove and
  POST /plugins/profiles/admin/links/remove remove the relationship.
  No deleting the underlying Jellyfin account.
- An account can appear in several switchers; maximum ten linked
  accounts shown per household. Another sub-profile cannot be
  linked directly: its main account must be selected instead.
- Critical permission rule: a **non-admin linked account with no
  Bonfire PIN can be opened by anyone already authorised to use the
  household switcher**, without entering that account's password
  again. Linking is an ongoing grant of access; it must be
  explicit, revocable and appropriate for household sharing.
  Administrators must have a PIN before linking; when switching
  to that account the PIN is always required.
- Switching issues a real Jellyfin bearer for the target user
  using AuthenticateDirect. The request may optionally end the
  caller's previous *single* session (EndPreviousSession);
  it never needs to rotate every linked user's credentials.
  The real new token appears in the switch API response, so it
  is **incompatible with directly exposing Bonfire switch API
  responses through our HA Web server-only-bearer broker**.
- Bonfire's Web "Who's watching?" UI processes isLinked tiles and
  shows them among the household cards. Separate beta
  folder-based "profile picker" for proxyClients (currently Moonfin)
  intentionally does NOT include linked accounts. Do not mistake
  success in Web for Moonfin/Swiftfin/Tizen acceptance.

**Recommended candidate** for retaining existing Jellyfin stable IDs,
individual history, bookmarks and regular sign-ins. Actual UI and
account/session lifecycle behaviour must still be tested in a
disposable instance with two synthetic users and supported authentication.

### B. Make Profile — identity-preserving but disruptive conversion

POST /plugins/profiles/admin/make-profile uses request.UserId
as ProfileUserId, so the existing Jellyfin user ID and its user-owned
watch history can survive. However it also:

- Hides the user from normal sign-in and changes its
  AuthenticationProviderId/policy.
- Changes the user password to a fresh random unknown value.
- Revokes ALL native sessions belonging to the existing user.
- Removes prior linked-account and main-household rows.
- Creates the new profile row with parental restrictions no wider
  than the target household, then reapplies policy.
- Sets KeepAccountOnDelete = !DeleteWithProfile.
  Default DeleteWithProfile=false preserves the user as an account
  on later profile deletion, but restoring it requires changing
  credentials/provider and signing out sessions again. This is
  not a transparent undo of the old login state.
- Refuses an administrator account, existing sub-profile, someone
  with their own profiles, or a Bonfire group member as source.

**Do NOT run** conversion on live existing household users just to
add Netflix-style tiles. The post-conversion credential/session
disruption is unacceptable until separately authorised and tested.

## Implications for our existing HA SSO architecture

The existing HA Jellyfin browser broker currently holds the real
Jellyfin token server-side and gives Web a nonsecret compatibility
token. Bonfire's JS/REST switch returns the actual Jellyfin token
and expects the client to use it. Simply enabling its JS switcher
behind our HA proxy would violate that token boundary.

Prefer first evaluating Bonfire's Linked Accounts only for *direct
Jellyfin/native clients*, without conflating it with the HA Web
broker's per-browser generation plan. The current UNWIRED HA
candidate still needs its own profile selector and tested private
server-side token handoff; do not forward a real token to Web.

The separately pinned native scoped-nginx 15/15 HTTP smoke proves
public API/static resources route with generation suffixes, but
authenticated Jellyfin Web, media ranges/HLS playlists and segments,
WebSocket 101/closure, active-stream termination, client redirects,
real Bonfire plugin startup and account/session lifecycle remain
UNTESTED. ISSUE-14 Seerr two-user login, CSRF and logout likewise
remain STOP-SHIP; /seerr/* remains HTTP503.

## Key source anchors (tag ad536d5)

- Controllers/ProfilesController.Accounts.cs:
  AddAccountLink, AdminAddAccountLink, RemoveAccountLink, MakeProfile;
  password rotation and full-session revoke only in MakeProfile path.
- Controllers/ProfilesBaseController.cs:
  EvaluateSwitch linked-account privilege/PIN rules.
- Controllers/ProfilesController.cs:
  SwitchProfile returns ActiveProfileToken; DeleteProfile honors
  KeepAccountOnDelete and may release instead of delete account.
- Configuration/LinkedAccounts.cs:
  refusal rules and persistence model.
- Web/profiles.js:
  linked cards in Web overlay and separate management flow.
- docs/developer-api.md:
  Other accounts, and the separate Moonfin beta picker limitations.
- media_stack/sso/experience/bonfire_211_source_audit.py:
  SHA-pinned mechanical verification of these source assumptions.
