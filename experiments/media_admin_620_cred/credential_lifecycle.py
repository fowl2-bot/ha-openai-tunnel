"""Pure credential lifecycle boundary for ha-mcp #620 (offline).

No network, no real secrets, no service calls. Adapters inject health/revocation
outcomes. State/audit/errors must never contain credential secret values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import time


class LifecycleError(ValueError):
    """Typed lifecycle error. Message must not include secret values."""


class InvalidTransition(LifecycleError):
    pass


class InvalidHealthCheck(LifecycleError):
    pass


STATES = {"active", "rotating", "revoked", "expired", "missing"}


def _now() -> float:
    return time.time()


def _require_ref(name: str, value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LifecycleError(f"{name} must be a non-empty string ref")
    # refs are identifiers, not secrets; keep them bounded/simple
    if len(value) > 200:
        raise LifecycleError(f"{name} too long")
    return value


def _require_actor(actor: str) -> str:
    if not isinstance(actor, str) or not actor.strip():
        raise LifecycleError("actor must be a non-empty verified identity ref")
    if len(actor) > 200:
        raise LifecycleError("actor too long")
    return actor


@dataclass(frozen=True)
class HealthCheck:
    ok: bool
    credential_ref: str
    candidate_ref: str
    checked_at: float
    probe: str
    detail_code: str = "ok"

    def validate(self) -> None:
        _require_ref("credential_ref", self.credential_ref)
        _require_ref("candidate_ref", self.candidate_ref)
        if not isinstance(self.probe, str) or not self.probe.strip() or len(self.probe) > 200:
            raise InvalidHealthCheck("probe must be a bounded non-empty string")
        if not isinstance(self.detail_code, str) or len(self.detail_code) > 200:
            raise InvalidHealthCheck("detail_code must be bounded string")
        if not isinstance(self.checked_at, (int, float)):
            raise InvalidHealthCheck("checked_at must be numeric")


@dataclass
class CredentialRecord:
    credential_ref: str
    state: str = "active"
    version: int = 1
    staged_candidate_ref: Optional[str] = None
    last_actor: Optional[str] = None
    last_reason: Optional[str] = None
    updated_at: float = field(default_factory=_now)

    def __post_init__(self) -> None:
        _require_ref("credential_ref", self.credential_ref)
        if self.state not in STATES:
            raise LifecycleError(f"unknown state: {self.state!r}")
        if self.version < 1:
            raise LifecycleError("version must be >= 1")

    def snapshot(self) -> Dict[str, Any]:
        # Redacted snapshot: refs/state only, never secrets.
        return {
            "credential_ref": self.credential_ref,
            "state": self.state,
            "version": self.version,
            "staged_candidate_ref": self.staged_candidate_ref,
            "last_actor": self.last_actor,
            "last_reason": self.last_reason,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class AuditEvent:
    action: str
    credential_ref: str
    actor: Optional[str]
    from_state: str
    to_state: str
    version: int
    reason: str
    ok: bool
    detail_code: str = "ok"
    candidate_ref: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "credential_ref": self.credential_ref,
            "actor": self.actor,
            "from_state": self.from_state,
            "to_state": self.to_state,
            "version": self.version,
            "reason": self.reason,
            "ok": self.ok,
            "detail_code": self.detail_code,
            "candidate_ref": self.candidate_ref,
        }


class CredentialLifecycle:
    def __init__(self, record: CredentialRecord):
        self.record = record
        self.events: List[AuditEvent] = []

    def _emit(self, **kw: Any) -> AuditEvent:
        ev = AuditEvent(**kw)
        self.events.append(ev)
        return ev

    def validate_for_use(self, *, now: Optional[float] = None) -> Dict[str, Any]:
        # Pure local gate. Real adapters must still revalidate auth before commit.
        _ = _now() if now is None else now
        usable = self.record.state == "active"
        return {
            "credential_ref": self.record.credential_ref,
            "usable": usable,
            "state": self.record.state,
            "version": self.record.version,
            "reason": "ok" if usable else f"state_{self.record.state}",
        }

    def begin_rotation(self, *, actor: str, candidate_ref: str, reason: str) -> AuditEvent:
        actor = _require_actor(actor)
        candidate_ref = _require_ref("candidate_ref", candidate_ref)
        reason = _require_ref("reason", reason)
        if self.record.state != "active":
            raise InvalidTransition(f"cannot begin rotation from state {self.record.state}")
        if candidate_ref == self.record.credential_ref:
            raise LifecycleError("candidate_ref must differ from active credential_ref")
        before = self.record.state
        self.record.state = "rotating"
        self.record.staged_candidate_ref = candidate_ref
        self.record.last_actor = actor
        self.record.last_reason = reason
        self.record.updated_at = _now()
        return self._emit(
            action="begin_rotation", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason=reason, ok=True,
            candidate_ref=candidate_ref,
        )

    def commit_rotation(self, *, actor: str, health: HealthCheck) -> AuditEvent:
        actor = _require_actor(actor)
        health.validate()
        if self.record.state != "rotating":
            raise InvalidTransition(f"cannot commit rotation from state {self.record.state}")
        staged = self.record.staged_candidate_ref
        if not staged:
            raise InvalidTransition("rotating state missing staged candidate")
        if health.credential_ref != self.record.credential_ref:
            raise InvalidHealthCheck("health check credential_ref mismatch")
        if health.candidate_ref != staged:
            raise InvalidHealthCheck("health check candidate_ref mismatch")
        before = self.record.state
        if not health.ok:
            # Automatic rollback: keep old ref active, no version bump.
            self.record.state = "active"
            self.record.staged_candidate_ref = None
            self.record.last_actor = actor
            self.record.last_reason = "health_check_failed"
            self.record.updated_at = _now()
            return self._emit(
                action="commit_rotation", credential_ref=self.record.credential_ref,
                actor=actor, from_state=before, to_state=self.record.state,
                version=self.record.version, reason="health_check_failed", ok=False,
                detail_code=health.detail_code or "health_check_failed",
                candidate_ref=staged,
            )
        # Commit: candidate becomes active ref; version increments.
        old_ref = self.record.credential_ref
        self.record.credential_ref = staged
        self.record.state = "active"
        self.record.staged_candidate_ref = None
        self.record.version += 1
        self.record.last_actor = actor
        self.record.last_reason = "rotation_committed"
        self.record.updated_at = _now()
        return self._emit(
            action="commit_rotation", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason="rotation_committed", ok=True,
            detail_code=health.detail_code,
            candidate_ref=old_ref,  # old ref shown as superseded ref (redacted id only)
        )

    def abort_rotation(self, *, actor: str, reason: str) -> AuditEvent:
        actor = _require_actor(actor)
        reason = _require_ref("reason", reason)
        if self.record.state != "rotating":
            raise InvalidTransition(f"cannot abort rotation from state {self.record.state}")
        before = self.record.state
        staged = self.record.staged_candidate_ref
        self.record.state = "active"
        self.record.staged_candidate_ref = None
        self.record.last_actor = actor
        self.record.last_reason = reason
        self.record.updated_at = _now()
        return self._emit(
            action="abort_rotation", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason=reason, ok=True,
            candidate_ref=staged,
        )

    def revoke(self, *, actor: str, reason: str) -> AuditEvent:
        actor = _require_actor(actor)
        reason = _require_ref("reason", reason)
        before = self.record.state
        if self.record.state == "revoked":
            return self._emit(
                action="revoke", credential_ref=self.record.credential_ref,
                actor=actor, from_state=before, to_state=self.record.state,
                version=self.record.version, reason=reason, ok=True,
                detail_code="already_revoked",
            )
        if self.record.state not in {"active", "rotating", "expired", "missing"}:
            raise InvalidTransition(f"cannot revoke from state {self.record.state}")
        self.record.state = "revoked"
        self.record.staged_candidate_ref = None
        self.record.last_actor = actor
        self.record.last_reason = reason
        self.record.updated_at = _now()
        return self._emit(
            action="revoke", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason=reason, ok=True,
        )

    def expire(self, *, observed_at: Optional[float] = None) -> AuditEvent:
        before = self.record.state
        if self.record.state == "expired":
            return self._emit(
                action="expire", credential_ref=self.record.credential_ref,
                actor=None, from_state=before, to_state=self.record.state,
                version=self.record.version, reason="already_expired", ok=True,
                detail_code="already_expired",
            )
        if self.record.state not in {"active", "rotating"}:
            raise InvalidTransition(f"cannot expire from state {self.record.state}")
        self.record.state = "expired"
        self.record.staged_candidate_ref = None
        self.record.last_reason = "expired"
        self.record.updated_at = _now() if observed_at is None else float(observed_at)
        return self._emit(
            action="expire", credential_ref=self.record.credential_ref,
            actor=None, from_state=before, to_state=self.record.state,
            version=self.record.version, reason="expired", ok=True,
        )
