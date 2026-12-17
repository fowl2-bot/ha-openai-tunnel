"""Isolated regression tests for supervised relay-shell and its diagnostics.

Covers: external SIGTERM, external SIGINT, failed start, crash loop with
bounded backoff, supervisor-initiated stop, relay-shell death not taking
down other children, the signal provenance formatter (simulated data), the
signalfd parser and the provenance whitelist.
"""

import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location(
    "dev_shell_start", Path(__file__).with_name("start.py")
)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def read_events(path) -> list[dict]:
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(line) for line in lines if line.strip()]


class RelaySupervisorCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.events = base / "relay-shell-events.jsonl"
        self.outage = base / "relay-shell-outage.json"
        self.provenance = base / "relay-shell-signal.json"
        for target, value in (
            ("RELAY_EVENTS_LOG", self.events),
            ("RELAY_OUTAGE_FILE", self.outage),
            ("RELAY_SIGNAL_PROVENANCE_FILE", self.provenance),
            ("DIAG_DIR", base),
        ):
            patcher = patch.object(app, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        listening = patch.object(app, "is_listening", return_value=False)
        listening.start()
        self.addCleanup(listening.stop)
        log = patch.object(app, "log")
        log.start()
        self.addCleanup(log.stop)

    def write_provenance(self, **overrides):
        record = {
            "schema": 1,
            "component": "relay-shell-wrapper",
            "event": "signal-received",
            "signal": "SIGTERM",
            "signal_number": signal.SIGTERM,
            "sender_pid": 999,
            "sender_uid": 0,
            "si_code": 0,
            "siginfo_available": True,
            "received_at_unix": time.time(),
            "received_at_utc": "2026-12-06T16:57:36Z",
            "wrapper_pid": 4242,
            "child_pid": 4243,
            "note": "forwarded to relay-shell and re-raised",
        }
        record.update(overrides)
        self.provenance.write_text(json.dumps(record), encoding="utf-8")
        return record


class ExternalSignalTests(RelaySupervisorCase):
    def external_signal(self, signo, label):
        sup = app.RelayShellSupervisor({})
        running = MagicMock(pid=4242)
        running.poll.return_value = None
        with patch.object(app.subprocess, "Popen", return_value=running):
            sup.tick(0)
        self.write_provenance(signal=label, signal_number=signo)
        dead = MagicMock(pid=4242)
        dead.poll.return_value = -signo
        sup.process = dead
        sup.started_at = 0
        sup.ready = True
        sup.tick(2)
        self.assertIsNone(sup.process)
        self.assertFalse(sup.ready)
        self.assertGreater(sup.retry_at, 2)
        events = read_events(self.events)
        event = events[-1]
        self.assertEqual(event["event"], "external-signal")
        self.assertEqual(event["signal_number"], signo)
        self.assertEqual(event["signal"], label)
        self.assertEqual(event["sender_pid"], 999)
        self.assertEqual(event["sender_uid"], 0)
        self.assertEqual(event["si_code"], 0)
        self.assertTrue(event["siginfo_available"])
        outage = json.loads(self.outage.read_text(encoding="utf-8"))
        self.assertEqual(outage["signal_number"], signo)
        self.assertFalse(outage["supervisor_request"])
        self.assertTrue(outage["ready_before_exit"])
        self.assertEqual(outage["sender_pid"], 999)
        self.assertEqual(outage["si_code"], 0)
        self.assertEqual(outage["pid"], 4242)

    def test_external_sigterm_recorded_and_retried(self):
        self.external_signal(signal.SIGTERM, "SIGTERM")

    def test_external_sigint_recorded_and_retried(self):
        self.external_signal(signal.SIGINT, "SIGINT")

    def test_external_signal_without_provenance_reports_unknown_sender(self):
        sup = app.RelayShellSupervisor({})
        dead = MagicMock(pid=77)
        dead.poll.return_value = -signal.SIGTERM
        sup.process = dead
        sup.started_at = 0
        sup.tick(1)
        outage = json.loads(self.outage.read_text(encoding="utf-8"))
        self.assertIsNone(outage["sender_pid"])
        self.assertIsNone(outage["sender_uid"])
        self.assertFalse(outage["siginfo_available"])
        self.assertEqual(outage["signal_number"], signal.SIGTERM)

    def test_stale_provenance_from_other_process_is_ignored(self):
        # A previous wrapper left a provenance file behind; a later SIGKILL
        # (uncatchable, no new provenance written) must not inherit the old
        # sender identity.
        self.write_provenance(wrapper_pid=9999, child_pid=10000,
                              signal="SIGTERM", signal_number=signal.SIGTERM,
                              sender_pid=1, sender_uid=0)
        sup = app.RelayShellSupervisor({})
        dead = MagicMock(pid=4242)
        dead.poll.return_value = -signal.SIGTERM
        sup.process = dead
        sup.started_at = 0
        sup.tick(1)
        outage = json.loads(self.outage.read_text(encoding="utf-8"))
        self.assertIsNone(outage["sender_pid"])
        self.assertIsNone(outage["sender_uid"])
        self.assertFalse(outage["siginfo_available"])
        self.assertEqual(outage["signal_number"], signal.SIGTERM)

    def test_stale_provenance_too_old_is_ignored(self):
        sup = app.RelayShellSupervisor({})
        dead = MagicMock(pid=4242)
        dead.poll.return_value = -signal.SIGTERM
        sup.process = dead
        now_mono = time.monotonic()
        sup.started_at = now_mono - 10
        self.write_provenance(wrapper_pid=4242, child_pid=4243,
                              signal="SIGTERM", signal_number=signal.SIGTERM,
                              sender_pid=1, sender_uid=0,
                              received_at_unix=time.time() - 9999)
        sup.tick(now_mono)
        outage = json.loads(self.outage.read_text(encoding="utf-8"))
        self.assertIsNone(outage["sender_pid"])
        self.assertFalse(outage["siginfo_available"])


class FailedStartTests(RelaySupervisorCase):
    def test_failed_start_records_and_retries_without_raising(self):
        sup = app.RelayShellSupervisor({})
        with patch.object(app.subprocess, "Popen",
                          side_effect=[FileNotFoundError, MagicMock(pid=9)]):
            sup.tick(0)
        self.assertIsNone(sup.process)
        events = read_events(self.events)
        self.assertEqual(events[-1]["event"], "launch-failed")
        self.assertEqual(events[-1]["error_type"], "FileNotFoundError")
        with patch.object(app.subprocess, "Popen",
                          return_value=MagicMock(pid=9)) as popen:
            sup.tick(1)
            popen.assert_not_called()
            sup.tick(100)
            popen.assert_called_once()

    def test_launch_failure_backoff_escalates(self):
        sup = app.RelayShellSupervisor({})
        with patch.object(app.subprocess, "Popen", side_effect=FileNotFoundError):
            sup.tick(0)
            self.assertEqual(sup.backoff, 15)
            sup.tick(15)
            self.assertEqual(sup.backoff, 30)
            sup.tick(45)
            self.assertEqual(sup.backoff, 60)

    def test_spawn_command_uses_wrapper_and_no_credentials(self):
        sup = app.RelayShellSupervisor({"PATH": "/bin", "CONTROL_PLANE_API_KEY": "secret"})
        command = sup.spawn_command()
        self.assertIn("--relay-wrapper", command)
        self.assertIn("--", command)
        self.assertEqual(command[-3:], ["gosu", "devshell", "relay-shell"])
        env = sup.spawn_env()
        self.assertNotIn("CONTROL_PLANE_API_KEY", env)
        self.assertEqual(env["RELAY_SIGNAL_PROVENANCE"], str(self.provenance))


class CrashLoopBackoffTests(RelaySupervisorCase):
    def test_crash_loop_backoff_bounded(self):
        sup = app.RelayShellSupervisor({})
        procs = [MagicMock(pid=i) for i in range(8)]
        with patch.object(app.subprocess, "Popen", side_effect=procs):
            now = 0.0
            delays = []
            for _ in range(7):
                sup.tick(now)
                self.assertIsNotNone(sup.process)
                sup.process.poll.return_value = 1
                sup.tick(now + 0.1)
                delays.append(sup.backoff)
                now = sup.retry_at
        self.assertEqual(delays, [15, 30, 60, 120, 240, 300, 300])
        events = read_events(self.events)
        self.assertEqual([e["event"] for e in events if e["event"] == "crash"],
                         ["crash"] * 7)
        outage = json.loads(self.outage.read_text(encoding="utf-8"))
        self.assertEqual(outage["exit_code"], 1)
        self.assertIsNone(outage["signal_number"])

    def test_sustained_ready_uptime_resets_backoff(self):
        sup = app.RelayShellSupervisor({})
        sup.failures = 4
        running = MagicMock(pid=101)
        running.poll.return_value = None
        with patch.object(app.subprocess, "Popen", return_value=running):
            sup.tick(0)
        with patch.object(app, "is_listening", return_value=True), \
                patch.object(app, "supervised_listener_ownership", return_value=(True, "")):
            sup.tick(1)
        running.poll.return_value = 1
        sup.tick(601)
        self.assertEqual(sup.backoff, 15)

    def test_ready_then_exit_crash_loop_escalates(self):
        sup = app.RelayShellSupervisor({})
        now = 0.0
        delays = []
        for pid in range(101, 108):
            running = MagicMock(pid=pid)
            running.poll.return_value = None
            with patch.object(app.subprocess, "Popen", return_value=running):
                sup.tick(now)
            with patch.object(app, "is_listening", return_value=True), \
                    patch.object(app, "supervised_listener_ownership", return_value=(True, "")):
                sup.tick(now + 1)
            self.assertTrue(sup.ready)
            running.poll.return_value = 0
            sup.tick(now + 30)
            delays.append(sup.backoff)
            now = sup.retry_at
        self.assertEqual(delays, [15, 30, 60, 120, 240, 300, 300])
        self.assertEqual(sup.failures, 5)

    def test_hung_start_recycled_without_blocking_supervisor(self):
        sup = app.RelayShellSupervisor({})
        running = MagicMock(pid=101)
        running.poll.return_value = None
        with patch.object(app.subprocess, "Popen", return_value=running):
            sup.tick(0)
        with patch.object(app.os, "killpg") as killpg:
            sup.tick(app.RELAY_START_TIMEOUT_SECONDS - 1)
            running.send_signal.assert_not_called()
            sup.tick(app.RELAY_START_TIMEOUT_SECONDS)
            running.send_signal.assert_called_once_with(signal.SIGTERM)
            self.assertTrue(sup.startup_timed_out)
            running.wait.assert_not_called()
            deadline = sup.startup_stop_deadline
            sup.tick(deadline - 1)
            killpg.assert_not_called()
            sup.tick(deadline)
            killpg.assert_called_once_with(101, signal.SIGKILL)
            sup.tick(deadline + 1)
            killpg.assert_called_once()
            running.wait.assert_not_called()
        running.poll.return_value = -signal.SIGKILL
        sup.tick(deadline + 2)
        self.assertIsNone(sup.process)
        self.assertGreater(sup.retry_at, deadline + 2)
        outage = json.loads(self.outage.read_text())
        self.assertTrue(outage["startup_timeout"])
        self.assertTrue(outage["supervisor_request"])
        self.assertIn("startup readiness timeout", app.format_relay_outage_text(outage))
        self.assertNotIn("external signal", app.format_relay_outage_text(outage))
        self.assertEqual([e["event"] for e in read_events(self.events)],
                         ["spawn", "startup-timeout", "startup-stop-escalated", "startup-timeout-exit"])

    def test_startup_timeout_graceful_exit_does_not_escalate(self):
        sup = app.RelayShellSupervisor({})
        running = MagicMock(pid=102)
        running.poll.return_value = None
        with patch.object(app.subprocess, "Popen", return_value=running):
            sup.tick(0)
        sup.tick(app.RELAY_START_TIMEOUT_SECONDS)
        running.poll.return_value = -signal.SIGTERM
        with patch.object(app.os, "killpg") as killpg:
            sup.tick(app.RELAY_START_TIMEOUT_SECONDS + 1)
            killpg.assert_not_called()
        self.assertIsNone(sup.process)
        self.assertTrue(json.loads(self.outage.read_text())["startup_timeout"])
        self.assertFalse(sup.startup_timed_out)


class SupervisorStopTests(RelaySupervisorCase):
    def test_supervisor_stop_terminates_group_and_records_event(self):
        sup = app.RelayShellSupervisor({})
        running = MagicMock(pid=777)
        running.poll.return_value = None
        running.returncode = -signal.SIGTERM
        sup.process = running
        with patch.object(app.os, "killpg") as killpg:
            sup.stop()
        killpg.assert_called_once_with(777, signal.SIGTERM)
        self.assertTrue(sup.stop_requested)
        self.assertIsNone(sup.process)
        events = read_events(self.events)
        self.assertEqual(events[-1]["event"], "supervisor-stop")
        self.assertEqual(events[-1]["pid"], 777)
        self.assertEqual(events[-1]["exit_code"], -signal.SIGTERM)

    def test_no_respawn_after_supervisor_stop(self):
        sup = app.RelayShellSupervisor({})
        sup.stop_requested = True
        with patch.object(app.subprocess, "Popen") as popen:
            sup.tick(0)
            popen.assert_not_called()

    def test_stop_when_never_started_is_safe(self):
        sup = app.RelayShellSupervisor({})
        sup.stop()
        self.assertTrue(sup.stop_requested)


class MainLoopIsolationTests(RelaySupervisorCase):
    def _run_main_with_relay_death(self):
        options = {
            "CONTROL_PLANE_TUNNEL_ID": "id",
            "CONTROL_PLANE_API_KEY": "key",
            "LOG_LEVEL": "info",
            "LOG_FORMAT": "struct-text",
            "T3_AUTOSTART": "false",
            "T3_NETWORK": "false",
            "ORCH_WEB_AUTOSTART": "false",
            "ORCH_WEB_TAILSCALE_PEER": "",
            "ORCH_WEB_TAILSCALE_LOGINS": "",
            "CRON_AUTOSTART": "false",
        }
        ticks = {"tunnel": 0, "web": 0, "t3": 0, "cron": 0}
        stops = []

        class FakeWorker:
            def __init__(self, name):
                self.name = name

            def tick(self, now):
                ticks[self.name] += 1
                if self.name == "tunnel" and ticks["tunnel"] >= 4:
                    app.STOP = True

            def stop(self):
                stops.append(self.name)

        first = MagicMock(pid=100)
        first.poll.return_value = None
        # Startup readiness consumes one poll; the wrapper then dies by an
        # external SIGTERM on the third supervisor poll of the main loop.
        first.poll.side_effect = [None, None, -signal.SIGTERM]
        later = MagicMock(pid=101)
        later.poll.return_value = None
        with patch.object(app, "read_options", return_value=options), \
                patch.object(app, "setup_folders"), \
                patch.object(app, "environments", return_value=({}, {}, None)), \
                patch.object(app.subprocess, "run"), \
                patch.object(app, "TunnelSupervisor", lambda env: FakeWorker("tunnel")), \
                patch.object(app, "OrchWebSupervisor", lambda *a, **k: FakeWorker("web")), \
                patch.object(app, "T3Supervisor", lambda *a, **k: FakeWorker("t3")), \
                patch.object(app, "CronSupervisor", lambda *a, **k: FakeWorker("cron")), \
                patch.object(app, "is_listening", return_value=True), \
                patch.object(app, "supervised_listener_ownership", return_value=(True, "")), \
                patch.object(app.subprocess, "Popen", side_effect=[first, later, later]), \
                patch.object(app, "time") as fake_time:
            values = iter(float(i) / 2 for i in range(400))
            fake_time.monotonic.side_effect = lambda: next(values)
            fake_time.time.return_value = 0.0
            fake_time.sleep.return_value = None
            app.main()
        return ticks, stops

    def test_relay_death_does_not_take_down_other_children(self):
        self.addCleanup(setattr, app, "STOP", False)
        app.STOP = False
        ticks, stops = self._run_main_with_relay_death()
        # The relay wrapper was killed by SIGTERM during the loop; the other
        # children kept being ticked afterwards instead of the launcher dying.
        self.assertGreaterEqual(ticks["tunnel"], 4)
        self.assertGreaterEqual(ticks["web"], 4)
        self.assertEqual(stops, ["tunnel", "web", "t3", "cron"])
        events = read_events(self.events)
        self.assertIn("external-signal", [e["event"] for e in events])

    def test_main_relay_death_event_is_sigterm(self):
        self.addCleanup(setattr, app, "STOP", False)
        self.addCleanup(setattr, app, "LAST_SIGNAL_NUMBER", None)
        app.STOP = False
        app.LAST_SIGNAL_NUMBER = None
        first = MagicMock(pid=100)
        first.poll.return_value = None
        later = MagicMock(pid=101)
        later.poll.return_value = None
        options = {
            "CONTROL_PLANE_TUNNEL_ID": "id", "CONTROL_PLANE_API_KEY": "key",
            "LOG_LEVEL": "info", "LOG_FORMAT": "struct-text",
            "T3_AUTOSTART": "false", "T3_NETWORK": "false",
            "ORCH_WEB_AUTOSTART": "false", "ORCH_WEB_TAILSCALE_PEER": "",
            "ORCH_WEB_TAILSCALE_LOGINS": "", "CRON_AUTOSTART": "false",
        }

        class FakeWorker:
            def __init__(self, *a, **k):
                pass

            def tick(self, now):
                app.STOP = True

            def stop(self):
                pass

        with patch.object(app, "read_options", return_value=options), \
                patch.object(app, "setup_folders"), \
                patch.object(app, "environments", return_value=({}, {}, None)), \
                patch.object(app.subprocess, "run"), \
                patch.object(app, "TunnelSupervisor", FakeWorker), \
                patch.object(app, "OrchWebSupervisor", FakeWorker), \
                patch.object(app, "T3Supervisor", FakeWorker), \
                patch.object(app, "CronSupervisor", FakeWorker), \
                patch.object(app, "is_listening", return_value=True), \
                patch.object(app, "supervised_listener_ownership", return_value=(True, "")), \
                patch.object(app.subprocess, "Popen", side_effect=[first, later]), \
                patch.object(app, "time") as fake_time:
            values = iter(float(i) / 2 for i in range(400))
            fake_time.monotonic.side_effect = lambda: next(values)
            fake_time.time.return_value = 0.0
            fake_time.sleep.return_value = None
            # The wrapper dies by an external SIGTERM on the second loop tick.
            first.poll.side_effect = [None, -signal.SIGTERM]
            app.main()
        events = read_events(self.events)
        event = next(e for e in events if e["event"] == "external-signal")
        self.assertEqual(event["signal_number"], signal.SIGTERM)

    def test_main_records_process_wide_shutdown_event(self):
        self.addCleanup(setattr, app, "STOP", False)
        self.addCleanup(setattr, app, "LAST_SIGNAL_NUMBER", None)
        app.STOP = False
        app.LAST_SIGNAL_NUMBER = None
        running = MagicMock(pid=100)
        running.poll.return_value = None
        options = {
            "CONTROL_PLANE_TUNNEL_ID": "id", "CONTROL_PLANE_API_KEY": "key",
            "LOG_LEVEL": "info", "LOG_FORMAT": "struct-text",
            "T3_AUTOSTART": "false", "T3_NETWORK": "false",
            "ORCH_WEB_AUTOSTART": "false", "ORCH_WEB_TAILSCALE_PEER": "",
            "ORCH_WEB_TAILSCALE_LOGINS": "", "CRON_AUTOSTART": "false",
        }

        class FakeWorker:
            def __init__(self, *a, **k):
                pass
            def tick(self, now):
                # Simulate launcher receiving SIGTERM (process-wide shutdown).
                if not app.STOP:
                    app.on_signal(signal.SIGTERM, None)
            def stop(self):
                pass

        with patch.object(app, "read_options", return_value=options), \
                patch.object(app, "setup_folders"), \
                patch.object(app, "environments", return_value=({}, {}, None)), \
                patch.object(app.subprocess, "run"), \
                patch.object(app, "TunnelSupervisor", FakeWorker), \
                patch.object(app, "OrchWebSupervisor", FakeWorker), \
                patch.object(app, "T3Supervisor", FakeWorker), \
                patch.object(app, "CronSupervisor", FakeWorker), \
                patch.object(app, "is_listening", return_value=True), \
                patch.object(app, "supervised_listener_ownership", return_value=(True, "")), \
                patch.object(app.subprocess, "Popen", return_value=running), \
                patch.object(app, "time") as fake_time:
            values = iter(float(i) / 2 for i in range(400))
            fake_time.monotonic.side_effect = lambda: next(values)
            fake_time.time.return_value = 0.0
            fake_time.sleep.return_value = None
            app.main()
        events = read_events(self.events)
        shutdown = [e for e in events if e["event"] == "process-wide-shutdown"]
        self.assertTrue(shutdown)
        self.assertEqual(shutdown[-1]["signal_number"], signal.SIGTERM)
        # Diagnostics must report it from the audit log (fresh-process case).
        buffer = io.StringIO()
        # Simulate fresh process: in-memory LAST_SIGNAL_NUMBER cleared.
        app.LAST_SIGNAL_NUMBER = None
        with redirect_stdout(buffer):
            app.print_relay_diagnostics()
        self.assertIn("launcher/process-wide signal: SIGTERM (audit log)", buffer.getvalue())


class ProvenanceFormatterTests(RelaySupervisorCase):
    def test_outage_record_from_simulated_signal(self):
        provenance = {
            "schema": 1, "signal": "SIGTERM", "signal_number": 15,
            "sender_pid": 1234, "sender_uid": 0, "si_code": 0,
            "siginfo_available": True,
        }
        record = app.build_relay_outage_record(
            pid=4242, signal_number=15, provenance=provenance,
            started_at_unix=1700000000.0, ended_at_unix=1700000024.0,
            supervisor_request=False, ready=True, retry_in_seconds=15)
        self.assertEqual(record["event"], "relay-shell-outage")
        self.assertEqual(record["signal"], "SIGTERM")
        self.assertEqual(record["sender_pid"], 1234)
        self.assertEqual(record["sender_uid"], 0)
        self.assertFalse(record["supervisor_request"])
        self.assertTrue(record["ready_before_exit"])
        self.assertEqual(record["retry_in_seconds"], 15)
        self.assertIsNone(record["exit_code"])

    def test_outage_record_without_siginfo(self):
        record = app.build_relay_outage_record(
            pid=10, signal_number=2, provenance={"siginfo_available": False},
            ended_at_unix=100.0, retry_in_seconds=30)
        self.assertIsNone(record["sender_pid"])
        self.assertIsNone(record["sender_uid"])
        self.assertFalse(record["siginfo_available"])
        self.assertEqual(record["signal"], "SIGINT")

    def test_outage_record_supervisor_stop(self):
        record = app.build_relay_outage_record(
            pid=10, exit_code=-15, supervisor_request=True, ended_at_unix=100.0)
        self.assertTrue(record["supervisor_request"])
        self.assertIsNone(record["signal_number"])
        self.assertIsNone(record["sender_pid"])

    def test_outage_record_rejects_non_integer_sender(self):
        record = app.build_relay_outage_record(
            pid=10, signal_number=15,
            provenance={"sender_pid": "not-a-pid", "sender_uid": None,
                        "siginfo_available": True},
            ended_at_unix=100.0)
        self.assertIsNone(record["sender_pid"])
        self.assertIsNone(record["sender_uid"])

    def test_format_external_signal_text(self):
        record = app.build_relay_outage_record(
            pid=4242, signal_number=15,
            provenance={"sender_pid": 1234, "sender_uid": 0,
                        "siginfo_available": True, "si_code": 0},
            ended_at_unix=1700000024.0, ready=True, retry_in_seconds=15)
        text = app.format_relay_outage_text(record)
        self.assertIn("external signal SIGTERM (15)", text)
        self.assertIn("sender: pid 1234 uid 0 (kernel siginfo, si_code 0)", text)
        self.assertIn("child pid: 4242", text)
        self.assertIn("ready before exit: yes", text)
        self.assertIn("restart scheduled in 15s", text)
        self.assertIn("redacted record", text)

    def test_format_supervisor_stop_text(self):
        record = app.build_relay_outage_record(
            pid=10, exit_code=-15, supervisor_request=True, ended_at_unix=1700000000.0)
        text = app.format_relay_outage_text(record)
        self.assertIn("supervisor-requested stop (not a crash)", text)
        self.assertNotIn("external signal", text)

    def test_format_unknown_sender_text(self):
        record = app.build_relay_outage_record(
            pid=10, signal_number=2, provenance={"siginfo_available": False},
            ended_at_unix=1700000000.0)
        text = app.format_relay_outage_text(record)
        self.assertIn("sender: unknown (siginfo unavailable)", text)

    def test_format_unknown_sender_with_si_code_text(self):
        record = app.build_relay_outage_record(
            pid=10, signal_number=2,
            provenance={"siginfo_available": False, "si_code": -6},
            ended_at_unix=1700000000.0)
        text = app.format_relay_outage_text(record)
        self.assertIn("sender: unknown (siginfo unavailable, si_code -6)", text)

    def test_text_contains_no_secret_material(self):
        record = app.build_relay_outage_record(
            pid=1, signal_number=15,
            provenance={"sender_pid": 2, "sender_uid": 0, "siginfo_available": True},
            ended_at_unix=1.0)
        text = app.format_relay_outage_text(record)
        for marker in ("PASSWORD", "TOKEN", "SECRET", "API_KEY"):
            self.assertNotIn(marker, text)


class ProvenanceFileTests(RelaySupervisorCase):
    def test_fallback_record_keeps_signal_number_without_sender(self):
        recorder = object.__new__(app.SignalProvenanceRecorder)
        recorder.provenance_path = str(self.provenance)
        record = recorder.write_record(None, child_pid=123, signum=signal.SIGTERM)
        self.assertEqual(record["signal_number"], signal.SIGTERM)
        self.assertFalse(record["siginfo_available"])
        self.assertIsNone(record["sender_pid"])
        self.assertEqual(app.read_signal_provenance()["signal_number"], signal.SIGTERM)

    def test_reader_whitelists_fields_and_drops_secrets(self):
        self.write_provenance()
        raw = json.loads(self.provenance.read_text(encoding="utf-8"))
        raw["CONTROL_PLANE_API_KEY"] = "secret"
        raw["argv"] = ["relay-shell", "--token", "xyz"]
        raw["env"] = {"CONTROL_PLANE_API_KEY": "secret"}
        self.provenance.write_text(json.dumps(raw), encoding="utf-8")
        provenance = app.read_signal_provenance(self.provenance)
        self.assertIsNotNone(provenance)
        self.assertEqual(provenance["sender_pid"], 999)
        self.assertNotIn("CONTROL_PLANE_API_KEY", provenance)
        self.assertNotIn("argv", provenance)
        self.assertNotIn("env", provenance)

    def test_reader_tolerates_missing_or_invalid_file(self):
        self.assertIsNone(app.read_signal_provenance(self.provenance))
        self.provenance.write_text("not json", encoding="utf-8")
        self.assertIsNone(app.read_signal_provenance(self.provenance))
        self.provenance.write_text("[1, 2]", encoding="utf-8")
        self.assertIsNone(app.read_signal_provenance(self.provenance))


class SignalfdParserTests(unittest.TestCase):
    def build_siginfo(self, signo, si_code, pid, uid):
        buf = bytearray(128)
        struct.pack_into("=Iii", buf, 0, signo, 0, si_code)
        struct.pack_into("=II", buf, 12, pid, uid)
        return bytes(buf)

    def test_kill_sender_identity_parsed(self):
        info = app.parse_signalfd_siginfo(self.build_siginfo(15, 0, 4321, 0))
        self.assertEqual(info["signal_number"], 15)
        self.assertEqual(info["si_code"], 0)
        self.assertEqual(info["sender_pid"], 4321)
        self.assertEqual(info["sender_uid"], 0)

    def test_tkill_sender_identity_parsed(self):
        info = app.parse_signalfd_siginfo(self.build_siginfo(2, -6, 5000, 10001))
        self.assertEqual(info["sender_pid"], 5000)
        self.assertEqual(info["sender_uid"], 10001)

    def test_kernel_generated_signal_has_no_sender(self):
        info = app.parse_signalfd_siginfo(self.build_siginfo(11, 1, 0, 0))
        self.assertEqual(info["signal_number"], 11)
        self.assertIsNone(info["sender_pid"])
        self.assertIsNone(info["sender_uid"])

    def test_short_buffer_rejected(self):
        self.assertIsNone(app.parse_signalfd_siginfo(b"\x00" * 8))


@unittest.skipUnless(sys.platform == "linux", "signal mask semantics are Linux-specific")
class SignalfdFailureTests(unittest.TestCase):
    def test_signalfd_failure_unblocks_signals_and_uses_fallback(self):
        signals = tuple(app.RELAY_WRAPPER_SIGNALS)
        old_handlers = {s: signal.getsignal(s) for s in signals}
        self.addCleanup(lambda: [signal.signal(s, old_handlers[s]) for s in signals])
        self.addCleanup(signal.pthread_sigmask, signal.SIG_UNBLOCK, set(signals))
        # Start from a clean mask.
        signal.pthread_sigmask(signal.SIG_UNBLOCK, set(signals))

        def boom(signums):
            # Simulate real bug: _signalfd_setup blocks first, then fails.
            signal.pthread_sigmask(signal.SIG_BLOCK, set(signums))
            raise OSError("simulated signalfd failure")

        with patch.object(app, "_signalfd_setup", side_effect=boom):
            rec = app.SignalProvenanceRecorder(provenance_path="")

        self.assertIsNone(rec.fd)
        self.assertFalse(rec.siginfo_supported)
        current = signal.pthread_sigmask(signal.SIG_BLOCK, [])
        for signo in signals:
            self.assertNotIn(signo, current,
                             f"{app.signal_name(signo)} must not remain blocked")


class DiagnosticsTests(RelaySupervisorCase):
    def test_events_log_is_bounded(self):
        filler = "x" * 512
        for index in range(200):
            app.append_relay_event({"event": "spawn", "filler": filler, "index": index})
        size = self.events.stat().st_size
        self.assertLess(size, app.RELAY_DIAG_MAX_BYTES + 4096)
        events = read_events(self.events)
        self.assertEqual(events[-1]["index"], 199)

    def test_events_append_survives_missing_directory(self):
        with patch.object(app, "RELAY_EVENTS_LOG", Path(self.tmp.name) / "absent" / "events.jsonl"):
            self.assertFalse(app.append_relay_event({"event": "spawn"}))

    def test_diagnostics_output_includes_outage_and_events(self):
        self.write_provenance()
        app.append_relay_event({"event": "spawn", "pid": 5})
        record = app.build_relay_outage_record(
            pid=4242, signal_number=15,
            provenance={"sender_pid": 999, "sender_uid": 0, "siginfo_available": True},
            ended_at_unix=1700000024.0, retry_in_seconds=15)
        app.write_relay_outage_record(record)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = app.print_relay_diagnostics()
        output = buffer.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("last captured relay-shell signal", output)
        self.assertIn('"sender_pid": 999', output)
        self.assertIn("external signal SIGTERM (15)", output)
        self.assertIn('"event": "spawn"', output)
        self.assertIn("no credentials", output)

    def test_diagnostics_output_without_any_data(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = app.print_relay_diagnostics()
        self.assertEqual(code, 0)
        self.assertIn("no signal provenance captured", buffer.getvalue())
        self.assertIn("no outage record on disk", buffer.getvalue())
        self.assertIn("launcher/process-wide signal: none (unknown)", buffer.getvalue())

    def test_diagnostics_reports_permission_denied_instead_of_missing(self):
        denied_paths = {self.events, self.outage, self.provenance}
        original_read_text = Path.read_text

        def denied(path, *args, **kwargs):
            if path in denied_paths:
                raise PermissionError(13, "Permission denied", str(path))
            return original_read_text(path, *args, **kwargs)

        buffer = io.StringIO()
        with patch.object(Path, "read_text", denied), redirect_stdout(buffer):
            code = app.print_relay_diagnostics()
        output = buffer.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("signal provenance unavailable: permission denied", output)
        self.assertIn("outage record unavailable: permission denied", output)
        self.assertIn("supervisor event log unavailable: permission denied", output)
        self.assertIn("diagnostics incomplete", output)
        self.assertNotIn("no signal provenance captured", output)
        self.assertNotIn("no outage record on disk", output)

    def test_diagnostics_reports_corrupt_audit_files(self):
        self.provenance.write_text("not json", encoding="utf-8")
        self.outage.write_text("[1, 2]", encoding="utf-8")
        self.events.write_text(
            "{broken}\n" + json.dumps({"event": "spawn", "pid": 5}) + "\n",
            encoding="utf-8")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = app.print_relay_diagnostics()
        output = buffer.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("signal provenance unavailable: invalid JSON", output)
        self.assertIn("outage record unavailable: invalid JSON object", output)
        self.assertIn("note: skipped 1 malformed supervisor event line(s)", output)
        self.assertIn('"event": "spawn"', output)

    def test_diagnostics_notes_malformed_event_lines_without_failing(self):
        self.events.write_text(
            "bad\n" + json.dumps({"event": "spawn", "pid": 5}) + "\n",
            encoding="utf-8")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = app.print_relay_diagnostics()
        output = buffer.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("note: skipped 1 malformed supervisor event line(s)", output)
        self.assertIn('"event": "spawn"', output)

    def test_diagnostics_reports_process_wide_shutdown_from_audit_log(self):
        app.append_relay_event({"event": "process-wide-shutdown",
                                "signal_number": signal.SIGTERM, "signal": "SIGTERM"})
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = app.print_relay_diagnostics()
        self.assertEqual(code, 0)
        out = buffer.getvalue()
        self.assertIn("launcher/process-wide signal: SIGTERM (audit log)", out)
        self.assertIn('"event": "process-wide-shutdown"', out)

    def test_ensure_relay_diag_dir_creates_directory(self):
        target = Path(self.tmp.name) / "diag"
        with patch.object(app, "DIAG_DIR", target):
            self.assertTrue(app.ensure_relay_diag_dir())
            self.assertTrue(target.is_dir())

    def test_launcher_signal_recorded_by_on_signal(self):
        app.on_signal(signal.SIGTERM, None)
        self.addCleanup(setattr, app, "STOP", False)
        self.addCleanup(setattr, app, "LAST_SIGNAL_NUMBER", None)
        self.assertTrue(app.STOP)
        self.assertEqual(app.LAST_SIGNAL_NUMBER, signal.SIGTERM)


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "fork"),
                     "signalfd provenance requires Linux")
