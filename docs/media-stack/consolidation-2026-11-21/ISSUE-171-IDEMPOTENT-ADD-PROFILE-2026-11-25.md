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

## Creator-only recovery after browser reload

The HA /pair GET now lists only operations whose created_by exactly
matches the Supervisor-trusted HA user and which are not already in
the canonical profile registry. A pending operation with a durably
known UID gets a Resume profile button with a FRESH one-time CSRF;
POST reuses the exact saved operation, re-verifies the Jellyfin user
and commits/reports the same UID without creating another native
account. Another HA user never sees that operation.

If native UID is unknown, the user instead sees a brief
administrator-reconciliation-required status and NO blind retry
button. The UI does not expose the native UID, private journal
contents or any Jellyfin bearer.

The actual local HTTP integration test simulates losing the error
response, refreshes GET /pair, confirms the original creator sees
the Resume button and a foreign creator does not, then completes
the original operation with a fresh CSRF and one native POST total.
This resolves the safe-known-UID browser reload case but does not
make unknown-outcome native POST automatically reconcilable.

## Test evidence

New test_jellyfin_create_intent.py entirely mocks Jellyfin and
uses a new private temporary filesystem per test: 24 PASS covering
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
2. Browser reload now has a creator-only Resume option when an
   exact native UID is durably recorded. If the native response
   was lost before UID capture, there is no safe user retry; an
   explicit operator audit/recovery tool is still missing.
3. Cross-client Add Profile is still incomplete: Bonfire native
   Add Profile provisions independently managed accounts. Linked
   Accounts exposes existing users in its Web switcher but does
   not create/bind the HA broker's canonical user mapping. Need
   explicit owner-approved, idempotent link and partial-failure
   recovery, plus consistent UID/watch history on supported devices.
