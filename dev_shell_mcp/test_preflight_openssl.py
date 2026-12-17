"""Hermetic tests for the native OpenSSL preflight script (Orch #652).

The script is exercised against stub toolchains in a temporary directory, so
these tests need neither libssl-dev nor a real compiler. They pin the
diagnostic behaviour that makes a missing OpenSSL build dependency detectable
instead of a confusing openssl-sys failure.
"""

from pathlib import Path
import os
import re
import stat
import subprocess
import tempfile
import unittest

HERE = Path(__file__).parent
PREFLIGHT = HERE / "preflight-openssl.sh"
BASE_PATH = "/usr/bin:/bin"


def write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class PreflightOpenSSLTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()

    def run_preflight(self, path: str):
        return subprocess.run(
            ["/bin/bash", str(PREFLIGHT)],
            capture_output=True,
            text=True,
            env={**os.environ, "PATH": path},
        )

    def stub_pkg_config(self, exists: bool = True):
        write_executable(
            self.bin / "pkg-config",
            "#!/bin/sh\n"
            "case \"$1\" in\n"
            "  --exists) exit %d ;;\n"
            "  --modversion) echo 3.5.10 ;;\n"
            "  *) echo '-I/usr/include -lssl -lcrypto' ;;\n"
            "esac\n" % (0 if exists else 1),
        )

    def stub_cc(self, compile_exit: int = 0, run_exit: int = 0):
        write_executable(
            self.bin / "cc",
            "#!/bin/sh\n"
            "out=''\n"
            "while [ $# -gt 0 ]; do\n"
            "  if [ \"$1\" = -o ]; then out=\"$2\"; shift 2; else shift; fi\n"
            "done\n"
            "if [ %d -ne 0 ]; then echo 'fatal error: openssl/ssl.h: No such file' >&2; exit %d; fi\n"
            "[ -n \"$out\" ] || exit 2\n"
            "printf '#!/bin/sh\\nexit %d\\n' > \"$out\"\n"
            "chmod +x \"$out\"\n" % (compile_exit, compile_exit, run_exit),
        )

    def test_script_is_executable_and_parses(self):
        self.assertTrue(PREFLIGHT.stat().st_mode & stat.S_IXUSR)
        result = subprocess.run(["bash", "-n", str(PREFLIGHT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_success_reports_version_and_marker(self):
        self.stub_pkg_config()
        self.stub_cc()
        result = self.run_preflight(f"{self.bin}:{BASE_PATH}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("openssl 3.5.10", result.stdout)
        self.assertIn("PREFLIGHT_OK", result.stdout)

    def test_missing_pkg_config_is_actionable(self):
        # Nothing but the empty stub dir: pkg-config must not resolve.
        result = self.run_preflight(str(self.bin))
        self.assertEqual(result.returncode, 10)
        self.assertIn("pkg-config not found", result.stderr)
        self.assertIn("apt-get install pkg-config", result.stderr)
        self.assertIn("Dev Shell image", result.stderr)
        self.assertIn("jLap", result.stderr)

    def test_missing_openssl_metadata_is_actionable(self):
        self.stub_pkg_config(exists=False)
        self.stub_cc()
        result = self.run_preflight(f"{self.bin}:{BASE_PATH}")
        self.assertEqual(result.returncode, 12)
        self.assertIn("openssl.pc", result.stderr)
        self.assertIn("libssl-dev", result.stderr)
        self.assertIn("openssl-devel", result.stderr)
        self.assertIn("Cross-target", result.stderr)
        self.assertIn("do not install packages ad hoc", result.stderr)

    def test_compile_failure_reports_compiler_output(self):
        self.stub_pkg_config()
        self.stub_cc(compile_exit=1)
        result = self.run_preflight(f"{self.bin}:{BASE_PATH}")
        self.assertEqual(result.returncode, 13)
        self.assertIn("compile/link against OpenSSL failed", result.stderr)
        self.assertIn("openssl/ssl.h: No such file", result.stderr)

    def test_run_failure_is_reported(self):
        self.stub_pkg_config()
        self.stub_cc(run_exit=1)
        result = self.run_preflight(f"{self.bin}:{BASE_PATH}")
        self.assertEqual(result.returncode, 14)
        self.assertIn("compiled but failed to run", result.stderr)

    def test_script_never_installs_packages(self):
        text = PREFLIGHT.read_text(encoding="utf-8")
        installer = re.compile(
            r"^\s*(sudo\s+)?(apt-get|apt|dnf|yum|apk|pacman|zypper)\s+install\b",
            re.MULTILINE,
        )
        self.assertIsNone(installer.search(text))


if __name__ == "__main__":
    unittest.main()
