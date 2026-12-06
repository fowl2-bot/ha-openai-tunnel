"""Drift guard for the accepted media-stack build baseline. Hermetic: local Git only."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import build_baseline as guard

HERE = Path(__file__).resolve().parent
HEX40 = set("0123456789abcdef")
HEX64 = set("0123456789abcdef")


def _manifest():
    root = guard.repo_root(HERE)
    path = (root / guard.MANIFEST_PATH) if root else HERE / "build-baseline.json"
    return guard.load_manifest(path)


def _git_init_with(files):
    """Create a committed temp repo holding files {path: bytes}."""
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name).resolve()
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1")
    for args in (["init", "-q"], ["config", "commit.gpgsign", "false"],
                 ["config", "user.email", "guard@test.invalid"], ["config", "user.name", "guard"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env=env)
    for rel, data in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True, env=env)
    subprocess.run(["git", "commit", "-q", "-m", "baseline"], cwd=root, check=True,
                   capture_output=True, env=env)
    return temp, root


class ManifestShapeTests(unittest.TestCase):
    def test_manifest_is_well_formed(self):
        manifest = _manifest()
        self.assertEqual(manifest["algorithm"], "sha256")
        self.assertEqual(len(manifest["baseline_commit"]), 40)
        self.assertTrue(set(manifest["baseline_commit"]) <= HEX40)
        self.assertIn("generated_at", manifest)
        files = manifest["files"]
        self.assertGreater(len(files), 0)
        self.assertEqual(list(files), sorted(files))
        for path, digest in files.items():
            self.assertTrue(guard.is_input(path), path)
            self.assertEqual(len(digest), 64, path)
            self.assertTrue(set(digest) <= HEX64, path)
        self.assertNotIn(guard.MANIFEST_PATH, files)


class ManifestAgainstBaselineCommitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = guard.repo_root(HERE)
        if cls.root is None:
            raise unittest.SkipTest("not a Git worktree; cannot read the baseline commit")

    def test_manifest_matches_git_objects_at_baseline_commit(self):
        manifest = _manifest()
        commit = manifest["baseline_commit"]
        present = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=self.root,
                                 capture_output=True).returncode == 0
        if not present:
            self.skipTest(f"baseline commit {commit} is not present in this clone")
        self.assertEqual(guard.git_manifest(self.root, commit), manifest["files"])


class WorkingTreeDriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = guard.repo_root(HERE)
        if cls.root is None:
            raise unittest.SkipTest("not a Git worktree; media inputs cannot be enumerated")

    def test_working_tree_media_inputs_match_baseline(self):
        manifest = _manifest()
        drift = guard.compare(manifest["files"], guard.working_manifest(self.root))
        if not drift.clean:
            self.fail(guard.format_failure(drift))


class FailurePathTests(unittest.TestCase):
    """These run without Git and prove the guard reports drift rather than passing it."""

    def test_identical_inputs_report_no_drift(self):
        files = {"media_stack/a.py": "1" * 64}
        self.assertTrue(guard.compare(files, dict(files)).clean)

    def test_changed_added_removed_are_named(self):
        baseline = {"media_stack/a.py": "1" * 64, "media_stack/b.py": "2" * 64}
        current = {"media_stack/a.py": "3" * 64, "media_stack/c.py": "4" * 64}
        drift = guard.compare(baseline, current)
        self.assertEqual(drift.changed, ("media_stack/a.py",))
        self.assertEqual(drift.added, ("media_stack/c.py",))
        self.assertEqual(drift.removed, ("media_stack/b.py",))
        self.assertFalse(drift.clean)
        message = guard.format_failure(drift)
        for path in ("media_stack/a.py", "media_stack/b.py", "media_stack/c.py"):
            self.assertIn(path, message)
        self.assertIn(guard.REBUILD_MESSAGE, message)
        self.assertIn("rebuild both Nix images (mediaImage + ssoPrototypeImage)", message)
        self.assertIn("re-record suites 1/2/3 evidence", message)
        self.assertIn("python3 media_stack/build_baseline.py --update", message)

    def test_mutated_copy_of_real_manifest_fails(self):
        manifest = _manifest()
        mutated = copy.deepcopy(manifest["files"])
        target = sorted(mutated)[0]
        mutated[target] = "0" * 64
        drift = guard.compare(manifest["files"], mutated)
        self.assertEqual(drift.changed, (target,))
        self.assertIn(target, guard.format_failure(drift))

    def test_dropped_manifest_entry_is_reported_as_added(self):
        manifest = _manifest()
        trimmed = copy.deepcopy(manifest["files"])
        dropped = sorted(trimmed)[-1]
        del trimmed[dropped]
        drift = guard.compare(trimmed, manifest["files"])
        self.assertEqual(drift.added, (dropped,))

    def test_guard_files_are_never_inputs(self):
        for path in guard.GUARD_PATHS:
            self.assertFalse(guard.is_input(path), path)
        self.assertTrue(guard.is_input("media_stack_sso/README.md"))
        self.assertFalse(guard.is_input("docs/README.md"))


class TemporaryRepoDriftTests(unittest.TestCase):
    """End to end on a throwaway Git repo: a real edit, addition and deletion must fail the check."""

    def setUp(self):
        self.temp, self.root = _git_init_with({
            "media_stack/.gitignore": b"*.log\n",
            "media_stack/a.py": b"print('a')\n",
            "media_stack/keep.txt": b"keep\n",
            "media_stack/gone.txt": b"gone\n",
            "media_stack_sso/b.txt": b"b\n",
            "docs/unrelated.md": b"not an input\n",
        })
        self.addCleanup(self.temp.cleanup)
        self.baseline = guard.git_manifest(self.root, "HEAD")

    def test_clean_tree_matches_git_blobs(self):
        self.assertEqual(guard.working_manifest(self.root), self.baseline)
        self.assertEqual(sorted(self.baseline), ["media_stack/.gitignore", "media_stack/a.py",
                                                 "media_stack/gone.txt", "media_stack/keep.txt",
                                                 "media_stack_sso/b.txt"])

    def test_edit_add_and_delete_are_detected(self):
        (self.root / "media_stack/a.py").write_bytes(b"print('changed')\n")
        (self.root / "media_stack/new.py").write_bytes(b"new\n")
        (self.root / "media_stack/gone.txt").unlink()
        (self.root / "docs/unrelated.md").write_bytes(b"ignored by guard\n")
        drift = guard.compare(self.baseline, guard.working_manifest(self.root))
        self.assertEqual(drift.changed, ("media_stack/a.py",))
        self.assertEqual(drift.added, ("media_stack/new.py",))
        self.assertEqual(drift.removed, ("media_stack/gone.txt",))
        message = guard.format_failure(drift)
        for path in ("media_stack/a.py", "media_stack/new.py", "media_stack/gone.txt"):
            self.assertIn(path, message)
        self.assertNotIn("docs/unrelated.md", message)

    def test_ignored_files_are_not_inputs(self):
        (self.root / "media_stack/debug.log").write_bytes(b"noise\n")
        self.assertTrue(guard.compare(self.baseline, guard.working_manifest(self.root)).clean)

    def test_sha256_is_over_raw_blob_bytes(self):
        digest = hashlib.sha256(b"keep\n").hexdigest()
        self.assertEqual(self.baseline["media_stack/keep.txt"], digest)


if __name__ == "__main__":
    unittest.main()
