"""Verify native Supervisor directory exclusion patterns and their boundaries."""
from pathlib import Path
import unittest


class BackupExclusions(unittest.TestCase):
    def test_git_checkouts_only(self):
        config = Path(__file__).with_name("config.yaml").read_text()
        paths = [line.strip()[3:-1] for line in config.splitlines()
                 if line.strip().startswith('- "*_dev_shell_mcp/')]
        expected = {
            "workspace/meta-orchestrator-state/worktrees",
            "home/.t3/worktrees/meta-orchestrator",
            "workspace/ha-mcp-native-tools",
            "workspace/openai-mcp-tunnel-python",
        }
        self.assertEqual(set(paths), {"*_dev_shell_mcp/" + p for p in expected})
        root = Path("/data/apps/data/2bd78627_dev_shell_mcp")

        def excluded(relative):
            path = root / relative
            return any(parent.match(pattern) for parent in (path, *path.parents)
                       for pattern in paths)

        for path in expected:
            self.assertTrue(excluded(path + "/checkout/target/output"))
        for path in (
            "workspace/git-remotes/ha-mcp.git/objects/pack/example.pack",
            "workspace/meta-orchestrator-state/control-plane.sqlite",
            "workspace/meta-orchestrator-state/orch-journal.git/HEAD",
            "workspace/catplay-nand-bringup/capture.bin",
            "workspace/meta-orchestrator/.git/refs/heads/unpublished",
            "workspace/ha-openai-tunnel/.git/HEAD",
            "home/.t3/scratch/project/untracked",
            "home/.t3/userdata/statev2.sqlite",
            "home/.t3/userdata/attachments/item",
            "home/.config/opencode/opencode.json",
            "options.json",
        ):
            self.assertFalse(excluded(path), path)
