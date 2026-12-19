import unittest

from credential_lifecycle import (
    CredentialLifecycle,
    CredentialRecord,
    HealthCheck,
    InvalidHealthCheck,
    InvalidTransition,
    LifecycleError,
)


# Canary is intentionally secret-like (contains chars rejected by safe ref syntax)
# so tests can prove it cannot be injected into audited/typed fields.
CANARY = "SUPER SECRET CANARY=620\n"


def mk(active_ref="cred:jellyfin:admin:v1"):
    return CredentialLifecycle(CredentialRecord(credential_ref=active_ref))


def ok_health(lc, *, checked_at=100.0, candidate_ref="cred:jellyfin:admin:v2", ok=True, detail_code="ok", probe="jellyfin:/Users/Me"):
    return HealthCheck(
        ok=ok,
        credential_ref=lc.record.credential_ref if lc.record.state == "rotating" else "cred:jellyfin:admin:v1",
        candidate_ref=candidate_ref,
        checked_at=checked_at,
        probe=probe,
        detail_code=detail_code,
        rotation_generation=lc.record.rotation_generation,
    )


class CredentialLifecycleTests(unittest.TestCase):
    def test_happy_path_rotation_commit(self):
        lc = mk()
        ev1 = lc.begin_rotation(actor="admin:1", candidate_ref="cred:jellyfin:admin:v2", reason="scheduled_rotation", now=100.0)
        self.assertTrue(ev1.ok)
        self.assertEqual(lc.record.state, "rotating")
        self.assertEqual(lc.record.staged_candidate_ref, "cred:jellyfin:admin:v2")
        self.assertEqual(lc.record.version, 1)
        self.assertEqual(lc.record.rotation_generation, 1)

        health = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:jellyfin:admin:v2", checked_at=101.0, probe="jellyfin:/Users/Me", rotation_generation=1)
        ev2 = lc.commit_rotation(actor="admin:1", health=health, now=101.0)
        self.assertTrue(ev2.ok)
        self.assertEqual(lc.record.state, "active")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v2")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertEqual(lc.record.version, 2)
        self.assertEqual(ev2.candidate_ref, "cred:jellyfin:admin:v2")
        self.assertEqual(ev2.superseded_ref, "cred:jellyfin:admin:v1")
        self.assertEqual(ev2.rotation_generation, 1)
        self.assertTrue(lc.validate_for_use(now=102.0)["usable"])

    def test_health_failure_rolls_back_without_version_bump(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        health = HealthCheck(ok=False, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=11.0, probe="qb:/api/v2/app/version", detail_code="auth_failed", rotation_generation=1)
        ev = lc.commit_rotation(actor="admin:1", health=health, now=11.0)
        self.assertFalse(ev.ok)
        self.assertEqual(ev.detail_code, "auth_failed")
        self.assertEqual(lc.record.state, "active")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v1")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertIsNone(lc.record.rotation_started_at)
        self.assertEqual(lc.record.version, 1)
        self.assertTrue(lc.validate_for_use(now=12.0)["usable"])
        # failed commit keeps candidate_ref as staged candidate for audit consistency
        self.assertEqual(ev.candidate_ref, "cred:v2")
        self.assertIsNone(ev.superseded_ref)

    def test_operator_abort_rolls_back(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        ev = lc.abort_rotation(actor="admin:1", reason="operator_rollback", now=11.0)
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "active")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v1")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertIsNone(lc.record.rotation_started_at)
        self.assertEqual(lc.record.version, 1)

    def test_revoke_blocks_use_and_is_idempotent(self):
        lc = mk()
        ev = lc.revoke(actor="admin:1", reason="compromised", now=5.0)
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "revoked")
        self.assertFalse(lc.validate_for_use(now=6.0)["usable"])
        ev2 = lc.revoke(actor="admin:1", reason="compromised_again", now=7.0)
        self.assertTrue(ev2.ok)
        self.assertEqual(ev2.detail_code, "already_revoked")
        self.assertEqual(lc.record.state, "revoked")

    def test_revoked_cannot_be_rotated(self):
        lc = mk()
        lc.revoke(actor="admin:1", reason="compromised", now=5.0)
        with self.assertRaises(InvalidTransition):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=6.0)

    def test_expired_blocks_use(self):
        lc = mk()
        ev = lc.expire(observed_at=123.0, actor="observer:1", reason="expired")
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "expired")
        self.assertFalse(lc.validate_for_use(now=124.0)["usable"])
        with self.assertRaises(InvalidTransition):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=125.0)

    def test_missing_blocks_use(self):
        lc = CredentialLifecycle(CredentialRecord(credential_ref="cred:missing", state="missing"))
        d = lc.validate_for_use(now=1.0)
        self.assertFalse(d["usable"])
        self.assertEqual(d["reason"], "state_missing")
        with self.assertRaises(InvalidTransition):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=2.0)

    def test_cannot_begin_rotation_from_non_active(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=1.0)
        with self.assertRaises(InvalidTransition):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v3", reason="again", now=2.0)

    def test_commit_requires_matching_refs(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        bad = HealthCheck(ok=True, credential_ref="cred:other", candidate_ref="cred:v2", checked_at=11.0, probe="p", rotation_generation=1)
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=bad, now=11.0)
        bad2 = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:wrong", checked_at=11.0, probe="p", rotation_generation=1)
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=bad2, now=11.0)
        # state unchanged
        self.assertEqual(lc.record.state, "rotating")
        self.assertEqual(lc.record.staged_candidate_ref, "cred:v2")

    def test_health_ok_must_be_bool(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        bad = HealthCheck(ok="false", credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=11.0, probe="p", rotation_generation=1)
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=bad, now=11.0)
        bad2 = HealthCheck(ok=1, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=11.0, probe="p", rotation_generation=1)
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=bad2, now=11.0)
        # no state change on invalid health
        self.assertEqual(lc.record.state, "rotating")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v1")
        self.assertEqual(lc.record.version, 1)

    def test_checked_at_must_be_finite_number_not_bool(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        for bad_checked in (True, False, float("nan"), float("inf"), "-1", None):
            health = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=bad_checked, probe="p", rotation_generation=1)  # type: ignore[arg-type]
            with self.assertRaises(InvalidHealthCheck):
                lc.commit_rotation(actor="admin:1", health=health, now=11.0)
        self.assertEqual(lc.record.state, "rotating")

    def test_commit_rotation_none_health_is_typed_error(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=None)  # type: ignore[arg-type]
        self.assertEqual(lc.record.state, "rotating")
        self.assertEqual(lc.record.version, 1)

    def test_stale_health_check_rejected(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=100.0)
        stale = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=100.0, probe="p", rotation_generation=1)
        # checked_at is at start but now is too late
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=stale, now=1000.0, max_age_seconds=300.0)
        self.assertEqual(lc.record.state, "rotating")
        self.assertEqual(lc.record.version, 1)

    def test_health_check_predating_rotation_rejected(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=100.0)
        old = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=99.0, probe="p", rotation_generation=1)
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=old, now=101.0)
        self.assertEqual(lc.record.state, "rotating")

    def test_replayed_health_check_from_previous_rotation_rejected(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=100.0)
        old_ok = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=101.0, probe="p", rotation_generation=1)
        lc.abort_rotation(actor="admin:1", reason="abort", now=102.0)
        # new rotation, same candidate ref but different generation
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate_again", now=200.0)
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=old_ok, now=201.0)
        # must still be rotating, not committed by replay
        self.assertEqual(lc.record.state, "rotating")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v1")
        self.assertEqual(lc.record.version, 1)
        # correct check for current generation works
        good = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=201.0, probe="p", rotation_generation=2)
        ev = lc.commit_rotation(actor="admin:1", health=good, now=201.0)
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.version, 2)

    def test_revoke_during_rotation_clears_candidate(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        ev = lc.revoke(actor="admin:1", reason="compromised", now=11.0)
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "revoked")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertIsNone(lc.record.rotation_started_at)
        self.assertFalse(lc.validate_for_use(now=12.0)["usable"])

    def test_expire_during_rotation_blocks_use(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=10.0)
        lc.expire(observed_at=11.0)
        self.assertEqual(lc.record.state, "expired")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertIsNone(lc.record.rotation_started_at)

    def test_audit_has_no_secret_canary_and_rejects_canary_injection(self):
        lc = mk()
        # Canary must be rejected when injected into typed fields (not stored/emitted).
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate-" + CANARY, now=1.0)
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:" + CANARY, candidate_ref="cred:v2", reason="rotate", now=1.0)
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:" + CANARY, reason="rotate", now=1.0)

        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate", now=1.0)
        # detail_code/probe are also constrained
        with self.assertRaises(InvalidHealthCheck):
            bad = HealthCheck(ok=False, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=2.0, probe="p", detail_code="bad" + CANARY, rotation_generation=1)
            lc.commit_rotation(actor="admin:1", health=bad, now=2.0)
        with self.assertRaises(InvalidHealthCheck):
            bad = HealthCheck(ok=False, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=2.0, probe="p" + CANARY, detail_code="auth_failed", rotation_generation=1)
            lc.commit_rotation(actor="admin:1", health=bad, now=2.0)

        health = HealthCheck(ok=False, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=2.0, probe="probe:ok", detail_code="auth_failed", rotation_generation=1)
        lc.commit_rotation(actor="admin:1", health=health, now=2.0)
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v3", reason="retry", now=3.0)
        lc.abort_rotation(actor="admin:1", reason="operator_abort", now=4.0)
        lc.revoke(actor="admin:1", reason="done", now=5.0)

        text = repr(lc.events) + repr(lc.record.snapshot())
        self.assertNotIn(CANARY, text)
        # also ensure no field accidentally carries canary
        for ev in lc.events:
            for v in ev.as_dict().values():
                self.assertNotIn(CANARY, repr(v))

    def test_rejects_empty_refs_and_actor(self):
        lc = mk()
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="", candidate_ref="cred:v2", reason="r", now=1.0)
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="", reason="r", now=1.0)
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="", now=1.0)

    def test_rejects_unsafe_ref_syntax(self):
        lc = mk()
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin 1", candidate_ref="cred:v2", reason="r", now=1.0)
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2\n", reason="r", now=1.0)
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="r=bad", now=1.0)

    def test_candidate_must_differ_from_active(self):
        lc = mk()
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:jellyfin:admin:v1", reason="noop", now=1.0)

    def test_commit_requires_rotating_state(self):
        lc = mk()
        health = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=1.0, probe="p", rotation_generation=1)
        with self.assertRaises(InvalidTransition):
            lc.commit_rotation(actor="admin:1", health=health, now=1.0)

    def test_abort_requires_rotating_state(self):
        lc = mk()
        with self.assertRaises(InvalidTransition):
            lc.abort_rotation(actor="admin:1", reason="nope", now=1.0)

    def test_validate_for_use_reports_evaluated_at(self):
        lc = mk()
        out = lc.validate_for_use(now=42.0)
        self.assertEqual(out["evaluated_at"], 42.0)
        self.assertTrue(out["usable"])


if __name__ == "__main__":
    unittest.main()
