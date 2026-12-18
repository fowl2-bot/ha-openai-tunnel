# Media credential lifecycle boundary (#620, offline slice)

Status: offline contract/state-machine slice only. No live wiring, no real
credentials, no service contacts, no deployment. Complements #619 (read-only
adapters/audit boundary) and #618 (transport/identity proof); does not claim
those gates.

## Goal

Define the guarded credential lifecycle boundary for media admin mutations
(#620): rotation, revocation, expiry, health checks, and operator rollback.
Credential values never enter model context, logs, audit records, or exceptions.

## Credential classes

- **Per-user session credential** (Jellyfin/Seerr): scoped to verified principal;
  mint/revoke/refresh where supported; fail closed on expiry/invalid/revoked.
- **Admin/service credential** (*arr, qBittorrent): full-scope; never exposed to
  model; only used inside trusted adapter boundary. Rotation/revocation support
  is service-specific and must be verified per pinned service version.

This slice models the lifecycle contract; real adapters supply health/revoke hooks.

## States

`active | rotating | revoked | expired | missing`

- `active`: usable after local validity check; real use still requires adapter
  auth revalidation before commit.
- `rotating`: new candidate staged; old credential remains authoritative until
  health check passes and commit occurs. Mutations requiring the credential are
  blocked except explicit rollback/abort.
- `revoked`/`expired`/`missing`: unusable; fail closed.

## Operations (typed, no secret values)

- `begin_rotation(actor, credential_ref, candidate_ref, reason)`:
  requires verified operator/admin actor, active state, distinct non-empty refs.
  Records staged candidate ref only (no secret). Moves active -> rotating.
- `commit_rotation(actor, credential_ref, health)`:
  requires rotating state and passing health check bound to same credential and
  candidate. On success: candidate becomes active, version increments, old ref
  is marked superseded (revocation delegated to adapter when supported).
  On health failure: automatic rollback to active (old ref), no version bump.
- `abort_rotation(actor, credential_ref, reason)`: operator rollback; rotating ->
  active, candidate discarded, no version bump.
- `revoke(actor, credential_ref, reason)`: active/rotating/missing? -> revoked;
  idempotent for already-revoked when same ref; clears staged candidate.
- `expire(credential_ref, observed_at)`: active/rotating -> expired (fail closed).
- `validate_for_use(credential_ref, now)`: pure gate; returns redacted decision.

All operations emit redacted audit events (credential ref, actor id, reason code,
state transition, version) with NO secret/candidate value.

## Health check contract

Health check is an injected boundary result, not performed by this module:
- `ok: bool`
- `credential_ref`, `candidate_ref`
- `checked_at`
- `probe`: bounded identifier (e.g. "jellyfin:/Users/Me", "qbittorrent:/api/v2/app/version")
- `detail_code`: redacted enum/string; no secrets/URLs with tokens

Commit requires `ok=true` and refs matching the staged rotation. A missing/failed
health check never commits.

## Revocation / rotation support

Where the upstream service supports explicit revocation/rotation, the adapter must
perform it and report a redacted outcome. Where unsupported, the lifecycle records
the local state as revoked/rotated and requires operator confirmation that the old
secret is no longer usable; the gap is surfaced in audit/status. No silent fallback.

## Rollback

- Failed health check => automatic rollback to previous active ref (no version bump).
- Operator `abort_rotation` => rollback to previous active ref.
- Interrupted rotation (process restart before commit) => state remains `rotating`;
  recovery path is explicit: operator/adapter must run health check then commit or
  abort. No automatic retry that could activate an unverified candidate.

## Redaction / safety invariants

- No credential secret, token, password, cookie, or API key in state, events,
  errors, or `repr`.
- Audit events carry refs/ids/reason codes only.
- Errors are typed; messages contain no secret values.
- State transitions are atomic under a caller-provided lock in real wiring; this
  pure module exposes deterministic transition functions for testing.

## Tests (offline)

`experiments/media_admin_620_cred/test_credential_lifecycle.py` covers:
- happy-path rotation commit on passing health check
- health-check failure => rollback, no version bump, candidate discarded
- operator abort => rollback
- revoke blocks use; expired blocks use; missing blocks use
- revoked/expired cannot be rotated without re-provisioning
- health check ref mismatch / stale check rejected
- audit events contain no canary secret values
- idempotent revoke behavior is explicit
- interrupted/rotating state blocks normal use until resolved
