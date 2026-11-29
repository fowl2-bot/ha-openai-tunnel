"""Focused tests for dev_shell_mcp.start.environments."""

import importlib.util
import os
from pathlib import Path
import unittest
from unittest import mock


def load_start():
    spec = importlib.util.spec_from_file_location(
        "dev_shell_start", Path(__file__).with_name("start.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


START = load_start()
LOCAL_BIN = "/data/home/.local/bin"


def options():
    return {
        "CONTROL_PLANE_TUNNEL_ID": "id",
        "CONTROL_PLANE_API_KEY": "key",
        "LOG_LEVEL": "info",
        "LOG_FORMAT": "struct-text",
    }


class EnvironmentsTests(unittest.TestCase):
    def env(self, **extra):
        base = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
        }
        base.update(extra)
        return base

    def test_prepends_local_bin_to_shell_path(self):
        with mock.patch.dict(os.environ, self.env(), clear=True):
            shell, tunnel = START.environments(options())
        self.assertEqual(
            shell["PATH"],
            f"{LOCAL_BIN}:/usr/local/bin:/usr/bin:/bin",
        )

    def test_preserves_existing_path_entries(self):
        path = "/custom/bin:/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _ = START.environments(options())
        self.assertEqual(shell["PATH"], f"{LOCAL_BIN}:{path}")

    def test_avoids_duplicate_when_already_present(self):
        path = f"/usr/local/bin:{LOCAL_BIN}:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _ = START.environments(options())
        self.assertEqual(shell["PATH"].split(":").count(LOCAL_BIN), 1)
        self.assertTrue(shell["PATH"].startswith(f"{LOCAL_BIN}:"))

    def test_avoids_duplicate_when_already_first(self):
        path = f"{LOCAL_BIN}:/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _ = START.environments(options())
        self.assertEqual(shell["PATH"], path)

    def test_tunnel_path_unchanged(self):
        path = "/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, tunnel = START.environments(options())
        self.assertEqual(tunnel["PATH"], path)
        self.assertNotEqual(shell["PATH"], tunnel["PATH"])

    def test_tunnel_keeps_credential_isolation(self):
        with mock.patch.dict(os.environ, self.env(), clear=True):
            shell, tunnel = START.environments(options())
        self.assertNotIn("CONTROL_PLANE_API_KEY", shell)
        self.assertNotIn("CONTROL_PLANE_TUNNEL_ID", shell)
        self.assertEqual(tunnel["CONTROL_PLANE_API_KEY"], "key")
        self.assertEqual(tunnel["CONTROL_PLANE_TUNNEL_ID"], "id")


if __name__ == "__main__":
    unittest.main()
