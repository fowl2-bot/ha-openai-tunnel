"""Offline watcher supervision, scope and renewal regressions."""
import importlib.util
import json
from pathlib import Path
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


class BootstrapBindingsTests(unittest.TestCase):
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
            self.assertEqual(popen.call_args.args[0], ["/usr/sbin/gosu", "devshell", "/data/home/.local/bin/orch", "t3-watch", "--supervised"])
            self.assertEqual(popen.call_args.kwargs["env"]["ORCH_T3_WAKE_ENABLE"], "1")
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
