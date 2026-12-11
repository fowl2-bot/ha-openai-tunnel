import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("dev_shell_start", Path(__file__).with_name("start.py"))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def options(**kwargs):
    base = {
        "CONTROL_PLANE_TUNNEL_ID": "id",
        "CONTROL_PLANE_API_KEY": "key",
        "LOG_LEVEL": "info",
        "LOG_FORMAT": "struct-text",
        "CRON_AUTOSTART": "true",
    }
    base.update(kwargs)
    return base


class BuildCrontabTests(unittest.TestCase):
    def build(self, raw, environ=None):
        return app.build_crontab(raw, environ or {})

    def test_header_is_sanitized_whitelist(self):
        environ = {
            "PATH": "/host/bin",
            "CONTROL_PLANE_API_KEY": "secret-key",
            "SUPERVISOR_TOKEN": "secret-token",
            "GH_TOKEN": "secret-gh",
            "TZ": "Europe/Berlin",
            "WEIRD": "value",
        }
        text, error = self.build("* * * * * true", environ)
        self.assertIsNone(error)
        self.assertIn("TZ=Europe/Berlin", text)
        self.assertNotIn("secret-key", text)
        self.assertNotIn("secret-token", text)
        self.assertNotIn("secret-gh", text)
        self.assertNotIn("WEIRD", text)
        self.assertIn("PATH=/opt/devshell/bin:", text)
        self.assertIn("HOME=/data/home", text)
        self.assertIn("LOGNAME=devshell", text)
        self.assertIn('MAILTO=""', text)

    def test_unsafe_tz_dropped(self):
        text, error = self.build("* * * * * true", {"TZ": "X; rm -rf /"})
        self.assertIsNone(error)
        self.assertNotIn("TZ=", text)

    def test_schedule_line_wrapped_with_flock_and_logging(self):
        text, error = self.build("* * * * * /data/home/tool run --flag 'a b'", {})
        self.assertIsNone(error)
        self.assertIn(
            "* * * * * /usr/bin/flock -n '/data/cron/locks/job-"
            , text)
        self.assertIn("/usr/local/bin/cron-job-run 'job-", text)
        self.assertIn("/bin/sh -c '/data/home/tool run --flag '\"'\"'a b'\"'\"''", text)

    def test_name_directive(self):
        raw = "# cron-name: autosync\n*/10 * * * * /data/home/tool sync\n"
        text, error = self.build(raw, {})
        self.assertIsNone(error)
        self.assertIn("cron-job-run 'autosync'", text)
        self.assertIn("'/data/cron/locks/autosync.lock'", text)

    def test_overlap_allow_skips_flock(self):
        raw = "# cron-overlap: allow\n*/5 * * * * /data/home/tool poll\n"
        text, error = self.build(raw, {})
        self.assertIsNone(error)
        self.assertNotIn("/usr/bin/flock", text)
        self.assertIn("cron-job-run 'job-", text)

    def test_duplicate_names_deduplicated(self):
        raw = "# cron-name: dup\n*/5 * * * * one\n# cron-name: dup\n*/5 * * * * two\n"
        text, error = self.build(raw, {})
        self.assertIsNone(error)
        self.assertIn("'dup'", text)
        self.assertIn("'dup-2'", text)

    def test_at_reboot_line_wrapped(self):
        text, error = self.build("@reboot /data/home/tool boot", {})
        self.assertIsNone(error)
        self.assertIn("@reboot /usr/bin/flock -n", text)

    def test_env_and_comment_lines_pass_through(self):
        raw = "# comment\nMYVAR=1\n*/5 * * * * echo hi\n"
        text, error = self.build(raw, {})
        self.assertIsNone(error)
        self.assertIn("# comment", text)
        self.assertIn("MYVAR=1", text)

    def test_invalid_line_rejected(self):
        text, error = self.build("not a cron line", {})
        self.assertIsNone(text)
        self.assertIn("invalid cron line", error)

    def test_crlf_normalized(self):
        text, error = self.build("* * * * * echo hi\r\n", {})
        self.assertIsNone(error)
        self.assertNotIn("\r", text)

    def test_percent_in_command_escaped(self):
        # cron treats an unescaped % as a newline/stdin separator; the
        # generated line must carry \% so the shell sees a literal %.
        text, error = self.build("* * * * * date +%s", {})
        self.assertIsNone(error)
        line = next(l for l in text.splitlines() if "cron-job-run" in l)
        self.assertTrue(line.startswith("* * * * * "))
        self.assertIn("/bin/sh -c 'date +\\%s'", line)

    def test_multiple_percents_escaped_and_command_preserved(self):
        text, error = self.build("*/5 * * * * printf '%s-%s\\n' a b", {})
        self.assertIsNone(error)
        line = next(l for l in text.splitlines() if "cron-job-run" in l)
        self.assertTrue(line.startswith("*/5 * * * * "))
        expected = app.sh_single_quote("printf '\\%s-\\%s\\n' a b")
        self.assertIn(f"/bin/sh -c {expected}", line)

    def test_operator_escaped_percent_not_double_escaped(self):
        text, error = self.build("* * * * * date +\\%s", {})
        self.assertIsNone(error)
        line = next(l for l in text.splitlines() if "cron-job-run" in l)
        self.assertIn("/bin/sh -c 'date +\\%s'", line)
        self.assertNotIn("\\\\%s", line)

    def test_percent_in_schedule_rejected(self):
        text, error = self.build("* % * * * true", {})
        self.assertIsNone(text)
        self.assertIn("invalid cron line", error)


class InstallCronJobsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.jobs = Path(self.tmp.name) / "jobs.crontab"

    def test_installs_and_removes_temp_file(self):
        self.jobs.write_text("* * * * * true\n")
        with patch.object(app.subprocess, "run") as run:
            self.assertTrue(app.install_cron_jobs(self.jobs, {}))
        run.assert_called_once()
        args = run.call_args.args[0]
        self.assertEqual(args[:3], ["/usr/bin/crontab", "-u", "devshell"])
        tmp = Path(args[3])
        self.assertFalse(tmp.exists())

    def test_invalid_file_keeps_previous_schedule(self):
        self.jobs.write_text("garbage line\n")
        with patch.object(app.subprocess, "run") as run, \
                patch.object(app, "log") as log:
            self.assertFalse(app.install_cron_jobs(self.jobs, {}))
        run.assert_not_called()
        log.assert_called_once()

    def test_crontab_failure_reported_not_raised(self):
        self.jobs.write_text("* * * * * true\n")
        with patch.object(app.subprocess, "run",
                          side_effect=subprocess.CalledProcessError(1, "crontab")), \
                patch.object(app, "log") as log:
            self.assertFalse(app.install_cron_jobs(self.jobs, {}))
        log.assert_called_once()


class CronSupervisorTests(unittest.TestCase):
    def setUp(self):
        # Hermetic ticks: never touch the host crontab or real jobs file.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        jobs = Path(tmp.name) / "absent-jobs.crontab"
        self.jobs_patcher = patch.object(app, "CRON_JOBS_FILE", jobs)
        self.install_patcher = patch.object(app, "install_cron_jobs", return_value=True)
        self.jobs_patcher.start()
        self.install_patcher.start()
        self.addCleanup(self.jobs_patcher.stop)
        self.addCleanup(self.install_patcher.stop)

    def test_default_enabled_from_option(self):
        with patch.dict(os.environ, {"CONTROL_PLANE_API_KEY": "secret"}, clear=True):
            shell, _, _ = app.environments(options())
            cron = app.CronSupervisor(options(), shell)
        self.assertTrue(cron.enabled)
        self.assertNotIn("CONTROL_PLANE_API_KEY", cron.env)
        self.assertEqual(set(cron.env) <= app.CRON_ENV_ALLOW, True)

    def test_disabled_never_starts(self):
        cron = app.CronSupervisor(options(CRON_AUTOSTART="false"), {})
        with patch.object(app.subprocess, "Popen") as popen:
            cron.tick(0)
            popen.assert_not_called()

    def test_start_command_and_sanitized_env(self):
        cron = app.CronSupervisor(options(), {"PATH": "/usr/bin:/bin", "HOME": "/data/home"})
        with patch.object(app.subprocess, "Popen") as popen:
            cron.tick(0)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [app.CRON_BIN, "-f"])
        self.assertEqual(kwargs["env"], {"PATH": "/usr/bin:/bin"})
        self.assertTrue(kwargs["start_new_session"])

    def test_crash_retried_without_raising(self):
        cron = app.CronSupervisor(options(), {})
        first, second = MagicMock(), MagicMock()
        first.poll.side_effect = [None, 1]
        with patch.object(app.subprocess, "Popen", side_effect=[first, second]) as popen:
            cron.tick(0)
            cron.tick(1)
            cron.tick(2)
            self.assertEqual(popen.call_count, 1)
            cron.tick(16)
            self.assertEqual(popen.call_count, 1)
            cron.tick(17)
            self.assertEqual(popen.call_count, 2)

    def test_missing_binary_retry(self):
        cron = app.CronSupervisor(options(), {})
        with patch.object(app.subprocess, "Popen", side_effect=FileNotFoundError) as popen:
            cron.tick(0)
            cron.tick(1)
            cron.tick(15)
            self.assertEqual(popen.call_count, 2)

    def test_jobs_change_reinstalls_and_restarts_cron(self):
        cron = app.CronSupervisor(options(), {})
        cron.installed_mtime = None
        running = MagicMock()
        running.poll.return_value = None
        cron.process = running
        with patch.object(app, "CRON_JOBS_FILE") as jobs_file, \
                patch.object(app, "install_cron_jobs", return_value=True) as install, \
                patch.object(app.subprocess, "Popen") as popen, \
                patch.object(app.os, "killpg") as killpg, \
                patch.object(app, "log"):
            jobs_file.stat.return_value.st_mtime_ns = 42
            cron.tick(0)
            install.assert_called_once()
            self.assertEqual(cron.installed_mtime, 42)
            killpg.assert_called_once()
            self.assertEqual(popen.call_count, 1)

    def test_failed_install_keeps_cron_running(self):
        cron = app.CronSupervisor(options(), {})
        running = MagicMock()
        running.poll.return_value = None
        cron.process = running
        with patch.object(app, "CRON_JOBS_FILE") as jobs_file, \
                patch.object(app, "install_cron_jobs", return_value=False) as install, \
                patch.object(app.subprocess, "Popen") as popen:
            jobs_file.stat.return_value.st_mtime_ns = 7
            cron.tick(0)
            install.assert_called_once()
            self.assertIs(cron.process, running)

    def test_shutdown_sends_sigterm_to_process_group(self):
        cron = app.CronSupervisor(options(), {})
        cron.process = MagicMock(pid=12345)
        with patch.object(app.os, "killpg") as kill:
            cron.stop()
            kill.assert_called_once_with(12345, app.signal.SIGTERM)
            self.assertIsNone(cron.process)


class ReadOptionsTests(unittest.TestCase):
    def test_cron_autostart_default_false_in_portable_mode(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(app, "OPTIONS_FILE", Path(d) / "absent"), \
                patch.dict(os.environ, {"CONTROL_PLANE_TUNNEL_ID": "id",
                                        "CONTROL_PLANE_API_KEY": "key"}, clear=True):
            opts = app.read_options()
        self.assertEqual(opts["CRON_AUTOSTART"], "false")

    def test_cron_autostart_bool_parsed(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(app, "OPTIONS_FILE", Path(d) / "absent"), \
                patch.dict(os.environ, {"CONTROL_PLANE_TUNNEL_ID": "id",
                                        "CONTROL_PLANE_API_KEY": "key",
                                        "CRON_AUTOSTART": "true"}, clear=True):
            opts = app.read_options()
        self.assertEqual(opts["CRON_AUTOSTART"], "true")


if __name__ == "__main__":
    unittest.main()
