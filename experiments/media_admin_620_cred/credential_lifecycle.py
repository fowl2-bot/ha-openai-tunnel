"""Pure credential lifecycle boundary for ha-mcp #620 (offline).

No network, no real secrets, no service calls. Adapters inject health/revocation
outcomes. State/audit/errors must never contain credential secret values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import math
import re
import time


class LifecycleError(ValueError):
    """Typed lifecycle error. Message must not include secret values."""


class InvalidTransition(LifecycleError):
    pass


class InvalidHealthCheck(LifecycleError):
    pass


STATES = {"active", "rotating", "revoked", "expired", "missing"}
# Safe identifier/reason-code syntax: no secrets, no whitespace/newlines, bounded.
_SAFE_TEXT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:._/@-]{0,199}$")
_DEFAULT_HEALTH_MAX_AGE_SECONDS = 300.0
_CLOCK_SKEW_SECONDS = 5.0


def _now() -> float:
    return time.time()


def _require_text(name: str, value: object, *, err: type[LifecycleError] = LifecycleError) -> str:
    if not isinstance(value, str) or not value:
        raise err(f"{name} must be a non-empty string")
    if len(value) > 200:
        raise err(f"{name} too long")
    if not _SAFE_TEXT_RE.fullmatch(value):
        raise err(f"{name} must use safe identifier/reason-code syntax")
    return value


def _require_ref(name: str, value: object, *, err: type[LifecycleError] = LifecycleError) -> str:
    # refs are identifiers, not secrets; keep them bounded/simple
    return _require_text(name, value, err=err)


def _require_actor(actor: object, *, err: type[LifecycleError] = LifecycleError) -> str:
    # Actor is a verified identity ref provided by upstream boundary.
    # This module enforces ref syntax/bounds only; authorization is upstream.
    return _require_text("actor", actor, err=err)


def _require_finite_number(name: str, value: object) -> float:
    # Strict numeric validation: bool is rejected even though bool subclasses int.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidHealthCheck(f"{name} must be a finite number")
    n = float(value)
    if not math.isfinite(n):
        raise InvalidHealthCheck(f"{name} must be a finite number")
    return n


@dataclass(frozen=True)
class HealthCheck:
    ok: bool
    credential_ref: str
    candidate_ref: str
    checked_at: float
    probe: str
    detail_code: str = "ok"
    # Binds this check to a specific rotation attempt/generation to prevent replay.
    rotation_generation: int = 0

    def validate(self) -> None:
        if not isinstance(self.ok, bool):
            raise InvalidHealthCheck("ok must be bool")
        _require_ref("credential_ref", self.credential_ref, err=InvalidHealthCheck)
        _require_ref("candidate_ref", self.candidate_ref, err=InvalidHealthCheck)
        _require_text("probe", self.probe, err=InvalidHealthCheck)
        _require_text("detail_code", self.detail_code, err=InvalidHealthCheck)
        _require_finite_number("checked_at", self.checked_at)
        if isinstance(self.rotation_generation, bool) or not isinstance(self.rotation_generation, int):
            raise InvalidHealthCheck("rotation_generation must be int")
        if self.rotation_generation < 1:
            raise InvalidHealthCheck("rotation_generation must be >= 1")


@dataclass
class CredentialRecord:
    credential_ref: str
    state: str = "active"
    version: int = 1
    staged_candidate_ref: Optional[str] = None
    last_actor: Optional[str] = None
    last_reason: Optional[str] = None
    updated_at: float = field(default_factory=_now)
    rotation_generation: int = 0
    rotation_started_at: Optional[float] = None

    def __post_init__(self) -> None:
        _require_ref("credential_ref", self.credential_ref)
        if self.state not in STATES:
            raise LifecycleError(f"unknown state: {self.state!r}")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise LifecycleError("version must be >= 1")
        if isinstance(self.rotation_generation, bool) or not isinstance(self.rotation_generation, int) or self.rotation_generation < 0:
            raise LifecycleError("rotation_generation must be >= 0")
        if self.staged_candidate_ref is not None:
            _require_ref("staged_candidate_ref", self.staged_candidate_ref)
        if self.last_actor is not None:
            _require_actor(self.last_actor)
        if self.last_reason is not None:
            _require_text("last_reason", self.last_reason)
        if self.rotation_started_at is not None:
            if isinstance(self.rotation_started_at, bool) or not isinstance(self.rotation_started_at, (int, float)):
                raise LifecycleError("rotation_started_at must be a finite number")
            if not math.isfinite(float(self.rotation_started_at)):
                raise LifecycleError("rotation_started_at must be a finite number")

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
            "rotation_generation": self.rotation_generation,
            "rotation_started_at": self.rotation_started_at,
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
    superseded_ref: Optional[str] = None
    rotation_generation: int = 0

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
            "superseded_ref": self.superseded_ref,
            "rotation_generation": self.rotation_generation,
        }


class CredentialLifecycle:
    def __init__(self, record: CredentialRecord):
        self.record = record
        self.events: List[AuditEvent] = []

    def _emit(self, **kw: Any) -> AuditEvent:
        ev = AuditEvent(**kw)
        self.events.append(ev)
        return ev

    def _clear_rotation(self) -> None:
        self.record.staged_candidate_ref = None
        self.record.rotation_started_at = None

    def validate_for_use(self, *, now: Optional[float] = None) -> Dict[str, Any]:
        # Pure local gate. Real adapters must still revalidate auth before commit.
        # `now` is accepted for caller-supplied time context (e.g. logging/correlation)
        # but expiry is an explicit observed state transition, not inferred here.
        ts = _now() if now is None else _require_finite_number("now", now)
        usable = self.record.state == "active"
        return {
            "credential_ref": self.record.credential_ref,
            "usable": usable,
            "state": self.record.state,
            "version": self.record.version,
            "reason": "ok" if usable else f"state_{self.record.state}",
            "evaluated_at": ts,
        }

    def begin_rotation(self, *, actor: str, candidate_ref: str, reason: str, now: Optional[float] = None) -> AuditEvent:
        actor = _require_actor(actor)
        candidate_ref = _require_ref("candidate_ref", candidate_ref)
        reason = _require_text("reason", reason)
        ts = _now() if now is None else _require_finite_number("now", now)
        if self.record.state != "active":
            raise InvalidTransition(f"cannot begin rotation from state {self.record.state}")
        if candidate_ref == self.record.credential_ref:
            raise LifecycleError("candidate_ref must differ from active credential_ref")
        before = self.record.state
        self.record.state = "rotating"
        self.record.staged_candidate_ref = candidate_ref
        self.record.last_actor = actor
        self.record.last_reason = reason
        self.record.updated_at = ts
        self.record.rotation_generation += 1
        self.record.rotation_started_at = ts
        return self._emit(
            action="begin_rotation", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason=reason, ok=True,
            candidate_ref=candidate_ref, rotation_generation=self.record.rotation_generation,
        )

    def commit_rotation(
        self,
        *,
        actor: str,
        health: HealthCheck,
        now: Optional[float] = None,
        max_age_seconds: float = _DEFAULT_HEALTH_MAX_AGE_SECONDS,
    ) -> AuditEvent:
        actor = _require_actor(actor)
        if not isinstance(health, HealthCheck):
            raise InvalidHealthCheck("health must be a HealthCheck")
        health.validate()
        ts = _now() if now is None else _require_finite_number("now", now)
        max_age = _require_finite_number("max_age_seconds", max_age_seconds)
        if max_age <= 0:
            raise InvalidHealthCheck("max_age_seconds must be > 0")
        if self.record.state != "rotating":
            raise InvalidTransition(f"cannot commit rotation from state {self.record.state}")
        staged = self.record.staged_candidate_ref
        started = self.record.rotation_started_at
        if not staged or started is None:
            raise InvalidTransition("rotating state missing staged candidate or rotation start")
        if health.credential_ref != self.record.credential_ref:
            raise InvalidHealthCheck("health check credential_ref mismatch")
        if health.candidate_ref != staged:
            raise InvalidHealthCheck("health check candidate_ref mismatch")
        if health.rotation_generation != self.record.rotation_generation:
            raise InvalidHealthCheck("health check rotation_generation mismatch")
        started_f = float(started)
        if health.checked_at < started_f:
            raise InvalidHealthCheck("health check predates rotation attempt")
        if health.checked_at > ts + _CLOCK_SKEW_SECONDS:
            raise InvalidHealthCheck("health check is from the future")
        if (ts - health.checked_at) > max_age:
            raise InvalidHealthCheck("health check is stale")
        before = self.record.state
        if not health.ok:
            # Automatic rollback: keep old ref active, no version bump.
            self.record.state = "active"
            self._clear_rotation()
            self.record.last_actor = actor
            self.record.last_reason = "health_check_failed"
            self.record.updated_at = ts
            return self._emit(
                action="commit_rotation", credential_ref=self.record.credential_ref,
                actor=actor, from_state=before, to_state=self.record.state,
                version=self.record.version, reason="health_check_failed", ok=False,
                detail_code=health.detail_code or "health_check_failed",
                candidate_ref=staged,
                rotation_generation=self.record.rotation_generation,
            )
        # Commit: candidate becomes active ref; version increments.
        old_ref = self.record.credential_ref
        self.record.credential_ref = staged
        self.record.state = "active"
        self._clear_rotation()
        self.record.version += 1
        self.record.last_actor = actor
        self.record.last_reason = "rotation_committed"
        self.record.updated_at = ts
        return self._emit(
            action="commit_rotation", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason="rotation_committed", ok=True,
            detail_code=health.detail_code,
            candidate_ref=staged,
            superseded_ref=old_ref,
            rotation_generation=self.record.rotation_generation,
        )

    def abort_rotation(self, *, actor: str, reason: str, now: Optional[float] = None) -> AuditEvent:
        actor = _require_actor(actor)
        reason = _require_text("reason", reason)
        ts = _now() if now is None else _require_finite_number("now", now)
        if self.record.state != "rotating":
            raise InvalidTransition(f"cannot abort rotation from state {self.record.state}")
        before = self.record.state
        staged = self.record.staged_candidate_ref
        self.record.state = "active"
        self._clear_rotation()
        self.record.last_actor = actor
        self.record.last_reason = reason
        self.record.updated_at = ts
        return self._emit(
            action="abort_rotation", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason=reason, ok=True,
            candidate_ref=staged,
            rotation_generation=self.record.rotation_generation,
        )

    def revoke(self, *, actor: str, reason: str, now: Optional[float] = None) -> AuditEvent:
        actor = _require_actor(actor)
        reason = _require_text("reason", reason)
        ts = _now() if now is None else _require_finite_number("now", now)
        before = self.record.state
        if self.record.state == "revoked":
            return self._emit(
                action="revoke", credential_ref=self.record.credential_ref,
                actor=actor, from_state=before, to_state=self.record.state,
                version=self.record.version, reason=reason, ok=True,
                detail_code="already_revoked",
                rotation_generation=self.record.rotation_generation,
            )
        if self.record.state not in {"active", "rotating", "expired", "missing"}:
            raise InvalidTransition(f"cannot revoke from state {self.record.state}")
        self.record.state = "revoked"
        self._clear_rotation()
        self.record.last_actor = actor
        self.record.last_reason = reason
        self.record.updated_at = ts
        return self._emit(
            action="revoke", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason=reason, ok=True,
            rotation_generation=self.record.rotation_generation,
        )

    def expire(self, *, actor: Optional[str] = None, observed_at: Optional[float] = None, reason: str = "expired") -> AuditEvent:
        if actor is not None:
            actor = _require_actor(actor)
        reason = _require_text("reason", reason)
        before = self.record.state
        ts = _now() if observed_at is None else _require_finite_number("observed_at", observed_at)
        if self.record.state == "expired":
            return self._emit(
                action="expire", credential_ref=self.record.credential_ref,
                actor=actor, from_state=before, to_state=self.record.state,
                version=self.record.version, reason="already_expired", ok=True,
                detail_code="already_expired",
                rotation_generation=self.record.rotation_generation,
            )
        if self.record.state not in {"active", "rotating"}:
            raise InvalidTransition(f"cannot expire from state {self.record.state}")
        self.record.state = "expired"
        self._clear_rotation()
        self.record.last_actor = actor
        self.record.last_reason = reason
        self.record.updated_at = ts
        return self._emit(
            action="expire", credential_ref=self.record.credential_ref,
            actor=actor, from_state=before, to_state=self.record.state,
            version=self.record.version, reason=reason, ok=True,
            rotation_generation=self.record.rotation_generation,
        )
