"""Verify the smoke test engine adapter without a real container runtime."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bin = Path(self.temp.name)
        self.log = self.bin / "commands.log"
        for exe in ("podman", "docker", "sudo"):
            path = self.bin / exe
            path.write_text(
                '#!/bin/sh\n'
                'printf "%s" "${0##*/}" >> "$COMMAND_LOG"\n'
                'for arg do printf " <%s>" "$arg" >> "$COMMAND_LOG"; done\n'
                'printf "\\n" >> "$COMMAND_LOG"\n'
                'if [ "${1:-}" = --remote=false ] && [ "${2:-}" = info ]; then\n'
                '  printf "%s\\n" "$ROOTLESS"\n'
                'fi\n'
            )
            path.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        ROOTLESS="true", COMMAND_LOG=str(self.log),
                        MEDIA_STACK_CONTAINER_ENGINE="podman", RUN_BROWSER_SSO="false")

    def run_script(self, actions="", **env):
        return subprocess.run(
            ["/bin/bash", "-ec", 'source "$1"; ' + actions, "smoke",
             str(HERE / "smoke-runtime.sh")],
            env=self.env | env, text=True, capture_output=True,
        )

    def commands(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_rootless_podman_commands(self):
        result = self.run_script('docker run --rm example; docker network create net; '
                                 'fixture_admin chown 0:2100 "/tmp/my fixture"; '
                                 'fixture_remove "/tmp/my fixture"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.commands(), [
            "podman <--remote=false> <info> <--format> <{{.Host.Security.Rootless}}>",
            "podman <--remote=false> <run> <--userns=host> <--rm> <example>",
            "podman <--remote=false> <network> <create> <net>",
            "podman <--remote=false> <unshare> <chown> <0:2100> </tmp/my fixture>",
            "podman <--remote=false> <unshare> <rm> <-rf> <--> </tmp/my fixture>",
        ])

    def test_default_docker_unchanged(self):
        result = self.run_script("docker run --rm example; fixture_admin chown 0:0 test",
                                 MEDIA_STACK_CONTAINER_ENGINE="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.commands(), [
            "docker <run> <--rm> <example>", "sudo <chown> <0:0> <test>"])

    def test_rootful_refused_before_fixture_creation(self):
        result = self.run_script("docker run example", ROOTLESS="false")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Local rootless Podman required", result.stderr)
        self.assertEqual(len(self.commands()), 1)

    def test_browser_mode_refused(self):
        result = self.run_script("docker run example", RUN_BROWSER_SSO="true")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("WebKit", result.stderr)
        self.assertEqual(len(self.commands()), 1)

    def test_unknown_engine_refused(self):
        result = self.run_script("docker run example", MEDIA_STACK_CONTAINER_ENGINE="other")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), [])


if __name__ == "__main__":
    unittest.main()
