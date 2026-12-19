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

- `begin_rotation(actor, candidate_ref, reason, now?)`:
  requires `active` state and a verified operator/admin actor ref supplied by the
  upstream boundary. This module enforces actor/ref syntax and bounds only;
  authorization/role verification is upstream. Candidate ref must differ from
  active ref. Records staged candidate ref only (no secret). Moves
  `active -> rotating`, increments `rotation_generation`, and records
  `rotation_started_at`.
- `commit_rotation(actor, health, now?, max_age_seconds?)`:
  requires `rotating` state and a valid injected `HealthCheck`. The health check
  is validated before any state change. On success (`ok=true`): candidate becomes
  active, version increments, staged candidate/start are cleared. On health
  failure (`ok=false`): automatic rollback to active (old ref), no version bump.
- `abort_rotation(actor, reason, now?)`: operator rollback; `rotating -> active`,
  candidate discarded, no version bump.
- `revoke(actor, reason, now?)`: `active|rotating|expired|missing -> revoked`;
  idempotent for already-revoked; clears staged candidate/start.
- `expire(actor?, observed_at?, reason?)`: `active|rotating -> expired` (fail closed);
  idempotent for already-expired. `observed_at` is the explicit observed expiry time.
- `validate_for_use(now?)`: pure local gate; returns redacted decision. `now` is
  accepted as caller-supplied evaluation time for correlation/logging; usability is
  based on explicit lifecycle state (expiry is an observed transition), not inferred
  from `now`. Real adapters must still revalidate auth before commit.

All operations emit redacted audit events (credential ref, actor id, reason code,
state transition, version, rotation generation, candidate/superseded refs as ids)
with NO secret/candidate value.

## Health check contract

Health check is an injected boundary result, not performed by this module:
- `ok: bool` (strict bool; truthy/falsey non-bool values rejected)
- `credential_ref`, `candidate_ref` (safe identifier refs)
- `rotation_generation` (int >= 1; must match current rotation attempt)
- `checked_at` (finite number, not bool)
- `probe`: bounded safe identifier (e.g. `jellyfin:/Users/Me`, `qb:/api/v2/app/version`)
- `detail_code`: bounded safe reason code; no secrets/URLs with tokens

Validation/commit rules (typed `InvalidHealthCheck` before any state change):
- `health` must be a `HealthCheck` (not `None`/wrong type).
- `ok` must be bool; `checked_at` must be finite number and not bool.
- refs/probe/detail_code must use safe identifier/reason-code syntax.
- `credential_ref` must match the active credential ref; `candidate_ref` must match
  the staged candidate ref.
- `rotation_generation` must match the current rotation attempt (prevents replay of
  a previous attempt's check).
- freshness: `checked_at` must be >= `rotation_started_at`, must not be in the future
  beyond small clock skew, and must not be older than `max_age_seconds` at commit.
- A missing/failed/stale/mismatched health check never commits.

## Revocation / rotation support

Where the upstream service supports explicit revocation/rotation, the adapter must
perform it and report a redacted outcome. **Deferred/gap (offline slice):** this
module does not model adapter revocation confirmation/outcome; it records local
lifecycle state only. Real wiring must surface unsupported revocation/rotation as an
explicit operator-visible gap requiring confirmation, and must not silently claim
upstream revocation succeeded.

## Rollback

- Failed health check => automatic rollback to previous active ref (no version bump).
- Operator `abort_rotation` => rollback to previous active ref.
- Interrupted rotation (process restart before commit) => state remains `rotating`;
  recovery path is explicit: operator/adapter must run a fresh health check bound to
  the same rotation generation (or explicitly abort and start a new rotation). No
  automatic retry that could activate an unverified candidate.

## Redaction / safety invariants

- No credential secret, token, password, cookie, or API key in state, events,
  errors, or `repr`.
- Refs/actor/reason/probe/detail_code are constrained to safe identifier/reason-code
  syntax and bounded length; unsafe/secret-like values are rejected (not stored).
- Audit events carry refs/ids/reason codes only.
- Errors are typed; messages contain no secret values.
- State transitions are deterministic in this pure module; real wiring must provide
  atomicity/locking.

## Audit event semantics

- `begin_rotation`: `candidate_ref` = staged candidate.
- `commit_rotation` success: `candidate_ref` = committed candidate, `superseded_ref` = old active ref.
- `commit_rotation` failure/rollback: `candidate_ref` = staged candidate that was not committed, `superseded_ref` = null.
- `abort_rotation`: `candidate_ref` = discarded staged candidate.
- `revoke`/`expire`: candidate fields are null; staged candidate/start cleared.

## Tests (offline)

`experiments/media_admin_620_cred/test_credential_lifecycle.py` covers:
- happy-path rotation commit on passing health check
- health-check failure => rollback, no version bump, candidate discarded
- operator abort => rollback
- revoke blocks use; expired blocks use; missing blocks use
- revoked/expired/missing cannot be rotated
- health check ref mismatch rejected
- strict health validation: `ok` must be bool; `checked_at` must be finite number (not bool)
- `commit_rotation(health=None)` raises typed `InvalidHealthCheck` (no AttributeError)
- stale health check rejected (max age / freshness)
- health check predating rotation attempt rejected
- replayed health check from previous rotation generation rejected
- rotation-generation binding enforced
- audit/event fields reject canary/secret-like injection; normal outputs contain no canary
- idempotent revoke/expire behavior is explicit
- interrupted/rotating state blocks normal use until resolved
- commit_rotation event ref semantics (`candidate_ref`/`superseded_ref`)
