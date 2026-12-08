"""Offline watcher supervision, scope and renewal regressions."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest import mock


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


W = load("watch_runtime", "orch_watch_runtime.py")
S = load("watch_start", "start.py")
PIN = "d1d6300a-6b4c-4426-b7bf-89eea62dd7a4"
BINDINGS = '{"opencode":{"instance":"opencode","driver":"opencode"}}'


class WatchRuntimeTests(unittest.TestCase):
    def test_mint_exact_scope_and_expiry(self):
        data = {"sessionId":"sid", "token":"fixture", "scopes":["orchestration:read"],
                "expiresAt":(datetime.now(timezone.utc)+timedelta(minutes=15)).isoformat()}
        with mock.patch.object(W, "command", return_value=data) as cmd:
            sid, token, deadline = W.mint({}, "orchestration:read")
            self.assertEqual((sid, token), ("sid", "fixture"))
            self.assertGreater(deadline, W.time.monotonic())
            self.assertIn("15m", cmd.call_args.args)
        for changes in ({"scopes":["orchestration:read", "orchestration:operate"]},
                        {"token":"bad token"}, {"expiresAt":datetime.now(timezone.utc).isoformat()}):
            with mock.patch.object(W, "command", return_value={**data, **changes}), mock.patch.object(W, "revoke") as revoke:
                with self.assertRaises(ValueError):
                    W.mint({}, "orchestration:read")
                revoke.assert_called_once_with({}, "sid")

    def test_pinned_descriptor_and_binding_validation(self):
        self.assertEqual(json.loads(W.bindings(BINDINGS)), json.loads(BINDINGS))
        for raw in ('{}', '{"invalid":{}}', '{"opencode":{"instance":"a","driver":"b"},"codex":{"instance":"a","driver":"b"}}'):
            with self.assertRaises(ValueError):
                W.bindings(raw)
        with self.assertRaises(ValueError):
            W.verify_environment("bad-pin")
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({"environmentId":PIN, "orchestrationProtocolVersion":2}).encode()
        with mock.patch.object(W, "build_opener") as opener:
            opener.return_value.open.return_value = response
            W.verify_environment(PIN)
            with self.assertRaises(ValueError):
                W.verify_environment("00000000-0000-0000-0000-000000000000")

    def test_junie_binding_is_exact_and_unambiguous(self):
        raw = json.loads(BINDINGS)
        raw["junie"] = {"instance": "junie", "driver": "acpRegistry"}
        self.assertEqual(json.loads(W.bindings(json.dumps(raw))), raw)
        for binding in ({"instance": "mistral-vibe", "driver": "acpRegistry"},
                        {"instance": "junie", "driver": "opencode"},
                        {"instance": "junie", "driver": "acpRegistry", "extra": "x"}):
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                W.bindings(json.dumps({"junie": binding}))
        raw["codex"] = raw["junie"]
        with self.assertRaises(ValueError):
            W.bindings(json.dumps(raw))

    def test_private_state_and_token_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            W.private_dir(path)
            token = path / "read"
            W.write_token(token, "fixture")
            self.assertEqual(token.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                W.write_token(token, "replacement")
            self.assertEqual(token.read_text(), "fixture")
            path.chmod(0o755)
            with self.assertRaises(ValueError):
                W.private_dir(path)
            link = Path(directory) / "link"
            link.symlink_to(path, target_is_directory=True)
            with self.assertRaises(ValueError):
                W.private_dir(link)

    def test_renewal_stops_child_and_revokes_pair(self):
        for routine, expected in [("0","0"), ("1","1"), ("true","0")]:
            with self.subTest(routine=routine):
                with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {
                    "HOME":"/data/home", "ORCH_T3_WAKE_ENVIRONMENT_ID":PIN, "ORCH_T3_PROVIDER_BINDINGS":BINDINGS,
                    "ORCH_T3_ROUTINE_WAKE_ENABLE":routine, "SUPERVISOR_TOKEN":"not-for-child", "ORCH_T3_TOKEN_FILE":"not-for-child",
                }, clear=True), mock.patch.object(W, "STOP", False), mock.patch.object(W, "STATE", Path(directory)/"state"), mock.patch.object(W, "verify_environment"), mock.patch.object(W.signal, "signal"), mock.patch.object(W, "mint", side_effect=[("read-id","read-secret",1000), ("operate-id","operate-secret",1000)]), mock.patch.object(W.time, "monotonic", side_effect=[1, 900]), mock.patch.object(W, "revoke") as revoke, mock.patch.object(W.subprocess, "Popen") as popen:
                    process = popen.return_value
                    process.poll.return_value = None
                    self.assertEqual(W.main(), 0)
                    process.terminate.assert_called_once()
                    self.assertEqual([call.args[1] for call in revoke.call_args_list], ["read-id", "operate-id"])
                    child_env = popen.call_args.kwargs["env"]
                    self.assertNotIn("SUPERVISOR_TOKEN", child_env)
                    self.assertEqual(child_env["ORCH_T3_WAKE_ENABLE"], "1")
                    self.assertEqual(child_env["ORCH_T3_ROUTINE_WAKE_ENABLE"], expected)
                    self.assertNotIn("read-secret", str(popen.call_args))
                    self.assertFalse(Path(child_env["ORCH_T3_TOKEN_FILE"]).exists())
                    self.assertTrue((Path(directory)/"state").is_dir())

    def test_second_mint_failure_revokes_first_without_launch(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {"ORCH_T3_WAKE_ENVIRONMENT_ID":PIN,"ORCH_T3_PROVIDER_BINDINGS":BINDINGS}, clear=True), mock.patch.object(W, "STOP", False), mock.patch.object(W, "STATE", Path(directory)/"state"), mock.patch.object(W.signal, "signal"), mock.patch.object(W, "verify_environment"), mock.patch.object(W, "mint", side_effect=[("read-id","secret",1000),ValueError("failed")]), mock.patch.object(W, "revoke") as revoke, mock.patch.object(W.subprocess, "Popen") as popen:
            self.assertEqual(W.main(), 1)
            revoke.assert_called_once_with({}, "read-id")
            popen.assert_not_called()


class WatchSupervisorTests(unittest.TestCase):
    def test_default_off_maintenance_and_release_restart(self):
        opts = {"T3_AUTOSTART":"true", "ORCH_T3_WAKE_ENVIRONMENT_ID":PIN, "ORCH_T3_PROVIDER_BINDINGS":BINDINGS}
        t3 = types.SimpleNamespace(process=object(), maintenance_stopped=False, _maintenance_held=lambda: False)
        runtime = types.SimpleNamespace(active_release_id=lambda: "release1")
        with mock.patch.dict("sys.modules", {"orch_web_runtime":runtime}), mock.patch.object(S, "_leader_exited", return_value=False), mock.patch.object(S.subprocess, "Popen") as popen, mock.patch.object(S, "terminate") as terminate:
            S.OrchWatchSupervisor(opts, {}).tick(1, t3)
            popen.assert_not_called()
            watch = S.OrchWatchSupervisor({**opts,"ORCH_T3_WAKE_ENABLE":"true"}, {"HOME":"/data/home","SUPERVISOR_TOKEN":"secret"})
            watch.tick(1, t3)
            self.assertEqual(popen.call_count, 1)
            self.assertEqual(popen.call_args.kwargs["env"]["ORCH_T3_ROUTINE_WAKE_ENABLE"], "0")
            for urgent, routine, autostart, expected in [("true", "true", "true", "1"), ("false", "true", "true", "0"), ("true", "true", "false", "0"), ("true", "false", "true", "0")]:
                candidate = S.OrchWatchSupervisor({**opts, "ORCH_T3_WAKE_ENABLE": urgent, "ORCH_T3_ROUTINE_WAKE_ENABLE": routine, "T3_AUTOSTART": autostart}, {"ORCH_T3_ROUTINE_WAKE_ENABLE":"1"})
                self.assertEqual(candidate.env["ORCH_T3_ROUTINE_WAKE_ENABLE"], expected)
            self.assertNotIn("SUPERVISOR_TOKEN", popen.call_args.kwargs["env"])
            watch.tick(2, t3)
            self.assertEqual(popen.call_count, 1)
            runtime.active_release_id = lambda: "release2"
            watch.tick(20, t3)
            self.assertEqual(popen.call_count, 2)
            self.assertEqual(terminate.call_count, 1)
            t3.maintenance_stopped = True
            watch.tick(21, t3)
            self.assertIsNone(watch.process)
            self.assertEqual(terminate.call_count, 2)


if __name__ == "__main__":
    unittest.main()
