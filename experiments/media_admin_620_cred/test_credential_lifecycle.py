import unittest

from credential_lifecycle import (
    CredentialLifecycle,
    CredentialRecord,
    HealthCheck,
    InvalidHealthCheck,
    InvalidTransition,
    LifecycleError,
)


CANARY = "SUPER_SECRET_CANARY_VALUE_620"


def mk(active_ref="cred:jellyfin:admin:v1"):
    return CredentialLifecycle(CredentialRecord(credential_ref=active_ref))


class CredentialLifecycleTests(unittest.TestCase):
    def test_happy_path_rotation_commit(self):
        lc = mk()
        ev1 = lc.begin_rotation(actor="admin:1", candidate_ref="cred:jellyfin:admin:v2", reason="scheduled_rotation")
        self.assertTrue(ev1.ok)
        self.assertEqual(lc.record.state, "rotating")
        self.assertEqual(lc.record.staged_candidate_ref, "cred:jellyfin:admin:v2")
        self.assertEqual(lc.record.version, 1)

        health = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:jellyfin:admin:v2", checked_at=1.0, probe="jellyfin:/Users/Me")
        ev2 = lc.commit_rotation(actor="admin:1", health=health)
        self.assertTrue(ev2.ok)
        self.assertEqual(lc.record.state, "active")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v2")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertEqual(lc.record.version, 2)
        self.assertTrue(lc.validate_for_use()["usable"])

    def test_health_failure_rolls_back_without_version_bump(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")
        health = HealthCheck(ok=False, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=2.0, probe="qb:/api/v2/app/version", detail_code="auth_failed")
        ev = lc.commit_rotation(actor="admin:1", health=health)
        self.assertFalse(ev.ok)
        self.assertEqual(ev.detail_code, "auth_failed")
        self.assertEqual(lc.record.state, "active")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v1")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertEqual(lc.record.version, 1)
        self.assertTrue(lc.validate_for_use()["usable"])

    def test_operator_abort_rolls_back(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")
        ev = lc.abort_rotation(actor="admin:1", reason="operator_rollback")
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "active")
        self.assertEqual(lc.record.credential_ref, "cred:jellyfin:admin:v1")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertEqual(lc.record.version, 1)

    def test_revoke_blocks_use_and_is_idempotent(self):
        lc = mk()
        ev = lc.revoke(actor="admin:1", reason="compromised")
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "revoked")
        self.assertFalse(lc.validate_for_use()["usable"])
        ev2 = lc.revoke(actor="admin:1", reason="compromised_again")
        self.assertTrue(ev2.ok)
        self.assertEqual(ev2.detail_code, "already_revoked")
        self.assertEqual(lc.record.state, "revoked")

    def test_expired_blocks_use(self):
        lc = mk()
        ev = lc.expire(observed_at=123.0)
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "expired")
        self.assertFalse(lc.validate_for_use()["usable"])
        with self.assertRaises(InvalidTransition):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")

    def test_missing_blocks_use(self):
        lc = CredentialLifecycle(CredentialRecord(credential_ref="cred:missing", state="missing"))
        d = lc.validate_for_use()
        self.assertFalse(d["usable"])
        self.assertEqual(d["reason"], "state_missing")
        with self.assertRaises(InvalidTransition):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")

    def test_cannot_begin_rotation_from_non_active(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")
        with self.assertRaises(InvalidTransition):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v3", reason="again")

    def test_commit_requires_matching_refs(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")
        bad = HealthCheck(ok=True, credential_ref="cred:other", candidate_ref="cred:v2", checked_at=1.0, probe="p")
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=bad)
        bad2 = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:wrong", checked_at=1.0, probe="p")
        with self.assertRaises(InvalidHealthCheck):
            lc.commit_rotation(actor="admin:1", health=bad2)
        # state unchanged
        self.assertEqual(lc.record.state, "rotating")

    def test_revoke_during_rotation_clears_candidate(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")
        ev = lc.revoke(actor="admin:1", reason="compromised")
        self.assertTrue(ev.ok)
        self.assertEqual(lc.record.state, "revoked")
        self.assertIsNone(lc.record.staged_candidate_ref)
        self.assertFalse(lc.validate_for_use()["usable"])

    def test_expire_during_rotation_blocks_use(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")
        lc.expire()
        self.assertEqual(lc.record.state, "expired")
        self.assertIsNone(lc.record.staged_candidate_ref)

    def test_audit_has_no_secret_canary(self):
        lc = mk()
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="rotate")
        health = HealthCheck(ok=False, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=1.0, probe="p", detail_code="auth_failed")
        lc.commit_rotation(actor="admin:1", health=health)
        lc.begin_rotation(actor="admin:1", candidate_ref="cred:v3", reason="retry")
        lc.abort_rotation(actor="admin:1", reason="operator_abort")
        lc.revoke(actor="admin:1", reason="done")
        text = repr(lc.events) + repr(lc.record.snapshot())
        self.assertNotIn(CANARY, text)
        # also ensure no field accidentally carries canary
        for ev in lc.events:
            for v in ev.as_dict().values():
                self.assertNotIn(CANARY, repr(v))

    def test_rejects_empty_refs_and_actor(self):
        lc = mk()
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="", candidate_ref="cred:v2", reason="r")
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="", reason="r")
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:v2", reason="")

    def test_candidate_must_differ_from_active(self):
        lc = mk()
        with self.assertRaises(LifecycleError):
            lc.begin_rotation(actor="admin:1", candidate_ref="cred:jellyfin:admin:v1", reason="noop")

    def test_commit_requires_rotating_state(self):
        lc = mk()
        health = HealthCheck(ok=True, credential_ref="cred:jellyfin:admin:v1", candidate_ref="cred:v2", checked_at=1.0, probe="p")
        with self.assertRaises(InvalidTransition):
            lc.commit_rotation(actor="admin:1", health=health)

    def test_abort_requires_rotating_state(self):
        lc = mk()
        with self.assertRaises(InvalidTransition):
            lc.abort_rotation(actor="admin:1", reason="nope")


if __name__ == "__main__":
    unittest.main()
