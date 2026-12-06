"""Local app staging safety regressions; no Supervisor/network dependency."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import prepare_local_apps as local_app_module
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

    def test_reject_symlink_output_parent_pointing_into_source(self):
        # Previously the lexical check accepted this and wrote inside Git.
        protected = self.source / "first"
        linked = Path(self.tmp.name) / "outside-looking-link"
        linked.symlink_to(protected, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "parent|source worktree"):
            prepare(self.source, linked / "would-write-inside-git", ["first"])
        self.assertFalse((protected / "would-write-inside-git").exists())

        # An existing dangling final-component symlink is not safe either.
        dangling = Path(self.tmp.name) / "dangling-candidate"
        dangling.symlink_to(Path(self.tmp.name) / "missing-target")
        with self.assertRaisesRegex(ValueError, "parent"):
            prepare(self.source, dangling, ["first"])

    def test_snapshot_sha_pinned_even_if_head_moves_during_prepare(self):
        # After rev-parse, a competing worker commits a different file.
        # Staging must not associate that new blob with the OLD SHA.
        config = self.source / "first/config.yaml"
        original_git = local_app_module.git
        before_sha = self.git("rev-parse", "HEAD").decode().strip()
        seen = []
        moved = False

        def race_git(root, *args):
            nonlocal moved
            data = original_git(root, *args)
            seen.append(args)
            if args[:2] == ("rev-parse", "--verify") and not moved:
                moved = True
                config.write_text(config.read_text() + "\n# competing commit\n")
                self.git("add", "first/config.yaml")
                self.git("commit", "-qm", "concurrent source change")
            return data

        with patch.object(local_app_module, "git", side_effect=race_git):
            with self.assertRaisesRegex(ValueError, "uncommitted source"):
                prepare(self.source, self.output, ["first"])
        self.assertFalse(self.output.exists())
        self.assertTrue(moved)
        self.assertNotEqual(self.git("rev-parse", "HEAD").decode().strip(), before_sha)
        # Confirm HEAD is not consulted for content after snapshot.
        self.assertTrue(any(args[:4] == ("ls-tree", "-r", "-z", before_sha)
                            for args in seen), seen)
        self.assertTrue(any(args[0] == "show" and
                            args[1] == f"{before_sha}:first/config.yaml"
                            for args in seen), seen)

    def test_reject_nested_or_alternative_options_indentation(self):
        src = self.source / "first/config.yaml"
        original = src.read_text()
        for variant in (
            "options:\n    auto_configure: true\n",
            "options:\n      auto_configure: true\n",
            "options:\n  unknown:\n    auto_configure: true\n",
            "options:\n  auto_configure: true\n    ignored: true\n",
        ):
            src.write_text(original.replace(
                "options:\n  auto_configure: true\n", variant))
            self.git("add", "first/config.yaml")
            self.git("commit", "-qm", "adversarial YAML options indentation")
            with self.assertRaisesRegex(ValueError, "options child indentation"):
                prepare(self.source, self.output, ["first"])
            self.assertFalse(self.output.exists())

    def test_comments_and_flat_options_remain_accepted(self):
        src = self.source / "first/config.yaml"
        src.write_text(src.read_text().replace(
            "options:\n  auto_configure: true\n",
            "options:\n  # comment retained\n  auto_configure: true\n"
            "  harmless_flag: false\n"))
        self.git("add", "first/config.yaml")
        self.git("commit", "-qm", "flat YAML options")
        prepare(self.source, self.output, ["first"])
        output=(self.output / "first/config.yaml").read_text()
        self.assertIn("auto_configure: false",output)
        self.assertIn("harmless_flag: false",output)
        self.assertIn("# comment retained",output)

    def test_refuse_to_overwrite_and_dirty_source(self):
        prepare(self.source, self.output, ["first"])
        with self.assertRaises(FileExistsError):
            prepare(self.source, self.output, ["first"])
        (self.source / "first/config.yaml").write_text("dirty")
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            prepare(self.source, Path(self.tmp.name) / "other", ["first"])

    def test_repository_default_apps_stage_offline(self):
        # The documented #563 staging step must remain runnable on main.
        # A real manifest regression (for example a duplicate top-level
        # key) previously broke the fail-closed parser only here.
        repository = Path(__file__).resolve().parents[1]
        defaults = list(local_app_module.DEFAULT_APPS)
        manifest = prepare(repository, self.output, defaults)
        self.assertEqual(manifest["local_git_commit"],
                         self.git_root(repository, "rev-parse", "HEAD").decode().strip())
        self.assertEqual([app["slug"] for app in manifest["apps"]],
                         ["local_" + app for app in defaults])
        for app in manifest["apps"]:
            self.assertEqual(app["boot"], "manual_only")
            self.assertTrue(app["ports_disabled"])

    @staticmethod
    def git_root(root, *args):
        return subprocess.check_output(["git", "-C", str(root), *args])


if __name__ == "__main__":
    unittest.main()
