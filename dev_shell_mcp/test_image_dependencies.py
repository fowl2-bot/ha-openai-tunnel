"""Regression guards for native build dependencies baked into the Dev Shell image.

These are static checks: they never build or run a container. They keep the
OpenSSL provisioning (Orch #652) from silently disappearing from the
Dockerfile, the amd64 smoke test, or the agent-facing documentation.
"""

from pathlib import Path
import re
import unittest

import yaml

HERE = Path(__file__).parent
DOCKERFILE = (HERE / "Dockerfile").read_text(encoding="utf-8")
SMOKE_TEST = (HERE / "smoke-test.sh").read_text(encoding="utf-8")
DOCS = (HERE / "DOCS.md").read_text(encoding="utf-8")
CONFIG = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))


class DockerfileTests(unittest.TestCase):
    def test_apt_install_includes_openssl_build_dependencies(self):
        # The apt-get install block lists one package per continuation line.
        for package in ("build-essential", "pkg-config", "libssl-dev"):
            with self.subTest(package=package):
                self.assertRegex(
                    DOCKERFILE,
                    re.compile(r"^\s+" + re.escape(package) + r"\s+\\$", re.MULTILINE),
                )

    def test_build_time_openssl_assertion(self):
        # Runs for every target architecture, including cross-built aarch64
        # images where the post-build smoke test does not run.
        self.assertIn("pkg-config --exists openssl", DOCKERFILE)
        self.assertIn("pkg-config --modversion openssl", DOCKERFILE)
        self.assertIn("#include <openssl/ssl.h>", DOCKERFILE)
        self.assertIn("pkg-config --cflags --libs openssl", DOCKERFILE)


class SmokeTestTests(unittest.TestCase):
    def test_smoke_test_exercises_openssl(self):
        self.assertIn("pkg-config --exists openssl", SMOKE_TEST)
        self.assertIn("pkg-config --modversion openssl", SMOKE_TEST)
        self.assertIn("#include <openssl/ssl.h>", SMOKE_TEST)
        self.assertIn("pkg-config --cflags --libs openssl", SMOKE_TEST)


class DocumentationTests(unittest.TestCase):
    def test_preflight_section_is_discoverable(self):
        self.assertIn("### Native OpenSSL build dependencies", DOCS)
        self.assertIn("pkg-config --exists openssl", DOCS)
        self.assertIn("PREFLIGHT_OK", DOCS)

    def test_documents_host_vs_cross_target_and_jlap(self):
        self.assertIn("Cross-target builds", DOCS)
        self.assertIn("jLap build container", DOCS)


class ArchitectureTests(unittest.TestCase):
    def test_image_targets_native_amd64_and_aarch64(self):
        self.assertEqual(CONFIG["arch"], ["amd64", "aarch64"])


if __name__ == "__main__":
    unittest.main()