class RelayWrapperIntegrationTests(unittest.TestCase):
    """End-to-end proof of the minimal capture mechanism (no tracing)."""

    def _start_wrapper(self, provenance, ready_file):
        start_py = Path(__file__).with_name("start.py")
        # The wrapper child announces its existence via a ready file; the
        # recorder is fully set up before the child is spawned, so once the
        # file exists it is safe to signal the wrapper.
        return subprocess.Popen(
            [sys.executable, str(start_py), "--relay-wrapper", "--",
             sys.executable, "-c",
             "import os, pathlib, time; "
             "pathlib.Path(os.environ['RELAY_WRAPPER_READY']).write_text('ready'); "
             "time.sleep(60)"],
            env={**os.environ,
                 "RELAY_SIGNAL_PROVENANCE": str(provenance),
                 "RELAY_WRAPPER_READY": str(ready_file)},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def _signal_wrapper(self, wrapper, ready_file, signo):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if wrapper.poll() is not None:
                return False
            if ready_file.exists():
                time.sleep(0.2)
                os.kill(wrapper.pid, signo)
                return True
            time.sleep(0.05)
        return False

    def test_wrapper_captures_sender_and_reraises_sigterm(self):
        with tempfile.TemporaryDirectory() as tmp:
            provenance = Path(tmp) / "signal.json"
            ready_file = Path(tmp) / "wrapper-child-ready"
            wrapper = self._start_wrapper(provenance, ready_file)
            try:
                self.assertTrue(self._signal_wrapper(wrapper, ready_file, signal.SIGTERM))
                returncode = wrapper.wait(timeout=20)
                self.assertEqual(returncode, -signal.SIGTERM)
                record = json.loads(provenance.read_text(encoding="utf-8"))
                self.assertEqual(record["signal_number"], signal.SIGTERM)
                self.assertTrue(record["siginfo_available"])
                self.assertEqual(record["sender_pid"], os.getpid())
                self.assertEqual(record["sender_uid"], os.getuid())
                self.assertEqual(record["si_code"], 0)
                child_pid = record["child_pid"]
                self.assertIsInstance(child_pid, int)
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    try:
                        os.kill(child_pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.05)
                with self.assertRaises(ProcessLookupError):
                    os.kill(child_pid, 0)
            finally:
                if wrapper.poll() is None:
                    wrapper.kill()
                    wrapper.wait()

    def test_wrapper_forwards_sigterm_to_child_with_clean_signal_mask(self):
        start_py = Path(__file__).with_name("start.py")
        with tempfile.TemporaryDirectory() as tmp:
            provenance = Path(tmp) / "signal.json"
            ready_file = Path(tmp) / "ready"
            marker = Path(tmp) / "handler-ran"
            child_script = (
                "import os, pathlib, signal, time\n"
                "p = pathlib.Path(os.environ['MARKER'])\n"
                "def h(s, f):\n"
                "    p.write_text('ok')\n"
                "    raise SystemExit(0)\n"
                "signal.signal(signal.SIGTERM, h)\n"
                "pathlib.Path(os.environ['RELAY_WRAPPER_READY']).write_text('ready')\n"
                "time.sleep(60)\n"
            )
            wrapper = subprocess.Popen(
                [sys.executable, str(start_py), "--relay-wrapper", "--",
                 sys.executable, "-c", child_script],
                env={**os.environ,
                     "RELAY_SIGNAL_PROVENANCE": str(provenance),
                     "RELAY_WRAPPER_READY": str(ready_file),
                     "MARKER": str(marker)},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if wrapper.poll() is not None:
                        break
                    if ready_file.exists():
                        time.sleep(0.2)
                        os.kill(wrapper.pid, signal.SIGTERM)
                        break
                    time.sleep(0.05)
                started_wait = time.monotonic()
                returncode = wrapper.wait(timeout=20)
                elapsed = time.monotonic() - started_wait
                self.assertEqual(returncode, -signal.SIGTERM)
                self.assertTrue(marker.exists(), "child SIGTERM handler did not run")
                self.assertEqual(marker.read_text(), "ok")
                self.assertLess(elapsed, 3.0, "child did not handle SIGTERM promptly")
                record = json.loads(provenance.read_text(encoding="utf-8"))
                self.assertEqual(record["signal_number"], signal.SIGTERM)
            finally:
                if wrapper.poll() is None:
                    wrapper.kill()
                    wrapper.wait()

    def test_direct_child_sigterm_graceful_exit_has_no_wrapper_provenance(self):
        start_py = Path(__file__).with_name("start.py")
        with tempfile.TemporaryDirectory() as tmp:
            provenance = Path(tmp) / "signal.json"
            ready = Path(tmp) / "child-pid"
            marker = Path(tmp) / "handled"
            child_script = (
                "import os, pathlib, signal, time, sys\n"
                "ready, marker = map(pathlib.Path, sys.argv[1:])\n"
                "def handle(sig, frame):\n"
                "    marker.write_text(str(sig))\n"
                "    raise SystemExit(0)\n"
                "signal.signal(signal.SIGTERM, handle)\n"
                "ready.write_text(str(os.getpid()))\n"
                "time.sleep(60)\n"
            )
            wrapper = subprocess.Popen(
                [sys.executable, str(start_py), "--relay-wrapper", "--",
                 sys.executable, "-c", child_script, str(ready), str(marker)],
                env={**os.environ, "RELAY_SIGNAL_PROVENANCE": str(provenance)},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
            try:
                deadline = time.monotonic() + 5
                while not ready.exists() and wrapper.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(ready.exists())
                child_pid = int(ready.read_text())
                os.kill(child_pid, signal.SIGTERM)
                self.assertEqual(wrapper.wait(timeout=5), 0)
                self.assertEqual(marker.read_text(), str(signal.SIGTERM.value))
                self.assertFalse(provenance.exists())
            finally:
                if wrapper.poll() is None:
                    os.killpg(wrapper.pid, signal.SIGKILL)
                    wrapper.wait(timeout=5)

    def test_wrapper_child_crash_propagates_exit_code(self):
        start_py = Path(__file__).with_name("start.py")
        with tempfile.TemporaryDirectory() as tmp:
            provenance = Path(tmp) / "signal.json"
            wrapper = subprocess.Popen(
                [sys.executable, str(start_py), "--relay-wrapper", "--",
                 sys.executable, "-c", "raise SystemExit(7)"],
                env={**os.environ, "RELAY_SIGNAL_PROVENANCE": str(provenance)},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                returncode = wrapper.wait(timeout=20)
                self.assertEqual(returncode, 7)
                self.assertFalse(provenance.exists())
            finally:
                if wrapper.poll() is None:
                    wrapper.kill()
                    wrapper.wait()

    def test_wrapper_child_self_killed_by_signal_preserves_signal_death(self):
        start_py = Path(__file__).with_name("start.py")
        with tempfile.TemporaryDirectory() as tmp:
            provenance = Path(tmp) / "signal.json"
            wrapper = subprocess.Popen(
                [sys.executable, str(start_py), "--relay-wrapper", "--",
                 sys.executable, "-c",
                 "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"],
                env={**os.environ, "RELAY_SIGNAL_PROVENANCE": str(provenance)},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                returncode = wrapper.wait(timeout=20)
                # Must be signal death (-9), not normal exit 247.
                self.assertEqual(returncode, -signal.SIGKILL)
                self.assertFalse(provenance.exists())
            finally:
                if wrapper.poll() is None:
                    wrapper.kill()
                    wrapper.wait()

    def test_wrapper_missing_command_reports_error(self):
        start_py = Path(__file__).with_name("start.py")
        with tempfile.TemporaryDirectory() as tmp:
            provenance = Path(tmp) / "signal.json"
            wrapper = subprocess.Popen(
                [sys.executable, str(start_py), "--relay-wrapper"],
                env={**os.environ, "RELAY_SIGNAL_PROVENANCE": str(provenance)},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            returncode = wrapper.wait(timeout=20)
            self.assertEqual(returncode, 2)
            self.assertFalse(provenance.exists())


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "fork"),
                     "signal provenance requires Linux")
class DirectChildSignalAttributionTests(unittest.TestCase):
    """Issue #688: direct signals to the child PID vs. observed attribution.

    Real subprocesses only. A signal sent DIRECTLY to the child (relay-shell
    position) is consumed inside the child; the wrapper cannot observe kernel
    siginfo for it, so graceful exit/fallback are preserved but sender
    identity is NOT recorded (unknown, not inferred). Sender pid/uid ARE
    recorded when the kernel siginfo reaches this process: direct signals to
    the wrapper PID, or a cooperative blocked-signal receiver.
    """

    def _wrapper(self, child_script, argv, provenance, **env_extra):
        start_py = Path(__file__).with_name("start.py")
        return subprocess.Popen(
            [sys.executable, str(start_py), "--relay-wrapper", "--",
             sys.executable, "-c", child_script, *argv],
            env={**os.environ, "RELAY_SIGNAL_PROVENANCE": str(provenance), **env_extra},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)

    def _wait_ready(self, ready, wrapper, deadline_s=5.0):
        deadline = time.monotonic() + deadline_s
        while time.monotonic() < deadline and not ready.exists() and wrapper.poll() is None:
            time.sleep(0.02)
        self.assertTrue(ready.exists(), "child never became ready")

    def _kill_wrapper(self, wrapper):
        if wrapper.poll() is None:
            try:
                os.killpg(wrapper.pid, signal.SIGKILL)
            except ProcessLookupError:
                wrapper.kill()
            wrapper.wait(timeout=5)

    def test_direct_child_sigterm_graceful_fallback_records_no_sender(self):
        self._direct_child_graceful_fallback(signal.SIGTERM, "SIGTERM")

    def test_direct_child_sigint_graceful_fallback_records_no_sender(self):
        self._direct_child_graceful_fallback(signal.SIGINT, "SIGINT")

    def _direct_child_graceful_fallback(self, signo, label):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            provenance = tmp / "signal.json"
            ready = tmp / "child-pid"
            marker = tmp / "handled"
            child_script = (
                "import os, pathlib, signal, time, sys\n"
                "ready, marker = map(pathlib.Path, sys.argv[1:])\n"
                "def handle(sig, frame):\n"
                "    marker.write_text(str(sig))\n"
                "    raise SystemExit(0)\n"
                "signal.signal(signal.SIGTERM, handle)\n"
                "signal.signal(signal.SIGINT, handle)\n"
                "ready.write_text(str(os.getpid()))\n"
                "time.sleep(60)\n"
            )
            wrapper = self._wrapper(child_script, [str(ready), str(marker)], provenance)
            try:
                self._wait_ready(ready, wrapper)
                child_pid = int(ready.read_text())
                os.kill(child_pid, signo)  # DIRECT to child pid, bypassing wrapper
                # Graceful child handler runs; child exits 0; wrapper preserves
                # it; signal semantics unchanged.
                self.assertEqual(wrapper.wait(timeout=5), 0)
                self.assertEqual(marker.read_text(), str(signo.value))
                # Fallback: no siginfo observed for a direct-to-child signal;
                # no sender identity recorded; nothing inferred.
                self.assertFalse(provenance.exists(),
                                 f"no provenance should be recorded for direct {label}")
            finally:
                self._kill_wrapper(wrapper)

    def test_direct_child_signal_death_falls_back_unknown_sender(self):
        # Child does NOT handle the signal: it dies by signal; wrapper
        # re-raises; supervisor-facing signal death preserved; sender unknown.
        for signo in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signo=signo), tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                provenance = tmp / "signal.json"
                ready = tmp / "child-pid"
                child_script = (
                    "import os, pathlib, sys, time\n"
                    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
                    "time.sleep(60)\n"
                )
                wrapper = self._wrapper(child_script, [str(ready)], provenance)
                try:
                    self._wait_ready(ready, wrapper)
                    child_pid = int(ready.read_text())
                    os.kill(child_pid, signo)  # DIRECT to child pid
                    returncode = wrapper.wait(timeout=5)
                    self.assertEqual(returncode, -signo.value)  # signal death preserved
                    # No sender observed for a direct-to-child signal; unknown.
                    self.assertFalse(provenance.exists())
                finally:
                    self._kill_wrapper(wrapper)

    def test_direct_sigterm_to_wrapper_records_observed_sender_identity(self):
        self._wrapper_pid_sender_recorded(signal.SIGTERM, -signal.SIGTERM.value)

    def test_direct_sigint_to_wrapper_records_observed_sender_identity(self):
        self._wrapper_pid_sender_recorded(signal.SIGINT, -signal.SIGINT.value)

    def _wrapper_pid_sender_recorded(self, signo, expected_returncode):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            provenance = tmp / "signal.json"
            ready = tmp / "wrapper-child-ready"
            child_script = (
                "import os, pathlib, time\n"
                "pathlib.Path(os.environ['RELAY_WRAPPER_READY']).write_text('ready')\n"
                "time.sleep(60)\n"
            )
            wrapper = self._wrapper(child_script, [], provenance,
                                    RELAY_WRAPPER_READY=str(ready))
            try:
                self._wait_ready(ready, wrapper)
                time.sleep(0.1)
                os.kill(wrapper.pid, signo)  # direct to WRAPPER pid
                returncode = wrapper.wait(timeout=5)
                self.assertEqual(returncode, expected_returncode)  # re-raised, semantics kept
                record = json.loads(provenance.read_text(encoding="utf-8"))
                self.assertEqual(record["schema"], 1)
                self.assertEqual(record["component"], "relay-shell-wrapper")
                self.assertEqual(record["event"], "signal-received")
                self.assertEqual(record["signal_number"], signo.value)
                self.assertTrue(record["siginfo_available"])
                # OBSERVED sender identity from kernel siginfo; pid/uid ints.
                self.assertEqual(record["sender_pid"], os.getpid())
                self.assertEqual(record["sender_uid"], os.getuid())
                self.assertIsInstance(record["si_code"], int)
                self.assertIsInstance(record["wrapper_pid"], int)
                self.assertIsInstance(record["child_pid"], int)
                # Bounded, credential-free, no free-form payload.
                self.assertTrue(set(record).issubset(set(app.RELAY_PROVENANCE_KEYS)))
                for key in ("sender_pid", "sender_uid", "signal_number", "si_code"):
                    self.assertIsInstance(record[key], int)
                blob = json.dumps(record)
                self.assertNotIn("CONTROL_PLANE", blob)
                self.assertNotIn("API_KEY", blob)
                self.assertNotIn("SUPERVISOR_TOKEN", blob)
            finally:
                self._kill_wrapper(wrapper)

    def test_blocked_signal_receiver_captures_kernel_siginfo_direct_send(self):
        # Kernel-level evidence (real subprocess): sender identity IS carried
        # per process; CPython exposes it via _signal.sigtimedwait to a
        # receiver that BLOCKS the signal. relay-shell does not do this and
        # cannot be injected; see DOCS.md issue #688.
        for signo in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signo=signo), tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                ready = tmp / "ready"
                child_script = (
                    "import _signal, json, os, signal, sys\n"
                    "signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})\n"
                    "pathlib = __import__('pathlib')\n"
                    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
                    "info = _signal.sigtimedwait({signal.SIGTERM, signal.SIGINT}, 10.0)\n"
                    "print(json.dumps({\n"
                    "  'si_signo': info.si_signo, 'si_code': info.si_code,\n"
                    "  'si_pid': info.si_pid, 'si_uid': info.si_uid,\n"
                    "  'si_errno': info.si_errno}))\n"
                )
                proc = subprocess.Popen(
                    [sys.executable, "-c", child_script, str(ready)],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                try:
                    self._wait_ready(ready, proc)
                    child_pid = int(ready.read_text())
                    os.kill(child_pid, signo)  # direct to child pid
                    out, _ = proc.communicate(timeout=5)
                    self.assertEqual(proc.returncode, 0)
                    info = json.loads(out.strip().splitlines()[-1])
                    self.assertEqual(info["si_signo"], signo.value)
                    self.assertEqual(info["si_pid"], os.getpid())  # observed sender
                    self.assertEqual(info["si_uid"], os.getuid())
                    self.assertIsInstance(info["si_code"], int)
                finally:
                    if proc.poll() is None:
                        proc.kill(); proc.wait()

    def test_blocked_signal_receiver_fallback_when_no_signal(self):
        # Fallback when siginfo is not available: sigtimedwait returns None
        # on timeout; nothing is fabricated.
        child_script = (
            "import _signal, signal, sys\n"
            "signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})\n"
            "info = _signal.sigtimedwait({signal.SIGTERM, signal.SIGINT}, 0.2)\n"
            "sys.stdout.write('NONE' if info is None else 'SIG')\n"
        )
        proc = subprocess.Popen([sys.executable, "-c", child_script],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        out, _ = proc.communicate(timeout=5)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(out, "NONE")

    def test_crash_restart_real_subprocess_no_regression(self):
        # Crash restart (bounded backoff) unaffected: real children, real
        # supervisor; no provenance recorded; restart after backoff.
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for target, value in (
            ("RELAY_EVENTS_LOG", base / "events.jsonl"),
            ("RELAY_OUTAGE_FILE", base / "outage.json"),
            ("RELAY_SIGNAL_PROVENANCE_FILE", base / "signal.json"),
            ("DIAG_DIR", base),
        ):
            p = patch.object(app, target, value); p.start(); self.addCleanup(p.stop)
        lp = patch.object(app, "is_listening", return_value=False); lp.start(); self.addCleanup(lp.stop)
        lg = patch.object(app, "log"); lg.start(); self.addCleanup(lg.stop)
        spawns = base / "spawns"
        child_script = (
            "import os, sys\n"
            "with open(sys.argv[1], 'a') as f: f.write(str(os.getpid()) + '\\n')\n"
            "raise SystemExit(3)\n"
        )
        sup = app.RelayShellSupervisor({})
        sup.spawn_command = lambda: [sys.executable, "-c", child_script, str(spawns)]
        sup.tick(0)
        first = sup.process
        self.assertIsNotNone(first)
        pid1 = first.pid
        deadline = time.monotonic() + 5
        while first.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        sup.tick(time.monotonic())
        self.assertIsNone(sup.process)
        events = read_events(base / "events.jsonl")
        self.assertEqual(events[-1]["event"], "crash")
        self.assertEqual(events[-1]["exit_code"], 3)
        self.assertEqual(events[-1]["pid"], pid1)
        self.assertFalse((base / "signal.json").exists())  # no provenance fabricated
        # Bounded backoff scheduled; restart after retry_at; second real child.
        sup.tick(sup.retry_at)
        self.assertIsNotNone(sup.process)
        self.assertNotEqual(sup.process.pid, pid1)
        pid2 = sup.process.pid
        deadline = time.monotonic() + 5
        while sup.process is not None and sup.process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        sup.tick(time.monotonic())
        lines = spawns.read_text().split()
        self.assertEqual(len(lines), 2)
        self.assertEqual(int(lines[0]), pid1)
        self.assertEqual(int(lines[1]), pid2)
        self.assertGreater(sup.backoff, app.RELAY_RETRY_SECONDS)  # backoff grows


LISTENER_SCRIPT = (
    "import socket, sys, time\n"
    "s = socket.socket()\n"
    "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
    "if len(sys.argv) > 2 and sys.argv[2] == 'reuseport':\n"
    "    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)\n"
    "s.bind(('127.0.0.1', int(sys.argv[1])))\n"
    "s.listen()\n"
    "print('bound', flush=True)\n"
    "time.sleep(120)\n"
)
IDLE_SCRIPT = "import time; time.sleep(120)"
SPAWN_LISTENER_SCRIPT = (
    "import subprocess, sys, time\n"
    "p = subprocess.Popen([sys.executable, '-c', sys.argv[2], sys.argv[1]],\n"
    "                     stdout=subprocess.PIPE, text=True)\n"
    "p.stdout.readline()\n"
    "print('bound', flush=True)\n"
    "time.sleep(120)\n"
)


@unittest.skipUnless(os.path.isdir("/proc/net") and hasattr(os, "pidfd_open"),
                     "needs Linux /proc and pidfd_open")
class RealListenerOwnershipTests(unittest.TestCase):
    """Readiness must prove the listener belongs to the supervised child.

    These tests use real processes, real sockets and the real is_listening()
    and listener_ownership(); only the diagnostics paths are redirected.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.events = base / "events.jsonl"
        for target, value in (
            ("RELAY_EVENTS_LOG", self.events),
            ("RELAY_OUTAGE_FILE", base / "outage.json"),
            ("RELAY_SIGNAL_PROVENANCE_FILE", base / "signal.json"),
            ("DIAG_DIR", base),
        ):
            patcher = patch.object(app, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        log = patch.object(app, "log")
        self.log = log.start()
        self.addCleanup(log.stop)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        patcher = patch.object(app, "PORT", self.port)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.procs = []
        self.addCleanup(self._reap)

    def _reap(self):
        for p in self.procs:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                p.kill()
            except OSError:
                pass
            p.wait()
            if p.stdout:
                p.stdout.close()

    def logged(self):
        return [str(c.args[0]) for c in self.log.call_args_list]

    def orphan(self, *extra, new_session=True):
        """A real listener in its own session, as a leftover of a previous run."""
        p = subprocess.Popen(
            [sys.executable, "-c", LISTENER_SCRIPT, str(self.port), *extra],
            stdout=subprocess.PIPE, text=True, start_new_session=new_session)
        self.procs.append(p)
        self.assertEqual(p.stdout.readline().strip(), "bound")
        return p

    def supervisor(self, *argv):
        sup = app.RelayShellSupervisor({})
        sup.spawn_command = lambda: [sys.executable, "-c", *argv]
        self.addCleanup(self._stop_sup, sup)
        return sup

    def _stop_sup(self, sup):
        if sup.process is not None:
            self.procs.append(sup.process)
        sup.stop()

    def drive(self, sup, until, now=0.0, step=0.5, wall=15.0):
        """Tick the real supervisor (default cadence, no busy loop) until `until`."""
        end = time.monotonic() + wall
        while time.monotonic() < end:
            sup.tick(now)
            if until():
                return now
            now += step
            time.sleep(0.05)
        self.fail("condition not reached within wall-clock bound")

    # 1. A real child that binds the port becomes ready.
    def test_real_child_binding_port_becomes_ready(self):
        sup = self.supervisor(LISTENER_SCRIPT, str(self.port))
        self.drive(sup, lambda: sup.ready)
        self.assertTrue(app.is_listening())
        self.assertEqual(
            [e["pid"] for e in read_events(self.events) if e["event"] == "ready"],
            [sup.process.pid])

    def test_listener_in_child_descendant_is_owned(self):
        # Real topology: supervised wrapper -> relay-shell (same session).
        sup = self.supervisor(SPAWN_LISTENER_SCRIPT, str(self.port), LISTENER_SCRIPT)
        self.drive(sup, lambda: sup.ready)

    # 2. A foreign orphan must never make a replacement ready.
    def test_orphan_listener_does_not_mark_idle_child_ready(self):
        orphan = self.orphan()
        sup = self.supervisor(IDLE_SCRIPT)
        # Drive well past the 30s startup deadline (supervisor clock is virtual).
        self.drive(sup, lambda: sup.startup_timed_out, wall=30)
        self.assertTrue(app.is_listening(), "a bare connect would have said ready")
        self.assertFalse(sup.ready)
        self.assertEqual([e for e in read_events(self.events) if e["event"] == "ready"], [])
        self.assertTrue(any(f"not in supervised session {sup.process.pid}" in m
                            and f"pid {orphan.pid}" in m for m in self.logged()), self.logged())
        # Existing startup-timeout recycle takes over; supervised child exits.
        self.drive(sup, lambda: sup.process is None, now=31.0)
        events = [e["event"] for e in read_events(self.events)]
        self.assertIn("startup-timeout", events)
        self.assertIn("startup-timeout-exit", events)
        self.assertIsNone(orphan.poll(), "foreign-session orphan must not be killed")

    def test_orphan_listener_with_child_that_fails_to_bind(self):
        orphan = self.orphan()
        fail_bind = (
            "import socket, sys\n"
            "s = socket.socket(); s.bind(('127.0.0.1', int(sys.argv[1])))\n")
        sup = self.supervisor(fail_bind, str(self.port))
        self.drive(sup, lambda: sup.process is None and sup.retry_at > 0 and
                   any(e["event"] == "crash" for e in read_events(self.events)))
        self.assertFalse(sup.ready)
        self.assertEqual([e for e in read_events(self.events) if e["event"] == "ready"], [])
        self.assertIsNone(orphan.poll())

    def test_shared_port_with_foreign_listener_is_not_ready(self):
        # SO_REUSEPORT lets a child share the port with an orphan. Connections
        # may reach either listener, so every listener must be owned.
        orphan = self.orphan("reuseport")
        sup = self.supervisor(LISTENER_SCRIPT, str(self.port), "reuseport")
        deadline = time.monotonic() + 3
        now = 0.0
        while time.monotonic() < deadline:
            sup.tick(now)
            now += 0.5
            time.sleep(0.05)
        self.assertFalse(sup.ready)
        self.assertTrue(any("not in supervised session" in m for m in self.logged()))
        self.assertIsNone(orphan.poll())

    def test_stop_kills_own_session_listener_but_not_foreign_process(self):
        foreign = subprocess.Popen([sys.executable, "-c", IDLE_SCRIPT], start_new_session=True)
        self.procs.append(foreign)
        sup = self.supervisor(SPAWN_LISTENER_SCRIPT, str(self.port), LISTENER_SCRIPT)
        self.drive(sup, lambda: sup.ready)
        group = sup.process.pid
        sup.stop()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.killpg(group, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            self.fail("own-session listener survived supervisor stop")
        self.assertIsNone(foreign.poll(), "a process outside the child's session was killed")

    # Direct checks of the ownership primitive.
    def test_ownership_attribution_by_session(self):
        orphan = self.orphan()
        ok, why = app.listener_ownership(self.port, orphan.pid)
        self.assertEqual((ok, why), (True, ""))
        ok, why = app.listener_ownership(self.port, os.getsid(0))
        self.assertFalse(ok)
        self.assertIn(f"pid {orphan.pid} (session {orphan.pid})", why)
        self.assertIsNone(orphan.poll())

    def test_ownership_fails_closed_when_proc_unreadable(self):
        orphan = self.orphan()
        with patch.object(app.Path, "read_text", side_effect=PermissionError):
            ok, why = app.listener_ownership(self.port, orphan.pid)
        self.assertFalse(ok)
        self.assertIn("unverifiable", why)
        with patch.object(app.os, "listdir", side_effect=PermissionError):
            ok, why = app.listener_ownership(self.port, orphan.pid)
        self.assertFalse(ok)

    def test_ownership_scan_is_time_bounded(self):
        orphan = self.orphan()
        ok, why = app.listener_ownership(self.port, orphan.pid, budget=-1.0)
        self.assertFalse(ok)
        self.assertIn("exceeded", why)

    def test_ownership_without_listener_is_false(self):
        ok, why = app.listener_ownership(self.port, os.getsid(0))
        self.assertFalse(ok)
        self.assertIn("no LISTEN socket", why)

    def test_ownership_resolves_ipv6_wildcard_listener(self):
        if not os.path.exists("/proc/net/tcp6"):
            self.skipTest("no tcp6")
        script = (
            "import socket, sys, time\n"
            "s = socket.socket(socket.AF_INET6)\n"
            "s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)\n"
            "s.bind(('::', int(sys.argv[1]))); s.listen()\n"
            "print('bound', flush=True); time.sleep(120)\n")
        p = subprocess.Popen([sys.executable, "-c", script, str(self.port)],
                             stdout=subprocess.PIPE, text=True, start_new_session=True)
        self.procs.append(p)
        if p.stdout.readline().strip() != "bound":
            self.skipTest("IPv6 dual-stack bind unavailable")
        self.assertTrue(app.is_listening())
        self.assertEqual(app.listener_ownership(self.port, p.pid), (True, ""))
        self.assertFalse(app.listener_ownership(self.port, os.getsid(0))[0])

    # pidfd guard: the process must be the same one for the whole inspection.
    def _kill_after_last_readlink(self, victim):
        real_listdir, real_readlink = os.listdir, os.readlink
        state = {"left": None}

        def listdir(path):
            out = real_listdir(path)
            if str(path) == f"/proc/{victim.pid}/fd":
                state["left"] = len(out)
            return out

        def readlink(path):
            out = real_readlink(path)
            if str(path).startswith(f"/proc/{victim.pid}/fd/"):
                state["left"] -= 1
                if state["left"] == 0:
                    victim.kill()
                    victim.wait()  # pid is now free for reuse
            return out
        return patch.object(app.os, "listdir", listdir), patch.object(app.os, "readlink", readlink)

    def test_pidfd_detects_process_exit_during_inspection(self):
        victim = self.orphan()
        inodes = app._listening_inodes(self.port)
        listdir, readlink = self._kill_after_last_readlink(victim)
        with listdir, readlink:
            self.assertIsNone(app._inspect_pid(victim.pid, inodes, victim.pid))

    def test_start_time_recheck_fallback_without_pidfd(self):
        victim = self.orphan()
        inodes = app._listening_inodes(self.port)
        listdir, readlink = self._kill_after_last_readlink(victim)
        with listdir, readlink, patch.object(app, "_open_pidfd", return_value=None):
            self.assertIsNone(app._inspect_pid(victim.pid, inodes, victim.pid))

    def test_inspect_live_process_with_and_without_pidfd(self):
        victim = self.orphan()
        inodes = app._listening_inodes(self.port)
        self.assertEqual(app._inspect_pid(victim.pid, inodes, victim.pid), (victim.pid, inodes))
        with patch.object(app, "_open_pidfd", return_value=None):
            self.assertEqual(app._inspect_pid(victim.pid, inodes, victim.pid), (victim.pid, inodes))
        self.assertIsNone(app._inspect_pid(victim.pid, inodes, os.getsid(0)))




class SupervisedOwnershipHelperTests(unittest.TestCase):
    def test_same_uid_helper_contract(self):
        with patch.object(app.os, "geteuid", return_value=0), patch.object(app.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, '[true, ""]\n', "")
            self.assertEqual(app.supervised_listener_ownership(8098, 42), (True, ""))
            self.assertEqual(run.call_args.args[0][:3], ["/usr/sbin/gosu", "devshell", "/opt/devshell/venv/bin/python"])
            self.assertEqual(run.call_args.args[0][-3:], ["--relay-listener-owner", "8098", "42"])
            run.return_value = subprocess.CompletedProcess([], 0, '[false, "foreign"]\n', "")
            self.assertEqual(app.supervised_listener_ownership(8098, 42), (False, "foreign"))
            run.return_value = subprocess.CompletedProcess([], 0, '{"bad":true}\n', "")
            self.assertFalse(app.supervised_listener_ownership(8098, 42)[0])
            run.return_value = subprocess.CompletedProcess([], 1, "", "")
            self.assertFalse(app.supervised_listener_ownership(8098, 42)[0])
            run.side_effect = subprocess.TimeoutExpired([], 3)
            self.assertFalse(app.supervised_listener_ownership(8098, 42)[0])


if __name__ == "__main__":
    unittest.main()
