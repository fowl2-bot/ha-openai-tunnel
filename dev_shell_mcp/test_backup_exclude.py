"""Test the generated positive selection against Supervisor's path matcher."""
import fnmatch
from pathlib import Path, PurePath
import random
import string
import tempfile
import tarfile
import unittest

from generate_backup_exclude import (
    compile_excludes, read_allowlist, rejected_names, rendered_config,
)

ROOT = PurePath("/data/apps/data/2bd78627_dev_shell_mcp")
try:
    from securetar import atomic_contents_add
except ImportError:
    atomic_contents_add = None


class BackupExclusions(unittest.TestCase):
    def test_literal_complement(self):
        names = {"a", "ab", "a-b", "abc", "b", ".foo", "z-"}
        patterns = rejected_names(names)
        rng = random.Random(422)
        candidates = names | {"a-", "a--", "a[", "Z", "!", "-", "aé"}
        candidates.update("".join(rng.choices(string.printable[:94], k=rng.randint(1, 12)))
                          for _ in range(10000))
        for name in candidates:
            if name in {".", ".."}:
                continue  # not actual directory-entry names
            self.assertEqual(any(fnmatch.fnmatchcase(name, p) for p in patterns),
                             name not in names, name)

    def test_config_is_generated(self):
        config = Path(__file__).with_name("config.yaml").read_text()
        self.assertEqual(config, rendered_config(config))

    def test_allowlist_and_default_deny(self):
        allowed = read_allowlist()
        patterns = compile_excludes(allowed)

        def excluded(path):
            p = ROOT / path
            return any(parent.match(pattern) for parent in (p, *p.parents)
                       for pattern in patterns)

        for path in allowed:
            self.assertFalse(excluded(path), path)
            self.assertFalse(excluded(path + "/nested/2bd78627_dev_shell_mcp/unknown"), path)
            self.assertTrue(excluded(path + "-unknown"), path)
        for path in (
            "workspace/meta-orchestrator-state/worktrees/ws-1/repo/target",
            "workspace/meta-orchestrator-state/backups/old.sqlite",
            "workspace/new-project/unique",
            "home/.cache/uv/file",
            "home/.rustup/toolchains/stable",
            "home/.t3/backups/old.sqlite",
            "home/.t3/worktrees/project",
            "home/.t3/scratch/project",
            "home/.local/bin/t3",
            "home/.local/share/pnpm/store/content",
            "unknown-new-dir/data",
        ):
            self.assertTrue(excluded(path), path)

    @unittest.skipUnless(atomic_contents_add, "pinned SecureTar not installed")
    def test_native_archive_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "fixture"
            keep = [
                "workspace/git-remotes/repo.git/HEAD",
                "workspace/meta-orchestrator-state/control-plane.sqlite",
                "workspace/meta-orchestrator-state/control-plane.sqlite-wal",
                "home/.t3/userdata/attachments/a",
                "home/.config/tool/settings",
                "options.json",
                "home/.config/2bd78627_dev_shell_mcp/new-name",
            ]
            discard = ["workspace/unlisted/data", "home/.cache/file",
                       "home/.t3/backups/old", "workspace/git-remotes-old/HEAD"]
            for name in keep + discard:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture")
            patterns = compile_excludes(read_allowlist())
            def excluded(item):
                full = ROOT / item.relative_to("data")
                return any(full.match(p) for p in patterns)
            archive = root / "fixture.tar"
            with tarfile.open(archive, "w", dereference=False) as tar:
                atomic_contents_add(tar, source, file_filter=excluded, arcname="data")
            with tarfile.open(archive) as tar:
                actual = {m.name.removeprefix("data/") for m in tar if m.isfile()}
            self.assertEqual(actual, set(keep))
