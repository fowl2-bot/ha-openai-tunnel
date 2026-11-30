"""Disposable Restic feasibility drill. Never reads live Dev Shell data."""

from contextlib import closing
import json
import os
from pathlib import Path
import random
import sqlite3
import subprocess
import tempfile
import unittest


BINARY = os.environ.get("RESTIC_TEST_BINARY")


@unittest.skipUnless(BINARY, "provide a verified Restic binary for the offline drill")
class ResticRecoveryDrill(unittest.TestCase):
    def test_dedup_and_restore_two_generations(self):
        binary = Path(BINARY).resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix="restic-fixture-") as temporary:
            root = Path(temporary)
            source = root / "data"
            repo = root / "repository"
            (source / "workspace/project").mkdir(parents=True)
            (source / "home/.t3/userdata").mkdir(parents=True)
            (source / "home/.cache/uv").mkdir(parents=True)
            unique = source / "workspace/project/untracked"
            duplicate = source / "workspace/project/identical-copy"
            # Incompressible deterministic data proves dedup, not compression.
            payload = random.Random(422).randbytes(8 * 1024 * 1024)
            unique.write_bytes(payload)
            duplicate.write_bytes(payload)
            self.assertNotEqual(unique.stat().st_ino, duplicate.stat().st_ino)
            (source / "home/.cache/uv/discard").write_bytes(b"generated")
            db_path = source / "home/.t3/userdata/statev2.sqlite"
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute("CREATE TABLE messages (body TEXT)")
                db.execute("INSERT INTO messages VALUES ('first')")
            password = root / "fixture-password"
            password.write_text("disposable fixture only")
            password.chmod(0o600)
            # Explicit repository, password and cache; ignore ambient Restic
            # config, credentials, hooks, or backend location.
            environment = {
                "PATH": os.defpath, "HOME": str(root), "LANG": "C.UTF-8",
                "RESTIC_PASSWORD_FILE": str(password),
            }

            def run(*args):
                result = subprocess.run(
                    [str(binary), "--repo", str(repo), "--no-cache", *args],
                    env=environment, cwd=root, check=True, capture_output=True,
                    text=True, timeout=60,
                )
                return result.stdout

            def backup():
                output = run("backup", "--json", "--compression", "off",
                             "--host", "disposable", "--exclude",
                             str(source / "home/.cache/uv"), str(source))
                rows = [json.loads(line) for line in output.splitlines()]
                return next(row for row in rows if row["message_type"] == "summary")

            run("init", "--repository-version", "2")
            first = backup()
            # Two identical 8 MiB files should require about 8 MiB of stored data.
            self.assertLess(first["data_added_packed"], 10 * 1024 * 1024)
            self.assertGreater(first["total_bytes_processed"], 16 * 1024 * 1024)
            unchanged = backup()
            self.assertLess(unchanged["data_added_packed"], 128 * 1024)
            changed = b"edited" + payload[6:]
            unique.write_bytes(changed)
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute("INSERT INTO messages VALUES ('second')")
            second = backup()
            self.assertLess(second["data_added_packed"], 5 * 1024 * 1024)
            run("check", "--read-data")

            for summary, expected, messages in (
                (first, payload, [("first",)]),
                (second, changed, [("first",), ("second",)]),
            ):
                restore = root / ("restore-" + summary["snapshot_id"])
                run("restore", summary["snapshot_id"], "--target", str(restore), "--verify")
                restored = restore / source.relative_to("/")
                self.assertEqual((restored / unique.relative_to(source)).read_bytes(), expected)
                self.assertEqual((restored / duplicate.relative_to(source)).read_bytes(), payload)
                self.assertFalse((restored / "home/.cache/uv").exists())
                with closing(sqlite3.connect(restored / db_path.relative_to(source))) as db:
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual(db.execute("SELECT body FROM messages ORDER BY rowid").fetchall(), messages)
            print("Restic fixture packed bytes: first=%d unchanged=%d changed=%d"
                  % (first["data_added_packed"], unchanged["data_added_packed"],
                     second["data_added_packed"]))
