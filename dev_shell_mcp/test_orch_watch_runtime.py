"""Offline watcher supervision, scope and renewal regressions."""
from contextlib import ExitStack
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


class WatchBackoffTests(unittest.TestCase):
    OPTS = {"T3_AUTOSTART": "true", "ORCH_T3_WAKE_ENABLE": "true",
            "ORCH_T3_WAKE_ENVIRONMENT_ID": PIN, "ORCH_T3_PROVIDER_BINDINGS": BINDINGS}

    def setUp(self):
        self.t3 = types.SimpleNamespace(process=object(), maintenance_stopped=False,
                                       _maintenance_held=lambda: False)
        self.runtime = types.SimpleNamespace(active_release_id=lambda: "release1")
        self.exited = []
        self.procs = []

    def popen(self, *args, **kwargs):
        proc = types.SimpleNamespace(pid=100 + len(self.procs))
        self.procs.append(proc)
        return proc

    def patches(self, popen):
        stack = ExitStack()
        stack.enter_context(mock.patch.dict("sys.modules", {"orch_web_runtime": self.runtime}))
        stack.enter_context(mock.patch.object(S, "_leader_exited", side_effect=lambda p: any(p is e for e in self.exited)))
        stack.enter_context(mock.patch.object(S, "_sweep_crashed_group"))
        stack.enter_context(mock.patch.object(S.subprocess, "Popen", side_effect=popen))
        self.terminate = stack.enter_context(mock.patch.object(S, "terminate"))
        return stack

    def test_crash_loop_backoff_is_bounded(self):
        watch = S.OrchWatchSupervisor(self.OPTS, {})
        delays = []
        with self.patches(self.popen):
            now = 0.0
            for _ in range(7):
                watch.tick(now, self.t3)
                self.assertIsNotNone(watch.process)
                self.exited.append(watch.process)
                watch.tick(now + 0.1, self.t3)
                delays.append(watch.backoff)
                now = watch.retry_at
        self.assertEqual(delays, [15, 30, 60, 120, 240, 300, 300])
        self.assertEqual(watch.failures, 5)

    def test_launch_failure_backs_off(self):
        watch = S.OrchWatchSupervisor(self.OPTS, {})
        with self.patches(mock.Mock(side_effect=OSError("boom"))):
            watch.tick(0, self.t3)
            self.assertEqual(watch.backoff, 15)
            watch.tick(15, self.t3)
            self.assertEqual(watch.backoff, 30)
            watch.tick(45, self.t3)
            self.assertEqual(watch.backoff, 60)

    def test_sustained_uptime_resets_backoff(self):
        watch = S.OrchWatchSupervisor(self.OPTS, {})
        watch.failures = 4
        watch.backoff = 240
        with self.patches(self.popen):
            watch.tick(0, self.t3)
            self.exited.append(watch.process)
            watch.tick(600, self.t3)
        self.assertEqual(watch.backoff, 15)
        self.assertEqual(watch.failures, 1)

    def test_release_change_resets_backoff_and_restarts_now(self):
        watch = S.OrchWatchSupervisor(self.OPTS, {})
        watch.failures = 4
        watch.backoff = 240
        with self.patches(self.popen):
            watch.tick(0, self.t3)
            self.assertEqual(len(self.procs), 1)
            self.runtime.active_release_id = lambda: "release2"
            watch.tick(1, self.t3)
        self.assertEqual(len(self.procs), 2)
        self.assertEqual(watch.backoff, 15)
        self.assertEqual(watch.failures, 0)
        self.assertEqual(self.terminate.call_count, 1)
        self.assertEqual(watch.release_id, "release2")


if __name__ == "__main__":
    unittest.main()