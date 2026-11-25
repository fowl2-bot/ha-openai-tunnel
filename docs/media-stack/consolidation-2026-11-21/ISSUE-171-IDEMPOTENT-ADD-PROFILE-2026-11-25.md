# ISSUE-171 — canonical Add Profile: recoverable broker creation

2026-11-25. Offline source implementation, not a new native Bonfire
feature or live HAOS deployment. Goal: Add Profile from a
Netflix-style selector, with the same native Jellyfin user ID, owner
and history on all supported household clients.

## Reproduced prior failures

The HA broker previously created a Jellyfin user before persisting
the canonical registry. If the registry save failed before atomic
replace, the user became an orphan. A retry by name was refused as
unmanaged and required manual recovery. If the registry was replaced
but directory fsync reported failure, the browser received 503
even though the registry was complete. A third source review
reproduced a different verified native account Name being committed
despite correct ID and nonadmin policy, making later pairing fail.

## Implemented bounded creation protocol

- The HA pairing page issues a random opaque operation ID distinct
  from one-time CSRF. The browser submits both; on failure the
  operation and name are preserved with a FRESH CSRF for retry.
- The protected POSIX lock serializes all operations. A root-only
  validated, atomically written and directory-fsynced
  internal/jellyfin.profile-creates.json journal stores operation,
  label, HA creator, prospective immutable key and optional native UID.
- An intent is saved DURABLY before native POST /Users/New. On
  valid native response, the exact returned UID is saved durably
  BEFORE native readback or canonical registry commit.
- The readback must verify exact native UID, expected managed Name,
  non-admin and enabled policy. Replay re-verifies the native user
  and either returns the exact matching canonical owner/key/UID
  or commits the same known UID without another POST.
- Unknown native POST outcome (the UID was never safely saved)
  ALWAYS fails closed: even a same-owner replay cannot create again
  or auto-adopt by display name. New operations for that name are
  also refused until explicit trusted reconciliation.
- Journal validation rejects duplicate op IDs, names, keys/UIDs,
  symlinks/hardlinks, unsafe modes and malformed data. Bounded to
  64 records with no automatic unresolved-operation pruning.
- Legacy internal calls without an operation still mint a fresh ID;
  idempotent replay requires the original operation ID.

## Test evidence

New test_jellyfin_create_intent.py entirely mocks Jellyfin and
uses a new private temporary filesystem per test: 15 PASS covering
same-operation replay, cross-owner/changed-name denial, lost native
response, untrusted name drift/UID, disabled/admin policy, journal
write failure, registry pre-replace failure, ambiguous post-replace
fsync result, state corruption, malicious links/modes and HTML escaping.

Existing test_profiles.py localhost real HTTP broker tests now submit
the separate operation ID and exercise the actual CSRF/retry flow.
Injected failure AFTER synthetic native POST but BEFORE registry
persistence returns HTTP503 with original operation and fresh
CSRF. Replaying the form returns HTTP200 without a second native
POST, preserving the original Jellyfin UID. Entire host local-ci.sh
regression passes. No real native user created and no HAOS changed.

## STOP-SHIP / follow-up

1. Unknown native POST outcome requires a separately reviewed
   operator tool verifying an EXACT UID and provenance. Do not
   recover by account name or delete an unmanaged native user.
2. A browser reload after a completely lost HTTP response may
   lose its operation ID. The new operation fails closed on name
   collision; a trusted pending-operation recovery UI is not
   yet provided. CSRF cannot simply be reused.
3. Cross-client Add Profile is still incomplete: Bonfire native
   Add Profile provisions independently managed accounts. Linked
   Accounts exposes existing users in its Web switcher but does
   not create/bind the HA broker's canonical user mapping. Need
   explicit owner-approved, idempotent link and partial-failure
   recovery, plus consistent UID/watch history on supported devices.
4. Actual Jellyfin12.4 authenticated HLS/WS and stale in-flight
   streams, Bonfire runtime and Seerr two-user CSRF/logout acceptance
   remain unrun. HAOS/ingress unchanged; /seerr/* stays HTTP503.
