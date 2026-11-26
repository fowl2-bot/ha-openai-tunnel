"""Local app staging safety regressions; no Supervisor/network dependency."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from prepare_local_apps import prepare


class LocalAppsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.source = Path(self.tmp.name) / "source"
        self.source.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "local@example.invalid")
        self.git("config", "user.name", "Test")
        app = self.source / "first"
        app.mkdir()
        (app / "config.yaml").write_text(
            'name: "First"\nslug: first\nversion: "0.1.0"\narch: [amd64]\n'
            'url: "https://github.com/fowl2-bot/suspended"\n'
            'ports:\n  8096/tcp: 8096\noptions:\n  auto_configure: true\n')
        (app / "Dockerfile").write_text("FROM scratch\n")
        (app / "Dockerfile").chmod(0o755)
        media = self.source / "media_stack_sso"
        media.mkdir()
        (media / "config.yaml").write_text(
            'name: "Media"\nslug: media_stack_sso\nversion: "0.0.4"\n'
            'arch: [amd64]\nimage: "ghcr.io/fowl2-bot/old-{arch}"\n')
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        (app / "secret-untracked").write_text("private")
        self.output = Path(self.tmp.name) / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.source), *args])

    def test_staging_does_not_publish_ports_or_copy_untracked(self):
        old = (self.source / "first/config.yaml").read_bytes()
        manifest = prepare(self.source, self.output, ["first"])
        result = (self.output / "first/config.yaml").read_text()
        self.assertFalse(manifest["installed"])
        self.assertEqual(manifest["apps"][0]["slug"], "local_first")
        self.assertNotIn("image:", result)
        self.assertNotIn("url:", result)
        self.assertIn("8096/tcp: null", result)
        self.assertIn("auto_configure: false", result)
        self.assertIn("boot: manual_only", result)
        self.assertFalse((self.output / "first/secret-untracked").exists())
        self.assertEqual(old, (self.source / "first/config.yaml").read_bytes())
        self.assertTrue((self.output / "first/Dockerfile").stat().st_mode & 0o100)

    def test_media_needs_explicit_local_base_not_ghcr(self):
        with self.assertRaisesRegex(ValueError, "locally imported"):
            prepare(self.source, self.output, ["media_stack_sso"])
        self.assertFalse(self.output.exists())
        with self.assertRaisesRegex(ValueError, "locally imported"):
            prepare(self.source, self.output, ["media_stack_sso"],
                    {"media_stack_sso": "ghcr.io/fowl2-bot/image:v1"})
        self.assertFalse(self.output.exists())
        result = prepare(self.source, self.output, ["media_stack_sso"],
                         {"media_stack_sso": "haos-media-stack:sso-ci"})
        self.assertEqual(result["apps"][0]["method"], "local-imported-oci-build")
        self.assertIn("FROM haos-media-stack:sso-ci",
                      (self.output / "media_stack_sso/Dockerfile").read_text())
        self.assertNotIn("image:", (self.output / "media_stack_sso/config.yaml").read_text())

    def test_reject_host_network_even_without_ports(self):
        config = self.source / "first/config.yaml"
        config.write_text(config.read_text() + "host_network: true\n")
        self.git("add", ".")
        self.git("commit", "-qm", "unsafe host network")
        with self.assertRaisesRegex(ValueError, "host-network"):
            prepare(self.source, self.output, ["first"])
        self.assertFalse(self.output.exists())

    def test_reject_inline_ports_and_yaml_truthy_network(self):
        src = self.source / "first/config.yaml"
        baseline = src.read_text()
        for extra in (
            'ports: {"8096/tcp": 8096}\nhost_network: yes\n',
            'ports: {"8096/tcp": 8096}\nhost_network: True\n',
            'ports: {"8096/tcp": 8096}\nhost_network: true\n',
        ):
            # Replace original block ports with hostile inline form.
            changed = baseline.replace("ports:\n  8096/tcp: 8096\n", extra)
            src.write_text(changed)
            self.git("add", ".")
            self.git("commit", "-qm", "hostile YAML")
            with self.assertRaisesRegex(ValueError, "host-network|inline/other ports"):
                prepare(self.source, self.output, ["first"])
            self.assertFalse(self.output.exists())

    def test_immutable_head_blob_guards_assume_unchanged_and_skip_worktree(self):
        src = self.source / "first/config.yaml"
        for flag in ("--assume-unchanged", "--skip-worktree"):
            src.write_text(src.read_text() + "host_network: true\n")
            self.git("update-index", flag, "first/config.yaml")
            # Git's cached-status flags must not defeat source provenance.
            with self.assertRaisesRegex(ValueError, "uncommitted source"):
                prepare(self.source, self.output, ["first"])
            self.assertFalse(self.output.exists())
            clear = "--no-assume-unchanged" if flag == "--assume-unchanged" else "--no-skip-worktree"
            self.git("update-index", clear, "first/config.yaml")
            src.write_bytes(self.git("show", "HEAD:first/config.yaml"))

    def test_reject_duplicate_keys_and_inline_options(self):
        src = self.source / "first/config.yaml"
        baseline = src.read_text()
        for change in (
            baseline + "ports:\n  8096/tcp: null\n",
            baseline.replace("options:\n  auto_configure: true\n",
                             "options: {auto_configure: true}\n")
        ):
            src.write_text(change)
            self.git("add", ".")
            self.git("commit", "-qm", "invalid configuration")
            with self.assertRaisesRegex(ValueError, "duplicate|inline options"):
                prepare(self.source, self.output, ["first"])
            self.assertFalse(self.output.exists())

    def test_refuse_to_overwrite_and_dirty_source(self):
        prepare(self.source, self.output, ["first"])
        with self.assertRaises(FileExistsError):
            prepare(self.source, self.output, ["first"])
        (self.source / "first/config.yaml").write_text("dirty")
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            prepare(self.source, Path(self.tmp.name) / "other", ["first"])


if __name__ == "__main__":
    unittest.main()