4. Actual Jellyfin12.4 authenticated HLS/WS and stale in-flight
   streams, Bonfire runtime and Seerr two-user CSRF/logout acceptance
   remain unrun. HAOS/ingress unchanged; /seerr/* stays HTTP503.

## 2026-11-25 capacity reservations and operator-only recovery

An independent review reproduced an over-capacity orphan: 15
committed profiles plus one known-UID pending create were 16 native
users, but another creator could start an additional operation and
consume the final *registered* slot. The originally pending profile
then failed to commit. Creation admission now counts the set-union
of committed profile keys and ALL outstanding durable intent keys
under the same POSIX lock. Unknown-UID intents reserve their slot
until trusted recovery, while completed intent+registry entries
are counted only once. Tests reproduced failure before the fix
and verify both known/unknown pending reservations and a full
registry's original-operation replay.

Added an explicit operator-only, root-only recovery entry point for
pending intents where the remote native POST may have succeeded but
the UID was not saved:

    python3 media_stack/sso/jellyfin-login.py \
      --operation <opaque-original-operation> \
      --creator <exact-supervisor-ha-id> \
      --native-uid <operator-verified-native-uid> \
      --confirm-native-uid <same-native-uid-again> \
      --evidence "Independent creation-log evidence identifying this UID"

This form is **read-only verification by default**. With an explicit
additional --apply flag, the operator confirms that independent
evidence establishes the exact native UID belongs to the pending
operation. The broker locks the canonical protected state, verifies
the matching creator and original operation with unknown native UID,
checks for conflicts with any existing profile or known operation,
requires exactly ONE native Jellyfin account of the expected full
name, and independently verifies that account's exact UID, enabled
status and non-admin policy.

Successful approval first appends a root-only, symlink/hardlink/mode
checked, fsynced recovery-attempt audit event to
internal/jellyfin.profile-create-recovery.log (operation, creator,
UID, evidence note and timestamp). It then persists the UID into
the existing operation journal. The trusted original owner can
subsequently resume the same operation through the ordinary HA
pairing page with a newly issued CSRF. The operator command does
not create native users, promote accounts, grant rights, delete
unmanaged accounts or change stored native passwords.

**Important limitation:** Native UID/name/policy checks do not
cryptographically prove that the account was created by this exact
prior operation. That provenance must be independently established
by the trusted operator before supplying --apply. The audit record
means recovery was *attempted*, not that the journal commit
necessarily succeeded. The operator must inspect state after an
error and may reattempt only after verifying it. Never use the
recovery command simply because a username matches.

New offline fault-injection cases cover unknown UID recovery,
dry-run no mutation, repeated UID/creator attestation, native
name drift, admin policy, duplicate name, an unsafe audit symlink,
and audit fsync failure blocking journal changes. Source-only
tests do not prove live Jellyfin first-run compatibility, HAOS
privilege separation or actual account provenance.

The CLI is invoked only by a trusted root operator, not an HA
endpoint, and has explicit dry-run / --apply separation. Operator
CLI unit tests confirm non-root execution is rejected and that
--apply never runs implicitly. The recovery audit fsyncs both file
and parent directory before the UID journal is mutated; a failed
audit aborts the binding. The recovery command does not prove
account-to-operation provenance; independent operator evidence
remains mandatory.

## Further security review: uncommitted, definitely no-effect intents

After b84950e, an independent reviewer noted that a durable
id:null intent may be left even if the native POST never ran
(e.g. a crash immediately after writing the intent) or its
failure was proven to have had no effect. Such an operation still
reserves a slot/name, appropriately fail-closed.

A future explicit root-only, independently evidenced **no-effect
retirement** workflow must release the capacity without allowing
a stale browser request to replay the old operation. It requires
a durable tombstone, fsynced operator audit, trusted independent
evidence that the native create could not complete late, exact
original operation/owner, and no name-based automatic adoption.
Simply not finding a native account of the expected name is
NOT sufficient proof of no side effect. This retirement path
is NOT implemented or executed; until then, an id:null intent
must remain reserved. Do not change the established
recover-existing-UID path or relax the 16-profile limit.

## 2026-11-25 — audited no-effect retirement and durable tombstones

Implemented a **separate** root-only operator command for the case
where an id:null creation intent demonstrably did NOT cause a native
Jellyfin account to be created and cannot later finish creating one.
This is NOT suitable for timeout/unknown-outcome cases where the
request might still be running; use the existing UID reconciliation
tool only when exact creation provenance is independently confirmed.

Dry-run, which changes no journal or audit state:

    python3 media_stack/sso/jellyfin-login.py retire-no-effect \
      --operation <original-opaque-id> \
      --confirm-operation <same-original-opaque-id> \
      --creator <exact-trusted-HA-identity> \
      --evidence "Independent, complete proof of no native POST and no late completion"

After independently verifying the evidence, explicitly add --apply.
Do not put credentials or other secrets in the evidence note.
This CLI is **not** exposed via the HA browser.

The implementation holds the same POSIX registry lock, checks the
exact operation/owner, requires pending state with id:null, refuses
existing registered identities, validates native user inventory and
refuses any account with the expected full managed name. Native
inventory absence is only a conservative check, NEVER sufficient
proof of no side effect, because a native account could have been
renamed or an in-flight POST could complete later. The operator
must independently establish a final no-effect outcome.

Successful --apply first appends an fsynced, root-only audit event
including the explicit evidence, then atomically replaces and
fsyncs the **same** creation journal entry with state=retired and
id:null. The operation's opaque ID, creator, name and immutable key
remain as a permanent tombstone. Creation admission excludes retired
keys from the 16-profile capacity calculation and their names from
the current-name reservation; owner-only pending lists omit them.
But a submitted old form token is NEVER reusable: it is rejected
before any native Jellyfin POST, even after another owner creates a
profile with that same display name.

Journal schema now writes version 2 with state=pending|retired.
Existing version-1 root-only journals are read and normalized as
pending records; a subsequent durable save upgrades them to v2
without deleting prior mappings. A retired record must have id:null,
and malformed/duplicated operation IDs or keys fail closed.
Every tombstone is retained; the maximum 64-operation journal limit
still applies even after retirement. No pruning/compaction is
implemented: discarding tombstones would re-enable stale replay
unless an equally durable permanent denylist replaced them.

If auditing fails, the state is unchanged. If the journal's atomic
replace succeeds but its directory fsync reports failure, the
operator may see an error although the retirement exists: re-read
the journal, never retry/create using the old operation and never
delete the tombstone.

Offline tests cover fail-before-native-POST, separate dry-run
and --apply, proof/owner mismatches, unknown versus known UID,
native-name collision, audit and journal failures, capacity
release at 16 slots, a new owner creating the former name with a
new operation, stale replay rejection, legacy-v1 upgrade and
malformed state refusal. The real local broker HTTP test also
proves owner-only pending warning disappears on retirement, the
old operation returns HTTP503 without native creation, and a
different fresh operation creates exactly one new mock user.

**No operation was retired against live Jellyfin**, and this
source-only workflow does not prove the external no-effect
evidence itself. Independent security review and live acceptance
are still required before deployment.
